"""Checks that no customer data reaches a log line, wherever a program puts it."""

from __future__ import annotations

import io
import logging
import re
from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import IntEnum, StrEnum
from pathlib import Path
from uuid import UUID

import pytest

from lumara.adapters.runtime.log_format import SafeFormatter, safe_value
from lumara.adapters.runtime.paths import DataMode

NAME, PHONE, EMAIL = "Jane Example", "555-0100", "jane@example.com"
PRIVATE = f"{NAME}, {PHONE}, {EMAIL}"
RECORD_ID = "0f8fad5b-d9cb-469f-a165-70867728950e"

LogCall = Callable[[logging.Logger], None]


class Priority(IntEnum):
    """An enum whose members are also numbers."""

    HIGH = 3


class TextEnum(StrEnum):
    """An enum whose members are also text."""

    MEMBER = PRIVATE


class NumberWithText(int):
    """A number that prints something else."""

    def __str__(self) -> str:
        """Return private text."""
        return PRIVATE


class LyingObject:
    """An object that claims to be text, as some proxy objects do."""

    @property
    def __class__(self) -> type:
        return str


def write_log(log: LogCall, *earlier: logging.Formatter) -> str:
    """Return what the safe formatter writes, after other formatters handled the same record."""
    # This logger is not registered with Python, so tests cannot affect each other.
    logger = logging.Logger("lumara.test")
    output = io.StringIO()
    for formatter, stream in [*((item, io.StringIO()) for item in earlier), (None, output)]:
        handler = logging.StreamHandler(stream)
        handler.setFormatter(formatter or SafeFormatter())
        logger.addHandler(handler)
    log(logger)
    return output.getvalue()


def message_of(log: LogCall) -> str:
    """Return the first line without the time, level, and logger."""
    return write_log(log).splitlines()[0].split(" ", 3)[3]


def assert_no_private_data(text: str) -> None:
    """Fail when any part of the made-up customer's details, or a folder, is in the text."""
    for private in (*NAME.split(), PHONE, EMAIL, str(Path(__file__).parent), "\\"):
        assert private not in text


# --- Values ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "shown"),
    [
        (DataMode.PORTABLE, "DataMode.PORTABLE"),
        (Priority.HIGH, "Priority.HIGH"),
        (TextEnum.MEMBER, "TextEnum.MEMBER"),
        (42, "42"),
        (-1, "-1"),
        (True, "True"),
        (None, "None"),
        (UUID(RECORD_ID), RECORD_ID),
        (RECORD_ID, RECORD_ID),
        (RECORD_ID.upper(), RECORD_ID.upper()),
        (ValueError, "ValueError"),
        (DataMode, "DataMode"),
        (ValueError(PRIVATE), "ValueError"),
        (KeyboardInterrupt(PRIVATE), "KeyboardInterrupt"),
        (PRIVATE, "<hidden str>"),
        ("", "<hidden str>"),
        ("42", "<hidden str>"),
        (f"{RECORD_ID} {NAME}", "<hidden str>"),
        (f"{NAME} {RECORD_ID}", "<hidden str>"),
        (f"{RECORD_ID}\n", "<hidden str>"),
        (RECORD_ID.replace("-", ""), "<hidden str>"),
        (PRIVATE.encode(), "<hidden bytes>"),
        (1.5, "<hidden float>"),
        (Decimal("1.5"), "<hidden Decimal>"),
        (date(1980, 1, 2), "<hidden date>"),
        (Path(PRIVATE), f"<hidden {type(Path()).__name__}>"),
        ([42], "<hidden list>"),
        ({NAME: 42}, "<hidden dict>"),
        (NumberWithText(42), "<hidden NumberWithText>"),
    ],
    ids=lambda value: re.sub(r"\W+", "-", repr(value))[:30],
)
def test_safe_value(value: object, shown: str) -> None:
    """IDs, whole numbers, and names from the code are shown, and everything else is hidden."""
    assert safe_value(value) == shown


# --- Messages ----------------------------------------------------------------------------


def test_complete_line() -> None:
    """The time is in UTC with milliseconds, and is cut off instead of rounded up."""
    record = logging.LogRecord("lumara.app", logging.INFO, "app.py", 1, "Started", (), None)
    record.created = datetime(2026, 12, 31, 23, 59, 59, 999_900, UTC).timestamp()
    assert SafeFormatter().format(record) == "2026-12-31T23:59:59.999Z INFO lumara.app Started"


@pytest.mark.parametrize(
    ("log", "message"),
    [
        (
            lambda log: log.info("Saved %s as %s", RECORD_ID, NAME),
            f"Saved {RECORD_ID} as <hidden str>",
        ),
        (
            lambda log: log.info("%d of %05d in %s", 1, 2, DataMode.SOURCE),
            "1 of 00002 in DataMode.SOURCE",
        ),
        (lambda log: log.info("%(n)d for %(who)s", {"n": 3, "who": NAME}), "3 for <hidden str>"),
        (lambda log: log.info("Row %s", {NAME: PHONE}), "Row <hidden dict>"),
        (lambda log: log.info("Row %r", {NAME: PHONE}), "Row <hidden dict>"),
        (lambda log: log.info("100% done"), "100% done"),
        (lambda log: log.info(ValueError(PRIVATE)), "ValueError"),
        (lambda log: log.info("Extra", extra={"customer": PRIVATE}), "Extra"),
    ],
    ids=["text", "numbers", "named", "mapping", "mapping-repr", "percent", "object", "extra"],
)
def test_message_shows_only_safe_arguments(log: LogCall, message: str) -> None:
    """Every way to pass values to a message gives their safe form."""
    assert message_of(log) == message


@pytest.mark.parametrize(
    ("message", "arguments"),
    [
        ("Saved %s and %s", (NAME,)),
        ("Saved %s", (NAME, PHONE)),
        ("Saved", (NAME,)),
        ("Saved %d", (NAME,)),
        ("Saved %(who)s", ({PHONE: NAME},)),
        ("Saved %", (NAME,)),
        ("Saved %y", (NAME,)),
        # Python refuses to write a number with this many digits.
        ("Saved %s", (10**5000,)),
        ("Saved %s", (LyingObject(),)),
    ],
    ids=["few", "many", "none", "type", "key", "cut-off", "unknown", "huge", "lying"],
)
def test_arguments_that_do_not_fit(message: str, arguments: tuple[object, ...]) -> None:
    """A programming mistake gives a readable line, and never an error or the raw values."""
    line = message_of(lambda log: log.info(message, *arguments))
    assert line == f"{message} <arguments do not fit>"


# --- Errors ------------------------------------------------------------------------------


def fail_with_cause() -> None:
    """Raise an error with private text, a note, and a cause."""
    try:
        int(PRIVATE)
    except ValueError as error:
        problem = RuntimeError(PRIVATE)
        problem.add_note(PRIVATE)
        raise problem from error


def fail_while_handling() -> None:
    """Raise an error while another one is being handled."""
    try:
        int(PRIVATE)
    except ValueError:
        raise KeyError(PRIVATE)  # noqa: B904


def fail_without_context() -> None:
    """Raise an error that hides the one before it."""
    try:
        int(PRIVATE)
    except ValueError:
        raise KeyError(PRIVATE) from None


def fail_with_group() -> None:
    """Raise a group that holds another group."""
    inner = ExceptionGroup(PRIVATE, [OSError(PRIVATE)])
    raise ExceptionGroup(PRIVATE, [ValueError(PRIVATE), inner]) from KeyError(PRIVATE)


FAILURES: dict[str, tuple[Callable[[], None], list[str]]] = {
    "cause": (fail_with_cause, ["  RuntimeError", "  caused by ValueError"]),
    "context": (fail_while_handling, ["  KeyError", "  while handling ValueError"]),
    "no-context": (fail_without_context, ["  KeyError"]),
    "group": (
        fail_with_group,
        [
            "  ExceptionGroup",
            "    contains ValueError",
            "    contains ExceptionGroup",
            "      contains OSError",
            "  caused by KeyError",
        ],
    ),
}


def log_failure(fail: Callable[[], None]) -> LogCall:
    """Return a call that logs the error of a function."""

    def log(logger: logging.Logger) -> None:
        """Run the function and log its error."""
        try:
            fail()
        except Exception:
            logger.exception("Import of %s failed", NAME)

    return log


@pytest.mark.parametrize("earlier", [[], [logging.Formatter()]], ids=["first", "after-standard"])
@pytest.mark.parametrize(("fail", "types"), FAILURES.values(), ids=FAILURES.keys())
def test_error_shows_types_and_steps_only(
    fail: Callable[[], None], types: list[str], earlier: list[logging.Formatter]
) -> None:
    """The text of every related error is left out, even when another handler stored it."""
    text = write_log(log_failure(fail), *earlier)
    assert_no_private_data(text)
    first, *details = text.splitlines()
    assert first.endswith("ERROR lumara.test Import of <hidden str> failed")
    step = re.compile(r" +test_log_format\.py:\d+ in [\w.<>]+")
    steps = [line for line in details if step.fullmatch(line)]
    assert [line for line in details if line not in steps] == types
    assert any(line.endswith(f" in {fail.__name__}") for line in steps)


def test_standard_formatter_would_show_private_data() -> None:
    """The errors above do hold private text, so the tests cannot pass by accident."""
    for fail, _ in FAILURES.values():
        logger, output = logging.Logger("lumara.test"), io.StringIO()
        logger.addHandler(logging.StreamHandler(output))
        log_failure(fail)(logger)
        assert all(private in output.getvalue() for private in (NAME, PHONE, EMAIL))


def test_step_names_the_line_and_the_method() -> None:
    """The line number points at the code that failed."""
    text = write_log(log_failure(fail_without_context))
    line = fail_without_context.__code__.co_firstlineno + 5
    assert f"    test_log_format.py:{line} in fail_without_context" in text.splitlines()


def test_stack_information_is_left_out() -> None:
    """Python writes full paths and source lines there."""
    text = write_log(lambda log: log.info("Here", stack_info=True))
    assert text.endswith(" Here\n")
    assert text.count("\n") == 1


def test_error_outside_an_except_block() -> None:
    """Python then records an error that is None."""
    assert message_of(lambda log: log.exception("Nothing failed")) == "Nothing failed"


def test_errors_in_a_circle_end() -> None:
    """Each error is described once."""
    first, second = ValueError(PRIVATE), KeyError(PRIVATE)
    first.__context__, second.__context__ = second, first
    text = write_log(lambda log: log.error("Failed", exc_info=first))
    assert text.splitlines()[1:] == ["  ValueError", "  while handling KeyError"]


def test_long_chain_of_errors() -> None:
    """A chain far past Python's recursion limit does not raise another error."""
    error = ValueError(PRIVATE)
    for _ in range(5000):
        following = ValueError(PRIVATE)
        following.__cause__ = error
        error = following
    text = write_log(lambda log: log.error("Failed", exc_info=error))
    assert text.count("ValueError") == 5001


def test_record_is_not_changed() -> None:
    """A later handler gets the record as it was."""
    try:
        fail_with_cause()
    except RuntimeError as error:
        details = (type(error), error, error.__traceback__)
    record = logging.LogRecord("lumara.app", logging.ERROR, "app.py", 1, "A %s", (NAME,), details)
    before = dict(vars(record))
    SafeFormatter().format(record)
    assert vars(record) == before
