"""Turns log records into text that holds no customer data, so log files are safe to share.

Python's own formatter writes every argument and the text of every error. The text of an error
often repeats the value that caused it, such as a customer's name.
"""

from __future__ import annotations

import logging
import re
import traceback
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from enum import Enum
from pathlib import PureWindowsPath
from types import NoneType
from uuid import UUID

# Exact types only. A subclass could print itself in any way.
SHOWN_TYPES = frozenset({int, bool, NoneType, UUID})
UUID_TEXT = re.compile(r"[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
ARGUMENTS_DO_NOT_FIT = "<arguments do not fit>"
INDENT = "  "

# How an error relates to the one before it, the error, and its depth inside error groups.
RelatedError = tuple[str, BaseException, int]


def safe_value(value: object) -> str:
    """Return what a log line may show for a value.

    Record IDs, whole numbers, and names from Lumara's own code are shown. Everything else is
    replaced by its type, because it could hold customer data.
    """
    kind = type(value)
    if kind in SHOWN_TYPES:
        return str(value)
    if isinstance(value, Enum):
        return f"{kind.__name__}.{value.name}"
    if isinstance(value, str) and (found := UUID_TEXT.fullmatch(value)):
        return found.group()
    if isinstance(value, type):
        return value.__name__
    if isinstance(value, BaseException):
        return kind.__name__
    return f"<hidden {kind.__name__}>"


class SafeFormatter(logging.Formatter):
    """Writes the time in UTC, the level, the logger, the message, and where an error happened.

    It reads the original parts of each record. Another handler may have stored finished text in
    `record.exc_text` or `record.message`, and that text can hold customer data. Stack
    information and extra fields are left out.
    """

    def format(self, record: logging.LogRecord) -> str:
        """Return the record as one line, followed by one line for each step of an error."""
        time = datetime.fromtimestamp(record.created, UTC).replace(tzinfo=None)
        stamp = f"{time.isoformat(timespec='milliseconds')}Z"
        lines = [f"{stamp} {record.levelname} {record.name} {_safe_message(record)}"]
        # Outside an `except` block, Python records an error that is None.
        if record.exc_info and record.exc_info[1] is not None:
            lines.extend(_describe_error(record.exc_info[1]))
        return "\n".join(lines)


class _SafeArguments:
    """Lets a message use named arguments such as `%(count)s`, but only in their safe form."""

    def __init__(self, values: Mapping[str, object]) -> None:
        self._values = values

    def __getitem__(self, name: str) -> int | str:
        return _safe_argument(self._values[name])

    def __repr__(self) -> str:
        # A plain `%s` prints the whole mapping, and its keys can hold customer data too.
        return safe_value(self._values)


def _safe_argument(value: object) -> int | str:
    """Return a safe value that also works with number formats such as `%d`."""
    return value if type(value) is int else safe_value(value)


def _safe_message(record: logging.LogRecord) -> str:
    """Return the message with its arguments in their safe form."""
    message, arguments = record.msg, record.args
    if not isinstance(message, str):
        return safe_value(message)
    # Python does the same, so a message without arguments may contain a percent sign.
    if not arguments:
        return message
    try:
        if isinstance(arguments, Mapping):
            return message % _SafeArguments(arguments)
        return message % tuple(_safe_argument(argument) for argument in arguments)
    except Exception:
        # After any error here, Python's logging would print the original arguments.
        return f"{message} {ARGUMENTS_DO_NOT_FIT}"


def _describe_error(error: BaseException) -> Iterator[str]:
    """Yield the type of an error and of every related error, each with the steps to it.

    A loop is used instead of recursion, because the error can be a RecursionError.
    """
    waiting: list[RelatedError] = [("", error, 1)]
    seen: set[int] = set()
    while waiting:
        relation, current, depth = waiting.pop()
        # Errors can refer to each other in a circle.
        if id(current) in seen:
            continue
        seen.add(id(current))
        yield f"{INDENT * depth}{relation}{type(current).__name__}"
        for frame, line in traceback.walk_tb(current.__traceback__):
            # The folder is left out, because it can contain a person's Windows user name.
            file = PureWindowsPath(frame.f_code.co_filename).name
            yield f"{INDENT * (depth + 1)}{file}:{line} in {frame.f_code.co_qualname}"
        waiting.extend(_related_errors(current, depth))


def _related_errors(error: BaseException, depth: int) -> list[RelatedError]:
    """Return the errors that belong to this one. The last one is described first."""
    related: list[RelatedError] = []
    if error.__cause__ is not None:
        related.append(("caused by ", error.__cause__, depth))
    # `raise ... from None` marks the earlier error as not important.
    elif error.__context__ is not None and not error.__suppress_context__:
        related.append(("while handling ", error.__context__, depth))
    if isinstance(error, BaseExceptionGroup):
        members = reversed(error.exceptions)
        related.extend(("contains ", member, depth + 1) for member in members)
    return related
