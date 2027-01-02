"""Checks the smoke test itself: it passes for a working copy, and fails for each broken part."""

from __future__ import annotations

import faulthandler
import json
import logging
import msvcrt
import shutil
import tempfile
import threading
import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from tkinter import ttk
from typing import Any

import pytest

import lumara
from lumara import app, smoke
from lumara.adapters.runtime.paths import RunContext
from lumara.engine.records import StorageError
from lumara.engine.settings import Theme
from lumara.ui.palettes import PALETTES
from lumara.ui.theme import ThemeManager
from lumara.ui.views.home import HomeView
from lumara.ui.views.settings import SettingsView
from lumara.ui.worker import JobHandlers, WorkerController
from real_starts import ICON, run_script

pytestmark = pytest.mark.usefixtures("hidden_desktop")

NAMES = ["program files", "light theme", "dark theme", "clean end"]
PASSED = [*(f"ok: {name}" for name in NAMES), f"Lumara {lumara.__version__}: smoke test passed"]


@pytest.fixture(autouse=True)
def temporary_folders(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return the folder in which the smoke test makes its data folder.

    After a hang, the data folder stays behind. It must not do so on the computer of a developer.
    """
    folder = tmp_path / "temporary"
    folder.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    # Programs that a test starts look here first.
    monkeypatch.setenv("TMPDIR", str(folder))
    return folder


@pytest.fixture
def report(tmp_path: Path) -> Path:
    """Return the path of a report that does not exist yet."""
    return tmp_path / "report.txt"


def run(report: Path, context: RunContext | None = None) -> tuple[int, list[str]]:
    """Run the smoke test, and return its exit code and the lines of its report."""
    code = app.main(["--headless-smoke", "--smoke-report", str(report)], context)
    return code, report.read_text(encoding="utf-8").splitlines()


# --- A working copy ------------------------------------------------------------------------


def test_working_copy_passes(
    report: Path,
    temporary_folders: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The console and the file say the same, and nothing is left behind."""
    stopped: list[bool] = []
    stop_timer = faulthandler.cancel_dump_traceback_later

    def stop() -> None:
        """Stop the time limit, which would otherwise end the program later."""
        stopped.append(True)
        stop_timer()

    monkeypatch.setattr(faulthandler, "cancel_dump_traceback_later", stop)
    assert run(report) == (app.EXIT_OK, PASSED)
    assert stopped
    assert capsys.readouterr() == ("\n".join(PASSED) + "\n", "")
    assert list(temporary_folders.iterdir()) == []
    assert logging.getLogger("lumara").handlers == []


def test_every_area_is_drawn_in_both_themes_unseen(
    report: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The window really works, but it is transparent and not in the taskbar."""
    drawn: set[tuple[str, str]] = set()
    drawn_before_job: list[int] = []
    submit_job = WorkerController.submit_job

    def watch(name: str, build: Callable[..., ttk.Frame]) -> Callable[..., ttk.Frame]:
        """Return a function that builds the area, and notes when it is on the screen."""

        def note(event: tk.Event[tk.Misc]) -> None:
            """Remember the color and the area."""
            root = event.widget.winfo_toplevel()
            assert (root.attributes("-alpha"), root.attributes("-toolwindow")) == (0.0, 1)
            drawn.add((str(ttk.Style(root).lookup("TFrame", "background")), name))

        def build_watched(*arguments: Any) -> ttk.Frame:
            """Build the area as usual."""
            view = build(*arguments)
            view.bind("<Map>", note)
            return view

        return build_watched

    def submit(*arguments: Any) -> None:
        """Count the areas so far, and start the job as usual."""
        drawn_before_job.append(len(drawn))
        submit_job(*arguments)

    monkeypatch.setattr(app, "HomeView", watch("Home", HomeView))
    monkeypatch.setattr(app, "SettingsView", watch("Settings", SettingsView))
    monkeypatch.setattr(WorkerController, "submit_job", submit)
    assert run(report) == (app.EXIT_OK, PASSED)
    names = ("Home", "Settings")
    assert drawn == {(PALETTES[theme].canvas, name) for theme in Theme for name in names}
    assert drawn_before_job == [2, 4]


@pytest.mark.parametrize("installed", [False, True])
def test_real_data_is_never_used(
    installed: bool, report: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Neither a chosen data folder nor the one of an installation is opened or changed."""
    data_dir = tmp_path / "profile" / "Lumara"
    data_dir.mkdir(parents=True)
    content = {"settings.json": b'{"theme": "dark"}', "lumara.db": b"customers"}
    for name, data in content.items():
        (data_dir / name).write_bytes(data)
    environment = {"LUMARA_DATA_DIR": str(data_dir)}
    bundle = None
    if installed:
        environment = {"LOCALAPPDATA": str(tmp_path / "profile")}
        bundle = tmp_path / "bundle"
        (bundle / "assets").mkdir(parents=True)
        shutil.copy(ICON, bundle / "assets")
    source = RunContext.current().source_root
    context = RunContext(installed, tmp_path / "Lumara.exe", bundle, source, environment)
    assert run(report, context) == (app.EXIT_OK, PASSED)
    assert {path.name: path.read_bytes() for path in data_dir.iterdir()} == content


def test_data_folder_may_be_busy_for_a_moment(
    report: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A virus scanner that looks at a new file is no mistake in Lumara."""
    original = smoke._delete_folder

    def delete_while_busy(folder: Path) -> None:
        """Hold one file open for a short time."""
        file = (folder / "lumara.db").open("rb")
        # Longer than several tries.
        timer = threading.Timer(0.5, file.close)
        timer.start()
        original(folder)
        timer.join()

    monkeypatch.setattr(smoke, "_delete_folder", delete_while_busy)
    assert run(report) == (app.EXIT_OK, PASSED)


# --- A broken copy -------------------------------------------------------------------------


def fail(*_: object, **__: object) -> Any:
    """Stand in for a part of Lumara that does not work."""
    raise ValueError("planted")


APPLY_THEME = ThemeManager.apply


def fail_in_the_dark(themes: ThemeManager, theme: Theme) -> None:
    """Apply only the light theme."""
    if theme is Theme.DARK:
        fail()
    APPLY_THEME(themes, theme)


def refuse_database(*_: object) -> None:
    """Fail with an error that Lumara expects, and normally shows in a message box."""
    raise StorageError("planted")


def fail_later(parent: tk.Misc, *_: object) -> HomeView:
    """Build an area with a timer that fails."""
    parent.after(0, fail)
    return HomeView(parent)


def fail_during_the_build(parent: tk.Misc) -> HomeView:
    """Build an area with a timer that fails before the window is complete."""
    parent.after_idle(fail)
    parent.update_idletasks()
    return HomeView(parent)


def fail_during_the_job(worker: WorkerController, *_: object) -> None:
    """Start a timer that fails, and no job. All areas are open by now."""
    worker._scheduler.after(0, fail)


def close_during_the_job(worker: WorkerController, *_: object) -> None:
    """Close the window soon, and start no job. All areas are open by now."""
    window = worker._scheduler
    window.after(0, window.destroy)


def log_at(level: int) -> Callable[[tk.Misc], HomeView]:
    """Return a function that builds an area and only writes its problem to the log."""

    def build(parent: tk.Misc) -> HomeView:
        """Write the line, and build the area as usual."""
        logging.getLogger("lumara.test").log(level, "Planted")
        return HomeView(parent)

    return build


def work_at_once(_: WorkerController, _label: str, work: Any, handlers: JobHandlers[Any]) -> None:
    """Run the job on the thread of the window."""
    handlers.on_done(work(None))


def stop_and(change: Callable[[app.Runtime], None]) -> Callable[[app.Runtime], None]:
    """Return a `stop_runtime` that also changes the files afterwards."""
    original = app.stop_runtime

    def stop(runtime: app.Runtime) -> None:
        """Close everything first, as usual."""
        original(runtime)
        change(runtime)

    return stop


def empty_database(runtime: app.Runtime) -> None:
    """Delete the content of the database."""
    runtime.paths.database_path.write_bytes(b"")


def lose_log(runtime: app.Runtime) -> None:
    """Delete the log."""
    (runtime.paths.logs_dir / "lumara.log").unlink()


LOGGED = "SmokeError: The log has a problem: "


@dataclass(frozen=True)
class Plant:
    """One broken part, and what the report must say about it."""

    part: str
    broken: Callable[..., Any]
    failed: str
    expected: str


@pytest.mark.parametrize(
    "plant",
    [
        Plant("app.RunContext.current", fail, "data folder", "ValueError: planted"),
        Plant("app.resolve_paths", fail, "data folder", "ValueError: planted"),
        Plant("app.upgrade_database", fail, "light theme", "ValueError: planted"),
        Plant("app.upgrade_database", refuse_database, "light theme", "StorageError: planted"),
        Plant("app.tk.Tk", fail, "light theme", "ValueError: planted"),
        Plant("app.HomeView", fail, "light theme", "ValueError: planted"),
        Plant("app.SettingsView", fail, "light theme", "ValueError: planted"),
        Plant("app.HomeView", fail_later, "light theme", "ValueError: planted"),
        Plant("app.HomeView", fail_during_the_build, "light theme", "ValueError: planted"),
        Plant("app.SettingsView", fail_later, "light theme", "ValueError: planted"),
        Plant("app.HomeView", log_at(logging.WARNING), "light theme", LOGGED),
        Plant("app.HomeView", log_at(logging.ERROR), "light theme", LOGGED),
        Plant("app.HomeView", log_at(logging.CRITICAL), "light theme", LOGGED),
        Plant("ui.theme.ThemeManager.apply", fail_in_the_dark, "dark theme", "ValueError: planted"),
        Plant("smoke._find_thread", fail, "light theme", "ValueError: planted"),
        Plant(
            "ui.worker.WorkerController.submit_job",
            work_at_once,
            "light theme",
            "SmokeError: The job did not run in the background",
        ),
        Plant(
            "app.stop_runtime",
            stop_and(empty_database),
            "light theme",
            "SmokeError: The database is empty",
        ),
        Plant("app.stop_runtime", stop_and(lose_log), "light theme", "FileNotFoundError: "),
    ],
)
def test_broken_part_fails(
    plant: Plant,
    report: Path,
    temporary_folders: Path,
    monkeypatch: pytest.MonkeyPatch,
    message_boxes: list[tuple[str, str]],
) -> None:
    """The report names the check and the error, and nobody has to close a message."""
    monkeypatch.setattr(f"lumara.{plant.part}", plant.broken)
    code, lines = run(report)
    assert code == app.EXIT_FAILURE
    before = NAMES[: NAMES.index(plant.failed)] if plant.failed in NAMES else []
    assert lines[: len(before)] == [f"ok: {name}" for name in before]
    assert lines[len(before)].startswith(f"FAILED: {plant.failed}: {plant.expected}")
    # The place of the error, for the person who has to correct it.
    assert lines[len(before) + 1] == "Traceback (most recent call last):"
    assert lines[-1] == f"Lumara {lumara.__version__}: smoke test failed"
    assert message_boxes == []
    assert list(temporary_folders.iterdir()) == []
    assert logging.getLogger("lumara").handlers == []


@pytest.mark.parametrize(
    ("submit_job", "expected"),
    [
        (fail_during_the_job, "ValueError: planted"),
        (close_during_the_job, "SmokeError: The job did not run in the background"),
    ],
)
def test_job_without_a_result_fails(
    submit_job: Callable[..., None],
    expected: str,
    report: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Nothing else ends the main loop here, because the job never does."""
    monkeypatch.setattr(WorkerController, "submit_job", submit_job)
    code, lines = run(report)
    assert code == app.EXIT_FAILURE
    assert lines[1] == f"FAILED: light theme: {expected}"


def test_missing_icon_fails(report: Path, tmp_path: Path) -> None:
    """Lumara starts without it, so nobody would notice that a build has forgotten it."""
    bundle = tmp_path / "bundle"
    (bundle / "assets").mkdir(parents=True)
    (bundle / "assets" / "README.txt").touch()
    code, lines = run(report, RunContext(True, tmp_path / "Lumara.exe", bundle, tmp_path, {}))
    assert code == app.EXIT_FAILURE
    assert lines[1].startswith(f"FAILED: light theme: {LOGGED}")
    assert "Windows cannot use the icon" in lines[1]


@pytest.mark.parametrize("exists", [False, True])
def test_missing_program_files_fail(exists: bool, report: Path, tmp_path: Path) -> None:
    """A build can forget them, and the folder can also be empty."""
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    if exists:
        (bundle / "assets" / "empty").mkdir(parents=True)
    context = RunContext(True, tmp_path / "Lumara.exe", bundle, tmp_path, {})
    code, lines = run(report, context)
    assert code == app.EXIT_FAILURE
    expected = f"SmokeError: There are no files in {bundle / 'assets'}"
    assert lines[0] == f"FAILED: program files: {expected}"


def test_program_file_that_cannot_be_read_fails(report: Path, tmp_path: Path) -> None:
    """A file that exists can still be out of reach."""
    bundle = tmp_path / "bundle"
    (bundle / "assets").mkdir(parents=True)
    with (bundle / "assets" / "logo.txt").open("w+") as file:
        file.write("logo")
        file.flush()
        file.seek(0)
        msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        code, lines = run(report, RunContext(True, tmp_path / "Lumara.exe", bundle, tmp_path, {}))
        file.seek(0)
        msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)
    assert code == app.EXIT_FAILURE
    assert lines[0].startswith("FAILED: program files: PermissionError: ")


def test_file_that_stays_open_fails(report: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Lumara has then not closed everything, and an update could not replace its files."""
    monkeypatch.setattr(smoke, "DELETE_SECONDS", 0.3)
    files = []
    hold = stop_and(lambda runtime: files.append(runtime.paths.database_path.open("rb")))
    monkeypatch.setattr(app, "stop_runtime", hold)
    try:
        code, lines = run(report)
    finally:
        for file in files:
            file.close()
    assert code == app.EXIT_FAILURE
    assert lines[:3] == PASSED[:3]
    assert lines[3].startswith("FAILED: clean end: PermissionError: ")


def test_report_that_cannot_be_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A script that waits for the report must not believe that everything is fine."""
    monkeypatch.setattr(app, "start_runtime", lambda _: pytest.fail("Started Lumara"))
    path = tmp_path / "missing" / "report.txt"
    assert app.main(["--headless-smoke", "--smoke-report", str(path)]) == app.EXIT_FAILURE
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("The smoke test could not write its files: ")
    assert captured.err.count("\n") == 1


def test_report_needs_the_smoke_test(report: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Otherwise, a forgotten option would open the normal window and wait."""
    with pytest.raises(SystemExit) as raised:
        app.main(["--smoke-report", str(report)])
    assert raised.value.code == 2
    assert "--smoke-report needs --headless-smoke" in capsys.readouterr().err
    assert not report.exists()


# --- Real programs -------------------------------------------------------------------------

LAUNCH = """
import runpy
sys.argv[:] = ["lumara", "--headless-smoke"]
runpy.run_module("lumara", run_name="__main__")
"""


CLEAN_UP_IN_THE_JOB = f"""
import gc
from lumara import smoke

# Python now cleans up only when it is told to, so the result is the same in every run.
gc.disable()
find_thread = smoke._find_thread

def clean_up(control):
    gc.collect()
    return find_thread(control)

smoke._find_thread = clean_up
{LAUNCH}"""


def test_background_job_finds_nothing_of_a_closed_window(tmp_path: Path) -> None:
    """Deleting the first window there ends the program with Tk 8.6, and is a warning with Tk 9."""
    result = run_script(tmp_path / "data", CLEAN_UP_IN_THE_JOB)
    assert (result.returncode, result.stderr) == (app.EXIT_OK, "")


def test_real_program_passes(tmp_path: Path) -> None:
    """`python -m lumara --headless-smoke` does not touch the chosen data folder."""
    data_dir = tmp_path / "data"
    result = run_script(data_dir, LAUNCH)
    assert (result.returncode, result.stderr) == (app.EXIT_OK, "")
    assert result.stdout.splitlines() == PASSED
    assert not data_dir.exists()


def test_real_program_fails_with_any_text(report: Path, tmp_path: Path) -> None:
    """A console that cannot show a letter must not hide the real problem."""
    text = "Zoë 客户"
    plant = f"""
def fail(parent):
    raise ValueError({text!r})

sys.stdout.reconfigure(encoding="cp1252", errors="strict")
app.HomeView = fail
sys.exit(app.main(["--headless-smoke", "--smoke-report", {str(report)!r}]))
"""
    result = run_script(tmp_path, plant)
    assert (result.returncode, result.stderr) == (app.EXIT_FAILURE, "")
    assert f"FAILED: light theme: ValueError: {text}" in report.read_text("utf-8").splitlines()
    shown = text.encode("ascii", "backslashreplace").decode()
    assert f"FAILED: light theme: ValueError: {shown}" in result.stdout.splitlines()


HANG = """
from lumara import smoke

def wait_forever(parent):
    while True:
        pass

app.HomeView = wait_forever
smoke.LIMIT_SECONDS = 1
"""


@pytest.mark.parametrize("output", ["console", "file", "nothing"])
def test_hang_ends_the_program(
    output: str, report: Path, tmp_path: Path, temporary_folders: Path
) -> None:
    """The report says where it hangs, and a script gets its exit code."""
    script = HANG
    options = ["--headless-smoke"]
    if output == "file":
        options += ["--smoke-report", str(report)]
    elif output == "nothing":
        script += "sys.stdout = sys.stderr = None\n"
    result = run_script(tmp_path, f"{script}app.main({options!r})\nprint('never')\n")
    assert result.returncode == app.EXIT_FAILURE
    assert "never" not in result.stdout
    assert len(list(temporary_folders.iterdir())) == 1
    details = report.read_text("utf-8") if output == "file" else result.stderr
    if output == "nothing":
        assert (result.stdout, details) == ("", "")
    else:
        assert "Timeout (0:00:01)!" in details
        assert "in wait_forever" in details


# Python removes both objects in a program without a console, such as the finished .exe.
WITHOUT_CONSOLE = """
import json
sys.stdout = sys.stderr = None
codes = []
for options in json.loads({options!r}):
    try:
        codes.append(app.main(options))
    except SystemExit as finished:
        codes.append(finished.code)
with open({result!r}, "w") as file:
    json.dump(codes, file)
"""


def test_every_option_works_without_a_console(report: Path, tmp_path: Path) -> None:
    """Nobody sees a text, but the exit codes and the report are right."""
    smoke_test = "--headless-smoke"
    expected = {
        ("--version",): 0,
        ("--help",): 0,
        ("--no-such-option",): 2,
        ("--smoke-report", str(report)): 2,
        (smoke_test,): 0,
        (smoke_test, "--smoke-report", str(report)): 0,
        (smoke_test, "--smoke-report", str(tmp_path / "missing" / "report.txt")): 1,
    }
    codes = tmp_path / "codes.json"
    options = json.dumps([list(given) for given in expected])
    result = run_script(tmp_path, WITHOUT_CONSOLE.format(options=options, result=str(codes)))
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
    assert json.loads(codes.read_text()) == list(expected.values())
    assert report.read_text("utf-8").splitlines() == PASSED
