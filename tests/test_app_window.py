"""Starts Lumara with its window, and checks that slow jobs never freeze it."""

from __future__ import annotations

import json
import logging
import re
import sys
import time
import tkinter as tk
from collections.abc import Callable, Iterator
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Any

import pytest

import conftest
from lumara import app
from lumara.adapters.database.storage import SqlStorage
from lumara.adapters.runtime.log_files import stop_logging
from lumara.adapters.runtime.paths import RunContext, resolve_paths
from lumara.engine.settings import Theme
from lumara.ui.main_window import MainWindow
from lumara.ui.palettes import PALETTES
from real_starts import close_window, run_script

pytestmark = pytest.mark.usefixtures("hidden_desktop")

PRIVATE = "Jane Example"


@pytest.fixture(autouse=True)
def stop_after_test() -> Iterator[None]:
    """Close the log, because Windows cannot delete the temporary folder while it is open."""
    yield
    stop_logging()


@pytest.fixture
def data_dir() -> Path:
    """Return the data folder that Lumara uses in this test."""
    return resolve_paths(RunContext.current()).data_dir


@pytest.fixture
def closed_storages(monkeypatch: pytest.MonkeyPatch) -> list[SqlStorage]:
    """Return every storage that gets closed. An open one leaves no trace in the data folder."""
    closed: list[SqlStorage] = []
    original = SqlStorage.close

    def close(storage: SqlStorage) -> None:
        """Close it, and remember it."""
        original(storage)
        closed.append(storage)

    monkeypatch.setattr(SqlStorage, "close", close)
    return closed


def read_log(data_dir: Path) -> str:
    """Return the log in a data folder."""
    return (data_dir / "logs" / "lumara.log").read_text(encoding="utf-8")


def find(parent: tk.Misc, kind: type[tk.Misc], text: str | None = None) -> list[Any]:
    """Return all visible widgets of a kind, and only those with this text if there is one."""
    found = []
    for child in parent.winfo_children():
        fits = isinstance(child, kind) and child.winfo_viewable()
        if fits and text in (None, str(child.cget("text"))):
            found.append(child)
        found += find(child, kind, text)
    return found


def texts(parent: tk.Misc) -> list[str]:
    """Return the text of every visible label inside a widget."""
    return [str(label.cget("text")) for label in find(parent, ttk.Label) if label.cget("text")]


def start(action: Callable[[MainWindow, tk.Tk], None]) -> int:
    """Start Lumara, do something in its open window, and close it like the user does."""

    def on_ready(window: MainWindow) -> None:
        """Do it, and let the main loop run before the window closes."""
        root = window.tabs.winfo_toplevel()
        assert isinstance(root, tk.Tk)
        action(window, root)
        # The button in the title bar calls this command.
        root.after(10, lambda: root.tk.call(root.protocol("WM_DELETE_WINDOW")))

    return app.main([], on_ready=on_ready)


# --- A normal start ------------------------------------------------------------------------


@pytest.mark.parametrize("theme", Theme)
def test_window_opens_with_the_stored_theme(
    theme: Theme,
    data_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    closed_storages: list[SqlStorage],
) -> None:
    """The user sees Home in the chosen colors, and everything is closed afterwards."""
    (data_dir / "settings.json").write_text(json.dumps({"theme": theme.value}), encoding="utf-8")
    dark_title_bars: list[bool] = []
    monkeypatch.setattr(app, "paint_title_bar", lambda _, dark: dark_title_bars.append(dark))
    opened: list[tk.Tk] = []

    def look(window: MainWindow, root: tk.Tk) -> None:
        """Check what is on the screen."""
        opened.append(root)
        assert root.winfo_viewable()
        # Only the smoke test hides its window from the user and from the taskbar.
        assert (root.attributes("-alpha"), root.attributes("-toolwindow")) == (1.0, 0)
        assert (root.title(), root.winfo_class()) == ("Lumara", "Lumara")
        assert "There are no customers yet." in texts(window.tabs)
        assert texts(window.status) == []
        assert ttk.Style(root).lookup("TFrame", "background") == PALETTES[theme].canvas
        assert set(dark_title_bars) == {theme is Theme.DARK}
        assert closed_storages == []

    assert start(look) == app.EXIT_OK
    with pytest.raises(tk.TclError, match="destroyed"):
        opened[0].winfo_exists()
    assert logging.getLogger("lumara").handlers == []
    assert len(closed_storages) == 1
    assert " ERROR " not in read_log(data_dir)


def test_full_resolution_comes_before_the_window(monkeypatch: pytest.MonkeyPatch) -> None:
    """Windows ignores the setting after the first window, and all text stays blurry."""
    steps: list[str] = []
    original = tk.Tk

    def open_root(**options: Any) -> tk.Tk:
        """Open the real window."""
        steps.append("window")
        return original(**options)

    monkeypatch.setattr(app, "use_full_resolution", lambda: steps.append("resolution"))
    monkeypatch.setattr(tk, "Tk", open_root)
    assert app.main([], on_ready=close_window) == app.EXIT_OK
    assert steps == ["resolution", "window"]


def test_window_never_waits_long_for_python() -> None:
    """Windows rounds the time down to whole milliseconds, and 0 means that nothing waits.

    The pause itself depends on how busy the computer is, so the slow test below allows much more.
    """
    intervals: list[float] = []
    assert start(lambda *_: intervals.append(sys.getswitchinterval())) == app.EXIT_OK
    assert 0 < intervals[0] < 0.001


def test_theme_choice_reaches_the_next_start(data_dir: Path) -> None:
    """The choice changes the open window and the real settings file."""
    path = data_dir / "settings.json"
    path.write_text('{"log_level": "debug", "newer": 1}', encoding="utf-8")

    def choose_dark(window: MainWindow, root: tk.Tk) -> None:
        """Choose the theme in Settings."""
        window.show_area("settings")
        root.update()
        find(window.tabs, ttk.Radiobutton, "Dark")[0].invoke()
        assert ttk.Style(root).lookup("TFrame", "background") == PALETTES[Theme.DARK].canvas
        assert texts(window.status) == ["Done", "The dark theme is saved."]

    def expect_dark(window: MainWindow, root: tk.Tk) -> None:
        """Look at the next window."""
        window.show_area("settings")
        root.update()
        assert find(window.tabs, ttk.Radiobutton, "Dark")[0].instate(["selected"])
        assert ttk.Style(root).lookup("TFrame", "background") == PALETTES[Theme.DARK].canvas

    assert start(choose_dark) == app.EXIT_OK
    assert json.loads(path.read_bytes()) == {"log_level": "debug", "newer": 1, "theme": "dark"}
    assert start(expect_dark) == app.EXIT_OK


def test_unused_settings_are_in_the_status_bar(
    data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Someone who starts the program with a double click does not see the console."""
    content = '{"log_level": "loud", "theme": "pink"}'
    (data_dir / "settings.json").write_text(content, encoding="utf-8")
    shown: list[str] = []
    assert start(lambda window, _: shown.extend(texts(window.status))) == app.EXIT_OK
    lines = capsys.readouterr().err.splitlines()
    assert [line.split(":")[0] for line in lines] == ["log_level", "theme"]
    assert shown == ["Warning", " ".join(lines)]


def test_error_in_the_window_is_reported(data_dir: Path) -> None:
    """Lumara goes on after an error in a click, and names the real log file."""

    def crash() -> None:
        """Fail like a click with a mistake in its code."""
        raise ValueError(PRIVATE)

    def cause_an_error(window: MainWindow, root: tk.Tk) -> None:
        """Wait for the message, and close it."""
        root.after(0, crash)
        deadline = time.monotonic() + conftest.FORGOTTEN_SECONDS
        while not (buttons := find(root, ttk.Button, "OK")):
            assert time.monotonic() < deadline, "there is no message"
            root.update()
        message = buttons[0].winfo_toplevel()
        assert message.title() == "Something went wrong"
        assert str(data_dir / "logs" / "lumara.log") in " ".join(texts(message))
        buttons[0].invoke()
        assert window.tabs.winfo_viewable()

    assert start(cause_an_error) == app.EXIT_OK
    log = read_log(data_dir)
    assert "ERROR lumara.ui.errors An action in the window failed\n  ValueError\n" in log
    assert PRIVATE not in log


# --- A start that cannot work --------------------------------------------------------------


def fail(*_: object, **__: object) -> None:
    """Stand in for a part of Lumara that does not work."""
    raise ValueError(PRIVATE)


@pytest.mark.parametrize("part", ["tk.Tk", "ThemeManager", "HomeView", "MainWindow"])
def test_window_that_cannot_be_built(
    part: str,
    data_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    message_boxes: list[tuple[str, str]],
    closed_storages: list[SqlStorage],
) -> None:
    """Support gets the details in the log, the user a plain message, and nothing stays open."""
    roots: list[tk.Tk] = []
    original = tk.Tk.__init__

    def remember(root: tk.Tk, *arguments: Any, **options: Any) -> None:
        """Open the real window, and remember it."""
        original(root, *arguments, **options)
        roots.append(root)

    monkeypatch.setattr(tk.Tk, "__init__", remember)
    with monkeypatch.context() as broken:
        broken.setattr(f"lumara.app.{part}", fail)
        assert app.main([]) == app.EXIT_FAILURE
    log_path = data_dir / "logs" / "lumara.log"
    message = (
        "The window could not be opened. Technical details for support are in this file:\n"
        f"{log_path}"
    )
    assert message_boxes == [("Lumara could not start", message)]
    assert "ERROR lumara.app The window could not be opened\n  ValueError\n" in read_log(data_dir)
    assert PRIVATE not in read_log(data_dir)
    assert len(roots) == (part != "tk.Tk")
    for root in roots:
        with pytest.raises(tk.TclError, match="destroyed"):
            root.winfo_exists()
    assert logging.getLogger("lumara").handlers == []
    assert len(closed_storages) == 1
    assert app.main([], on_ready=close_window) == app.EXIT_OK


@pytest.mark.parametrize("part", ["RunContext.current", "resolve_paths", "upgrade_database"])
def test_unexpected_problem_before_the_window(
    part: str, monkeypatch: pytest.MonkeyPatch, message_boxes: list[tuple[str, str]]
) -> None:
    """A mistake in Lumara itself is no reason to disappear without a word."""
    monkeypatch.setattr(f"lumara.app.{part}", fail)
    assert app.main([]) == app.EXIT_FAILURE
    ((title, text),) = message_boxes
    assert title == "Lumara could not start"
    assert text.startswith("Something unexpected went wrong (ValueError). Restart the computer,")
    assert PRIVATE not in text
    assert logging.getLogger("lumara").handlers == []


def test_log_is_open_until_the_message_was_shown(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If the message box fails as well, the log is the only place that says so."""

    def refuse(*_: str) -> None:
        """Fail like Tkinter without its files."""
        raise tk.TclError("no display")

    monkeypatch.setattr(messagebox, "showerror", refuse)
    monkeypatch.setattr(app, "MainWindow", fail)
    assert app.main([]) == app.EXIT_FAILURE
    errors = re.findall(r"ERROR (\S+) (.+)", read_log(data_dir))
    assert errors == [
        ("lumara.app", "The window could not be opened"),
        ("lumara.ui.errors", "The message about a problem at startup could not be shown"),
    ]


# --- Tests that go wrong -------------------------------------------------------------------


def test_forgotten_window_fails_its_test(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without `on_ready`, the window waits for the user. A test must not wait forever."""
    monkeypatch.setattr(conftest, "FORGOTTEN_SECONDS", 0.3)
    with pytest.raises(pytest.fail.Exception, match="still open after"):
        app.main([])


def test_error_in_on_ready_leaves_no_window() -> None:
    """The main loop of a later start would also wait for a window that is still open."""
    opened: list[tk.Tk] = []

    def crash(window: MainWindow) -> None:
        """Fail like a mistake in a test."""
        root = window.tabs.winfo_toplevel()
        assert isinstance(root, tk.Tk)
        opened.append(root)
        raise ValueError(PRIVATE)

    with pytest.raises(ValueError, match=PRIVATE):
        app.main([], on_ready=crash)
    with pytest.raises(tk.TclError, match="destroyed"):
        opened[0].winfo_exists()


def test_window_of_another_test_does_not_block_a_start() -> None:
    """A run on GitHub waited 15 minutes for such a window, until GitHub stopped it."""
    forgotten = tk.Tk()
    try:
        assert app.main([], on_ready=close_window) == app.EXIT_OK
    finally:
        forgotten.destroy()


# --- Slow jobs in a real program -----------------------------------------------------------

# A job can only be added through the worker, which `main` keeps to itself.
WITH_WORKER = """
import json, time
import tkinter as tk
from tkinter import ttk
from lumara.ui.worker import JobHandlers, WorkerController

class KnownWorker(WorkerController):
    def __init__(self, scheduler):
        super().__init__(scheduler)
        global worker
        worker = self

app.WorkerController = KnownWorker

def unexpected(result):
    print("The job ended by itself:", result, flush=True)
"""

# The job never waits for a file or the network, which would give the window time to work.
RESPONSIVE = """
rounds = 0

def calculate(control):
    global rounds
    number = 1
    while True:
        control.check_cancelled()
        for step in range(1000):
            number = (number * 31 + step) % 1_000_003
        rounds += 1

def find(parent, text):
    for child in parent.winfo_children():
        if isinstance(child, ttk.Button) and child.cget("text") == text:
            return child
        found = find(child, text)
        if found:
            return found

def start(window):
    root = window.tabs.winfo_toplevel()
    pauses, last = [], [time.perf_counter()]

    def tick():
        now = time.perf_counter()
        pauses.append(now - last[0])
        last[0] = now
        root.after(10, tick)

    def cancelled():
        facts = {"longest": max(pauses), "ticks": len(pauses), "rounds": rounds}
        print(json.dumps({**facts, "jobs": len(worker.jobs)}), flush=True)
        window.close()

    worker.submit_job("Calculating", calculate, JobHandlers(unexpected, unexpected, cancelled))
    tick()
    # The user goes on working in the meantime.
    root.after(700, lambda: window.show_area("settings"))
    root.after(1400, lambda: window.show_area("home"))
    root.after(2000, lambda: find(window.status, "Cancel").invoke())

sys.exit(app.main([], on_ready=start))
"""


def test_slow_job_leaves_the_window_responsive(data_dir: Path) -> None:
    """The exit check of Milestone 4: no long pause, and the Cancel button stops the job."""
    result = run_script(data_dir, WITH_WORKER + RESPONSIVE)
    assert (result.returncode, result.stderr) == (app.EXIT_OK, "")
    facts = json.loads(result.stdout)
    # The longest pause was 0.03 seconds here. A busy GitHub machine needs more room, and people
    # notice a window that hangs for half a second.
    assert facts["longest"] < 0.5
    # Otherwise, the window or the job did not really work, and the number above means nothing.
    assert facts["ticks"] > 20
    assert facts["rounds"] > 20
    assert facts["jobs"] == 0
    assert "did not stop in time" not in read_log(data_dir)


STUBBORN = """
def ignore_everything(control):
    while True:
        sum(range(1000))

def start(window):
    root = window.tabs.winfo_toplevel()
    worker.submit_job("Stubborn", ignore_everything, JobHandlers(unexpected, unexpected))

    def close():
        print(time.time(), flush=True)
        window.close()

    root.after(300, close)

sys.exit(app.main([], on_ready=start))
"""


def test_stuck_job_does_not_keep_the_program_running(data_dir: Path) -> None:
    """The window waits a moment for the job, and then the program ends without it."""
    result = run_script(data_dir, WITH_WORKER + STUBBORN)
    seconds = time.time() - float(result.stdout)
    assert (result.returncode, result.stderr) == (app.EXIT_OK, "")
    # It took 1.1 seconds here. One of them is the time that the job gets to stop.
    assert seconds < 10
    assert "WARNING lumara.ui.worker Background jobs that did not stop in time: 1" in read_log(
        data_dir
    )
