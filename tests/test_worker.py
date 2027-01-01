"""Checks background jobs without a window. A stand-in plays the part of Tkinter's `after`."""

from __future__ import annotations

import logging
import subprocess
import sys
import threading
import time
import weakref
from collections.abc import Callable, Iterator

import pytest

from lumara.ui.worker import (
    CLOSE_WAIT_SECONDS,
    MAX_THREADS,
    POLL_MILLISECONDS,
    Job,
    JobCancelled,
    JobControl,
    JobHandlers,
    Progress,
    WorkerController,
)

# Only reached when something is broken. Generous, because a busy GitHub machine can be slow.
GIVE_UP_SECONDS = 20.0
PRIVATE = "Jane Customer"


class WindowStandIn:
    """Keeps calls for later, as a window does, and runs them when a test asks for it.

    Attributes:
        calls: The functions that wait, by identifier.
        errors: What the functions raised. Tkinter also catches such errors and goes on.
    """

    def __init__(self) -> None:
        self.calls: dict[str, Callable[[], None]] = {}
        self.errors: list[BaseException] = []
        self._count = 0

    def after(self, milliseconds: int, callback: Callable[[], None], /) -> str:
        """Remember the call."""
        assert milliseconds == POLL_MILLISECONDS
        self._count += 1
        self.calls[str(self._count)] = callback
        return str(self._count)

    def after_cancel(self, identifier: str, /) -> None:
        """Forget the call."""
        del self.calls[identifier]

    def run_once(self) -> None:
        """Run every call that waits now."""
        for identifier in list(self.calls):
            callback = self.calls.pop(identifier, None)
            if callback is None:
                continue
            try:
                callback()
            except Exception as error:
                self.errors.append(error)

    def run_until(self, condition: Callable[[], object]) -> None:
        """Run calls until the condition is true, and fail if that takes far too long."""
        give_up = time.monotonic() + GIVE_UP_SECONDS
        while not condition():
            assert time.monotonic() < give_up, "the job never reached the expected state"
            self.run_once()
            # Gives the background threads a turn.
            time.sleep(0.001)


class Answers:
    """Handlers that write down what they were called with, and on which thread."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, object]] = []
        self.threads: set[int] = set()

    def _add(self, name: str, value: object) -> None:
        self.calls.append((name, value))
        self.threads.add(threading.get_ident())

    def handlers(self, name: str = "") -> JobHandlers[object]:
        """Return handlers for one job. The name tells several jobs apart."""
        return JobHandlers(
            on_done=lambda result: self._add(f"{name}done", result),
            on_error=lambda error: self._add(f"{name}error", type(error)),
            on_cancelled=lambda: self._add(f"{name}cancelled", None),
        )


class Gate:
    """Work that starts, and then waits until the test opens the gate."""

    def __init__(self) -> None:
        self.started = threading.Event()
        self.open = threading.Event()

    def ignore_cancel(self, control: JobControl) -> str:
        """Wait, and never look at the cancel."""
        self.started.set()
        assert self.open.wait(GIVE_UP_SECONDS)
        return "finished"

    def listen(self, control: JobControl) -> str:
        """Wait, and stop soon after a cancel."""
        self.started.set()
        give_up = time.monotonic() + GIVE_UP_SECONDS
        while not self.open.wait(0.001):
            control.check_cancelled()
            assert time.monotonic() < give_up
        return "finished"


@pytest.fixture
def window() -> WindowStandIn:
    """Return a stand-in for the window."""
    return WindowStandIn()


@pytest.fixture
def answers() -> Answers:
    """Return an empty list of answers."""
    return Answers()


@pytest.fixture
def gates() -> Iterator[list[Gate]]:
    """Return gates that all open after the test, so that no thread stays behind."""
    gates = [Gate() for _ in range(MAX_THREADS + 3)]
    yield gates
    for gate in gates:
        gate.open.set()


@pytest.fixture
def worker(window: WindowStandIn, gates: list[Gate]) -> Iterator[WorkerController]:
    """Return a controller that is closed after the test."""
    controller = WorkerController(window)
    yield controller
    for gate in gates:
        gate.open.set()
    controller.close()


def fail(control: JobControl) -> None:
    """Fail with a message that holds private text."""
    raise ValueError(PRIVATE)


def wait_for_endings(worker: WorkerController, count: int) -> None:
    """Wait until this many jobs have ended, without reporting them yet."""
    give_up = time.monotonic() + GIVE_UP_SECONDS
    while worker._endings.qsize() < count:
        assert time.monotonic() < give_up, "the job never ended"
        time.sleep(0.001)


def fill_threads(worker: WorkerController, gates: list[Gate], answers: Answers) -> list[Job]:
    """Keep every thread busy with a job that waits at its gate."""
    jobs = []
    for number in range(MAX_THREADS):
        work = gates[number].ignore_cancel
        jobs.append(worker.submit_job("Busy", work, answers.handlers(f"{number}-")))
        assert gates[number].started.wait(GIVE_UP_SECONDS)
    return jobs


# --- How a job ends ------------------------------------------------------------------------


def test_result_arrives_on_the_thread_of_the_window(
    window: WindowStandIn, worker: WorkerController, answers: Answers
) -> None:
    """The work runs elsewhere, so the window stays usable."""
    worker.submit_job("Count", lambda control: threading.get_ident(), answers.handlers())
    window.run_until(lambda: answers.calls)
    [(name, work_thread)] = answers.calls
    assert name == "done"
    assert work_thread != threading.get_ident()
    assert answers.threads == {threading.get_ident()}
    assert worker.jobs == ()


def test_failed_job_is_reported_and_logged(
    window: WindowStandIn,
    worker: WorkerController,
    answers: Answers,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The log line has the error for its type and place, but not what the job was about."""
    worker.submit_job(f"Send to {PRIVATE}", fail, answers.handlers())
    window.run_until(lambda: answers.calls)
    assert answers.calls == [("error", ValueError)]
    [record] = caplog.records
    assert (record.levelno, record.name) == (logging.ERROR, "lumara.ui.worker")
    assert record.getMessage() == "A background job failed"
    assert record.exc_info is not None
    assert record.exc_info[0] is ValueError


@pytest.mark.parametrize("error", [SystemExit, KeyboardInterrupt])
def test_work_cannot_end_its_thread(
    error: type[BaseException], window: WindowStandIn, worker: WorkerController, answers: Answers
) -> None:
    """Python ends a thread silently after `SystemExit`, and the job would stay open forever."""

    def leave(control: JobControl) -> None:
        """Raise an error that is no `Exception`."""
        raise error

    for _ in range(MAX_THREADS + 1):
        worker.submit_job("Leave", leave, answers.handlers())
    window.run_until(lambda: not worker.jobs)
    assert answers.calls == [("error", error)] * (MAX_THREADS + 1)


def test_running_job_stops_after_a_cancel(
    window: WindowStandIn, worker: WorkerController, answers: Answers, gates: list[Gate]
) -> None:
    """The window shows that it is stopping, until the work has noticed it."""
    job = worker.submit_job("Import", gates[0].listen, answers.handlers())
    assert gates[0].started.wait(GIVE_UP_SECONDS)
    assert not job.cancelling
    job.cancel()
    assert job.cancelling
    assert worker.jobs == (job,)
    window.run_until(lambda: answers.calls)
    assert answers.calls == [("cancelled", None)]
    assert worker.jobs == ()


def test_job_that_finished_anyway_is_done(
    window: WindowStandIn, worker: WorkerController, answers: Answers, gates: list[Gate]
) -> None:
    """The change was made, so "cancelled" would be wrong."""
    job = worker.submit_job("Save", gates[0].ignore_cancel, answers.handlers())
    assert gates[0].started.wait(GIVE_UP_SECONDS)
    job.cancel()
    gates[0].open.set()
    window.run_until(lambda: answers.calls)
    assert answers.calls == [("done", "finished")]


def test_work_can_stop_itself(
    window: WindowStandIn, worker: WorkerController, answers: Answers
) -> None:
    """`JobCancelled` means the same wherever it comes from."""

    def give_up(control: JobControl) -> None:
        """Stop without a click on Cancel."""
        raise JobCancelled

    worker.submit_job("Import", give_up, answers.handlers())
    window.run_until(lambda: answers.calls)
    assert answers.calls == [("cancelled", None)]


def test_cancel_works_without_a_handler(
    window: WindowStandIn, worker: WorkerController, answers: Answers, gates: list[Gate]
) -> None:
    """Most screens need no reaction to a cancel."""
    handlers = JobHandlers[str](answers.handlers().on_done, answers.handlers().on_error)
    job = worker.submit_job("Import", gates[0].listen, handlers)
    job.cancel()
    window.run_until(lambda: not worker.jobs)
    assert answers.calls == []
    assert window.errors == []


def test_second_and_late_cancels_do_nothing(
    window: WindowStandIn, worker: WorkerController, answers: Answers, gates: list[Gate]
) -> None:
    """An impatient user gets one answer."""
    changes: list[int] = []
    stopped = worker.submit_job("Import", gates[0].listen, answers.handlers())
    done = worker.submit_job("Count", lambda control: 3, answers.handlers())
    window.run_until(lambda: answers.calls)
    worker.add_listener(lambda: changes.append(len(worker.jobs)))
    done.cancel()
    assert not done.cancelling
    stopped.cancel()
    stopped.cancel()
    assert changes == [1]
    window.run_until(lambda: not worker.jobs)
    assert answers.calls == [("done", 3), ("cancelled", None)]


# --- Several jobs --------------------------------------------------------------------------


def test_waiting_job_never_starts_after_a_cancel(
    window: WindowStandIn, worker: WorkerController, answers: Answers, gates: list[Gate]
) -> None:
    """It ends at once, although every thread is still busy."""
    busy = fill_threads(worker, gates, answers)
    waiting = gates[MAX_THREADS]
    job = worker.submit_job("Wait", waiting.ignore_cancel, answers.handlers())
    job.cancel()
    window.run_until(lambda: answers.calls)
    assert answers.calls == [("cancelled", None)]
    assert worker.jobs == tuple(busy)
    for gate in gates:
        gate.open.set()
    window.run_until(lambda: not worker.jobs)
    assert not waiting.started.is_set()
    assert len(answers.calls) == MAX_THREADS + 1


def test_jobs_start_in_the_order_they_were_added(
    window: WindowStandIn, worker: WorkerController, answers: Answers, gates: list[Gate]
) -> None:
    """All but one thread are busy, so the order of the others is certain."""
    fill_threads(worker, gates, answers)
    names = [f"job {number}" for number in range(20)]
    started: list[str] = []
    for name in names:
        worker.submit_job(name, lambda control, name=name: started.append(name), answers.handlers())
    assert [job.label for job in worker.jobs] == ["Busy"] * MAX_THREADS + names
    assert started == []
    gates[0].open.set()
    window.run_until(lambda: len(worker.jobs) == MAX_THREADS - 1)
    assert started == names


def test_few_threads_do_all_the_work(
    window: WindowStandIn, worker: WorkerController, answers: Answers
) -> None:
    """Four jobs that calculated at the same moment froze a real window for over half a second."""
    used: set[int] = set()
    for _ in range(50):
        worker.submit_job(
            "Count", lambda control: used.add(threading.get_ident()), answers.handlers()
        )
    window.run_until(lambda: not worker.jobs)
    assert 1 <= len(used) <= MAX_THREADS
    assert MAX_THREADS == 2, "measure the pauses of a real window before you change this"


def test_every_job_gets_exactly_one_answer(window: WindowStandIn, worker: WorkerController) -> None:
    """A cancel can arrive at the same moment in which a thread starts or finishes the job."""
    everyone = [Answers() for _ in range(600)]
    started: set[int] = set()
    for number, answers in enumerate(everyone):
        job = worker.submit_job(
            "Count", lambda control, number=number: started.add(number), answers.handlers()
        )
        if number % 3:
            job.cancel()
    window.run_until(lambda: not worker.jobs)
    for number, answers in enumerate(everyone):
        expected = "done" if number in started else "cancelled"
        assert [name for name, _ in answers.calls] == [expected]
    assert window.errors == []


def test_failed_handler_does_not_stop_the_other_jobs(
    window: WindowStandIn, worker: WorkerController, answers: Answers, gates: list[Gate]
) -> None:
    """Tkinter's error handler gets the error, and everyone else still gets an answer."""

    def break_down(result: object) -> None:
        """Fail like a screen with a mistake in it."""
        raise ZeroDivisionError

    jobs = MAX_THREADS + 1
    for number in range(jobs):
        handlers = JobHandlers(break_down, break_down) if number == 0 else answers.handlers()
        worker.submit_job("Work", gates[number].ignore_cancel, handlers)
        gates[number].open.set()
    window.run_until(lambda: not worker.jobs)
    assert [type(error) for error in window.errors] == [ZeroDivisionError]
    assert answers.calls == [("done", "finished")] * (jobs - 1)
    assert window.calls == {}


def test_waiting_handler_does_not_stop_the_other_jobs(
    window: WindowStandIn, worker: WorkerController, answers: Answers, gates: list[Gate]
) -> None:
    """A handler can open a dialog in which the window goes on working."""

    def ask_the_user(result: object) -> None:
        """Let the other job finish while this handler is still running."""
        gates[1].open.set()
        window.run_until(lambda: answers.calls)

    worker.submit_job("Ask", gates[0].ignore_cancel, JobHandlers(ask_the_user, ask_the_user))
    worker.submit_job("Other", gates[1].ignore_cancel, answers.handlers())
    gates[0].open.set()
    window.run_until(lambda: not worker.jobs)
    assert answers.calls == [("done", "finished")]
    assert window.errors == []


def test_waiting_handler_finds_jobs_that_have_already_ended(
    window: WindowStandIn, worker: WorkerController, answers: Answers
) -> None:
    """The dialog reports the second job, and nothing waits for it again afterwards."""

    def ask_the_user(result: object) -> None:
        """Let the window report the other job while this handler is still running."""
        window.run_until(lambda: answers.calls)

    worker.submit_job("Ask", lambda control: None, JobHandlers(ask_the_user, ask_the_user))
    wait_for_endings(worker, 1)
    worker.submit_job("Other", lambda control: None, answers.handlers())
    wait_for_endings(worker, 2)
    window.run_once()
    assert answers.calls == [("done", None)]
    assert (worker.jobs, window.calls, window.errors) == ((), {}, [])


def test_handler_can_start_the_next_job(window: WindowStandIn, worker: WorkerController) -> None:
    """The window gets a turn after each step, even when the next step has already ended."""
    steps: list[int] = []

    def next_step(step: int) -> None:
        """Start another step, and wait until it has ended."""
        steps.append(step)
        if step < 4:
            worker.submit_job("Step", lambda control: step + 1, JobHandlers(next_step, print))
            wait_for_endings(worker, 1)

    worker.submit_job("Step", lambda control: 1, JobHandlers(next_step, print))
    wait_for_endings(worker, 1)
    for turn in range(1, 5):
        window.run_once()
        assert steps == list(range(1, turn + 1))
    assert window.calls == {}
    assert window.errors == []


# --- Progress and listeners ----------------------------------------------------------------


def test_only_the_newest_progress_is_shown(
    window: WindowStandIn, worker: WorkerController, answers: Answers, gates: list[Gate]
) -> None:
    """Thousands of reports cause one change in the window."""
    total = 5000

    def report_often(control: JobControl) -> str:
        """Report each part once the test listens, and then wait."""
        assert gates[1].open.wait(GIVE_UP_SECONDS)
        for done in range(1, total + 1):
            control.report(done, total)
        return gates[0].ignore_cancel(control)

    job = worker.submit_job("Import", report_often, answers.handlers())
    shown: list[Progress | None] = []
    worker.add_listener(lambda: shown.append(job.progress))
    gates[1].open.set()
    assert gates[0].started.wait(GIVE_UP_SECONDS)
    window.run_once()
    window.run_once()
    assert shown == [Progress(total, total)]


def test_listener_hears_about_every_change(
    window: WindowStandIn, worker: WorkerController, answers: Answers, gates: list[Gate]
) -> None:
    """The status bar needs to know about a new job, a cancel, and an ending, and nothing else."""
    seen: list[list[tuple[str, bool]]] = []
    worker.add_listener(lambda: seen.append([(job.label, job.cancelling) for job in worker.jobs]))
    assert seen == []
    job = worker.submit_job("Import", gates[0].listen, answers.handlers())
    assert job.progress is None
    assert gates[0].started.wait(GIVE_UP_SECONDS)
    window.run_once()
    job.cancel()
    window.run_until(lambda: answers.calls)
    assert seen == [[("Import", False)], [("Import", True)], []]


def test_failed_listener_does_not_cost_a_job_its_answer(
    window: WindowStandIn, worker: WorkerController, answers: Answers, gates: list[Gate]
) -> None:
    """A mistake in the status bar must not look like a job that never ends."""

    def break_down() -> None:
        """Fail like a status bar with a mistake in it."""
        raise ZeroDivisionError

    worker.submit_job("Save", gates[0].ignore_cancel, answers.handlers())
    worker.add_listener(break_down)
    gates[0].open.set()
    window.run_until(lambda: answers.calls)
    assert answers.calls == [("done", "finished")]
    assert [type(error) for error in window.errors] == [ZeroDivisionError]


def test_idle_controller_schedules_nothing(
    window: WindowStandIn, worker: WorkerController, answers: Answers, gates: list[Gate]
) -> None:
    """A window that only stands open costs no computing time."""
    assert window.calls == {}
    for gate in gates[:2]:
        worker.submit_job("Wait", gate.ignore_cancel, answers.handlers())
        assert len(window.calls) == 1, "one look serves all jobs"
    window.run_once()
    assert len(window.calls) == 1
    for gate in gates:
        gate.open.set()
    window.run_until(lambda: len(answers.calls) == 2)
    assert window.calls == {}


def test_finished_job_keeps_nothing_in_memory(
    window: WindowStandIn, worker: WorkerController, answers: Answers
) -> None:
    """A thread that waits for its next job must not hold on to a large document."""

    class Document:
        """Something large."""

    document = Document()
    alive = weakref.ref(document)
    handlers = JobHandlers[object](lambda result: answers.calls.append(("done", 0)), print)
    worker.submit_job("Read", lambda control, document=document: document, handlers)
    del document, handlers
    window.run_until(lambda: answers.calls)
    # The thread can need a moment to go back to waiting.
    window.run_until(lambda: alive() is None)


# --- Closing -------------------------------------------------------------------------------


def test_close_stops_jobs_and_calls_nobody(
    window: WindowStandIn, answers: Answers, gates: list[Gate]
) -> None:
    """The widgets that the handlers use are gone by then."""
    worker = WorkerController(window)
    changes: list[int] = []
    for gate in gates:
        worker.submit_job("Import", gate.listen, answers.handlers())
    for gate in gates[:MAX_THREADS]:
        assert gate.started.wait(GIVE_UP_SECONDS)
    worker.add_listener(lambda: changes.append(1))
    started = time.monotonic()
    worker.close()
    assert time.monotonic() - started < CLOSE_WAIT_SECONDS, "every job listened to the cancel"
    assert [gate.started.is_set() for gate in gates] == [True] * MAX_THREADS + [False] * 3
    assert (worker.jobs, window.calls, answers.calls, changes) == ((), {}, [], [])
    with pytest.raises(RuntimeError, match="closing"):
        worker.submit_job("Late", fail, answers.handlers())
    worker.close()


def test_close_waits_once_for_all_stuck_jobs(
    window: WindowStandIn,
    worker: WorkerController,
    answers: Answers,
    gates: list[Gate],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Two stuck jobs take as long as one, and the log says how many there were."""
    fill_threads(worker, gates, answers)
    started = time.monotonic()
    worker.close()
    # A second click on the close button does not wait or write to the log again.
    worker.close()
    waited = time.monotonic() - started
    # Almost twice the limit leaves room for a slow machine, and is still less than one wait for
    # each thread.
    assert CLOSE_WAIT_SECONDS * 0.9 <= waited < CLOSE_WAIT_SECONDS * 1.9
    message = f"Background jobs that did not stop in time: {MAX_THREADS}"
    assert [record.getMessage() for record in caplog.records] == [message]


def test_handler_can_close_the_controller(
    window: WindowStandIn, answers: Answers, gates: list[Gate]
) -> None:
    """Nobody is called after that, although another job has ended as well."""
    worker = WorkerController(window)
    close = JobHandlers[object](lambda result: worker.close(), print)
    worker.submit_job("Close", lambda control: None, close)
    wait_for_endings(worker, 1)
    worker.submit_job("Other", lambda control: None, answers.handlers())
    wait_for_endings(worker, 2)
    window.run_once()
    window.run_once()
    assert (answers.calls, window.calls, window.errors) == ([], {}, [])


STUCK_PROGRAM = """
import threading
from lumara.ui.worker import JobHandlers, WorkerController

class Window:
    def after(self, milliseconds, callback): return ""
    def after_cancel(self, identifier): pass

started = threading.Event()
def stuck(control):
    started.set()
    threading.Event().wait()

worker = WorkerController(Window())
worker.submit_job("Stuck", stuck, JobHandlers(print, print))
assert started.wait(20)
worker.close()
print("closed")
"""


def test_stuck_job_cannot_keep_the_program_running() -> None:
    """A real program ends, although one of its jobs never does."""
    command = [sys.executable, "-c", STUCK_PROGRAM]
    result = subprocess.run(command, capture_output=True, text=True, timeout=GIVE_UP_SECONDS)
    assert (result.returncode, result.stdout) == (0, "closed\n")
