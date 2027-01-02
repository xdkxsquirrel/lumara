"""Uses a window with fields like a person does: with the keyboard, and by reading it."""

from __future__ import annotations

import time
import tkinter as tk
from collections.abc import Callable, Iterator
from tkinter import ttk

# Much longer than any check in a test needs. Without a limit, a mistake would let a test wait
# forever instead of failing.
GIVE_UP_SECONDS = 10


class FormRobot:
    """Types and reads in one window.

    Args:
        root: The window.
    """

    def __init__(self, root: tk.Tk) -> None:
        self.root = root

    def take_focus(self) -> None:
        """Let the window have the keyboard, as Windows does for a new program."""
        self.root.update()
        self.root.nametowidget(self.root.tk.call("focus", "-lastfor", ".")).focus_force()
        self.root.update()

    def type(self, text: str) -> None:
        """Type into the field that has the keyboard focus. A selected text is replaced."""
        # This is what Tk itself does for each key. It also ignores a disabled field.
        self.root.tk.call("ttk::entry::Insert", str(self.focused()), text)
        self.root.update()

    def press(self, *keys: str) -> None:
        """Press keys in the widget that has the keyboard focus."""
        for key in keys:
            self.focused().event_generate(key)
            self.root.update()

    def fill(self, *texts: str) -> None:
        """Type one text after the other, with the Tab key between them."""
        for number, text in enumerate(texts):
            if number:
                self.press("<Tab>")
            self.type(text)

    def click(self, text: str) -> None:
        """Click on the button or the box with this text."""
        (button,) = (b for b in self.widgets(ttk.Button, ttk.Checkbutton) if b.cget("text") == text)
        for event in ("<Enter>", "<ButtonPress-1>", "<ButtonRelease-1>", "<Leave>"):
            button.event_generate(event, x=5, y=5)
        self.root.update()

    def move_to(self, label: str) -> None:
        """Click into a field, and select what is in it."""
        for event in ("<ButtonPress-1>", "<ButtonRelease-1>", "<<SelectAll>>"):
            self.entries()[label].event_generate(event, x=5, y=5)
        self.root.update()

    def wait_until(self, is_done: Callable[[], bool]) -> None:
        """Let the window work until something has happened."""
        give_up = time.monotonic() + GIVE_UP_SECONDS
        while not is_done():
            assert time.monotonic() < give_up, "the window did not finish in time"
            self.root.update()
            time.sleep(0.005)

    def focused(self) -> tk.Misc:
        """Return the widget that has the keyboard focus."""
        focus = self.root.focus_get()
        assert focus is not None, "the window has lost the keyboard focus"
        return focus

    def focused_label(self) -> str:
        """Return the name of the field or the button that has the keyboard focus."""
        widget = self.focused()
        if isinstance(widget, ttk.Entry):
            return next(iter(self.labels(widget.master)))
        return str(widget.cget("text"))

    def labels(self, parent: tk.Misc | None = None) -> list[str]:
        """Return every text that can be read, except those in fields and on buttons."""
        labels = self.widgets(ttk.Label, parent=parent)
        return [str(label.cget("text")) for label in labels if label.cget("text")]

    def entries(self) -> dict[str, ttk.Entry]:
        """Return each entry by the label above it."""
        return {self.labels(entry.master)[0]: entry for entry in self.widgets(ttk.Entry)}

    def typed(self) -> dict[str, str]:
        """Return what is in each field, also if it shows only dots."""
        return {label: entry.get() for label, entry in self.entries().items()}

    def problems(self) -> dict[str, str]:
        """Return each problem that can be read, by the label of its field or an empty text."""
        found = {}
        for label in self.widgets(ttk.Label):
            if str(label.cget("style")) == "Error.TLabel" and label.cget("text"):
                # Only a field has its name as the first label beside the problem.
                beside = [w for w in label.master.winfo_children() if type(w) is ttk.Label]
                title = str(beside[0].cget("text"))
                found[title if title in self.entries() else ""] = str(label.cget("text"))
        return found

    def widgets(self, *kinds: type[tk.Widget], parent: tk.Misc | None = None) -> list[tk.Widget]:
        """Return all visible widgets of these kinds, from top to bottom."""
        return [w for w in self._inside(parent or self.root) if type(w) in kinds]

    def _inside(self, parent: tk.Misc) -> Iterator[tk.Misc]:
        """Yield every visible widget inside another one."""
        for child in parent.winfo_children():
            if child.winfo_viewable():
                yield child
                yield from self._inside(child)
