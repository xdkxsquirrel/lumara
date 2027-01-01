"""Starts Lumara in every kind of run and checks where it writes."""

from __future__ import annotations

import logging
import os
import re
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

import lumara
from lumara import app
from lumara.adapters.runtime.log_files import stop_logging
from lumara.adapters.runtime.paths import DATA_DIR_VARIABLE, DataMode, RunContext, resolve_paths
from lumara.engine.settings import LogLevel

PRIVATE = "Jane Example"
# Starting Python takes well under a second. This leaves room for a busy CI machine.
LAUNCH_TIMEOUT_SECONDS = 30


@pytest.fixture(autouse=True)
def stop_after_test() -> Iterator[None]:
    """Close the log, because Windows cannot delete the temporary folder while it is open."""
    yield
    stop_logging()


def pretend_installation(root: Path, mode: DataMode) -> tuple[RunContext, Path]:
    """Create the files of an installation, and return its start and expected data folder."""
    repository, program = root / "repository", root / "program"
    for assets in (root / "bundle" / "assets", repository / "packaging" / "assets"):
        assets.mkdir(parents=True)
        (assets / "logo.txt").write_text("logo", encoding="utf-8")
    (repository / "pyproject.toml").touch()
    program.mkdir()
    (program / "Lumara.exe").touch()
    data_dirs = {
        DataMode.OVERRIDE: root / "chosen",
        DataMode.PORTABLE: program / "data",
        DataMode.INSTALLED: root / "profile" / "Lumara",
        DataMode.SOURCE: repository / "data",
    }
    data_dir = data_dirs[mode]
    environment = {"LOCALAPPDATA": str(root / "profile")}
    if mode is DataMode.PORTABLE:
        data_dir.mkdir()
    if mode is DataMode.OVERRIDE:
        environment[DATA_DIR_VARIABLE] = str(data_dir)
    frozen = mode is not DataMode.SOURCE
    bundle = root / "bundle" if frozen else None
    return RunContext(frozen, program / "Lumara.exe", bundle, repository, environment), data_dir


def files_in(folder: Path) -> set[Path]:
    """Return every file in the folder and its subfolders."""
    return {path for path in folder.rglob("*") if path.is_file()}


def program_files(root: Path) -> dict[Path, tuple[int, bytes]]:
    """Return the change time and content of everything that belongs to the program.

    A folder's change time also shows a file that was created in it and deleted again.
    """
    folders = (root / "bundle", root / "repository" / "packaging")
    paths = [path for folder in folders for path in (folder, *folder.rglob("*"))]
    return {
        path: (path.stat().st_mtime_ns, path.read_bytes() if path.is_file() else b"")
        for path in paths
    }


def read_log(data_dir: Path) -> str:
    """Return the log in a data folder."""
    return (data_dir / "logs" / "lumara.log").read_text(encoding="utf-8")


# --- A normal start ------------------------------------------------------------------------


@pytest.mark.parametrize("mode", DataMode)
def test_start_writes_only_the_log(
    mode: DataMode, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Each kind of run uses its own data folder, and leaves the program's files alone."""
    context, data_dir = pretend_installation(tmp_path, mode)
    files, program = files_in(tmp_path), program_files(tmp_path)
    assert app.main([], context) == app.EXIT_OK
    assert program_files(tmp_path) == program
    assert files_in(tmp_path) - files == {data_dir / "logs" / "lumara.log"}
    started = f"INFO lumara.app Started Lumara {lumara.__version__} with {mode}"
    assert re.fullmatch(rf"\S+Z {re.escape(started)}\n", read_log(data_dir))
    captured = capsys.readouterr()
    assert captured.out.startswith("usage: lumara ")
    assert captured.err == ""
    assert logging.getLogger("lumara").handlers == []


@pytest.mark.parametrize("mode", DataMode)
def test_settings_come_from_the_data_folder(mode: DataMode, tmp_path: Path) -> None:
    """The stored log level is used from the first line on."""
    context, data_dir = pretend_installation(tmp_path, mode)
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "settings.json").write_text('{"log_level": "warning"}', encoding="utf-8")
    runtime = app.start_runtime(context)
    assert runtime.paths == resolve_paths(context)
    assert runtime.paths.settings_path == data_dir / "settings.json"
    assert runtime.loaded.settings.log_level is LogLevel.WARNING
    logging.getLogger("lumara.test").warning("Still open")
    assert read_log(data_dir).count("\n") == 1


@pytest.mark.parametrize(
    ("content", "field"),
    [(f"{{{PRIVATE}", "settings.json"), (f'{{"log_level": "{PRIVATE}"}}', "log_level")],
    ids=["damaged", "not-allowed"],
)
def test_settings_problem_does_not_stop_the_start(
    content: str, field: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The user gets one line per problem, and the log only says how many there were."""
    context, data_dir = pretend_installation(tmp_path, DataMode.INSTALLED)
    data_dir.mkdir(parents=True)
    (data_dir / "settings.json").write_text(content, encoding="utf-8")
    assert app.main([], context) == app.EXIT_OK
    captured = capsys.readouterr()
    assert re.fullmatch(rf"{re.escape(field)}: The .+\n", captured.err)
    assert captured.out.startswith("usage: lumara ")
    _, warning = read_log(data_dir).splitlines()
    assert warning.endswith(" WARNING lumara.app Stored settings that were not used: 1")
    assert PRIVATE not in captured.err + warning


# --- A start that cannot work --------------------------------------------------------------


def choose_program_folder(context: RunContext, data_dir: Path) -> RunContext:
    """Ask for a data folder among the program's own files."""
    environment = {DATA_DIR_VARIABLE: str(context.bundle_dir)}
    return RunContext(True, context.executable, context.bundle_dir, data_dir, environment)


def block_data_folder(context: RunContext, data_dir: Path) -> RunContext:
    """Put a file where the data folder should be."""
    data_dir.parent.mkdir()
    data_dir.touch()
    return context


def block_settings(context: RunContext, data_dir: Path) -> RunContext:
    """Put a folder where the settings file should be, which Windows refuses to read."""
    (data_dir / "settings.json").mkdir(parents=True)
    return context


def block_log(context: RunContext, data_dir: Path) -> RunContext:
    """Put a folder where the log file should be."""
    (data_dir / "logs" / "lumara.log").mkdir(parents=True)
    return context


@pytest.mark.parametrize(
    ("block", "expected"),
    [
        (choose_program_folder, "It belongs to the program"),
        (block_data_folder, "Lumara cannot use the data folder"),
        (block_settings, "Lumara cannot read the settings file"),
        (block_log, "Close other programs that use the file"),
    ],
)
def test_unusable_folder_gives_a_plain_message(
    block: Callable[[RunContext, Path], RunContext],
    expected: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Lumara explains the problem in one line, and changes nothing."""
    context = block(*pretend_installation(tmp_path, DataMode.INSTALLED))
    files = files_in(tmp_path)
    # Scripts depend on the number itself, so the constant alone is not enough here.
    assert app.main([], context) == app.EXIT_FAILURE == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert expected in captured.err
    assert captured.err.count("\n") == 1
    assert ".." not in captured.err
    assert files_in(tmp_path) == files
    assert logging.getLogger("lumara").handlers == []


@pytest.mark.parametrize("option", ["--version", "--help", "--no-such-option"])
def test_simple_options_open_no_folder(
    option: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """They also work on a computer where the data folder is unusable."""
    monkeypatch.setattr(RunContext, "current", lambda: pytest.fail("Read the environment"))
    context, _ = pretend_installation(tmp_path, DataMode.INSTALLED)
    before = sorted(tmp_path.rglob("*"))
    for given in (None, context):
        # `argparse` ends the program by itself, except after --version.
        try:
            app.main([option], given)
        except SystemExit as finished:
            assert finished.code == (2 if option == "--no-such-option" else 0)
    assert sorted(tmp_path.rglob("*")) == before


# --- Real processes ------------------------------------------------------------------------


def run_python(data_dir: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    """Run Python with a chosen data folder, and return its output."""
    return subprocess.run(
        [sys.executable, *arguments],
        env={**os.environ, DATA_DIR_VARIABLE: str(data_dir)},
        capture_output=True,
        text=True,
        timeout=LAUNCH_TIMEOUT_SECONDS,
        check=False,
    )


def test_real_start(tmp_path: Path) -> None:
    """`python -m lumara` uses the chosen folder, and its name does not reach the log."""
    data_dir = tmp_path / PRIVATE
    result = run_python(data_dir, "-m", "lumara")
    assert (result.returncode, result.stderr) == (app.EXIT_OK, "")
    assert read_log(data_dir).endswith(f"{lumara.__version__} with DataMode.OVERRIDE\n")
    assert PRIVATE not in read_log(data_dir)


CRASH = f"""
import argparse
from lumara import app

def crash(parser):
    raise ValueError({PRIVATE!r})

argparse.ArgumentParser.print_help = crash
app.main([])
"""


def test_crash_after_the_start_is_recorded(tmp_path: Path) -> None:
    """The log is still open when Python reports an unexpected error."""
    result = run_python(tmp_path, "-c", CRASH)
    assert result.returncode == 1
    assert f"ValueError: {PRIVATE}" in result.stderr
    log = read_log(tmp_path)
    assert re.search(r"^\S+Z CRITICAL \S+ Unexpected ValueError$", log, re.MULTILINE)
    assert re.search(r"^ +app\.py:\d+ in main$", log, re.MULTILINE)
    assert PRIVATE not in log


def test_tests_cannot_open_real_data(tmp_path_factory: pytest.TempPathFactory) -> None:
    """Without any preparation, a test gets an empty temporary data folder."""
    paths = resolve_paths(RunContext.current())
    assert paths.mode is DataMode.OVERRIDE
    assert paths.data_dir.is_relative_to(tmp_path_factory.getbasetemp())
    assert list(paths.data_dir.iterdir()) == []
