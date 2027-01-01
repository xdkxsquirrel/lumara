"""Writes Lumara's log to files of limited size, and records unexpected errors there.

Several Lumara windows can share one log. A text viewer can also keep it open while Lumara
writes, and no line may be lost in either case.
"""

from __future__ import annotations

import ctypes
import logging
import msvcrt
import sys
import threading
import time
from contextlib import suppress
from ctypes import wintypes
from io import TextIOWrapper
from logging.handlers import RotatingFileHandler
from pathlib import Path
from types import TracebackType

from lumara.adapters.runtime.log_format import SafeFormatter, safe_value
from lumara.engine.settings import LogLevel

LOG = logging.getLogger(__name__)

# Only Lumara's own messages are kept. Those of other libraries can contain customer data.
RECORDED_LOGGER = "lumara"
LOG_NAME = "lumara.log"
# About 10,000 lines, which is still easy to open in Notepad and to attach to an email.
MAX_FILE_BYTES = 1_000_000
# Together with the current file, this keeps about 60,000 lines in 6 MB.
OLDER_FILES = 5

PYTHON_LEVELS = {
    LogLevel.DEBUG: logging.DEBUG,
    LogLevel.INFO: logging.INFO,
    LogLevel.WARNING: logging.WARNING,
    LogLevel.ERROR: logging.ERROR,
}

# While another Lumara window renames the log, Windows refuses to open it. A rename takes far less
# than this, and a person does not notice a pause of this length.
MAX_OPEN_WAIT_SECONDS = 0.1
# Short compared to the longest wait, so that a line is hardly delayed.
OPEN_RETRY_SECONDS = 0.002

# Values that Windows defines for CreateFileW.
FILE_APPEND_DATA = 0x0004
FILE_SHARE_READ_AND_WRITE = 0x0001 | 0x0002
OPEN_ALWAYS = 4
FILE_ATTRIBUTE_NORMAL = 0x0080
ERROR_SHARING_VIOLATION = 32
INVALID_HANDLE = wintypes.HANDLE(-1).value

_KERNEL32 = ctypes.WinDLL("kernel32", use_last_error=True)
_KERNEL32.CreateFileW.restype = wintypes.HANDLE
_KERNEL32.CreateFileW.argtypes = [
    wintypes.LPCWSTR,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.LPVOID,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.HANDLE,
]


class LogFileHandler(RotatingFileHandler):
    """Writes to one file, and starts a new one before the size limit is passed.

    While another program has the log open, Windows refuses to rename it. Python's own handler
    then moves and deletes the older files again for every new line. This one renames the
    current file first, and touches the older files only after that has worked.
    """

    def __init__(self, path: Path) -> None:
        """Open the file, or create it.

        Args:
            path: The current log file. Its folder must exist.

        Raises:
            OSError: If the file cannot be opened for writing.
        """
        super().__init__(path, maxBytes=MAX_FILE_BYTES, backupCount=OLDER_FILES, encoding="utf-8")

    def doRollover(self) -> None:
        """Start a new file, or keep the current one while another program has it open."""
        # Windows cannot rename the file while this handler has it open either. The next write
        # opens it again.
        if self.stream:
            self.stream.close()
            self.stream = None
        # After a refusal the file grows past the limit, and the next line tries again.
        with suppress(OSError):
            self._move_waiting_file()
            Path(self.baseFilename).rename(self._name_with("next"))
            self._move_waiting_file()

    def handleError(self, record: logging.LogRecord) -> None:
        """Report a line that could not be written, such as when the disk is full.

        Python's version also prints the values of the message, which can hold customer data.
        """
        # A program without a console has no error output, and it can also fail by itself.
        if sys.stderr:
            with suppress(OSError):
                reason = safe_value(sys.exc_info()[1])
                sys.stderr.write(f"Lumara could not write a line to its log: {reason}\n")

    def _open(self) -> TextIOWrapper:
        """Open the file so that lines from several programs cannot overwrite each other.

        Raises:
            OSError: If the file cannot be opened for writing.
        """
        give_up = time.monotonic() + MAX_OPEN_WAIT_SECONDS
        while True:
            try:
                return open(self.baseFilename, "a", encoding=self.encoding, opener=_open_for_append)
            except OSError as error:
                # Waiting does not help with any other problem, such as a write-protected file.
                if error.winerror != ERROR_SHARING_VIOLATION or time.monotonic() > give_up:
                    raise
            time.sleep(OPEN_RETRY_SECONDS)

    def _name_with(self, ending: str) -> Path:
        """Return the path of the log file that has this ending."""
        return Path(f"{self.baseFilename}.{ending}")

    def _move_waiting_file(self) -> None:
        """Make the waiting file, if there is one, the newest of the older files.

        Each step renames a file to a free name. When Windows refuses a step, no file is lost,
        and a later call continues at the free name.

        Raises:
            OSError: If another program has one of the files open.
        """
        endings = ["next", *(str(number) for number in range(1, self.backupCount + 1))]
        files = [self._name_with(ending) for ending in endings]
        free = next((place for place, file in enumerate(files) if not file.exists()), None)
        # Every name is taken, so the oldest file has to go.
        if free is None:
            files[-1].unlink()
            free = len(files) - 1
        for place in range(free, 0, -1):
            files[place - 1].rename(files[place])


class _ActiveLog:
    """Connects a log file to Lumara's messages and unexpected errors until it is closed."""

    def __init__(self, logger: logging.Logger, handler: logging.Handler, level: int) -> None:
        self._logger, self._handler = logger, handler
        self._earlier_level, self._earlier_propagate = logger.level, logger.propagate
        self._earlier_hook, self._earlier_thread_hook = sys.excepthook, threading.excepthook
        logger.addHandler(handler)
        logger.setLevel(level)
        # Otherwise another library's handler could write the same messages without SafeFormatter.
        logger.propagate = False
        sys.excepthook = self._handle_error
        threading.excepthook = self._handle_thread_error

    def close(self) -> None:
        """Restore everything as it was, and close the file."""
        sys.excepthook = self._earlier_hook
        threading.excepthook = self._earlier_thread_hook
        self._logger.removeHandler(self._handler)
        self._logger.setLevel(self._earlier_level)
        self._logger.propagate = self._earlier_propagate
        self._handler.close()

    def _handle_error(
        self, kind: type[BaseException], error: BaseException, trace: TracebackType | None
    ) -> None:
        """Record an error that ends the program, and pass it on."""
        _record_error(kind, error)
        self._earlier_hook(kind, error, trace)

    def _handle_thread_error(self, details: threading.ExceptHookArgs) -> None:
        """Record an error that ends another thread, and pass it on."""
        _record_error(details.exc_type, details.exc_value)
        self._earlier_thread_hook(details)


_active_log: _ActiveLog | None = None


def start_logging(logs_dir: Path, level: LogLevel) -> None:
    """Write Lumara's messages and unexpected errors to `lumara.log`.

    A second call replaces the first one. If it fails, the first one continues.

    Args:
        logs_dir: The folder for the log files. It must exist.
        level: The least serious kind of message to keep.

    Raises:
        OSError: If the log file cannot be opened for writing.
    """
    global _active_log
    python_level = PYTHON_LEVELS[level]
    handler = LogFileHandler(logs_dir / LOG_NAME)
    handler.setFormatter(SafeFormatter())
    stop_logging()
    _active_log = _ActiveLog(logging.getLogger(RECORDED_LOGGER), handler, python_level)


def stop_logging() -> None:
    """Close the log file and restore what `start_logging` changed, if it was called."""
    global _active_log
    if _active_log is not None:
        _active_log.close()
        _active_log = None


def _record_error(kind: type[BaseException], error: BaseException | None) -> None:
    """Write an unexpected error to the log, with its type and location."""
    # Both are ways to end the program on purpose.
    if not issubclass(kind, KeyboardInterrupt | SystemExit):
        LOG.critical("Unexpected %s", kind, exc_info=error)


def _open_for_append(path: str, _flags: int) -> int:
    """Open a file that Windows itself extends at every write, and return its number.

    Python moves to the end of the file and then writes. Another program can write between
    those two steps, and one of the lines is lost.

    Raises:
        OSError: If Windows refuses to open the file.
    """
    # Other programs may read and write, but the missing permission to delete also stops them
    # from renaming the file while a Lumara window writes to it.
    handle = _KERNEL32.CreateFileW(
        path,
        FILE_APPEND_DATA,
        FILE_SHARE_READ_AND_WRITE,
        None,
        OPEN_ALWAYS,
        FILE_ATTRIBUTE_NORMAL,
        None,
    )
    if handle == INVALID_HANDLE:
        raise ctypes.WinError(ctypes.get_last_error())
    return msvcrt.open_osfhandle(handle, 0)
