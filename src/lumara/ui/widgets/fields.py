"""Fields in which the user types, each with its own line for a problem.

Nothing here uses a Tkinter variable. Python can clean up such a variable in a background thread,
and this fails or even ends the program.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from tkinter import ttk

from lumara.engine.input_errors import InputError

# 320 pixels at 100% scale: room for a long email address, and about 50 letters in each line of a
# text. Points grow with the scale of the screen.
FIELD_WIDTH = "240p"
_SPACE = "6p"
# Less than elsewhere, because the line for a problem is already between two fields.
_FIELD_SPACE = "3p"
_SMALL_SPACE = "2p"
# What a hidden field shows for each character. Windows uses the same one.
_DOT = "•"

# The field in which the user types the password once more. An `InputError` never names it.
REPEATED = "repeated"
_REPEATED_FROM = "password"

# What was typed into each field, by its key.
Values = Mapping[str, str]


class TextField(ttk.Frame):
    """A label, an entry, and below it a line for a problem.

    The line is always there, so that nothing moves when a short message appears.

    Args:
        parent: The widget that holds the field.
        label: The name of the field, for the user.
        hidden: Whether the field shows dots instead of the text, as for a password. Copying gives
            only the dots too.
    """

    def __init__(self, parent: tk.Misc, label: str, hidden: bool = False) -> None:
        super().__init__(parent)
        self._is_secret = hidden
        self.columnconfigure(0, weight=1, minsize=FIELD_WIDTH)
        ttk.Label(self, text=label).grid(sticky="w")
        self._entry = ttk.Entry(self)
        self._entry.grid(sticky="ew", pady=(_SMALL_SPACE, 0))
        self._problem = ttk.Label(self, style="Error.TLabel", wraplength=FIELD_WIDTH)
        self._problem.grid(sticky="w")
        self.reveal(False)

    @property
    def text(self) -> str:
        """What the user has typed, without any change."""
        return self._entry.get()

    def clear(self) -> None:
        """Empty the field. This also works while it is disabled, which Tk would ignore."""
        before = self._entry.state(["!disabled"])
        self._entry.delete(0, "end")
        self._entry.state(before)

    def focus(self) -> None:
        """Move the keyboard focus here, and select the text so that typing replaces it."""
        self._entry.focus_set()
        self._entry.selection_range(0, "end")
        self._entry.icursor("end")

    def show_problem(self, message: str) -> None:
        """Show what is wrong with this field, or nothing for an empty text."""
        self._problem.configure(text=message)

    def enable(self, enabled: bool) -> None:
        """Let the user change the field, or not."""
        self._entry.state(["!disabled" if enabled else "disabled"])

    def reveal(self, visible: bool) -> None:
        """Show the text of a hidden field, or dots again. Other fields always show it."""
        self._entry.configure(show=_DOT if self._is_secret and not visible else "")

    def on_enter(self, callback: Callable[[object], None]) -> None:
        """Call a function when Enter is pressed in the field."""
        self._entry.bind("<Return>", callback)


@dataclass(frozen=True)
class FieldPlan:
    """One field of a form.

    Attributes:
        key: The name that an `InputError` uses for this field.
        label: The name for the user.
        hidden: Whether it is for a password.
    """

    key: str
    label: str
    hidden: bool = False


class Form(ttk.Frame):
    """Fields below each other, and a button that sends them. Enter does the same.

    A form with a password also has the box **Show password**. Nothing is sent while a field is
    empty, or while the repeated password is another one.

    Args:
        parent: The widget that holds the form.
        plans: The fields from top to bottom.
        button: The text of the button.
        on_send: Receives what was typed. It has to call `wait` if the answer takes a moment.

    Attributes:
        fields: Each field by its key.
    """

    def __init__(
        self,
        parent: tk.Misc,
        plans: Sequence[FieldPlan],
        button: str,
        on_send: Callable[[Values], None],
    ) -> None:
        super().__init__(parent)
        self._on_send = on_send
        self._can_send = True
        self.fields: dict[str, TextField] = {}
        for plan in plans:
            field = TextField(self, plan.label, plan.hidden)
            field.pack(fill="x", pady=(0, _FIELD_SPACE))
            self.fields[plan.key] = field
        self._show_password = ttk.Checkbutton(self, text="Show password", command=self._reveal)
        # Without a variable, the box would start with a mark for "neither on nor off".
        self._show_password.state(["!alternate"])
        if any(plan.hidden for plan in plans):
            self._show_password.pack(anchor="w")
        # Most forms never need it, so it takes up space only while it says something.
        self._problem = ttk.Label(self, style="Error.TLabel", wraplength=FIELD_WIDTH)
        self._button = ttk.Button(self, text=button, style="Accent.TButton", command=self.submit)
        self._button.pack(anchor="e", pady=(_SPACE, 0))
        self._connect_enter()

    def submit(self, _event: object = None) -> None:
        """Hand over what was typed, or show what is missing. Does nothing while waiting."""
        if not self._can_send:
            return
        self.show_problem("")
        values = {key: field.text for key, field in self.fields.items()}
        for key, text in values.items():
            if not text:
                self.show_field_problem(InputError(key, "This field is empty."))
                return
        if REPEATED in values and values[REPEATED] != values[_REPEATED_FROM]:
            self.show_field_problem(InputError(REPEATED, "The two passwords are not the same."))
            return
        self._on_send(values)

    def wait(self) -> None:
        """Disable everything until `go_on` is called. The keyboard focus stays where it is."""
        self._allow(fields=False, button=False)

    def pause(self) -> None:
        """Disable only the button, so that the user can already type."""
        self._allow(fields=True, button=False)

    def go_on(self) -> None:
        """Enable everything again."""
        self._allow(fields=True, button=True)

    def clear(self) -> None:
        """Empty every field."""
        for field in self.fields.values():
            field.clear()

    def focus_first_empty(self) -> None:
        """Move the keyboard focus to the first field in which the user has to type."""
        empty = [field for field in self.fields.values() if not field.text]
        for field in empty[:1]:
            field.focus()

    def show_problem(self, message: str) -> None:
        """Show a problem that belongs to no field, and remove all others."""
        for field in self.fields.values():
            field.show_problem("")
        self._problem.configure(text=message)
        if message:
            self._problem.pack(before=self._button, anchor="w", pady=(_SPACE, 0))
        else:
            self._problem.pack_forget()

    def show_field_problem(self, error: InputError) -> None:
        """Show a problem below its field and move there, and remove all others."""
        field = self.fields.get(error.field)
        if field is None:
            # A rule about something that this form does not show. The user must still hear of it.
            self.show_problem(str(error))
            return
        self.show_problem("")
        field.show_problem(str(error))
        field.focus()

    def _connect_enter(self) -> None:
        """Send the form with Enter, wherever the keyboard focus is in it.

        Windows gives the Enter key of the number pad the same name.
        """
        for field in self.fields.values():
            field.on_enter(self.submit)
        for widget in (self._show_password, self._button):
            widget.bind("<Return>", self.submit)

    def _allow(self, *, fields: bool, button: bool) -> None:
        """Enable or disable the fields and the button."""
        self._can_send = button
        for field in self.fields.values():
            field.enable(fields)
        self._show_password.state(["!disabled" if fields else "disabled"])
        self._button.state(["!disabled" if button else "disabled"])

    def _reveal(self) -> None:
        """Show or hide the passwords, as the box says."""
        for field in self.fields.values():
            field.reveal(self._show_password.instate(["selected"]))
