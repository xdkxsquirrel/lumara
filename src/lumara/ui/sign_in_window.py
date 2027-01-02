"""The window in which somebody sets up Lumara, signs in, or chooses a new password."""

from __future__ import annotations

import time
import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from functools import partial
from tkinter import ttk
from uuid import UUID

from lumara.engine.input_errors import InputError
from lumara.engine.passwords import MIN_PASSWORD_LENGTH
from lumara.engine.records import StorageError
from lumara.engine.sign_in import (
    SignedInUser,
    SignInError,
    SignInPausedError,
    SignInService,
)
from lumara.ui.widgets.fields import FIELD_WIDTH, REPEATED, FieldPlan, Form, Values
from lumara.ui.worker import JobControl, JobHandlers, WorkerController

# Points grow with the scale of the screen.
_PAGE_SPACE = "18p"
_TEXT_SPACE = "12p"

_PASSWORD_RULE = f"Use at least {MIN_PASSWORD_LENGTH} characters, such as a few words in a row."


@dataclass(frozen=True)
class _Page:
    """What one page shows."""

    title: str
    text: str
    fields: tuple[FieldPlan, ...]
    button: str


_SET_UP = _Page(
    "Set up Lumara",
    "You are the first user, so you become the administrator. Nobody can show you a forgotten "
    f"password, so keep it in a safe place. {_PASSWORD_RULE}",
    (
        FieldPlan("full_name", "Full name"),
        FieldPlan("username", "Username"),
        FieldPlan("password", "Password", hidden=True),
        FieldPlan(REPEATED, "Password again", hidden=True),
    ),
    "Create account",
)
_SIGN_IN = _Page(
    "Sign in",
    "",
    (FieldPlan("username", "Username"), FieldPlan("password", "Password", hidden=True)),
    "Sign in",
)
_NEW_PASSWORD = _Page(
    "Choose a new password",
    "An administrator knows your password. Choose one that only you know. " + _PASSWORD_RULE,
    (
        FieldPlan("password", "New password", hidden=True),
        FieldPlan(REPEATED, "New password again", hidden=True),
    ),
    "Save password",
)

# Runs in the background with what was typed. It must not know the window, because a background
# thread could otherwise be the last one that uses it, and Tkinter allows only its own thread to
# delete a window.
_Action = Callable[[SignInService, Values], SignedInUser]
# A refusal is an answer too. Every other error means that the check itself has failed.
_Answer = SignedInUser | InputError | SignInError


class SignInWindow:
    """Fills a window with one page at a time, and closes it when somebody has signed in.

    Apply the theme first. The window opens with the page that fits.

    Args:
        root: The window to fill.
        service: Checks the passwords.
        worker: Runs the checks. It is closed together with the window.

    Raises:
        StorageError: If the users cannot be read. The window is not open then.

    Attributes:
        user: Who has signed in, or None as long as nobody has.
    """

    def __init__(self, root: tk.Tk, service: SignInService, worker: WorkerController) -> None:
        needs_setup = service.needs_setup()
        self.user: SignedInUser | None = None
        self._root = root
        self._service = service
        self._worker = worker
        self._is_closed = False
        root.withdraw()
        root.title("Lumara")
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self._frame = ttk.Frame(root, padding=_PAGE_SPACE)
        self._frame.pack()
        if needs_setup:
            self._open_page(_SET_UP, _create_administrator)
        else:
            self._open_page(_SIGN_IN, _sign_in)
        _place_window(root)
        root.deiconify()
        self._form.focus_first_empty()

    def close(self) -> None:
        """Close the window, also during a check. Nobody is signed in by that check then."""
        if self._is_closed:
            return
        self._is_closed = True
        # No password stays in a field for longer than it is needed.
        self._form.clear()
        # A check can need a moment to stop, and the window would not react any more.
        self._root.withdraw()
        try:
            self._worker.close()
        finally:
            self._root.destroy()

    def _open_page(self, page: _Page, action: _Action) -> None:
        """Replace everything in the window.

        Args:
            page: What to show.
            action: What the button does.
        """
        for part in self._frame.winfo_children():
            part.destroy()
        title = ttk.Label(self._frame, text=page.title, style="Title.TLabel")
        title.pack(anchor="w", pady=(0, _TEXT_SPACE))
        if page.text:
            text = ttk.Label(self._frame, text=page.text, wraplength=FIELD_WIDTH)
            text.pack(anchor="w", pady=(0, _TEXT_SPACE))
        self._page = page
        self._form = Form(self._frame, page.fields, page.button, partial(self._start, action))
        self._form.pack()

    def _show_page(self, page: _Page, action: _Action) -> None:
        """Go to another page of the open window."""
        self._form.clear()
        self._open_page(page, action)
        self._form.focus_first_empty()

    def _start(self, action: _Action, values: Values) -> None:
        """Check what was typed in the background, because this takes a noticeable time."""
        self._form.wait()
        work = partial(_ask, action, self._service, values)
        handlers = JobHandlers(partial(self._show_answer, values), self._show_failure)
        self._worker.submit_job("Sign-in", work, handlers)

    def _show_answer(self, values: Values, answer: _Answer) -> None:
        """Let the person in, or show why not."""
        if isinstance(answer, SignedInUser):
            self._let_in(answer, values)
            return
        self._form.go_on()
        if isinstance(answer, InputError):
            self._form.show_field_problem(answer)
            return
        if self._page is _SIGN_IN:
            self._form.fields["password"].clear()
            self._form.show_field_problem(InputError("password", str(answer)))
        else:
            # Somebody else has set up Lumara, or has changed this account in the meantime.
            self._show_page(_SIGN_IN, _sign_in)
            self._form.show_problem(str(answer))
        if isinstance(answer, SignInPausedError):
            self._form.pause()
            self._count_down(time.monotonic() + answer.remaining.total_seconds())

    def _let_in(self, user: SignedInUser, values: Values) -> None:
        """Close the window, or ask for a new password first."""
        if user.must_change_password:
            action = partial(_change_password, user.id, values["password"])
            self._show_page(_NEW_PASSWORD, action)
            return
        self.user = user
        self.close()

    def _show_failure(self, error: BaseException) -> None:
        """Show that the check could not be made. The user can try it again.

        Raises:
            BaseException: If this is a mistake in Lumara. The user then sees the usual message.
        """
        self._form.go_on()
        if not isinstance(error, StorageError):
            raise error
        self._form.show_problem(str(error))

    def _count_down(self, end: float) -> None:
        """Show how long the pause still lasts, and enable the button at its end.

        Args:
            end: When the next try is allowed, as `time.monotonic` counts.
        """
        remaining = end - time.monotonic()
        password = self._form.fields["password"]
        self._form.show_problem("")
        if remaining <= 0:
            self._form.go_on()
            return
        password.show_problem(str(SignInPausedError(timedelta(seconds=remaining))))
        # When the number of seconds in the message changes, and a millisecond later at the end.
        milliseconds = int(remaining % 1 * 1000) + 1
        self._root.after(milliseconds, self._count_down, end)


def _place_window(root: tk.Tk) -> None:
    """Put the window in the middle of the screen. Its size follows its content."""
    root.update_idletasks()
    left = (root.winfo_screenwidth() - root.winfo_reqwidth()) // 2
    top = (root.winfo_screenheight() - root.winfo_reqheight()) // 2
    # Never above the screen, where nobody could reach the title bar.
    root.geometry(f"+{max(0, left)}+{max(0, top)}")


def _ask(action: _Action, service: SignInService, values: Values, _control: JobControl) -> _Answer:
    """Return who has signed in, or why nobody has."""
    try:
        return action(service, values)
    except (InputError, SignInError) as error:
        # The traceback would keep the password in memory for as long as the error exists.
        return error.with_traceback(None)


def _create_administrator(service: SignInService, values: Values) -> SignedInUser:
    """Create the first user from the page for the first start."""
    return service.create_first_administrator(
        values["username"], values["full_name"], values["password"]
    )


def _sign_in(service: SignInService, values: Values) -> SignedInUser:
    """Check a username and a password."""
    return service.sign_in(values["username"], values["password"])


def _change_password(
    user_id: UUID, current: str, service: SignInService, values: Values
) -> SignedInUser:
    """Replace the temporary password, which is still needed to prove who wants this."""
    return service.change_own_password(user_id, current, values["password"])
