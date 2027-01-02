"""Checks the finished Lumara.exe as an office user would use it, on a computer without Python.

They need a build, so the name of this file keeps them out of the normal test run. Start them with

    .venv/Scripts/python.exe -m pytest tests/exe_checks.py -v
"""

from __future__ import annotations

import ctypes
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from collections.abc import Iterator
from contextlib import closing, suppress
from ctypes import wintypes
from pathlib import Path

import pytest

import lumara
from lumara.adapters.database.upgrades import UPGRADES
from running_exe import RunningExe, Window, loaded_files

PROGRAM = Path(__file__).parents[1] / "dist" / "Lumara.exe"
WINDOWS = Path(os.environ["SYSTEMROOT"])
# Half a second is normal. A user who closes Lumara to replace the file does not wait longer.
END_SECONDS = 10.0
# DWMWA_USE_IMMERSIVE_DARK_MODE: whether the title bar is dark.
DARK_TITLE_BAR = 20
# The files of the user after Lumara was used.
PROGRAM_FILE = "Desktop/Lumara.exe"
DATA_FILES = {"AppData/Local/Lumara/lumara.db", "AppData/Local/Lumara/logs/lumara.log"}

pytestmark = pytest.mark.usefixtures("hidden_desktop")


class Office:
    """A Windows user who has never used Lumara or Python.

    Args:
        profile: The folder of this user. Every folder that Windows names to a program is in it.
    """

    def __init__(self, profile: Path) -> None:
        self.profile = profile
        self.program = profile / "Desktop" / "Lumara.exe"
        local = profile / "AppData" / "Local"
        self.temporary = local / "Temp"
        self.data = local / "Lumara"
        self.environment = {
            "SYSTEMROOT": str(WINDOWS),
            # Not the folder above it, where an installed Python puts its `py.exe`.
            "PATH": str(WINDOWS / "System32"),
            # Without it, Windows finds no program at all, and the search for Python proves nothing.
            "PATHEXT": ".COM;.EXE;.BAT;.CMD",
            "USERPROFILE": str(profile),
            "LOCALAPPDATA": str(local),
            "TEMP": str(self.temporary),
            "TMP": str(self.temporary),
        }

    def start(self) -> RunningExe:
        """Double-click the program."""
        return RunningExe(self.program, self.environment)

    def use_once(self) -> None:
        """Start Lumara, wait for its window, and close it."""
        with self.start() as lumara_exe:
            close(lumara_exe, lumara_exe.wait_for_window("Lumara"))

    def files(self) -> set[str]:
        """Return every file of this user, also those that Lumara should not have written."""
        found = (path for path in self.profile.rglob("*") if path.is_file())
        return {path.relative_to(self.profile).as_posix() for path in found}

    def finds(self, program: str) -> bool:
        """Return True if Windows finds a program for this user."""
        search = [str(WINDOWS / "System32" / "where.exe"), program]
        folder = self.program.parent
        result = subprocess.run(
            search, env=self.environment, cwd=folder, capture_output=True, check=False
        )
        return result.returncode == 0


def close(lumara_exe: RunningExe, window: Window, code: int = 0) -> None:
    """Close a window like the user does, and expect the program to end soon."""
    window.close()
    assert lumara_exe.wait_for_end(END_SECONDS) == code


def log_messages(data: Path) -> list[str]:
    """Return the lines of the log without their time."""
    lines = (data / "logs" / "lumara.log").read_text(encoding="utf-8").splitlines()
    return [line.partition("Z ")[2] or line for line in lines]


def start_messages(mode: str, *, new: bool) -> list[str]:
    """Return what one start writes to the log."""
    created = ["INFO lumara.app Created a new database"] if new else []
    return [
        f"INFO lumara.app Started Lumara {lumara.__version__} with DataMode.{mode}",
        *created,
        f"INFO lumara.app Opened the database with upgrade {len(UPGRADES)}",
    ]


@pytest.fixture
def office(tmp_path: Path) -> Iterator[Office]:
    """Return a user who has just copied Lumara.exe to the desktop."""
    # A check that is left out would look like a good one.
    assert PROGRAM.is_file(), f"There is no program at {PROGRAM}. Build it first."
    # Many names have a space or a letter that is not English.
    user = Office(tmp_path / "Jürgen Example")
    user.program.parent.mkdir(parents=True)
    user.temporary.mkdir(parents=True)
    shutil.copy(PROGRAM, user.program)
    assert user.finds("cmd")
    assert not any(user.finds(name) for name in ("python", "python3", "pythonw", "py", "pyw"))
    yield user
    # pytest keeps the folders of the last three runs, and this file has 18 MB. Windows refuses to
    # delete it if a check has failed and the program was stopped only a moment ago.
    with suppress(OSError):
        user.program.unlink()


def test_normal_start(office: Office) -> None:
    """All data is in the profile of the user, and nothing is beside the program."""
    office.use_once()
    assert office.files() == {PROGRAM_FILE} | DATA_FILES
    assert log_messages(office.data) == start_messages("INSTALLED", new=True)


def test_program_brings_its_own_python(office: Office) -> None:
    """It uses none of the files of the Python that has built it, which this computer has."""
    with office.start() as lumara_exe:
        window = lumara_exe.wait_for_window("Lumara")
        (unpacked,) = office.temporary.iterdir()
        files = loaded_files(window.process_id)
        # Data in this folder would be lost, because Lumara deletes it at the end.
        names = {path.name for path in unpacked.rglob("*")}
        close(lumara_exe, window)
    own = {path.name for path in files if path.is_relative_to(unpacked)}
    assert any(re.fullmatch(r"python3\d+\.dll", name) for name in own)
    assert {"_tkinter.pyd", "_sqlite3.pyd"} <= own
    for folder in (sys.prefix, sys.base_prefix):
        assert not [path for path in files if path.is_relative_to(folder)]
    assert not names & {"lumara.db", "lumara.log", "logs", "settings.json"}


def test_portable_data_folder(office: Office) -> None:
    """With a `data` folder beside the program, everything is in it, also in another place."""
    (office.program.parent / "data").mkdir()
    office.use_once()
    stick = office.program.parent.rename(office.profile / "USB stick")
    office.program = stick / "Lumara.exe"
    office.use_once()
    files = ("Lumara.exe", "data/lumara.db", "data/logs/lumara.log")
    assert office.files() == {f"USB stick/{name}" for name in files}
    assert not office.data.exists()
    expected = [*start_messages("PORTABLE", new=True), *start_messages("PORTABLE", new=False)]
    assert log_messages(stick / "data") == expected


def test_write_protected_program_folder(office: Office) -> None:
    """In many offices, only an administrator can change the folder of a program."""
    folder, user = office.program.parent, os.environ["USERNAME"]
    # WD and AD are the rights to add a file and to add a folder.
    lock = ["icacls", str(folder), "/deny", f"{user}:(WD,AD)"]
    subprocess.run(lock, check=True, capture_output=True)
    try:
        with pytest.raises(PermissionError):
            (folder / "test.txt").touch()
        office.use_once()
    finally:
        unlock = ["icacls", str(folder), "/remove:d", user]
        subprocess.run(unlock, check=True, capture_output=True)
    assert office.files() == {PROGRAM_FILE} | DATA_FILES


def is_dark(window: Window) -> bool:
    """Return True if Windows draws a dark title bar, which belongs to the dark theme."""
    value = ctypes.c_int(-1)
    number, size = wintypes.HWND(window.number), ctypes.sizeof(value)
    read = ctypes.WinDLL("dwmapi").DwmGetWindowAttribute
    assert read(number, DARK_TITLE_BAR, ctypes.byref(value), size) == 0
    return bool(value.value)


@pytest.mark.parametrize("folder", ["Desktop", "Programs"], ids=["replaced", "moved"])
def test_new_copy_keeps_the_data(folder: str, office: Office) -> None:
    """An update is only a new file. It goes on with the settings, the database, and the log."""
    with office.start() as lumara_exe:
        window = lumara_exe.wait_for_window("Lumara")
        assert not is_dark(window)
        close(lumara_exe, window)
    settings = office.data / "settings.json"
    settings.write_text(json.dumps({"log_level": "info", "theme": "dark"}), encoding="utf-8")
    with closing(sqlite3.connect(office.data / "lumara.db")) as database, database:
        # There are no customers before Milestone 6.
        database.execute("CREATE TABLE kept (name TEXT)")
    # This fails if anything still uses the old file.
    office.program.unlink()
    office.program = office.profile / folder / "Lumara.exe"
    office.program.parent.mkdir(exist_ok=True)
    shutil.copy(PROGRAM, office.program)
    with office.start() as lumara_exe:
        window = lumara_exe.wait_for_window("Lumara")
        assert is_dark(window)
        close(lumara_exe, window)
    with closing(sqlite3.connect(office.data / "lumara.db")) as database:
        assert database.execute("SELECT count(*) FROM kept").fetchone() == (0,)
    expected = [*start_messages("INSTALLED", new=True), *start_messages("INSTALLED", new=False)]
    assert log_messages(office.data) == expected


def test_two_windows(office: Office) -> None:
    """Both work with the same data, and closing one leaves the other open."""
    with office.start() as first, office.start() as second:
        windows = [lumara_exe.wait_for_window("Lumara") for lumara_exe in (first, second)]
        close(first, windows[0])
        assert second.windows() == [windows[1]]
        close(second, windows[1])
    assert office.files() == {PROGRAM_FILE} | DATA_FILES
    both = [*start_messages("INSTALLED", new=True), *start_messages("INSTALLED", new=False)]
    # They start at the same time, so their lines can be mixed.
    assert sorted(log_messages(office.data)) == sorted(both)


def test_closed_window_leaves_nothing_behind(office: Office) -> None:
    """Lumara unpacks itself at each start. Without cleaning up, the disk would slowly fill."""
    with office.start() as lumara_exe:
        window = lumara_exe.wait_for_window("Lumara")
        assert [path.name[:4] for path in office.temporary.iterdir()] == ["_MEI"]
        close(lumara_exe, window)
        assert list(office.temporary.iterdir()) == []


def test_damaged_database(office: Office) -> None:
    """The user learns which file is damaged, and Lumara does not touch it."""
    office.data.mkdir()
    database = office.data / "lumara.db"
    content = b"This is not a database. " * 1000
    database.write_bytes(content)
    with office.start() as lumara_exe:
        message = lumara_exe.wait_for_window("Lumara could not start")
        assert any(f"The database {database} is damaged" in text for text in message.texts())
        close(lumara_exe, message, code=1)
    assert database.read_bytes() == content
    assert "ERROR lumara.app The database cannot be used" in log_messages(office.data)
    assert office.files() == {PROGRAM_FILE} | DATA_FILES
