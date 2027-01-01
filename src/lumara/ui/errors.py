"""Tells the user when something goes wrong, and keeps the window usable.

Tkinter prints an error from a click or a timer to the console and goes on. The finished program
has no console, so `ErrorReporter` writes each one to the log and shows a message.

Nothing here waits for the user. A message that waits inside an error handler would stop the code
that failed from being cleaned up, and a timer could fail again inside it without an end.
"""

from __future__ import annotations

import logging
import time
import tkinter as tk
import traceback
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from tkinter import messagebox, ttk
from types import CodeType, TracebackType

LOG = logging.getLogger(__name__)

# A timer that fails more often than this is annoying enough to be shown only once. After a longer
# pause, the user has probably tried something again, and must hear that it failed again.
REPEAT_SECONDS = 10.0
# When a window closes, Windows gives the keyboard focus to the one below it, a moment later. A
# message that is already open by then never gets the focus, and no key works any more. One
# millisecond is enough, because Tk handles the waiting news from Windows first.
_OPEN_DELAY_MILLISECONDS = 1
# About 75 letters in a line, which is easy to read. Points grow with the scale of the screen.
_TEXT_WIDTH = "300p"
_WIDE_SPACE = "12p"

# Every step that led to an error. It holds no value from the program, so it is safe to keep.
_Place = tuple[type[BaseException], tuple[tuple[CodeType, int], ...]]


def show_startup_problem(message: str) -> None:
    """Show a problem that keeps Lumara from starting, and wait until the user has read it.

    This uses the message box of Windows, because the main window and its theme may not exist yet.

    Args:
        message: What happened and what the user can do, in plain words.
    """
    try:
        messagebox.showerror("Lumara could not start", message)
    except (tk.TclError, RuntimeError):
        # Tkinter itself cannot start. There is no other way to reach the user.
        LOG.exception("The message about a problem at startup could not be shown")


@dataclass(frozen=True)
class _Message:
    """What one dialog says."""

    title: str
    text: str


class ErrorReporter:
    """Logs unexpected errors, and shows messages one after the other.

    Args:
        root: The main window.
        log_path: The log file, which the message about an unexpected error names.
    """

    def __init__(self, root: tk.Tk, log_path: str) -> None:
        self._root = root
        self._unexpected = _Message(
            "Something went wrong",
            "Something went wrong, and your last action may not be finished. "
            "Please check it before you go on.\n\n"
            f"Technical details for support are in this file:\n{log_path}",
        )
        # The first one is on the screen, and the others wait.
        self._messages: list[_Message] = []
        # When each error that repeats by itself was last seen.
        self._repeating: dict[_Place, float] = {}

    def install(self) -> None:
        """Receive every error from a click, a key press, or a timer from now on."""
        self._root.report_callback_exception = self._report_error

    def show_problem(self, title: str, message: str) -> None:
        """Show an expected problem, such as a record that someone else has changed.

        The call returns at once. While another message is open, this one waits for its turn.

        Args:
            title: The problem in a few words.
            message: What happened and what the user can do, in plain words.
        """
        self._add(_Message(title, message))

    def _report_error(
        self, kind: type[BaseException], error: BaseException, trace: TracebackType | None
    ) -> None:
        """Log an unexpected error and show a message about it.

        Raises:
            SystemExit: If the program should end, and the same for KeyboardInterrupt.
        """
        if issubclass(kind, SystemExit | KeyboardInterrupt):
            raise error
        # The user must hear about the error, even if the log has a problem of its own.
        with suppress(Exception):
            LOG.error("An action in the window failed", exc_info=error)
        if not self._repeats_by_itself(kind, trace):
            self._add(self._unexpected)

    def _repeats_by_itself(self, kind: type[BaseException], trace: TracebackType | None) -> bool:
        """Return True for an error that the user already knows about, and that does not stop.

        The user cannot start anything while a message is open. An error that arrives then comes
        from a timer. Without this check, its next message would open right after the first one
        is closed, and the window could not be used any more.
        """
        steps = tuple((frame.f_code, line) for frame, line in traceback.walk_tb(trace))
        place, now = (kind, steps), time.monotonic()
        last_seen = self._repeating.get(place)
        known = last_seen is not None and now - last_seen < REPEAT_SECONDS
        if known or self._messages:
            self._repeating[place] = now
        return known

    def _add(self, message: _Message) -> None:
        """Show a message now or after the others, unless it is already one of them."""
        if message in self._messages:
            return
        self._messages.append(message)
        if len(self._messages) == 1:
            self._open_soon()

    def _open_soon(self) -> None:
        """Open the first message in a moment."""
        self._root.after(_OPEN_DELAY_MILLISECONDS, self._open_first)

    def _open_first(self) -> None:
        """Open the first message, or go on with the next one if this is not possible."""
        try:
            if _close_open_list(self._root):
                # The list is a window too, so its focus also moves a moment later. Without this
                # pause, the message got no keys in 7 of 20 tries.
                self._open_soon()
            else:
                _MessageWindow(self._root, self._messages[0], self._open_next)
        except Exception:
            # A problem with the log must not keep the next message from opening.
            with suppress(Exception):
                LOG.exception("A message could not be shown")
            self._open_next()

    def _open_next(self) -> None:
        """Forget the first message, and open the one after it."""
        del self._messages[0]
        if self._messages:
            self._open_soon()


class _MessageWindow:
    """One open message. The rest of Lumara cannot be used until it is closed.

    Args:
        root: The main window.
        message: What to show.
        on_close: Called after the window has closed.
    """

    def __init__(self, root: tk.Tk, message: _Message, on_close: Callable[[], None]) -> None:
        self._root = root
        self._on_close = on_close
        # The window that had all clicks and key presses before, such as another dialog.
        self._earlier_grab = ""
        self._parent = self._find_parent()
        self._window = tk.Toplevel(root)
        try:
            self._window.withdraw()
            self._build(message)
            self._open()
        except BaseException:
            # Half a window without a button could not be closed.
            self._window.destroy()
            raise

    def _build(self, message: _Message) -> None:
        """Fill the window, and connect the mouse and the keyboard."""
        window = self._window
        window.title(message.title)
        window.resizable(False, False)
        frame = ttk.Frame(window, padding=_WIDE_SPACE)
        frame.pack()
        ttk.Label(frame, text=message.text, wraplength=_TEXT_WIDTH).pack(anchor="w")
        self._button = ttk.Button(frame, text="OK", style="Accent.TButton", command=self._close)
        self._button.pack(anchor="e", pady=(_WIDE_SPACE, 0))
        window.protocol("WM_DELETE_WINDOW", self._close)
        for key in ("<Return>", "<Escape>"):
            window.bind(key, self._close)
        window.bind("<Map>", self._take_control)
        window.bind("<Unmap>", self._stay_visible)

    def _open(self) -> None:
        """Open the window in the middle of its parent, but never outside the screen."""
        window = self._window
        # Calculates the size of the text.
        window.update_idletasks()
        middle_x, middle_y = self._middle_of_parent()
        # The virtual root covers all screens together.
        left, width = window.winfo_vrootx(), window.winfo_vrootwidth()
        top, height = window.winfo_vrooty(), window.winfo_vrootheight()
        x = _fit(middle_x, window.winfo_reqwidth(), left, width)
        y = _fit(middle_y, window.winfo_reqheight(), top, height)
        window.geometry(f"+{x}+{y}")
        # Stays above the parent, and is minimized together with it.
        self._ask("wm", "transient", str(window), self._parent)
        window.deiconify()

    def _middle_of_parent(self) -> tuple[int, int]:
        """Return the middle of the parent, or of the screen while the parent is hidden."""
        if not self._is_visible(self._parent):
            return self._window.winfo_screenwidth() // 2, self._window.winfo_screenheight() // 2
        facts = ("rootx", "rooty", "width", "height")
        x, y, width, height = (int(self._ask("winfo", fact, self._parent)) for fact in facts)
        return x + width // 2, y + height // 2

    def _find_parent(self) -> str:
        """Return the window that the user works in, which can also be another dialog."""
        dialog = self._ask("grab", "current", ".")
        return dialog if dialog and self._is_visible(dialog) else "."

    def _take_control(self, event: tk.Event[tk.Misc]) -> None:
        """Receive all clicks and key presses. Tk allows this only once the window is visible."""
        # The window also gets this event for each widget inside it, and again after it was
        # minimized.
        holder = self._ask("grab", "current", ".")
        if event.widget is self._window and holder != str(self._window):
            self._earlier_grab = holder
            self._window.grab_set()
            self._button.focus_set()

    def _stay_visible(self, event: tk.Event[tk.Misc]) -> None:
        """Open again after the other dialog below this one was hidden.

        Windows hides both together. Nobody could then close this one, and it would still receive
        all clicks. When the user minimizes Lumara, both come back together later.
        """
        if event.widget is self._window and self._root.state() not in ("iconic", "withdrawn"):
            self._window.transient(self._root)
            self._window.deiconify()

    def _close(self, _event: object = None) -> None:
        """Close the window, and give control back. Windows returns the keyboard focus itself."""
        self._window.destroy()
        if self._earlier_grab and self._is_visible(self._earlier_grab):
            self._ask("grab", "set", self._earlier_grab)
        self._on_close()

    def _is_visible(self, path: str) -> bool:
        """Return True for a widget that exists and is on the screen."""
        return all(self._ask("winfo", fact, path) == "1" for fact in ("exists", "viewable"))

    def _ask(self, *command: str) -> str:
        """Send a command to Tk itself, and return its answer."""
        return _ask(self._root, *command)


def _close_open_list(root: tk.Tk) -> bool:
    """Close the list of a Combobox if it is open, and return True in that case.

    The list would otherwise close when the message opens. It then gives the keyboard focus back
    to its field, and the message could not be closed with a key.
    """
    holder = _ask(root, "grab", "current", ".")
    if not holder or _ask(root, "winfo", "class", holder) != "ComboboxPopdown":
        return False
    _ask(root, "ttk::combobox::Unpost", _ask(root, "winfo", "parent", holder))
    return True


def _ask(root: tk.Tk, *command: str) -> str:
    """Send a command to Tk itself, and return its answer.

    Tkinter fails for widgets that it has not made, such as the list of a Combobox.
    """
    return str(root.tk.call(*command))


def _fit(middle: int, size: int, start: int, space: int) -> int:
    """Return where a window begins that has this middle, moved into the space if necessary."""
    return max(start, min(middle - size // 2, start + space - size))
