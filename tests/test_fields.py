"""Checks the fields and the form in a real window."""

from __future__ import annotations

import ctypes
import tkinter as tk
from collections.abc import Iterator, Sequence
from ctypes import wintypes
from tkinter import ttk

import pytest

from form_robot import FormRobot
from lumara.engine.input_errors import InputError
from lumara.engine.settings import Theme
from lumara.ui.theme import ThemeManager
from lumara.ui.widgets.fields import REPEATED, FieldPlan, Form, TextField, Values

PLANS = (
    FieldPlan("username", "Username"),
    FieldPlan("password", "Password", hidden=True),
    FieldPlan(REPEATED, "Password again", hidden=True),
)
SECRET = "correct horse battery"
DOT = "•"
LONG = "This problem needs several lines, because somebody has explained it in great detail. " * 2


@pytest.fixture(name="robot")
def robot_fixture(tk_root: tk.Tk) -> Iterator[FormRobot]:
    """Return a robot for an open window. An error in a click or a key press fails the test."""
    errors: list[BaseException] = []
    tk_root.report_callback_exception = lambda _kind, error, _trace: errors.append(error)
    ThemeManager(tk_root, lambda *_: None).apply(Theme.LIGHT)
    tk_root.deiconify()
    yield FormRobot(tk_root)
    assert errors == []


class Sent(Form):
    """A form that remembers what it has sent.

    Attributes:
        sent: The values of each time.
    """

    def __init__(self, robot: FormRobot, plans: Sequence[FieldPlan] = PLANS) -> None:
        """Open the form, and start in its first field."""
        self.sent: list[Values] = []
        super().__init__(robot.root, plans, "Send", self.sent.append)
        self.pack()
        self.focus_first_empty()
        robot.take_focus()


def open_field(robot: FormRobot, *, hidden: bool = False) -> TextField:
    """Show one field that has the keyboard focus."""
    field = TextField(robot.root, "Name", hidden)
    field.pack()
    field.focus()
    robot.take_focus()
    return field


# --- One field -----------------------------------------------------------------------------


@pytest.mark.parametrize("hidden", [False, True])
def test_text_is_returned_as_typed(hidden: bool, robot: FormRobot) -> None:
    """A space at the end can belong to a password."""
    field = open_field(robot, hidden=hidden)
    robot.type(" Zoë 客户 ")
    assert field.text == " Zoë 客户 "
    assert robot.labels() == ["Name"]


def test_hidden_field_shows_only_dots(robot: FormRobot) -> None:
    """The text can be seen for as long as the user wants it."""
    field = open_field(robot, hidden=True)
    robot.type(SECRET)
    (entry,) = robot.entries().values()
    assert str(entry.cget("show")) == DOT
    field.reveal(True)
    assert str(entry.cget("show")) == ""
    field.reveal(False)
    assert str(entry.cget("show")) == DOT


def test_password_cannot_be_copied_from_a_hidden_field(robot: FormRobot) -> None:
    """Somebody at the computer could otherwise paste it into another program."""
    field = open_field(robot, hidden=True)
    robot.type(SECRET)
    robot.root.clipboard_clear()
    field.focus()
    robot.press("<<Copy>>")
    assert robot.root.clipboard_get() == DOT * len(SECRET)


def test_normal_field_always_shows_its_text(robot: FormRobot) -> None:
    """The box for passwords changes only passwords."""
    field = open_field(robot)
    (entry,) = robot.entries().values()
    for visible in (False, True, False):
        field.reveal(visible)
        assert str(entry.cget("show")) == ""


def test_focus_selects_the_text(robot: FormRobot) -> None:
    """Somebody who starts to type replaces a wrong text."""
    field = open_field(robot)
    robot.type("wrong")
    field.focus()
    robot.type("right")
    assert field.text == "right"


@pytest.mark.parametrize("enabled", [True, False])
def test_field_can_always_be_emptied(enabled: bool, robot: FormRobot) -> None:
    """A password must not stay in a field that is disabled during a check."""
    field = open_field(robot, hidden=True)
    robot.type(SECRET)
    field.enable(enabled)
    field.clear()
    assert field.text == ""
    robot.type("more")
    assert field.text == ("more" if enabled else "")


def test_problem_of_a_field(robot: FormRobot) -> None:
    """A short one moves nothing, and a long one makes nothing wider."""
    field = open_field(robot)
    size = field.winfo_reqwidth(), field.winfo_reqheight()
    field.show_problem("This is wrong.")
    robot.root.update()
    assert robot.problems() == {"Name": "This is wrong."}
    assert (field.winfo_reqwidth(), field.winfo_reqheight()) == size
    field.show_problem(LONG)
    robot.root.update()
    assert field.winfo_reqwidth() == size[0]
    assert field.winfo_reqheight() > size[1]
    field.show_problem("")
    robot.root.update()
    assert robot.problems() == {}


# --- The form ------------------------------------------------------------------------------


def test_tab_goes_from_top_to_bottom(robot: FormRobot) -> None:
    """The first field has the focus, and the button comes last."""
    form = Sent(robot)
    order = [robot.focused_label()]
    for _ in range(4):
        robot.press("<Tab>")
        order.append(robot.focused_label())
    assert order == ["Username", "Password", "Password again", "Show password", "Send"]
    assert form.sent == []


@pytest.mark.parametrize("tabs", range(5))
def test_enter_sends_from_everywhere(tabs: int, robot: FormRobot) -> None:
    """It does the same as the button."""
    form = Sent(robot)
    robot.fill("jane", SECRET, SECRET)
    form.fields["username"].focus()
    robot.press(*["<Tab>"] * tabs, "<Return>")
    assert form.sent == [{"username": "jane", "password": SECRET, REPEATED: SECRET}]


@pytest.mark.parametrize("is_number_pad", [False, True])
def test_both_enter_keys_of_windows(is_number_pad: bool, robot: FormRobot) -> None:
    """`event_generate` cannot press the one of the number pad, so this sends what Windows sends."""
    form = Sent(robot)
    robot.fill("jane", SECRET, SECRET)
    # WM_KEYDOWN with VK_RETURN. Bit 24 tells the two keys apart, and 0x1C is their place.
    details = 1 | 0x1C << 16 | is_number_pad << 24
    window = wintypes.HWND(robot.root.winfo_id())
    ctypes.WinDLL("user32").SendMessageW(window, 0x0100, 0x0D, details)
    robot.root.update()
    assert len(form.sent) == 1


def test_button_sends(robot: FormRobot) -> None:
    """The mouse works too."""
    form = Sent(robot)
    robot.fill("jane", SECRET, SECRET)
    robot.click("Send")
    assert len(form.sent) == 1


@pytest.mark.parametrize("missing", range(3))
def test_empty_field(missing: int, robot: FormRobot) -> None:
    """It is shown at once, and nothing is checked."""
    texts = ["jane", SECRET, SECRET]
    texts[missing] = ""
    form = Sent(robot)
    robot.fill(*texts)
    robot.press("<Return>")
    label = PLANS[missing].label
    assert robot.problems() == {label: "This field is empty."}
    assert robot.focused_label() == label
    assert form.sent == []


def test_different_passwords(robot: FormRobot) -> None:
    """Somebody who mistypes a new password could never sign in again."""
    form = Sent(robot)
    robot.fill("jane", SECRET, SECRET.upper())
    robot.press("<Return>")
    assert robot.problems() == {"Password again": "The two passwords are not the same."}
    assert robot.focused_label() == "Password again"
    assert form.sent == []
    robot.type(SECRET)
    robot.press("<Return>")
    assert robot.problems() == {}
    assert len(form.sent) == 1


@pytest.mark.parametrize("position", range(3))
def test_problem_of_the_engine(position: int, robot: FormRobot) -> None:
    """Only the newest one is shown, below the field that it is about."""
    form = Sent(robot)
    form.show_problem("An earlier problem")
    form.show_field_problem(InputError("username", "Another earlier problem"))
    form.show_field_problem(InputError(PLANS[position].key, "This is wrong."))
    robot.root.update()
    label = PLANS[position].label
    assert robot.problems() == {label: "This is wrong."}
    assert robot.focused_label() == label


def test_problem_without_a_field(robot: FormRobot) -> None:
    """A form that does not know a field must not hide its problem. It needs no space before."""
    form = Sent(robot)
    height = form.winfo_reqheight()
    form.show_field_problem(InputError("role", "You cannot change your own role."))
    robot.root.update()
    assert robot.problems() == {"": "You cannot change your own role."}
    assert form.winfo_reqheight() > height
    form.show_problem("")
    robot.root.update()
    assert robot.problems() == {}
    assert form.winfo_reqheight() == height


def states(robot: FormRobot) -> dict[str, bool]:
    """Return which fields, boxes, and buttons can be used."""
    others = robot.widgets(ttk.Checkbutton, ttk.Button)
    parts = robot.entries() | {str(other.cget("text")): other for other in others}
    return {name: part.instate(["!disabled"]) for name, part in parts.items()}  # type: ignore[attr-defined]


def test_nothing_works_while_waiting(robot: FormRobot) -> None:
    """A second Enter would otherwise check the same password twice."""
    form = Sent(robot)
    robot.fill("jane", SECRET, SECRET)
    form.fields["password"].focus()
    form.wait()
    assert set(states(robot).values()) == {False}
    robot.type("more")
    robot.press("<Return>")
    robot.click("Send")
    assert form.sent == []
    assert robot.typed() == {"Username": "jane", "Password": SECRET, "Password again": SECRET}
    form.go_on()
    assert set(states(robot).values()) == {True}
    assert robot.focused_label() == "Password"
    robot.press("<Return>")
    assert len(form.sent) == 1


def test_only_the_button_waits_during_a_pause(robot: FormRobot) -> None:
    """The user can already type the next password. The keyboard focus does not jump at the end."""
    form = Sent(robot)
    form.pause()
    assert [name for name, works in states(robot).items() if not works] == ["Send"]
    robot.fill("jane", SECRET, SECRET)
    robot.press("<Return>")
    assert (form.sent, robot.problems()) == ([], {})
    form.fields[REPEATED].clear()
    robot.move_to("Username")
    form.go_on()
    assert robot.focused_label() == "Username"
    robot.fill("jane", SECRET, SECRET)
    robot.press("<Return>")
    assert len(form.sent) == 1


def test_box_shows_all_passwords(robot: FormRobot) -> None:
    """It is off at first, and works with the mouse and the space key."""
    Sent(robot)
    (box,) = robot.widgets(ttk.Checkbutton)
    assert box.instate(["!selected", "!alternate"])  # type: ignore[attr-defined]

    def shown() -> list[str]:
        """Return what each field shows instead of its text."""
        return [str(entry.cget("show")) for entry in robot.entries().values()]

    assert shown() == ["", DOT, DOT]
    robot.click("Show password")
    assert shown() == ["", "", ""]
    assert robot.focused_label() == "Show password"
    robot.press("<space>")
    assert shown() == ["", DOT, DOT]


def test_form_without_a_password_has_no_box(robot: FormRobot) -> None:
    """It would do nothing."""
    Sent(robot, [FieldPlan("full_name", "Full name")])
    assert robot.widgets(ttk.Checkbutton) == []


def test_form_can_be_emptied_while_waiting(robot: FormRobot) -> None:
    """The window does this when it closes during a check."""
    form = Sent(robot)
    robot.fill("jane", SECRET, SECRET)
    form.wait()
    form.clear()
    assert set(robot.typed().values()) == {""}


def test_focus_goes_to_the_first_empty_field(robot: FormRobot) -> None:
    """Without one, it stays where it is."""
    form = Sent(robot)
    robot.fill("jane", SECRET)
    form.focus_first_empty()
    assert robot.focused_label() == "Password again"
    robot.type(SECRET)
    form.fields["username"].focus()
    form.focus_first_empty()
    assert robot.focused_label() == "Username"


def test_no_tkinter_variable_is_used(robot: FormRobot, monkeypatch: pytest.MonkeyPatch) -> None:
    """A background thread that cleans one up can end the program."""
    monkeypatch.setattr(tk.Variable, "__init__", lambda *_, **__: pytest.fail("made a variable"))
    Sent(robot)
