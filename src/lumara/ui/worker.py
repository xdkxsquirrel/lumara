"""Runs slow work in the background, so that the window stays usable.

Background threads do the work. Everything else here, including each handler and listener, runs on
the window's own thread, because Tkinter allows no other thread to touch a widget.

Work must follow two rules:

* It never uses a widget or another part of the window. It returns a result, and a handler shows it.
* It can end in the middle when Lumara closes. The database undoes an unfinished transaction by
  itself. Work that writes a file must write a temporary file and rename it at the end.

ADR-0003 explains why the threads are made here and not by `ThreadPoolExecutor`.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from queue import SimpleQueue
from typing import Any, Generic, Protocol, TypeVar

LOG = logging.getLogger(__name__)

ResultT = TypeVar("ResultT")

# One long job does not block the next one. With more threads, jobs that calculate in Python would
# freeze the window: the longest pause was 0.2 seconds with two of them, and 0.6 with four.
MAX_THREADS = 2
# Short enough that a result seems to appear at once, and long enough to cost nothing noticeable.
POLL_MILLISECONDS = 50
# Lets a job that listens to a cancel finish cleanly, and is still short for a user who waits for
# the window to close.
CLOSE_WAIT_SECONDS = 1.0


class Scheduler(Protocol):
    """Calls a function later on the window's thread. Every Tkinter widget can do this."""

    def after(self, milliseconds: int, callback: Callable[[], None], /) -> str:
        """Call the function once after this time, and return an identifier for `after_cancel`."""
        ...

    def after_cancel(self, identifier: str, /) -> None:
        """Forget a call that has not happened yet."""
        ...


class JobCancelled(Exception):
    """The user cancelled the job. The work raises this to stop, and should not catch it."""


@dataclass(frozen=True)
class Progress:
    """How many parts of a job are finished, for example 3 of 20 messages."""

    done: int
    total: int


class _JobState:
    """What the window and one background thread both use. Nothing in it belongs to a widget."""

    def __init__(self) -> None:
        self.cancel_requested = threading.Event()
        # Only the newest progress is kept, so a job can report as often as it likes.
        self.progress: Progress | None = None
        self._claim = threading.Lock()

    def claim(self) -> bool:
        """Return True for the first caller only.

        A background thread claims a job to start it, and a cancel claims it to prevent that.
        The lock is never released, so exactly one of them wins.
        """
        return self._claim.acquire(blocking=False)


class JobControl:
    """What the work of a job uses to report progress and to notice a cancel."""

    def __init__(self, state: _JobState) -> None:
        self._state = state

    def check_cancelled(self) -> None:
        """Stop the work here if the user cancelled it. Call this often, between two steps.

        Raises:
            JobCancelled: If the job was cancelled.
        """
        if self._state.cancel_requested.is_set():
            raise JobCancelled

    def report(self, done: int, total: int) -> None:
        """Replace the progress that the window shows.

        Args:
            done: How many parts are finished.
            total: How many parts there are.
        """
        self._state.progress = Progress(done, total)


def _ignore() -> None:
    """Do nothing. For jobs whose cancel needs no reaction."""


@dataclass(frozen=True)
class JobHandlers(Generic[ResultT]):
    """What happens after a job. Exactly one of these is called, once, on the window's thread.

    Attributes:
        on_done: Receives the result. Also called after a cancel that came too late, because the
            work was really done.
        on_error: Receives what the work raised. It is already in the log.
        on_cancelled: Called when the job stopped because of a cancel, or never started.
    """

    on_done: Callable[[ResultT], None]
    on_error: Callable[[BaseException], None]
    on_cancelled: Callable[[], None] = _ignore


class Job:
    """A job as the window sees it. Use it on the window's thread only.

    Attributes:
        label: What the job does, for the user. It can hold a customer's name, so never log it.
    """

    def __init__(self, label: str, state: _JobState, cancel: Callable[[], None]) -> None:
        self.label = label
        self._state = state
        self._cancel = cancel

    @property
    def progress(self) -> Progress | None:
        """The newest progress, or None when the work has not reported any."""
        return self._state.progress

    @property
    def cancelling(self) -> bool:
        """Whether the job was cancelled. The work may need a moment to notice it."""
        return self._state.cancel_requested.is_set()

    def cancel(self) -> None:
        """Ask the job to stop. Does nothing when it has already ended."""
        self._cancel()


# Calls the one handler that fits how the work ended.
_Ending = Callable[[JobHandlers[Any]], None]
# Work that waits for a thread. None tells the thread to stop.
_Task = tuple[_JobState, Callable[[JobControl], object]]


class WorkerController:
    """Runs jobs on a few background threads, and reports their endings on the window's thread.

    Create and use it on the window's thread only.
    """

    def __init__(self, scheduler: Scheduler) -> None:
        self._scheduler = scheduler
        self._tasks: SimpleQueue[_Task | None] = SimpleQueue()
        self._endings: SimpleQueue[tuple[_JobState, _Ending]] = SimpleQueue()
        self._threads: list[threading.Thread] = []
        # In the order they were added. The handlers stay here, out of reach of the threads.
        self._unfinished: dict[_JobState, tuple[Job, JobHandlers[Any]]] = {}
        self._listeners: list[Callable[[], None]] = []
        self._shown_progress: list[Progress | None] = []
        self._timer: str | None = None
        self._closed = False

    @property
    def jobs(self) -> tuple[Job, ...]:
        """The jobs that wait or run, oldest first."""
        return tuple(job for job, _ in self._unfinished.values())

    def add_listener(self, callback: Callable[[], None]) -> None:
        """Call this function after every change of `jobs` or of one of them."""
        self._listeners.append(callback)

    def submit_job(
        self,
        label: str,
        work: Callable[[JobControl], ResultT],
        handlers: JobHandlers[ResultT],
    ) -> Job:
        """Start work in the background, or let it wait until a thread is free.

        Args:
            label: What the job does, for the user.
            work: The slow function. See the rules for work at the top of this module.
            handlers: What happens afterwards.

        Returns:
            The job, which can show its progress and be cancelled.

        Raises:
            RuntimeError: If the controller is closed.
        """
        if self._closed:
            raise RuntimeError("The window is closing, so no new job can start.")
        state = _JobState()
        job = Job(label, state, lambda: self._cancel(state))
        self._unfinished[state] = (job, handlers)
        self._tasks.put((state, work))
        self._add_thread()
        self._schedule_poll()
        self._notify()
        return job

    def close(self) -> None:
        """Cancel every job, and wait a moment for them to stop.

        No handler or listener is called afterwards. A job that does not listen is left behind,
        and ends together with the program.
        """
        if self._closed:
            return
        self._closed = True
        self._stop_poll()
        for state in self._unfinished:
            state.cancel_requested.set()
            state.claim()
        self._unfinished.clear()
        for _ in self._threads:
            self._tasks.put(None)
        # One limit for all threads together, so that several stuck jobs do not add up.
        deadline = time.monotonic() + CLOSE_WAIT_SECONDS
        for thread in self._threads:
            thread.join(max(0.0, deadline - time.monotonic()))
        stuck = sum(thread.is_alive() for thread in self._threads)
        if stuck:
            LOG.warning("Background jobs that did not stop in time: %d", stuck)

    def _add_thread(self) -> None:
        """Start one more thread, until there are enough."""
        if len(self._threads) == MAX_THREADS:
            return
        # Python ends a daemon thread together with the program. It would wait for any other kind,
        # so one stuck job could keep Lumara running after its window has closed.
        arguments = (self._tasks, self._endings)
        thread = threading.Thread(target=_work_through, args=arguments, daemon=True)
        self._threads.append(thread)
        thread.start()

    def _cancel(self, state: _JobState) -> None:
        """Cancel one job, unless it has ended or was cancelled before."""
        if state not in self._unfinished or state.cancel_requested.is_set():
            return
        state.cancel_requested.set()
        # A job that still waits ends now. Otherwise, it would wait for a thread just to stop.
        if state.claim():
            self._endings.put((state, _end_cancelled))
        self._notify()

    def _schedule_poll(self) -> None:
        """Look for news soon. The last job that ends stops this again."""
        if self._timer is None:
            self._timer = self._scheduler.after(POLL_MILLISECONDS, self._poll)

    def _stop_poll(self) -> None:
        """Forget the next look."""
        if self._timer is not None:
            self._scheduler.after_cancel(self._timer)
            self._timer = None

    def _poll(self) -> None:
        """Report new progress and every job that has ended."""
        self._timer = None
        # Before any handler runs. A handler can fail, or can open a dialog and wait for the user,
        # and the other jobs must go on reporting.
        self._schedule_poll()
        if [job.progress for job in self.jobs] != self._shown_progress:
            self._notify()
        # Only the endings that are here now. Handlers that start new jobs could otherwise keep
        # the window busy in this loop.
        for _ in range(self._endings.qsize()):
            # A handler can close the controller, or open a dialog in which this function runs
            # again and reports the rest.
            if self._closed or self._endings.empty():
                return
            self._finish(*self._endings.get())

    def _finish(self, state: _JobState, ending: _Ending) -> None:
        """Remove a job that has ended, and call its handler."""
        _, handlers = self._unfinished.pop(state)
        if not self._unfinished:
            self._stop_poll()
        try:
            self._notify()
        finally:
            # A listener that fails must not cost the job its only answer.
            ending(handlers)

    def _notify(self) -> None:
        """Call every listener, and remember which progress they can see."""
        self._shown_progress = [job.progress for job in self.jobs]
        for listener in self._listeners:
            listener()


def _work_through(
    tasks: SimpleQueue[_Task | None], endings: SimpleQueue[tuple[_JobState, _Ending]]
) -> None:
    """Do one task after the other until None arrives. This is all that a thread does."""
    while (task := tasks.get()) is not None:
        state, work = task
        # A cancel can have claimed the job while it waited.
        if state.claim():
            endings.put((state, _run(work, JobControl(state))))
        # The thread now waits for the next task, and must not keep the data of this one alive.
        del task, state, work


def _run(work: Callable[[JobControl], ResultT], control: JobControl) -> _Ending:
    """Do the work, and return the call of the handler that fits."""
    try:
        result = work(control)
    except JobCancelled:
        return _end_cancelled
    except BaseException as error:
        # Also SystemExit, which would silently end this thread and leave the job open forever.
        LOG.exception("A background job failed")
        failure = error
        return lambda handlers: handlers.on_error(failure)
    return lambda handlers: handlers.on_done(result)


def _end_cancelled(handlers: JobHandlers[Any]) -> None:
    """Report a job that was stopped by a cancel."""
    handlers.on_cancelled()
