"""Checks the window for the sign-in with the real service and a real database."""

from __future__ import annotations

import logging
import threading
import tkinter as tk
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from datetime import timedelta
from functools import partial
from pathlib import Path
from tkinter import ttk
from typing import Any

import pytest

from fakes import FixedClock
from form_robot import FormRobot
from lumara.adapters.database.storage import SqlStorage
from lumara.engine.models.users import Role
from lumara.engine.passwords import PasswordHasher
from lumara.engine.records import StorageError
from lumara.engine.settings import Theme
from lumara.engine.sign_in import SignedInUser, SignInError, SignInService
from lumara.ui import sign_in_window
from lumara.ui.sign_in_window import SignInWindow
from lumara.ui.theme import ThemeManager
from lumara.ui.worker import JobHandlers, WorkerController
from storage_samples import open_lumara
from user_samples import LOW_COST, PASSWORD, SlowHasher, add_user, change_user, load_users
from window_pixels import find_same_colors, take_picture

WRONG, NEW = "wrong horse battery", "another good sentence"
NOT_RIGHT = "The username or the password is not right."
SET_UP, SIGN_IN, NEW_PASSWORD = "Set up Lumara", "Sign in", "Choose a new password"
# In pixels at 100% scale: 48 for the taskbar of Windows 11, and 32 for the title bar.
TASKBAR_AND_TITLE = 80


class Door(FormRobot):
    """The sign-in window of an office, and a robot that uses it.

    Attributes:
        storage: The database.
        clock: Measures the pause in the service.
        hasher: Lets a test do something during each check.
        service: Checks the passwords.
        themes: Changes the colors.
        errors: What went wrong in a click, a key press, or a timer.
    """

    def __init__(self, root: tk.Tk, storage: SqlStorage, clock: FixedClock) -> None:
        """Prepare everything, and open nothing yet."""
        super().__init__(root)
        self.storage, self.clock, self.hasher = storage, clock, SlowHasher()
        self.service = SignInService(storage, self.hasher, clock)
        self.worker = WorkerController(root)
        self.themes = ThemeManager(root, lambda *_: None)
        self.themes.apply(Theme.LIGHT)
        self.errors: list[BaseException] = []
        root.report_callback_exception = lambda _kind, error, _trace: self.errors.append(error)

    def open(self) -> SignInWindow:
        """Open the window."""
        self.window = SignInWindow(self.root, self.service, self.worker)
        self.take_focus()
        return self.window

    def finish(self) -> None:
        """Wait for the end of the check."""
        self.wait_until(lambda: self.is_closed() or not self.worker.jobs)
        if not self.is_closed():
            self.root.update()

    def send(self, *texts: str) -> None:
        """Fill the fields with the keyboard, press Enter, and wait for the answer."""
        self.fill(*texts)
        self.focused().event_generate("<Return>")
        self.finish()

    def is_closed(self) -> bool:
        """Return True if the window does not exist any more."""
        try:
            self.root.winfo_exists()
        except tk.TclError:
            return True
        return False

    def title(self) -> str:
        """Return the title of the page."""
        return self.labels()[0]


@pytest.fixture(name="storage")
def storage_fixture(tmp_path: Path) -> Iterator[SqlStorage]:
    """Yield a new database with Lumara's own tables."""
    with open_lumara(tmp_path / "lumara.db", FixedClock()) as storage:
        yield storage


@pytest.fixture(name="door")
def door_fixture(tk_root: tk.Tk, storage: SqlStorage) -> Iterator[Door]:
    """Return a door that is not open yet. Nothing may go wrong without the user hearing of it."""
    door = Door(tk_root, storage, FixedClock())
    yield door
    door.worker.close()
    assert door.errors == []


@pytest.fixture(name="jane")
def jane_fixture(storage: SqlStorage) -> SignedInUser:
    """Save an administrator, and return what the service says about them."""
    record = add_user(storage, "jane", full_name="Jane Example", role=Role.ADMINISTRATOR)
    return SignedInUser(record.id, "jane", "Jane Example", Role.ADMINISTRATOR, False)


# --- The three pages -----------------------------------------------------------------------


def test_first_start(door: Door) -> None:
    """Somebody sets up Lumara with the keyboard alone, and is signed in."""
    window = door.open()
    assert door.title() == SET_UP
    text = door.labels()[1]
    assert "become the administrator" in text
    assert "Nobody can show you a forgotten password" in text
    assert list(door.entries()) == ["Full name", "Username", "Password", "Password again"]
    assert door.focused_label() == "Full name"
    door.send("Jane Example", "Jane", PASSWORD, PASSWORD)
    assert door.is_closed()
    (record,) = load_users(door.storage)
    assert window.user == SignedInUser(record.id, "jane", "Jane Example", Role.ADMINISTRATOR, False)
    assert door.service.sign_in("jane", PASSWORD) == window.user


def test_sign_in(door: Door, jane: SignedInUser) -> None:
    """The username can be typed in any way."""
    window = door.open()
    assert door.labels() == [SIGN_IN, "Username", "Password"]
    assert door.focused_label() == "Username"
    assert window.user is None
    door.send("JANE", PASSWORD)
    assert door.is_closed()
    assert window.user == jane


def test_sign_in_with_the_mouse(door: Door, jane: SignedInUser) -> None:
    """The button does the same as Enter."""
    window = door.open()
    door.fill("jane", PASSWORD)
    door.click("Sign in")
    door.finish()
    assert window.user == jane


def test_temporary_password(door: Door, jane: SignedInUser) -> None:
    """Nobody gets in before they have chosen their own."""
    sam = add_user(door.storage, "sam", must_change_password=True)
    window = door.open()
    door.send("sam", PASSWORD)
    assert door.title() == NEW_PASSWORD
    assert list(door.entries()) == ["New password", "New password again"]
    assert door.focused_label() == "New password"
    assert window.user is None
    door.send(NEW, NEW)
    assert door.is_closed()
    assert window.user == SignedInUser(sam.id, "sam", "Sam Example", Role.STAFF, False)
    assert door.service.sign_in("sam", NEW) == window.user


def test_temporary_password_is_not_enough(door: Door, jane: SignedInUser) -> None:
    """Somebody who closes the window instead has to choose one the next time."""
    add_user(door.storage, "sam", must_change_password=True)
    before = load_users(door.storage)
    window = door.open()
    door.send("sam", PASSWORD)
    window.close()
    assert window.user is None
    assert load_users(door.storage) == before


@pytest.mark.parametrize("users", [0, 1])
def test_window(users: int, door: Door) -> None:
    """It is in the middle of the screen, as large as its content, and has the name of Lumara."""
    for _ in range(users):
        add_user(door.storage, "jane")
    door.open()
    root = door.root
    assert (root.title(), root.state()) == ("Lumara", "normal")
    assert root.resizable() == (False, False)
    assert (root.winfo_width(), root.winfo_height()) == (
        root.winfo_reqwidth(),
        root.winfo_reqheight(),
    )
    # The title bar and the edges belong to the window, but not to these numbers.
    space = 0.5 * root.winfo_fpixels("1i")
    assert abs(root.winfo_rootx() + root.winfo_width() / 2 - root.winfo_screenwidth() / 2) < space
    assert abs(root.winfo_rooty() + root.winfo_height() / 2 - root.winfo_screenheight() / 2) < space
    assert root.winfo_y() >= 0


# --- What can be wrong ---------------------------------------------------------------------


@pytest.mark.parametrize("name", ["jane", "nobody"])
def test_wrong_password(name: str, door: Door, jane: SignedInUser) -> None:
    """Only the password has to be typed again. An unknown username looks the same."""
    window = door.open()
    door.send(name, WRONG)
    assert door.problems() == {"Password": NOT_RIGHT}
    assert door.typed() == {"Username": name, "Password": ""}
    assert door.focused_label() == "Password"
    assert window.user is None
    door.send(PASSWORD)
    assert door.is_closed() is (name == "jane")


def test_account_that_is_turned_off(door: Door, jane: SignedInUser) -> None:
    """The person can ask somebody for help."""
    change_user(door.storage, jane.id, is_active=False)
    door.open()
    door.send("jane", PASSWORD)
    message = "This account is turned off. Ask an administrator."
    assert door.problems() == {"Password": message}


@dataclass
class PauseClock:
    """The time during a pause, which passes only when a test says so.

    Attributes:
        now: The seconds since any moment, as `time.monotonic` counts.
        waits: How long the window wanted to wait each time, in milliseconds.
    """

    now: float = 100.0
    waits: list[int] = field(default_factory=list)

    def monotonic(self) -> float:
        """Return the current time."""
        return self.now


@pytest.fixture(name="pause_clock")
def pause_clock_fixture(door: Door, monkeypatch: pytest.MonkeyPatch) -> PauseClock:
    """Give the window another clock, because a busy computer would make a real second longer."""
    clock, after = PauseClock(), door.root.after

    def watch(milliseconds: int, *call: Any) -> str:
        """Remember the wait if it belongs to the pause, and wait as usual."""
        if call and getattr(call[0], "__name__", "") == "_count_down":
            clock.waits.append(milliseconds)
        return after(milliseconds, *call)

    monkeypatch.setattr(door.root, "after", watch)
    monkeypatch.setattr(sign_in_window, "time", clock)
    return clock


def test_pause_after_too_many_wrong_passwords(
    door: Door, jane: SignedInUser, pause_clock: PauseClock
) -> None:
    """The button works again by itself. What was typed meanwhile is not lost."""
    window = door.open()
    door.fill("jane")
    door.press("<Tab>")
    for _ in range(5):
        door.send(WRONG)
        assert door.problems() == {"Password": NOT_RIGHT}
    door.clock.move_forward(timedelta(seconds=28.8))
    door.send(PASSWORD)
    (button,) = door.widgets(ttk.Button)
    assert button.instate(["disabled"])  # type: ignore[attr-defined]
    message = "Too many wrong passwords. Wait {}, and try again."
    assert door.problems() == {"Password": message.format("2 seconds")}
    # The text changes after 0.2 seconds, and a millisecond makes sure that they are over.
    assert pause_clock.waits[0] in (200, 201)
    assert door.focused_label() == "Password"
    door.type(PASSWORD)
    door.press("<Return>")
    assert door.worker.jobs == ()
    pause_clock.now += 0.9
    door.wait_until(lambda: door.problems() == {"Password": message.format("1 second")})
    pause_clock.now += 0.29
    waits = len(pause_clock.waits)
    door.wait_until(lambda: len(pause_clock.waits) > waits + 1)
    assert button.instate(["disabled"])  # type: ignore[attr-defined]
    pause_clock.now += 0.02
    door.wait_until(lambda: door.problems() == {})
    assert button.instate(["!disabled"])  # type: ignore[attr-defined]
    assert door.typed() == {"Username": "jane", "Password": PASSWORD}
    assert door.focused_label() == "Password"
    door.clock.move_forward(timedelta(seconds=1.2))
    door.send()
    assert window.user == jane


@pytest.mark.parametrize(
    ("texts", "label", "start"),
    [
        (["\t", "jane", PASSWORD, PASSWORD], "Full name", "Enter a full name"),
        (["Jane Example", "two words", PASSWORD, PASSWORD], "Username", "A username can have"),
        (["Jane Example", "jane", "short", "short"], "Password", "Use at least 12 characters"),
        (["Jane Example", "jane", PASSWORD, WRONG], "Password again", "The two passwords are not"),
    ],
)
def test_bad_field_at_the_first_start(texts: list[str], label: str, start: str, door: Door) -> None:
    """The problem is below its field, and everything else stays."""
    window = door.open()
    door.send(*texts)
    ((found, problem),) = door.problems().items()
    assert (found, problem[: len(start)]) == (label, start)
    assert door.focused_label() == label
    assert list(door.typed().values()) == texts
    assert (window.user, load_users(door.storage)) == (None, [])


@pytest.mark.parametrize("new", ["short", PASSWORD])
def test_bad_new_password(new: str, door: Door, jane: SignedInUser) -> None:
    """The temporary one cannot be kept."""
    change_user(door.storage, jane.id, must_change_password=True)
    door.open()
    door.send("jane", PASSWORD)
    door.send(new, new)
    assert door.title() == NEW_PASSWORD
    assert list(door.problems()) == ["New password"]
    door.send(NEW, NEW)
    assert door.window.user is not None


@pytest.mark.parametrize("page", [SET_UP, NEW_PASSWORD])
def test_different_passwords_are_not_checked(page: str, door: Door) -> None:
    """This needs no answer from the background."""
    if page == NEW_PASSWORD:
        add_user(door.storage, "jane", must_change_password=True)
    door.open()
    if page == NEW_PASSWORD:
        door.send("jane", PASSWORD)
        door.fill(NEW, WRONG)
    else:
        door.fill("Jane Example", "jane", PASSWORD, WRONG)
    door.press("<Return>")
    assert door.worker.jobs == ()
    assert list(door.problems().values()) == ["The two passwords are not the same."]


def test_another_window_was_faster(door: Door) -> None:
    """Two people have opened Lumara for the first time."""
    window = door.open()
    add_user(door.storage, "kim", role=Role.ADMINISTRATOR)
    door.send("Jane Example", "jane", PASSWORD, PASSWORD)
    assert door.title() == SIGN_IN
    message = "Lumara was already set up in another window. Sign in instead."
    assert door.problems() == {"": message}
    assert door.typed() == {"Username": "", "Password": ""}
    assert door.focused_label() == "Username"
    assert (window.user, len(load_users(door.storage))) == (None, 1)
    door.send("kim", PASSWORD)
    assert window.user is not None


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"is_active": False}, "This account is turned off. Ask an administrator."),
        ({"password_hash": PasswordHasher(LOW_COST).hash(WRONG)}, "The password is not right."),
    ],
)
def test_account_changes_before_the_new_password(
    changes: dict[str, object], message: str, door: Door, jane: SignedInUser
) -> None:
    """The temporary password has become worthless, so the person has to start again."""
    change_user(door.storage, jane.id, must_change_password=True)
    window = door.open()
    door.send("jane", PASSWORD)
    change_user(door.storage, jane.id, **changes)
    door.send(NEW, NEW)
    assert door.title() == SIGN_IN
    assert door.problems() == {"": message}
    assert door.focused_label() == "Username"
    assert window.user is None


def refuse(*_: object) -> None:
    """Stand in for a database that cannot be used."""
    raise StorageError("The database is busy.")


def test_database_that_cannot_be_used(
    door: Door, jane: SignedInUser, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The person can try it again without typing anything."""
    window = door.open()
    with monkeypatch.context() as broken:
        broken.setattr(SignInService, "sign_in", refuse)
        door.send("jane", PASSWORD)
    assert door.title() == SIGN_IN
    assert door.problems() == {"": "The database is busy."}
    assert door.typed() == {"Username": "jane", "Password": PASSWORD}
    assert door.focused_label() == "Password"
    door.send()
    assert window.user == jane


def test_database_that_cannot_be_used_at_the_start(
    door: Door, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nobody could know which page to show. The caller tells the user."""
    monkeypatch.setattr(SignInService, "needs_setup", refuse)
    with pytest.raises(StorageError, match="busy"):
        door.open()
    assert door.root.state() == "withdrawn"
    assert door.root.winfo_children() == []


def test_mistake_in_lumara(door: Door, jane: SignedInUser, monkeypatch: pytest.MonkeyPatch) -> None:
    """The user gets the usual message, and the window can still be used."""
    window = door.open()
    with monkeypatch.context() as broken:
        broken.setattr(SignInService, "sign_in", lambda *_: 1 / 0)
        door.send("jane", PASSWORD)
    assert [type(error) for error in door.errors] == [ZeroDivisionError]
    door.errors.clear()
    door.send()
    assert window.user == jane


# --- During a check ------------------------------------------------------------------------


def test_window_works_during_a_check(door: Door, jane: SignedInUser) -> None:
    """The check runs on another thread. A second Enter changes nothing."""
    started, go_on = threading.Event(), threading.Event()
    threads: list[int] = []

    def wait_for_test() -> None:
        """Hold the check until the test has looked at the window."""
        threads.append(threading.get_ident())
        started.set()
        go_on.wait(5)

    door.hasher.meanwhile = wait_for_test
    window = door.open()
    door.fill("jane", PASSWORD)
    door.press("<Return>")
    door.wait_until(started.is_set)
    parts = [*door.entries().values(), *door.widgets(ttk.Button, ttk.Checkbutton)]
    assert all(part.instate(["disabled"]) for part in parts)  # type: ignore[attr-defined]
    door.press("<Return>")
    assert len(door.worker.jobs) == 1
    assert (door.is_closed(), window.user) == (False, None)
    go_on.set()
    door.finish()
    assert window.user == jane
    assert threads == [threads[0]]
    assert threads[0] != threading.get_ident()


def test_close_during_a_check(
    door: Door, jane: SignedInUser, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The window disappears at once. The check ends later, and lets nobody in."""
    started, go_on = threading.Event(), threading.Event()
    seen: list[tuple[str, set[str]]] = []
    close = WorkerController.close

    def close_slowly(worker: WorkerController) -> None:
        """Look at the window before the wait for the check, and let the check finish."""
        typed = {entry.get() for entry in entries}
        seen.append((door.root.state(), typed))
        go_on.set()
        close(worker)

    door.hasher.meanwhile = lambda: (started.set(), go_on.wait(5))
    window = door.open()
    entries = list(door.entries().values())
    door.fill("jane", PASSWORD)
    door.press("<Return>")
    door.wait_until(started.is_set)
    with monkeypatch.context() as watched:
        watched.setattr(WorkerController, "close", close_slowly)
        # The X at the top of the window.
        door.root.tk.call(door.root.protocol("WM_DELETE_WINDOW"))
        window.close()
    assert seen == [("withdrawn", {""})]
    assert door.is_closed()
    assert window.user is None


def test_window_closes_even_if_the_check_cannot(
    door: Door, jane: SignedInUser, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An error at this point must not leave an invisible window behind."""
    window = door.open()
    with monkeypatch.context() as broken:
        broken.setattr(WorkerController, "close", lambda _: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            window.close()
    assert door.is_closed()


@dataclass
class Jobs:
    """What the window has given to the background, and what came back.

    Attributes:
        works: The function of each job.
        answers: The result of each job.
    """

    works: list[object] = field(default_factory=list)
    answers: list[object] = field(default_factory=list)


@pytest.fixture(name="jobs")
def jobs_fixture(monkeypatch: pytest.MonkeyPatch) -> Jobs:
    """Watch every job. They run as usual."""
    jobs, submit = Jobs(), WorkerController.submit_job

    def watch(
        worker: WorkerController, label: str, work: Callable[..., object], handlers: JobHandlers
    ) -> object:
        """Remember the work and its answer."""

        def on_done(answer: object) -> None:
            """Remember the answer, and hand it on."""
            jobs.answers.append(answer)
            handlers.on_done(answer)

        jobs.works.append(work)
        return submit(worker, label, work, replace(handlers, on_done=on_done))

    monkeypatch.setattr(WorkerController, "submit_job", watch)
    return jobs


def parts_of(work: object) -> Iterator[object]:
    """Yield everything that a background job can reach through its function."""
    yield work
    if isinstance(work, partial):
        for part in (work.func, *work.args, *work.keywords.values()):
            yield from parts_of(part)
    for cell in getattr(work, "__closure__", None) or ():
        yield from parts_of(cell.cell_contents)
    if hasattr(work, "__self__"):
        yield work.__self__


@pytest.mark.parametrize("page", [SET_UP, SIGN_IN, NEW_PASSWORD])
def test_check_does_not_know_the_window(page: str, door: Door, jobs: Jobs) -> None:
    """A background thread that is the last one to use a window can end the whole program."""
    if page != SET_UP:
        add_user(door.storage, "jane", must_change_password=page == NEW_PASSWORD)
    door.open()
    if page == SET_UP:
        door.send("Jane Example", "jane", PASSWORD, PASSWORD)
    else:
        door.send("jane", PASSWORD)
    if page == NEW_PASSWORD:
        door.send(NEW, NEW)
    kinds = {type(part) for work in jobs.works for part in parts_of(work)}
    assert SignInService in kinds
    assert not any(issubclass(kind, tk.Misc | SignInWindow) for kind in kinds)


# --- Secrets -------------------------------------------------------------------------------


def hidden(door: Door) -> list[str]:
    """Return the fields that show dots."""
    return [name for name, entry in door.entries().items() if entry.cget("show")]


def test_passwords_are_hidden_on_every_page(door: Door) -> None:
    """Each page starts with the box turned off, also after it was on."""
    door.open()
    assert hidden(door) == ["Password", "Password again"]
    door.click("Show password")
    assert hidden(door) == []
    add_user(door.storage, "kim", must_change_password=True)
    door.move_to("Full name")
    door.send("Jane Example", "jane", PASSWORD, PASSWORD)
    assert (door.title(), hidden(door)) == (SIGN_IN, ["Password"])
    door.click("Show password")
    door.move_to("Username")
    door.send("kim", PASSWORD)
    assert (door.title(), hidden(door)) == (NEW_PASSWORD, ["New password", "New password again"])


def test_log_has_no_password_and_no_failed_job(
    door: Door, jane: SignedInUser, caplog: pytest.LogCaptureFixture
) -> None:
    """A wrong password is no mistake in Lumara, so support must not read about one."""
    caplog.set_level(logging.DEBUG)
    change_user(door.storage, jane.id, must_change_password=True)
    door.open()
    # Somebody starts in the wrong field.
    door.send(PASSWORD, WRONG)
    door.send(WRONG)
    door.move_to("Username")
    door.send("jane", PASSWORD)
    door.send("short", "short")
    door.send(NEW, NEW)
    assert door.is_closed()
    levels = [record.levelname for record in caplog.records]
    assert levels == ["WARNING", "WARNING", "INFO", "INFO"]
    shown = "".join(caplog.handler.format(record) for record in caplog.records)
    assert not [secret for secret in (PASSWORD, WRONG, NEW, "jane", "Traceback") if secret in shown]


def test_answer_does_not_keep_the_password(door: Door, jane: SignedInUser, jobs: Jobs) -> None:
    """The traceback of an error would hold everything that the service was called with."""
    door.open()
    door.send("jane", WRONG)
    (answer,) = jobs.answers
    assert isinstance(answer, SignInError)
    assert answer.__traceback__ is None


# --- Themes and sizes ----------------------------------------------------------------------


def open_page(door: Door, page: str) -> None:
    """Open the window with a page and a problem on it."""
    if page != SET_UP:
        add_user(door.storage, "jane", must_change_password=True)
    door.open()
    if page == NEW_PASSWORD:
        door.send("jane", PASSWORD)
        door.send("short", "short")
    elif page == SIGN_IN:
        door.send("jane", WRONG)
    else:
        door.send("Jane Example", "two words", PASSWORD, PASSWORD)
    assert (door.title(), len(door.problems())) == (page, 1)


@pytest.mark.parametrize("scale", [1.0, 1.5])
@pytest.mark.parametrize("page", [SET_UP, SIGN_IN, NEW_PASSWORD])
def test_everything_can_be_read(
    page: str, scale: float, door: Door, set_scale: Callable[[float], None]
) -> None:
    """Nothing is cut off, and nothing is outside the window."""
    set_scale(scale)
    door.themes.apply(Theme.LIGHT)
    open_page(door, page)
    right, bottom = door.root.winfo_width(), door.root.winfo_height()
    for widget in door.widgets(ttk.Label, ttk.Entry, ttk.Button, ttk.Checkbutton):
        width, height = widget.winfo_width(), widget.winfo_height()
        assert width >= widget.winfo_reqwidth(), widget
        assert height >= widget.winfo_reqheight(), widget
        left = widget.winfo_rootx() - door.root.winfo_rootx()
        top = widget.winfo_rooty() - door.root.winfo_rooty()
        assert left >= 0, widget
        assert top >= 0, widget
        assert left + width <= right, widget
        assert top + height <= bottom, widget


# What Windows chooses for these screens, and 125% on the small one for somebody who sees less well.
@pytest.mark.parametrize(("screen", "scale"), [(768, 1.0), (768, 1.25), (1080, 1.5)])
def test_largest_page_fits_on_a_laptop(
    screen: int, scale: float, door: Door, set_scale: Callable[[float], None]
) -> None:
    """The button must not be behind the taskbar."""
    set_scale(scale)
    door.themes.apply(Theme.LIGHT)
    door.open()
    assert door.title() == SET_UP
    assert door.root.winfo_reqheight() <= screen - TASKBAR_AND_TITLE * scale


@pytest.mark.parametrize("page", [SET_UP, SIGN_IN, NEW_PASSWORD])
def test_every_color_belongs_to_the_theme(page: str, door: Door) -> None:
    """A color that stays the same in both themes comes from Tk, and not from Lumara."""
    open_page(door, page)
    pictures = []
    for theme in Theme:
        door.themes.apply(theme)
        # The cursor blinks, and would be in only one of the pictures.
        door.root.update()
        pictures.append(take_picture(door.root))
    assert find_same_colors(door.root, *pictures) == {}
