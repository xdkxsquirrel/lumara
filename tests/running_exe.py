"""Starts the finished Lumara.exe in checks, and uses its windows like a person would.

Everything happens on the hidden desktop of the `hidden_desktop` fixture, which a check needs.
"""

from __future__ import annotations

import ctypes
import subprocess
import time
from collections.abc import Callable, Mapping
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType

from hidden_desktop import DESKTOP_NAME

# A start takes two seconds. This leaves room for a busy GitHub computer with an antivirus program.
LIMIT_SECONDS = 60.0
# Short enough not to slow a check down.
_PAUSE_SECONDS = 0.02
# CREATE_SUSPENDED and CREATE_UNICODE_ENVIRONMENT
_START_FLAGS = 0x4 | 0x400
# JobObjectExtendedLimitInformation with JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE, and where Windows
# expects it in the 144 bytes of the structure.
_LIMITS, _END_WITH_CHECK, _FLAGS_OFFSET, _LIMITS_SIZE = 9, 0x2000, 16, 144
# JobObjectBasicProcessIdList, with room for far more than the two processes of Lumara.exe.
_PROCESS_LIST, _MOST_PROCESSES = 3, 50
# PROCESS_QUERY_INFORMATION and PROCESS_VM_READ
_LOOK_INSIDE = 0x400 | 0x10
# WM_SYSCOMMAND with SC_CLOSE: what the X in the corner and Alt+F4 send.
_COMMAND, _CLOSE = 0x112, 0xF060
# WM_GETTEXT. A frozen window never answers, so SMTO_ABORTIFHUNG gives up after a second.
_GET_TEXT, _GIVE_UP_IF_FROZEN, _ANSWER_MILLISECONDS = 0xD, 2, 1000
# Longer than every message of Lumara and every path.
_TEXT_LENGTH = 2000

_kernel = ctypes.WinDLL("kernel32", use_last_error=True)
_user = ctypes.WinDLL("user32", use_last_error=True)
_kernel.CreateJobObjectW.restype = _kernel.OpenProcess.restype = wintypes.HANDLE
_EachWindow = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


class _StartupInfo(ctypes.Structure):
    """STARTUPINFOW. The `subprocess` module of Python cannot choose a desktop."""

    _fields_ = (
        ("size", wintypes.DWORD),
        ("reserved", wintypes.LPWSTR),
        ("desktop", wintypes.LPWSTR),
        ("others", ctypes.c_byte * 80),
    )


class _ProcessInformation(ctypes.Structure):
    """PROCESS_INFORMATION."""

    _fields_ = (
        ("process", wintypes.HANDLE),
        ("thread", wintypes.HANDLE),
        ("process_id", wintypes.DWORD),
        ("thread_id", wintypes.DWORD),
    )


class _ProcessList(ctypes.Structure):
    """JOBOBJECT_BASIC_PROCESS_ID_LIST."""

    _fields_ = (
        ("assigned", wintypes.DWORD),
        ("count", wintypes.DWORD),
        ("ids", ctypes.c_size_t * _MOST_PROCESSES),
    )


@dataclass(frozen=True)
class Window:
    """A window that a person could see.

    Attributes:
        number: The number that Windows has given it.
        title: The text in its title bar.
        process_id: The process it belongs to.
    """

    number: int
    title: str
    process_id: int

    def close(self) -> None:
        """Click the X in the corner."""
        _check(_user.PostMessageW(wintypes.HWND(self.number), _COMMAND, _CLOSE, 0))

    def texts(self) -> list[str]:
        """Return the text of everything in the window, such as a message and its button."""
        found: list[str] = []

        def read(number: int, _: int) -> bool:
            """Remember one text, and go on with the next."""
            found.append(_read(number))
            return True

        _user.EnumChildWindows(wintypes.HWND(self.number), _EachWindow(read), 0)
        return [text for text in found if text]


class RunningExe:
    """One start of a program. Use it in a `with` block, which ends it in every case.

    Windows puts the program and everything that it starts into one group, a "job". Nothing else
    can get into it, so only the program itself is ever stopped.

    Args:
        program: The file to start. Its folder is the working folder, as after a double click.
        environment: All variables that the program gets.
    """

    def __init__(self, program: Path, environment: Mapping[str, str]) -> None:
        self._job = wintypes.HANDLE(_check(_kernel.CreateJobObjectW(None, None)))
        limits = ctypes.create_string_buffer(_LIMITS_SIZE)
        ctypes.c_uint32.from_buffer(limits, _FLAGS_OFFSET).value = _END_WITH_CHECK
        _check(_kernel.SetInformationJobObject(self._job, _LIMITS, limits, _LIMITS_SIZE))
        start = _StartupInfo(size=ctypes.sizeof(_StartupInfo), desktop=DESKTOP_NAME)
        started = _ProcessInformation()
        variables = "".join(f"{name}={value}\0" for name, value in sorted(environment.items()))
        command = ctypes.create_unicode_buffer(subprocess.list2cmdline([str(program)]))
        _check(
            _kernel.CreateProcessW(
                str(program),
                command,
                None,
                None,
                False,
                _START_FLAGS,
                ctypes.create_unicode_buffer(variables),
                str(program.parent),
                ctypes.byref(start),
                ctypes.byref(started),
            )
        )
        self._process = wintypes.HANDLE(started.process)
        # Not before this may it start the second process, which would otherwise be outside.
        _check(_kernel.AssignProcessToJobObject(self._job, self._process))
        _kernel.ResumeThread(wintypes.HANDLE(started.thread))
        _kernel.CloseHandle(wintypes.HANDLE(started.thread))

    def __enter__(self) -> RunningExe:
        """Return the program itself."""
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        """Stop whatever still runs."""
        _kernel.TerminateJobObject(self._job, 1)
        wait_until(lambda: not self.process_ids(), "the end of all processes")
        _kernel.CloseHandle(self._process)
        _kernel.CloseHandle(self._job)

    def process_ids(self) -> set[int]:
        """Return the number of each process that still runs."""
        found = _ProcessList()
        size = ctypes.sizeof(found)
        _check(
            _kernel.QueryInformationJobObject(
                self._job, _PROCESS_LIST, ctypes.byref(found), size, None
            )
        )
        return set(found.ids[: found.count])

    def windows(self) -> list[Window]:
        """Return all windows of the program that a person could see."""
        mine, found = self.process_ids(), []

        def look(number: int, _: int) -> bool:
            """Remember one window, and go on with the next."""
            process_id = wintypes.DWORD()
            _user.GetWindowThreadProcessId(wintypes.HWND(number), ctypes.byref(process_id))
            if process_id.value in mine and _can_be_seen(number):
                found.append(Window(number, _read(number), process_id.value))
            return True

        _user.EnumWindows(_EachWindow(look), 0)
        return found

    def wait_for_window(self, title: str) -> Window:
        """Return the window with this title as soon as it is open.

        Raises:
            AssertionError: If another window opens, or the program ends, or nothing happens.
        """
        found: list[Window] = []

        def has_news() -> bool:
            """Return True if there is a window, or if there will never be one."""
            found[:] = self.windows()
            return bool(found) or not self.process_ids()

        wait_until(has_news, f"the window {title!r}")
        assert found, f"The program has ended with code {self.wait_for_end()}"
        texts = [(window.title, *window.texts()) for window in found]
        assert [window.title for window in found] == [title], f"Other windows opened: {texts}"
        return found[0]

    def wait_for_end(self, seconds: float = LIMIT_SECONDS) -> int:
        """Return the exit code as soon as all processes have ended."""
        wait_until(lambda: not self.process_ids(), "the end of the program", seconds)
        code = wintypes.DWORD()
        _check(_kernel.GetExitCodeProcess(self._process, ctypes.byref(code)))
        return code.value


def loaded_files(process_id: int) -> set[Path]:
    """Return each program library that a process uses, and the program itself."""
    process = wintypes.HANDLE(_check(_kernel.OpenProcess(_LOOK_INSIDE, False, process_id)))
    try:
        # Far more than the about 80 that Lumara uses.
        modules, needed = (wintypes.HMODULE * 1000)(), wintypes.DWORD()
        size = ctypes.sizeof(modules)
        _check(_kernel.K32EnumProcessModules(process, modules, size, ctypes.byref(needed)))
        name = ctypes.create_unicode_buffer(_TEXT_LENGTH)
        found = set()
        for module in modules[: needed.value // ctypes.sizeof(wintypes.HMODULE)]:
            place = wintypes.HMODULE(module)
            # A library that Lumara has just released has no name any more.
            if _kernel.K32GetModuleFileNameExW(process, place, name, _TEXT_LENGTH):
                found.add(Path(name.value))
        return found
    finally:
        _kernel.CloseHandle(process)


def wait_until(condition: Callable[[], object], what: str, seconds: float = LIMIT_SECONDS) -> None:
    """Wait for something, but not without an end.

    Args:
        condition: Returns something true as soon as it has happened.
        what: What the check waits for, for the message.
        seconds: How long to wait at most.

    Raises:
        AssertionError: If it has not happened by then.
    """
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, f"Waited {seconds} seconds for {what}"
        time.sleep(_PAUSE_SECONDS)


def _check(result: int) -> int:
    """Return the result of a Windows function, which is 0 after an error."""
    if not result:
        raise ctypes.WinError(ctypes.get_last_error())
    return result


def _can_be_seen(number: int) -> bool:
    """Return True for an open window with a size.

    On a hidden desktop, Windows gives each program two windows without a size. They belong to
    the display of the keyboard language.
    """
    place = wintypes.RECT()
    _user.GetWindowRect(wintypes.HWND(number), ctypes.byref(place))
    has_size = place.right > place.left and place.bottom > place.top
    return has_size and bool(_user.IsWindowVisible(wintypes.HWND(number)))


def _read(number: int) -> str:
    """Return the title of a window, or the text of a part of it."""
    text = ctypes.create_unicode_buffer(_TEXT_LENGTH)
    limits = (_GIVE_UP_IF_FROZEN, _ANSWER_MILLISECONDS, None)
    _user.SendMessageTimeoutW(wintypes.HWND(number), _GET_TEXT, _TEXT_LENGTH, text, *limits)
    return text.value
