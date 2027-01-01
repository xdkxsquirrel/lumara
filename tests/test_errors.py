"""Checks what the user sees and what the log gets when something goes wrong in the window."""

from __future__ import annotations

import logging
import tkinter as tk
from collections.abc import Callable, Iterator
from pathlib import Path
from tkinter import messagebox, ttk

import pytest

from lumara.adapters.runtime.log_files import LOG_NAME, start_logging, stop_logging
from lumara.adapters.runtime.log_format import SafeFormatter
from lumara.engine.settings import LogLevel
from lumara.ui.errors import REPEAT_SECONDS, ErrorReporter, show_startup_problem
from window_pixels import show_unseen

# Stands for a customer's data in the text of an error.
PRIVATE = "Maria Example, 555-0100"
LOG_PATH = r"C:\Data\logs\lumara.log"
UNEXPECTED = "Something went wrong"
# The shortest time that a timer can have.
SOON = 1


@pytest.fixture
def root(tk_root: tk.Tk) -> tk.Tk:
    """Return an open main window with a field that has the keyboard focus."""
    field = ttk.Entry(tk_root, name="field", width=60)
    field.pack(pady=100)
    ttk.Button(tk_root, name="save", text="Save", command=fail).pack()
    show_unseen(tk_root)
    tk_root.focus_force()
    field.focus_set()
    tk_root.update()
    return tk_root


@pytest.fixture
def reporter(root: tk.Tk) -> ErrorReporter:
    """Return an installed reporter."""
    reporter = ErrorReporter(root, LOG_PATH)
    reporter.install()
    return reporter


@pytest.fixture
def log_file(tmp_path: Path) -> Iterator[Path]:
    """Return the real log file of this test."""
    start_logging(tmp_path, LogLevel.INFO)
    yield tmp_path / LOG_NAME
    stop_logging()


def fail(_event: object = None) -> None:
    """Fail like a mistake in Lumara, with customer data in the error."""
    raise ValueError(PRIVATE)


def settle(root: tk.Tk) -> None:
    """Wait until timers, and Windows with its news about the focus, have nothing more to do."""
    done = tk.BooleanVar(root, False)
    # A message that closes lets the next one open a moment later, so one round is not enough.
    for _ in range(3):
        root.after(2 * SOON, done.set, True)
        root.wait_variable(done)
        root.update()


def fail_soon(root: tk.Tk, action: Callable[[], None] = fail) -> None:
    """Let a timer fail, and wait until this has been reported."""
    root.after(SOON, action)
    settle(root)


def open_messages(root: tk.Tk) -> list[tk.Toplevel]:
    """Return every open message."""
    windows = [child for child in root.winfo_children() if isinstance(child, tk.Toplevel)]
    return [window for window in windows if window.winfo_name() != "other"]


def the_message(root: tk.Tk) -> tk.Toplevel:
    """Return the message that is open, and fail unless it is the only one."""
    (window,) = open_messages(root)
    return window


def read_text(widget: tk.Misc) -> str:
    """Return all the text in a window, with its title."""
    parts = [widget.title()] if isinstance(widget, tk.Toplevel) else []
    if isinstance(widget, ttk.Label | ttk.Button):
        parts.append(str(widget.cget("text")))
    return "\n".join([*parts, *(read_text(child) for child in widget.winfo_children())])


def press(root: tk.Tk, key: str) -> None:
    """Press a key in the widget that has the keyboard focus."""
    path = str(root.tk.call("focus"))
    assert path, "the test window has lost the keyboard focus"
    root.tk.call("event", "generate", path, key)
    settle(root)


def grab_holder(root: tk.Tk) -> str:
    """Return the widget that gets all clicks, or nothing."""
    return str(root.tk.call("grab", "current", "."))


# --- Unexpected errors ---------------------------------------------------------------------


def click(root: tk.Tk) -> None:
    """Click on a button that fails."""
    button = root.children["save"]
    for event in ("<Enter>", "<ButtonPress-1>", "<ButtonRelease-1>"):
        button.event_generate(event, x=5, y=5)
    settle(root)


def press_bound_key(root: tk.Tk) -> None:
    """Press a key that is connected to code that fails."""
    root.bind("<F5>", fail)
    press(root, "<F5>")


@pytest.mark.parametrize("cause", [click, press_bound_key, fail_soon])
def test_error_is_logged_and_shown(
    cause: Callable[[tk.Tk], None], root: tk.Tk, reporter: ErrorReporter, log_file: Path
) -> None:
    """The user learns what to do, the log gets the place, and nobody gets private text."""
    cause(root)
    text, log = read_text(the_message(root)), log_file.read_text("utf-8")
    assert UNEXPECTED in text
    assert "last action may not be finished" in text
    assert LOG_PATH in text
    assert log.count(" ERROR lumara.ui.errors ") == 1
    assert "ValueError\n" in log
    assert "in fail\n" in log
    for private in (PRIVATE, "ValueError", "Maria"):
        assert private not in text
    assert "Maria" not in log
    # The window still works.
    press(root, "<Return>")
    assert open_messages(root) == []
    root.children["field"].focus_set()
    press(root, "<KeyPress-x>")
    assert root.children["field"].get() == "x"


def test_timer_that_keeps_failing(root: tk.Tk, reporter: ErrorReporter, log_file: Path) -> None:
    """One message opens. It does not come back after each click while the timer goes on."""
    for _ in range(20):
        fail_soon(root)
    message = the_message(root)
    press(root, "<Return>")
    for _ in range(20):
        fail_soon(root)
    assert not message.winfo_exists()
    assert open_messages(root) == []
    assert log_file.read_text("utf-8").count(" ERROR ") == 40


@pytest.mark.parametrize(("pause", "shown"), [(REPEAT_SECONDS - 0.1, 0), (REPEAT_SECONDS, 1)])
def test_error_returns_after_a_pause(
    pause: float,
    shown: int,
    root: tk.Tk,
    reporter: ErrorReporter,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The user may have tried again by then, and must not think that it worked."""
    now = [100.0]
    monkeypatch.setattr("lumara.ui.errors.time.monotonic", lambda: now[0])
    fail_soon(root)
    fail_soon(root)
    press(root, "<Return>")
    # The time counts from the last one, and not from the first.
    for _ in range(3):
        now[0] += REPEAT_SECONDS - 1
        fail_soon(root)
        assert open_messages(root) == []
    now[0] += pause
    fail_soon(root)
    assert len(open_messages(root)) == shown


def test_same_click_fails_again(root: tk.Tk, reporter: ErrorReporter) -> None:
    """Without a message, the user would think that the second try has worked."""
    for _ in range(3):
        press_bound_key(root)
        the_message(root)
        press(root, "<Return>")
        assert open_messages(root) == []


def test_other_error_after_a_repeating_one(root: tk.Tk, reporter: ErrorReporter) -> None:
    """Only the error that repeats is silent. The same code can also fail for a click."""
    fail_soon(root)
    fail_soon(root)
    press(root, "<Return>")
    fail_soon(root, lambda: fail())
    assert len(open_messages(root)) == 1


@pytest.mark.parametrize("kind", [KeyboardInterrupt, SystemExit])
def test_program_can_still_be_ended(
    kind: type[BaseException], root: tk.Tk, reporter: ErrorReporter, log_file: Path
) -> None:
    """Both are ways to end the program on purpose, and not a mistake."""

    def end() -> None:
        """Ask the program to end."""
        raise kind

    root.after(SOON, end)
    # Ends the test after five seconds if nothing else does.
    root.after(5000, root.quit)
    with pytest.raises(kind):
        root.mainloop()
    assert open_messages(root) == []
    assert log_file.read_text("utf-8") == ""


# --- Problems while a problem is reported --------------------------------------------------


def break_format(monkeypatch: pytest.MonkeyPatch) -> None:
    """Let each line fail where logging expects it, such as with a full disk."""

    def refuse(*_: object) -> str:
        """Fail like a full disk."""
        raise OSError

    monkeypatch.setattr(SafeFormatter, "format", refuse)


def break_logger(monkeypatch: pytest.MonkeyPatch) -> None:
    """Let logging itself fail."""

    def refuse(*_: object, **__: object) -> None:
        """Fail in a way that logging does not handle."""
        raise RuntimeError

    monkeypatch.setattr(logging.Logger, "_log", refuse)


@pytest.mark.parametrize("break_log", [break_format, break_logger])
def test_log_that_cannot_be_written(
    break_log: Callable[[pytest.MonkeyPatch], None],
    root: tk.Tk,
    reporter: ErrorReporter,
    log_file: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The user hears about the error in any case."""
    break_log(monkeypatch)
    fail_soon(root)
    assert UNEXPECTED in read_text(the_message(root))
    assert log_file.read_text("utf-8") == ""


def refuse_button(*_: object, **__: object) -> None:
    """Fail after the window and its text exist."""
    raise tk.TclError("not enough memory")


def test_message_that_cannot_be_shown(
    root: tk.Tk, reporter: ErrorReporter, log_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Both errors are in the log, no empty window stays behind, and the next message works."""
    with monkeypatch.context() as patch:
        patch.setattr(ttk, "Button", refuse_button)
        fail_soon(root)
    log = log_file.read_text("utf-8")
    assert log.count(" ERROR lumara.ui.errors ") == 2
    assert "in fail\n" in log
    assert "in refuse_button\n" in log
    assert open_messages(root) == []
    assert grab_holder(root) == ""
    reporter.show_problem("Title", "Text")
    settle(root)
    the_message(root)


def test_message_that_cannot_be_shown_or_logged(
    root: tk.Tk, reporter: ErrorReporter, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Even then, the next message works."""
    with monkeypatch.context() as patch:
        break_logger(patch)
        patch.setattr(ttk, "Button", refuse_button)
        fail_soon(root)
    assert open_messages(root) == []
    reporter.show_problem("Title", "Text")
    settle(root)
    assert read_text(the_message(root)).startswith("Title")


def test_problem_after_the_main_window_has_closed(
    root: tk.Tk, reporter: ErrorReporter, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nobody can see the message, but the code that reports it can finish its work."""
    root.destroy()
    reporter.show_problem("Title", "Text")
    # The fixture wants to destroy the window as well.
    monkeypatch.setattr(root, "destroy", lambda: None)


# --- Expected problems ---------------------------------------------------------------------


def test_problems_come_one_after_the_other(
    root: tk.Tk, reporter: ErrorReporter, log_file: Path
) -> None:
    """No message is lost, none is there twice, and an expected problem is no error."""
    reporter.show_problem("First", "Someone else changed it.")
    reporter.show_problem("Second", "The disk is full.")
    reporter.show_problem("First", "Someone else changed it.")
    assert log_file.read_text("utf-8") == ""
    fail_soon(root)
    reporter.show_problem("Second", "The disk is full.")
    seen = []
    while open_messages(root):
        seen.append(read_text(the_message(root)))
        press(root, "<Return>")
    assert seen[:2] == ["First\nSomeone else changed it.\nOK", "Second\nThe disk is full.\nOK"]
    assert [UNEXPECTED in text for text in seen] == [False, False, True]


def test_long_text_gets_several_lines(root: tk.Tk, reporter: ErrorReporter) -> None:
    """All of it can be read without making the window larger, which is not possible."""
    reporter.show_problem("Title", "Someone else changed this customer. " * 20)
    settle(root)
    message = the_message(root)
    assert message.winfo_width() < root.winfo_fpixels("400p")
    assert message.winfo_width() >= message.winfo_reqwidth()
    assert message.winfo_height() >= message.winfo_reqheight()
    assert message.resizable() == (False, False)


def test_same_problem_can_happen_again(root: tk.Tk, reporter: ErrorReporter) -> None:
    """A message that the user has closed is not remembered."""
    for _ in range(2):
        reporter.show_problem("Title", "Text")
        settle(root)
        the_message(root)
        press(root, "<Return>")


# --- Keyboard, focus, and other windows ----------------------------------------------------


@pytest.mark.parametrize("way", ["<Return>", "<Escape>", "<space>", "close button"])
def test_message_closes_and_returns_the_focus(
    way: str, root: tk.Tk, reporter: ErrorReporter
) -> None:
    """The user can go on typing where they were."""
    reporter.show_problem("Title", "Text")
    settle(root)
    message = the_message(root)
    assert grab_holder(root) == str(message)
    assert str(root.tk.call("focus")).startswith(f"{message}.")
    assert str(message.transient()) == "."
    if way == "close button":
        root.tk.eval(message.protocol("WM_DELETE_WINDOW"))
    elif way == "<space>":
        press(root, "<KeyPress-space>")
        press(root, "<KeyRelease-space>")
    else:
        press(root, way)
    root.update()
    assert open_messages(root) == []
    assert grab_holder(root) == ""
    assert str(root.tk.call("focus")) == ".field"
    reporter.show_problem("Next", "Text")
    settle(root)
    assert read_text(the_message(root)).startswith("Next")


@pytest.fixture
def other(root: tk.Tk) -> tk.Toplevel:
    """Return another open dialog that gets all clicks, with a Combobox that has the focus."""
    other = tk.Toplevel(root, name="other")
    other.transient(root)
    ttk.Combobox(other, name="choice", values=["One"]).pack()
    root.update()
    other.grab_set()
    other.focus_force()
    other.children["choice"].focus_set()
    root.update()
    return other


@pytest.mark.parametrize("is_list_open", [False, True])
def test_message_above_another_dialog(
    is_list_open: bool, root: tk.Tk, other: tk.Toplevel, reporter: ErrorReporter
) -> None:
    """The other dialog gets the clicks back. An open list does not disturb this."""
    if is_list_open:
        root.tk.call("ttk::combobox::Post", ".other.choice")
        root.update()
        assert grab_holder(root) == ".other.choice.popdown"
    fail_soon(root)
    message = the_message(root)
    assert str(message.transient()) == ".other"
    assert grab_holder(root) == str(message)
    assert str(root.tk.call("focus")).startswith(f"{message}.")
    press(root, "<Escape>")
    assert open_messages(root) == []
    assert grab_holder(root) == ".other"
    assert str(root.tk.call("focus")) == ".other.choice"


@pytest.mark.parametrize("change", ["withdraw", "destroy"])
def test_dialog_below_disappears(
    change: str, root: tk.Tk, other: tk.Toplevel, reporter: ErrorReporter
) -> None:
    """A hidden message that still gets all clicks would freeze Lumara."""
    fail_soon(root)
    getattr(other, change)()
    root.update()
    message = the_message(root)
    assert message.winfo_viewable()
    assert grab_holder(root) == str(message)
    message.focus_force()
    root.update()
    press(root, "<Return>")
    assert open_messages(root) == []
    assert grab_holder(root) == ""


@pytest.mark.parametrize("state", ["iconic", "withdrawn"])
def test_main_window_is_hidden(state: str, root: tk.Tk, reporter: ErrorReporter) -> None:
    """The message is visible, and still there when the main window opens."""
    root.state(state)
    root.update()
    fail_soon(root)
    message = the_message(root)
    assert message.winfo_viewable()
    root.deiconify()
    root.update()
    assert message.winfo_viewable()
    assert grab_holder(root) == str(message)


def test_user_minimizes_lumara(root: tk.Tk, reporter: ErrorReporter) -> None:
    """The message goes away with the main window, and comes back with it."""
    fail_soon(root)
    message = the_message(root)
    root.iconify()
    root.update()
    assert not message.winfo_viewable()
    root.deiconify()
    root.update()
    assert message.winfo_viewable()
    assert grab_holder(root) == str(message)


# --- Position ------------------------------------------------------------------------------


def test_message_is_in_the_middle(root: tk.Tk, reporter: ErrorReporter) -> None:
    """The user finds it at once."""
    root.geometry("800x600+100+50")
    root.update()
    fail_soon(root)
    message = the_message(root)
    for place, size in (("x", "width"), ("y", "height")):
        main_middle = getattr(root, f"winfo_root{place}")() + getattr(root, f"winfo_{size}")() / 2
        middle = getattr(message, f"winfo_{place}")() + getattr(message, f"winfo_{size}")() / 2
        # The title bar of the message is not part of its size.
        assert abs(main_middle - middle) <= 2


@pytest.mark.parametrize("position", ["+-9000+0", "+9000+0", "+0+-9000", "+0+9000"])
def test_message_is_never_outside_the_screen(
    position: str, root: tk.Tk, reporter: ErrorReporter
) -> None:
    """The main window can be moved partly off the screen, with its middle outside."""
    root.geometry(position)
    root.update()
    fail_soon(root)
    message = the_message(root)
    left, top = root.winfo_vrootx(), root.winfo_vrooty()
    assert left <= message.winfo_x() <= left + root.winfo_vrootwidth() - message.winfo_width()
    assert top <= message.winfo_y() <= top + root.winfo_vrootheight() - message.winfo_height()


# --- Before the main window exists ---------------------------------------------------------


def test_startup_problem_uses_the_windows_message_box(monkeypatch: pytest.MonkeyPatch) -> None:
    """The real box would wait for a click forever."""
    shown: list[tuple[str, str]] = []
    monkeypatch.setattr(messagebox, "showerror", lambda *texts: shown.append(texts))
    show_startup_problem("The data folder cannot be used.")
    assert shown == [("Lumara could not start", "The data folder cannot be used.")]


@pytest.mark.parametrize("error", [tk.TclError("no display"), RuntimeError("no main window")])
def test_startup_problem_that_cannot_be_shown(
    error: Exception, log_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Lumara then still ends in its normal way."""

    def refuse(*_: str) -> None:
        """Fail like Tkinter without its files."""
        raise error

    monkeypatch.setattr(messagebox, "showerror", refuse)
    show_startup_problem("The data folder cannot be used.")
    log = log_file.read_text("utf-8")
    assert log.count(" ERROR lumara.ui.errors ") == 1
    assert "folder" not in log
