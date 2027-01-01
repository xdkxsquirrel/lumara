"""The bar at the bottom of the main window, with the last message and the running job."""

from __future__ import annotations

import tkinter as tk
from enum import Enum
from tkinter import ttk

from lumara.ui.texts import shorten
from lumara.ui.worker import Job, WorkerController

# The rest of a small window is for the progress, the button, and the message.
MAX_JOB_LETTERS = 24
# A message with several lines still has about five words in each. Points grow with the scale of
# the screen.
_MIN_TEXT_WIDTH = "150p"
_BAR_LENGTH = "60p"
_SPACE = "6p"
_SMALL_SPACE = "3p"
# The message gives up its space first, down to the width above. Only then is a job cut off.
_TEXT_WEIGHT, _JOB_WEIGHT = 1000, 1


class MessageKind(Enum):
    """What a message is about. The value is the word in front of it, which does not need color."""

    INFO = "Info"
    SUCCESS = "Done"
    WARNING = "Warning"
    ERROR = "Error"


_STYLES = {
    MessageKind.INFO: "Info.TLabel",
    MessageKind.SUCCESS: "Success.TLabel",
    MessageKind.WARNING: "Warning.TLabel",
    MessageKind.ERROR: "Error.TLabel",
}


class StatusBar(ttk.Frame):
    """Shows the last message, and the oldest job while one is unfinished.

    Args:
        parent: The widget that holds the bar.
        worker: Runs the jobs.
    """

    def __init__(self, parent: tk.Misc, worker: WorkerController) -> None:
        super().__init__(parent, padding=(_SPACE, _SMALL_SPACE))
        self._worker = worker
        self._kind = ttk.Label(self)
        self._kind.grid(row=0, column=0, padx=(0, _SPACE))
        self._text = ttk.Label(self)
        self._text.grid(row=0, column=1, sticky="ew")
        # A long message gets as many lines as it needs.
        self._text.bind("<Configure>", lambda e: self._text.configure(wraplength=e.width))
        self._job_frame = ttk.Frame(self)
        self._build_job()
        self.columnconfigure(1, weight=_TEXT_WEIGHT, minsize=_MIN_TEXT_WIDTH)
        self.columnconfigure(2, weight=_JOB_WEIGHT)
        # The bar would otherwise grow with each job, and everything above it would jump.
        self.rowconfigure(0, minsize=self._cancel.winfo_reqheight())
        worker.add_listener(self._show_jobs)
        self._show_jobs()

    def show(self, message: str, kind: MessageKind) -> None:
        """Show a message instead of the last one.

        Args:
            message: What happened, in plain words. It can have a customer's name.
            kind: What the message is about.
        """
        self._kind.configure(text=kind.value, style=_STYLES[kind])
        self._text.configure(text=message)

    def _build_job(self) -> None:
        """Make everything that is visible during a job. The button is first, and never cut off."""
        self._cancel = ttk.Button(self._job_frame, text="Cancel", command=self._cancel_job)
        self._count = ttk.Label(self._job_frame)
        self._bar = ttk.Progressbar(self._job_frame, length=_BAR_LENGTH)
        self._label = ttk.Label(self._job_frame)
        for widget in (self._cancel, self._count, self._bar, self._label):
            widget.pack(side="right", padx=(_SPACE, 0))

    def _show_jobs(self) -> None:
        """Show the oldest job, or nothing if all jobs have ended."""
        jobs = self._worker.jobs
        if not jobs:
            self._hide_job()
            return
        parts = [self._show_progress(jobs[0])]
        if len(jobs) > 1:
            parts.append(f"and {len(jobs) - 1:,} more")
        self._count.configure(text=" ".join(filter(None, parts)))
        self._label.configure(text=shorten(jobs[0].label, MAX_JOB_LETTERS))
        self._cancel.configure(state="disabled" if jobs[0].cancelling else "normal")
        self._job_frame.grid(row=0, column=2, sticky="e")

    def _show_progress(self, job: Job) -> str:
        """Move the bar, and return the text about the progress.

        The bar moves by itself if the job does not know how much is finished.
        """
        progress = job.progress
        text = ""
        if progress is not None and progress.total > 0:
            text = f"{progress.done:,} of {progress.total:,}"
            self._bar.stop()
            share = min(progress.done / progress.total, 1)
            self._bar.configure(mode="determinate", maximum=1, value=share)
        elif str(self._bar.cget("mode")) != "indeterminate":
            # Each new start would begin again at the left side.
            self._bar.configure(mode="indeterminate", maximum=100, value=0)
            self._bar.start()
        return "Cancelling" if job.cancelling else text

    def _hide_job(self) -> None:
        """Hide the job. Its button must not keep the keyboard focus, because no key would work."""
        self._bar.stop()
        self._bar.configure(mode="determinate")
        if str(self.tk.call("focus")) == str(self._cancel):
            following = self._cancel.tk_focusNext()
            if following is not None:
                following.focus_set()
        self._job_frame.grid_remove()

    def _cancel_job(self) -> None:
        """Cancel the job that is visible."""
        for job in self._worker.jobs[:1]:
            job.cancel()
