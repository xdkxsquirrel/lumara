"""Checks the command line and the `python -m lumara` launcher."""

from __future__ import annotations

import runpy
import subprocess
import sys
from pathlib import Path

import pytest

import lumara
from lumara import app
from lumara.ui.main_window import MainWindow
from real_starts import LAUNCH_TIMEOUT_SECONDS


@pytest.fixture(autouse=True)
def plain_help_text(monkeypatch: pytest.MonkeyPatch) -> None:
    """Turn off the colors that Python 3.14 can add to help text."""
    monkeypatch.setenv("NO_COLOR", "1")


def test_version_option_prints_name_and_version(capsys: pytest.CaptureFixture[str]) -> None:
    """`--version` prints one line and succeeds."""
    assert app.main(["--version"]) == app.EXIT_OK
    captured = capsys.readouterr()
    assert captured.out == f"Lumara {lumara.__version__}\n"
    assert captured.err == ""


def test_no_arguments_opens_the_window(
    hidden_desktop: None, capsys: pytest.CaptureFixture[str]
) -> None:
    """Starting without options prints nothing, and succeeds after the window was closed."""
    windows: list[MainWindow] = []

    def close(window: MainWindow) -> None:
        """Remember the window, and close it like the user does."""
        windows.append(window)
        assert window.close()

    assert app.main([], on_ready=close) == app.EXIT_OK
    assert len(windows) == 1
    assert capsys.readouterr() == ("", "")


def test_help_option_describes_the_options(capsys: pytest.CaptureFixture[str]) -> None:
    """`--help` shows every option and succeeds."""
    with pytest.raises(SystemExit) as raised:
        app.main(["--help"])
    assert raised.value.code == 0
    captured = capsys.readouterr()
    assert captured.out.startswith("usage: lumara ")
    for option in ("--version", "--headless-smoke", "--smoke-report FILE"):
        assert option in captured.out
    assert captured.err == ""


def test_unknown_option_exits_with_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    """An unknown option exits with code 2 and explains itself on stderr."""
    with pytest.raises(SystemExit) as raised:
        app.main(["--no-such-option"])
    captured = capsys.readouterr()
    assert raised.value.code == 2
    assert captured.out == ""
    assert captured.err.startswith("usage: lumara ")
    assert "--no-such-option" in captured.err


def test_launcher_passes_on_the_exit_code(monkeypatch: pytest.MonkeyPatch) -> None:
    """The launcher reports a failure from `main` instead of always succeeding."""
    # 7 is arbitrary. It only has to differ from the codes Python and argparse use.
    monkeypatch.setattr(app, "main", lambda: 7)
    with pytest.raises(SystemExit) as raised:
        runpy.run_module("lumara", run_name="__main__")
    assert raised.value.code == 7


def test_installed_package_runs_from_another_folder(tmp_path: Path) -> None:
    """`python -m lumara --version` works outside the repository folder."""
    result = subprocess.run(
        [sys.executable, "-m", "lumara", "--version"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=LAUNCH_TIMEOUT_SECONDS,
        check=False,
    )
    assert result.returncode == app.EXIT_OK
    assert result.stdout == f"Lumara {lumara.__version__}\n"
    assert result.stderr == ""
