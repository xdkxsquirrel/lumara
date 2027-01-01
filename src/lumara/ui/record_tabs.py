"""Shows the selected area in the first tab, and each open record in a tab of its own.

A page decides by itself whether it may close, and can ask the user there. Titles are never
logged, because a title can be the name of a customer.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from tkinter import ttk
from typing import Protocol
from uuid import UUID

# Long enough for most names. With longer tabs, only a few would fit into the window.
MAX_TAB_LETTERS = 24
# A style of its own, because the space for the menu button belongs to these tabs only.
_STYLE = "Records.TNotebook"
# The same space around the tabs as in `ui/styles.py`. Points grow with the scale of the screen.
_SIDE_SPACE = "1.5p"
_TOP_SPACE = "3p"
_PAGE_SPACE = "6p"


@dataclass(frozen=True)
class RecordKey:
    """Identifies a record, so that it never opens twice.

    Attributes:
        kind: The kind of record, such as `customer`.
        record_id: The ID of the record.
    """

    kind: str
    record_id: UUID


class RecordPage(Protocol):
    """The content of a tab, which a screen provides."""

    @property
    def widget(self) -> tk.Widget:
        """The widget that holds the whole page."""
        ...

    def can_close(self) -> bool:
        """Return True if nothing would be lost. The page can ask the user first."""
        ...


@dataclass(frozen=True)
class _Tab:
    """An open record."""

    page: RecordPage
    frame: ttk.Frame
    heading: ttk.Label


class RecordTabs(ttk.Frame):
    """The tabs of the main window.

    Ctrl+Tab and Ctrl+Shift+Tab switch between the tabs, and Ctrl+W closes a record. They work
    everywhere in the window.

    Args:
        parent: The widget that holds the tabs.
    """

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent)
        self._tabs: dict[RecordKey, _Tab] = {}
        self._is_asking = False
        self._notebook = ttk.Notebook(self, style=_STYLE)
        self._notebook.place(relwidth=1, relheight=1)
        self._area = ttk.Frame(self._notebook)
        self._notebook.add(self._area)
        # Every tab in the order in which it was last used. The selected one is at the end.
        self._used: list[ttk.Frame] = [self._area]
        self._menu_button = ttk.Menubutton(self, text="Open records")
        self._menu = tk.Menu(self._menu_button, postcommand=self._fill_menu)
        self._menu_button.configure(menu=self._menu)
        self._selected_path = tk.StringVar(self)
        self._reserved: tuple[str, int] | None = None
        self._connect_events()

    @property
    def area_parent(self) -> ttk.Frame:
        """The widget in which every area must be built."""
        return self._area

    def show_area(self, title: str, page: tk.Widget) -> None:
        """Show an area in the first tab, and select this tab.

        The area before it is hidden and not destroyed, so it can be shown again. The keyboard
        focus stays where it is if that is outside of the tabs, such as in the sidebar.

        Args:
            title: The text of the tab.
            page: The area. It must have been built in `area_parent`.
        """
        page.pack(in_=self._area, fill="both", expand=True)
        for other in self._area.pack_slaves():
            if other is not page:
                other.pack_forget()
        self._ask("tab", self._area, "-text", _shorten(title))
        is_inside = self._has_focus(self)
        self._select(self._area)
        if is_inside:
            self._focus_page()

    def open_record(
        self, key: RecordKey, title: str, build: Callable[[tk.Misc], RecordPage]
    ) -> None:
        """Select the tab of a record, and make it first if the record is not open yet.

        Args:
            key: The record.
            title: The name of the record for the user.
            build: Makes the page in the widget that it receives. An error in it is raised again
                and leaves no tab behind.
        """
        if key not in self._tabs:
            self._tabs[key] = self._make_tab(key, title, build)
            self._used.append(self._tabs[key].frame)
            self._show_menu_button()
        self._select_record(key)

    def rename(self, key: RecordKey, title: str) -> None:
        """Show a new title, for example after the user has changed the name.

        Nothing happens if the record is not open, because it can close while a change is saved.
        """
        if key in self._tabs:
            tab = self._tabs[key]
            tab.heading.configure(text=title)
            self._ask("tab", tab.frame, "-text", _shorten(title))

    def close_record(self, key: RecordKey) -> bool:
        """Close the tab of a record, unless its page refuses.

        Returns:
            True if the record is not open any more.
        """
        if key not in self._tabs:
            return True
        if not self._may_close(key):
            return False
        self._remove(key)
        return True

    def close_all(self) -> bool:
        """Close every record, or none of them if one page refuses.

        Returns:
            True if no record is open any more.
        """
        keys = list(self._tabs)
        # Ask all pages first. The user may want to stay, and then needs the other tabs as well.
        if not all(self._may_close(key) for key in keys):
            return False
        self._remove(*keys)
        return not self._tabs

    def _connect_events(self) -> None:
        """Connect the mouse, the keyboard, and changes of the theme."""
        self._notebook.bind("<<NotebookTabChanged>>", self._remember_selected)
        self._notebook.bind("<Button-2>", self._close_clicked)
        self._menu_button.bind("<Configure>", self._reserve_space)
        self._menu_button.bind("<<ThemeChanged>>", self._reserve_space)
        window = self.winfo_toplevel()
        window.bind("<Control-Tab>", lambda _: self._switch(1), add="+")
        window.bind("<Control-Shift-Tab>", lambda _: self._switch(-1), add="+")
        # The second one is for Caps Lock.
        for keys in ("<Control-w>", "<Control-Lock-W>"):
            window.bind(keys, self._close_selected, add="+")

    def _make_tab(self, key: RecordKey, title: str, build: Callable[[tk.Misc], RecordPage]) -> _Tab:
        """Build a page with its full title and a button to close it, and add its tab."""
        frame = ttk.Frame(self._notebook)
        try:
            page = build(frame)
            header = ttk.Frame(frame, padding=_PAGE_SPACE)
            close = ttk.Button(header, text="Close", command=lambda: self.close_record(key))
            close.pack(side="right", anchor="n")
            heading = ttk.Label(header, text=title)
            heading.pack(side="left", fill="x", expand=True)
            # A long title gets as many lines as it needs.
            heading.bind("<Configure>", lambda event: heading.configure(wraplength=event.width))
            header.pack(side="top", fill="x")
            page.widget.pack(in_=frame, side="top", fill="both", expand=True)
            self._notebook.add(frame, text=_shorten(title))
        except BaseException:
            frame.destroy()
            raise
        return _Tab(page, frame, heading)

    def _may_close(self, key: RecordKey) -> bool:
        """Ask a page whether it may close. The user must see it, because it can ask them."""
        # Lumara goes on working while a page waits for an answer. Nothing else may close then.
        if self._is_asking or key not in self._tabs:
            return False
        self._is_asking = True
        may_close = False
        try:
            self._select(self._tabs[key].frame)
            may_close = self._tabs[key].page.can_close()
        finally:
            self._is_asking = False
            # The user goes on in this page, also after an error.
            if not may_close:
                self._focus_page()
        return may_close

    def _remove(self, *keys: RecordKey) -> None:
        """Destroy pages with their tabs, and return to the tab that was used before them."""
        frames = [self._tabs.pop(key).frame for key in keys]
        self._used = [frame for frame in self._used if frame not in frames]
        self._select(self._used[-1])
        # Forgetting a tab would only hide its page, so the memory and timers would stay.
        for frame in frames:
            frame.destroy()
        self._show_menu_button()
        self._focus_page()

    def _select(self, frame: ttk.Frame) -> None:
        """Select a tab."""
        self._ask("select", frame)
        self._remember_selected()

    def _select_record(self, key: RecordKey) -> None:
        """Select the tab of an open record, so that the user can type there at once."""
        self._select(self._tabs[key].frame)
        self._focus_page()

    def _remember_selected(self, _event: object = None) -> None:
        """Move the selected tab to the end of the list."""
        selected = self._ask("select")
        self._used.sort(key=lambda frame: str(frame) == selected)

    def _focus_page(self) -> None:
        """Move the keyboard focus into the selected page. It would stay in a hidden one."""
        page = self._used[-1]
        # The user may be in the middle of a page that was selected already.
        if self._has_focus(page):
            return
        # Tk can only find a field that is visible already.
        self.update_idletasks()
        field = page.tk_focusNext()
        # Without any field in the page, Tk finds one somewhere else in the window.
        if field is None or not str(field).startswith(f"{page}."):
            field = page
        field.focus_set()

    def _has_focus(self, widget: tk.Widget) -> bool:
        """Return True if the keyboard focus is inside a widget, or was before a dialog opened."""
        return str(self.tk.call("focus", "-lastfor", self)).startswith(f"{widget}.")

    def _switch(self, step: int) -> str:
        """Select the next or the previous tab, and start again after the last one."""
        index = int(self._ask("index", "current")) + step
        self._ask("select", index % int(self._ask("index", "end")))
        self._remember_selected()
        self._focus_page()
        # Otherwise, Tk would also move the focus to the next field.
        return "break"

    def _close_selected(self, _event: object) -> None:
        """Close the selected record. The area in the first tab always stays."""
        self._close_frame(str(self._used[-1]))

    def _close_clicked(self, event: tk.Event[tk.Misc]) -> None:
        """Close the record whose tab was clicked with the middle mouse button."""
        index = self._ask("identify", "tab", event.x, event.y)
        # There is no number beside the tabs.
        if index:
            frames = self.tk.splitlist(self.tk.call(self._notebook, "tabs"))
            self._close_frame(str(frames[int(index)]))

    def _close_frame(self, path: str) -> None:
        """Close the record with this frame, if it belongs to one."""
        for key, tab in list(self._tabs.items()):
            if str(tab.frame) == path:
                self.close_record(key)

    def _fill_menu(self) -> None:
        """List every open record with its full title, in the order of the tabs."""
        self._menu.delete(0, "end")
        self._selected_path.set(self._ask("select"))
        for key, tab in self._tabs.items():
            self._menu.add_radiobutton(
                label=str(tab.heading.cget("text")),
                variable=self._selected_path,
                value=str(tab.frame),
                command=partial(self._select_record, key),
            )

    def _show_menu_button(self) -> None:
        """Show the menu only while a record is open."""
        if self._tabs:
            self._menu_button.place(relx=1, anchor="ne")
        else:
            self._menu_button.place_forget()

    def _reserve_space(self, _event: object) -> None:
        """Keep the tabs from going below the menu button, which has another size in each font."""
        reserved = (ttk.Style(self).theme_use(), self._menu_button.winfo_reqwidth())
        # A change of a style also reports a new theme, so this would otherwise never end.
        if reserved != self._reserved:
            self._reserved = reserved
            # Tk 8.6.12 ignores all four if one of them is not a whole number.
            side, top = self.winfo_pixels(_SIDE_SPACE), self.winfo_pixels(_TOP_SPACE)
            space = (side, top, reserved[1], 0)
            ttk.Style(self).configure(_STYLE, tabmargins=space)

    def _ask(self, *words: object) -> str:
        """Send a command to the notebook, and return its answer as text."""
        return str(self.tk.call(self._notebook, *words))


def _shorten(title: str) -> str:
    """Return the text of a tab."""
    if len(title) <= MAX_TAB_LETTERS:
        return title
    return f"{title[: MAX_TAB_LETTERS - 1].rstrip()}…"
