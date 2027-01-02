"""Checks how Lumara.exe is built and tested, without building it."""

from __future__ import annotations

import ctypes
import os
import runpy
import shutil
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import lumara
from lumara.adapters.runtime.paths import RunContext, resolve_paths

REPOSITORY = Path(__file__).parents[1]
SPEC = REPOSITORY / "packaging" / "lumara.spec"
SCRIPT = REPOSITORY / "scripts" / "smoke-exe.ps1"
# Far more than PowerShell needs on a busy GitHub machine.
SCRIPT_LIMIT_SECONDS = 60
# How long the script waits for a hanging program. A slow computer has started its child by then.
HANG_SECONDS = 5


# --- The build file ------------------------------------------------------------------------


@dataclass(frozen=True)
class Build:
    """What the build file asks PyInstaller for.

    Attributes:
        analysis: The options of `Analysis`, with the program under `scripts`.
        exe: The options of `EXE`, with the unnamed ones under `parts`.
    """

    analysis: dict[str, Any]
    exe: dict[str, Any]


def read_spec(spec: Path) -> Build:
    """Run the build file with stand-ins that only remember their options."""
    found: dict[str, dict[str, Any]] = {}
    parts = SimpleNamespace(pure="pure", scripts="scripts", binaries="binaries", datas="datas")

    def analyze(scripts: list[str], **options: Any) -> SimpleNamespace:
        """Stand in for the search for all modules."""
        found["analysis"] = {"scripts": scripts, **options}
        return parts

    def write(*contents: object, **options: Any) -> None:
        """Stand in for the step that writes the file."""
        found["exe"] = {"parts": contents, **options}

    names = {
        "SPECPATH": str(spec.parent),
        "Analysis": analyze,
        "PYZ": lambda modules: f"packed {modules}",
        "EXE": write,
    }
    runpy.run_path(str(spec), init_globals=names)
    return Build(**found)


@pytest.fixture(scope="module")
def build() -> Build:
    """Return the options of the real build file."""
    return read_spec(SPEC)


def details_of(build: Build) -> dict[str, str]:
    """Return what Windows will show under Properties > Details."""
    table = build.exe["version"].kids[0].kids[0]
    return {entry.name: entry.val for entry in table.kids}


def test_everything_is_in_one_file(build: Build) -> None:
    """With a part missing here, PyInstaller would make a folder, or a program without Tk."""
    assert build.exe["parts"] == ("packed pure", "scripts", "binaries", "datas")
    assert build.exe["name"] == "Lumara"


def test_program_has_no_console_and_no_compression(build: Build) -> None:
    """A user would close the black window, and antivirus programs block UPX."""
    assert build.exe["console"] is False
    assert build.exe["upx"] is False


def test_build_starts_the_real_program(build: Build) -> None:
    """The .exe and `python -m lumara` run the same code."""
    source = REPOSITORY / "src"
    assert build.analysis["scripts"] == [str(source / "lumara" / "__main__.py")]
    assert build.analysis["pathex"] == [str(source)]


def test_files_arrive_where_lumara_looks(build: Build, tmp_path: Path) -> None:
    """The program unpacks itself into a folder, and Lumara finds its icon and other files there."""
    ((origin, folder),) = build.analysis["datas"]
    assert Path(origin) == REPOSITORY / "packaging" / "assets"
    environment = {"LUMARA_DATA_DIR": str(tmp_path / "data")}
    context = RunContext(True, tmp_path / "Lumara.exe", tmp_path / "bundle", tmp_path, environment)
    assert resolve_paths(context).assets_dir == tmp_path / "bundle" / folder


def test_program_has_the_icon(build: Build) -> None:
    """Explorer shows it, and a wrong path would stop the build."""
    assert Path(build.exe["icon"]) == REPOSITORY / "packaging" / "assets" / "lumara.ico"
    assert Path(build.exe["icon"]).is_file()


def test_windows_shows_the_details(build: Build) -> None:
    """The Task Manager shows the description as the name of the program."""
    assert details_of(build) == {
        "FileDescription": "Lumara",
        "ProductName": "Lumara",
        "Comments": "Customer and document management",
        "OriginalFilename": "Lumara.exe",
        "FileVersion": lumara.__version__,
        "ProductVersion": lumara.__version__,
    }


def test_version_is_written_in_one_place(tmp_path: Path) -> None:
    """A new number in the package is enough for the next build."""
    package = tmp_path / "src" / "lumara"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text('__version__ = "12.3.45"\n', encoding="utf-8")
    spec = tmp_path / "packaging" / "lumara.spec"
    spec.parent.mkdir()
    shutil.copy(SPEC, spec)
    build = read_spec(spec)
    details = details_of(build)
    assert details["FileVersion"] == details["ProductVersion"] == "12.3.45"
    numbers = build.exe["version"].ffi
    # Windows compares these, and stores two in each number.
    expected = (12 << 16 | 3, 45 << 16)
    assert (numbers.fileVersionMS, numbers.fileVersionLS) == expected
    assert (numbers.productVersionMS, numbers.productVersionLS) == expected


def test_builder_is_only_a_tool() -> None:
    """Lumara itself must run without PyInstaller."""
    project = tomllib.loads((REPOSITORY / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert not any("pyinstaller" in name for name in project["dependencies"])
    assert any("pyinstaller" in name for name in project["optional-dependencies"]["dev"])


# --- The script that tests the program ------------------------------------------------------


@pytest.fixture
def temporary_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return the folder in which the script lets the program write its report."""
    # A space, as in many user names.
    folder = tmp_path / "Jane Example"
    folder.mkdir()
    for name in ("TEMP", "TMP"):
        monkeypatch.setenv(name, str(folder))
    return folder


def pretend_program(folder: Path, *lines: str) -> Path:
    """Write a program that gets the same options as Lumara.exe. %3 is the file for the report."""
    program = folder / "pretend lumara.cmd"
    program.write_text("\n".join(("@echo off", *lines, "")), encoding="ascii")
    return program


def run_script(program: Path, *options: str) -> tuple[int, list[str]]:
    """Test a program with the script, and return the exit code and the lines of the output."""
    command = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT)]
    result = subprocess.run(
        [*command, "-Program", str(program), *options],
        capture_output=True,
        text=True,
        timeout=SCRIPT_LIMIT_SECONDS,
        check=False,
    )
    assert result.stderr == ""
    return result.returncode, result.stdout.splitlines()


@pytest.mark.parametrize("code", [0, 1, 3])
def test_script_passes_on_the_result(code: int, temporary_folder: Path) -> None:
    """PowerShell alone would not even wait. The report appears once, and no file is left."""
    program = pretend_program(
        temporary_folder,
        "echo directly",
        "echo options: %1 %2> %3",
        "echo second line>> %3",
        f"exit {code}",
    )
    expected = ["options: --headless-smoke --smoke-report", "second line"]
    assert run_script(program) == (code, expected)
    assert list(temporary_folder.iterdir()) == [program]


def test_script_waits_for_the_program(temporary_folder: Path) -> None:
    """The result of a slow start counts, and not the moment when the program has started."""
    program = pretend_program(temporary_folder, "ping -n 3 127.0.0.1 >nul", "echo late> %3")
    assert run_script(program) == (0, ["late"])


def test_script_fails_without_a_program(temporary_folder: Path) -> None:
    """Somebody has forgotten to build it."""
    missing = temporary_folder / "Lumara.exe"
    message = f"FAILED: There is no program at {missing}. Build it first."
    assert run_script(missing) == (1, [message])


@pytest.mark.parametrize("line", ["rem nothing", "type nul> %3"], ids=["missing", "empty"])
def test_script_fails_without_a_report(line: str, temporary_folder: Path) -> None:
    """Exit code 0 alone could also come from a program that does not know the option."""
    program = pretend_program(temporary_folder, line, "exit 0")
    message = "FAILED: The program wrote no report. Its exit code was 0."
    assert run_script(program) == (1, [message])


@pytest.fixture
def python_everywhere(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give the script a computer on which each program finds Python, like those of GitHub."""
    monkeypatch.setenv("PATH", str(Path(sys.executable).parent), prepend=os.pathsep)
    monkeypatch.setenv("PYTHONHOME", "C:/Python")
    # GitHub has this one already, and writes it as `pythonLocation`.
    monkeypatch.setenv("PYTHONLOCATION", "C:/Python")


def read_variables(lines: list[str]) -> dict[str, str]:
    """Read the output of `set` in capitals, because Windows keeps the first spelling of a name."""
    return dict(line.upper().split("=", 1) for line in lines if "=" in line)


@pytest.mark.usefixtures("python_everywhere")
def test_script_hides_python_from_the_program(temporary_folder: Path) -> None:
    """Only the folder of Windows is left. Without the option, the program gets everything."""
    program = pretend_program(temporary_folder, "set> %3", "where python>> %3 2>nul")
    code, lines = run_script(program)
    assert (code, lines[-1].lower().endswith("python.exe")) == (0, True)
    variables = read_variables(lines)
    assert variables["PYTHONHOME"] == variables["PYTHONLOCATION"] == "C:/PYTHON"
    code, lines = run_script(program, "-HidePython")
    # `where` is the last command, and now it finds nothing.
    assert (code, lines[0]) == (1, "Python is hidden from the program.")
    variables = read_variables(lines)
    assert variables["PATH"] == str(Path(os.environ["SYSTEMROOT"], "System32")).upper()
    assert not [name for name in variables if name.startswith("PYTHON")]


def test_script_fails_if_python_is_still_there(
    temporary_folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows also looks in the current folder. The program is not started in this case."""
    python = temporary_folder / "py.bat"
    python.touch()
    monkeypatch.chdir(temporary_folder)
    program = pretend_program(temporary_folder, "echo started> %3")
    message = f"FAILED: The program could still find Python: {python}"
    assert run_script(program, "-HidePython") == (1, [message])


def test_script_fails_if_the_search_does_not_work(
    temporary_folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without this variable, Windows finds no program at all, and so no Python either."""
    monkeypatch.delenv("PATHEXT")
    program = pretend_program(temporary_folder, "echo started> %3")
    message = "FAILED: The search for Python does not work on this computer."
    assert run_script(program, "-HidePython") == (1, [message])


def is_running(number: int) -> bool:
    """Return True if a process with this number still works."""
    kernel = ctypes.WinDLL("kernel32")
    kernel.OpenProcess.restype = ctypes.c_void_p
    # SYNCHRONIZE: only for waiting.
    process = ctypes.c_void_p(kernel.OpenProcess(0x100000, False, number))
    if not process:
        return False
    # WAIT_TIMEOUT: it has not ended within 0 milliseconds.
    waiting = kernel.WaitForSingleObject(process, 0) == 0x102
    kernel.CloseHandle(process)
    return waiting


def test_script_stops_a_hanging_program(temporary_folder: Path) -> None:
    """It stops what the program has started, lets the program clean up, and stops nothing else."""
    wait = "import os, sys, time; print(os.getpid(), flush=True); time.sleep(60)"
    # Without the small program that a virtual environment puts in front of Python.
    python = getattr(sys, "_base_executable", sys.executable)
    program = pretend_program(
        temporary_folder,
        "echo the last line> %3",
        f'"{python}" -c "{wait}" > "%~dp0child.txt"',
        'echo cleaned > "%~dp0cleaned.txt"',
    )
    with subprocess.Popen([python, "-c", "import time; time.sleep(60)"]) as other:
        code, lines = run_script(program, "-TimeoutSeconds", str(HANG_SECONDS))
        other_survived = is_running(other.pid)
        other.kill()
    message = f"FAILED: The program was still running after {HANG_SECONDS} seconds."
    assert (code, lines) == (1, ["the last line", message])
    assert not is_running(int((temporary_folder / "child.txt").read_text(encoding="ascii")))
    # Lumara.exe deletes its unpacked files at this point.
    assert (temporary_folder / "cleaned.txt").exists()
    assert other_survived


def test_script_looks_in_the_build_folder(tmp_path: Path) -> None:
    """Without an option, it tests the program of its own repository, from any folder."""
    script = tmp_path / "scripts" / SCRIPT.name
    script.parent.mkdir()
    shutil.copy(SCRIPT, script)
    command = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)]
    result = subprocess.run(
        command,
        cwd=os.environ["SYSTEMROOT"],
        capture_output=True,
        text=True,
        timeout=SCRIPT_LIMIT_SECONDS,
        check=False,
    )
    assert result.returncode == 1
    assert str(tmp_path / "dist" / "Lumara.exe") in result.stdout


# --- The checks of the finished program -----------------------------------------------------


def run_pytest(place: Path) -> subprocess.CompletedProcess[str]:
    """Run the tests in a folder or file as a program of its own."""
    command = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", str(place)]
    return subprocess.run(
        command,
        cwd=place.parent,
        capture_output=True,
        text=True,
        timeout=SCRIPT_LIMIT_SECONDS,
        check=False,
    )


def test_checks_need_a_build(tmp_path: Path) -> None:
    """They stay out of the normal test run. Started by name, they fail instead of being skipped."""
    folder = tmp_path / "tests"
    folder.mkdir()
    for name in ("conftest.py", "hidden_desktop.py", "running_exe.py", "exe_checks.py"):
        shutil.copy(REPOSITORY / "tests" / name, folder)
    assert run_pytest(folder).returncode == pytest.ExitCode.NO_TESTS_COLLECTED
    result = run_pytest(folder / "exe_checks.py")
    assert result.returncode == pytest.ExitCode.TESTS_FAILED
    assert f"There is no program at {tmp_path / 'dist' / 'Lumara.exe'}" in result.stdout
    assert "passed" not in result.stdout
    assert "skipped" not in result.stdout
