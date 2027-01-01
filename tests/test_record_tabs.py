"""Checks the tabs of the main window with real mouse and keyboard events."""

from __future__ import annotations

import ctypes
import gc
import tkinter as tk
import weakref
from collections.abc import Callable, Iterator
from ctypes import wintypes
from tkinter import font, ttk
from uuid import UUID

import pytest

from lumara.engine.settings import Theme
from lumara.ui.record_tabs import MAX_TAB_LETTERS, RecordKey, RecordPage, RecordTabs
from lumara.ui.theme import ThemeManager

NAMES = ("Example Bakery", "Maria Example", "Example Garage")
# The height of a tab is about 25 pixels, and it starts at the top.
ON_A_TAB = 15
WINDOW_WIDTH = 1000


class Page:
    """A record with one field, which allows or refuses to be closed."""

    def __init__(self, parent: tk.Misc) -> None:
        """Build the page."""
        self.widget: tk.Widget = ttk.Frame(parent)
        self.first = ttk.Entry(self.widget)
        self.first.pack()
        self.asked = 0
        self.answer: Callable[[], bool] = lambda: True

    def can_close(self) -> bool:
        """Count the question, and give the chosen answer."""
        self.asked += 1
        return self.answer()


class Desk:
    """A window with tabs, and the pages that were opened in it."""

    def __init__(self, root: tk.Tk) -> None:
        """Open the window with an area in the first tab, and a field outside of the tabs."""
        self.root = root
        self.sidebar = ttk.Entry(root)
        self.sidebar.pack()
        self.tabs = RecordTabs(root)
        self.tabs.pack(fill="both", expand=True)
        self.home = ttk.Entry(self.tabs.area_parent)
        self.pages: list[Page] = []
        self.tabs.show_area("Home", self.home)
        root.geometry(f"{WINDOW_WIDTH}x400+50+50")
        root.deiconify()
        root.update()
        root.focus_force()
        root.update()
        (self.notebook,) = (c for c in self.tabs.winfo_children() if isinstance(c, ttk.Notebook))
        (self.button,) = (c for c in self.tabs.winfo_children() if isinstance(c, ttk.Menubutton))

    def build(self, parent: tk.Misc) -> Page:
        """Build a page and remember it."""
        self.pages.append(Page(parent))
        return self.pages[-1]

    def open(self, *titles: str) -> None:
        """Open one record for each title. The number of a record is its place in `pages`."""
        for title in titles:
            self.tabs.open_record(key(len(self.pages)), title, self.build)
        self.root.update()

    def labels(self) -> list[str]:
        """Return the text of every tab."""
        return [str(self.notebook.tab(tab, "text")) for tab in self.notebook.tabs()]

    def selected(self) -> str:
        """Return the text of the selected tab."""
        return str(self.notebook.tab("current", "text"))

    def tab_at(self, x: int) -> str:
        """Return the number of the tab at this position, or nothing."""
        return str(self.root.tk.call(self.notebook, "identify", "tab", x, ON_A_TAB))

    def click(self, number: int, event: str = "<ButtonPress-1>") -> None:
        """Click on a tab."""
        x = next(x for x in range(WINDOW_WIDTH) if self.tab_at(x + 5) == str(number))
        self.notebook.event_generate(event, x=x + 5, y=ON_A_TAB)
        self.root.update()

    def press(self, keys: str) -> None:
        """Press keys in the widget that has the keyboard focus."""
        focus = self.focus()
        assert focus is not None, "the test window has lost the keyboard focus"
        focus.event_generate(keys)
        self.root.update()

    def focus(self) -> tk.Misc | None:
        """Return the widget that has the keyboard focus."""
        return self.root.focus_get()

    def header(self, number: int) -> tuple[ttk.Label, ttk.Button]:
        """Return the full title of a page and its button."""
        frame = self.pages[number].widget.master
        assert frame is not None
        (header,) = (c for c in frame.winfo_children() if c is not self.pages[number].widget)
        (label,) = (c for c in header.winfo_children() if isinstance(c, ttk.Label))
        (button,) = (c for c in header.winfo_children() if isinstance(c, ttk.Button))
        return label, button

    def menu(self) -> tk.Menu:
        """Return the list of open records, as it is when it opens."""
        menu = self.button.nametowidget(self.button.cget("menu"))
        assert isinstance(menu, tk.Menu)
        self.root.tk.eval(menu.cget("postcommand"))
        return menu


def key(number: int, kind: str = "customer") -> RecordKey:
    """Return the key of a record."""
    return RecordKey(kind, UUID(int=number))


@pytest.fixture
def themes(tk_root: tk.Tk) -> ThemeManager:
    """Return the themes, with the light one in use."""
    themes = ThemeManager(tk_root, lambda *_: None)
    themes.apply(Theme.LIGHT)
    # The news about the theme arrives now, and not after the tabs exist.
    tk_root.update()
    return themes


@pytest.fixture
def desk(tk_root: tk.Tk, themes: ThemeManager) -> Iterator[Desk]:
    """Return an open window with tabs. An error in a click or a key press fails the test."""
    errors: list[BaseException] = []
    tk_root.report_callback_exception = lambda _kind, error, _trace: errors.append(error)
    yield Desk(tk_root)
    assert errors == []


# --- Open ----------------------------------------------------------------------------------


def test_record_never_opens_twice(desk: Desk) -> None:
    """The second time selects the tab, and keeps what the user has typed there."""
    desk.open(*NAMES)
    desk.pages[0].first.insert(0, "typed")
    desk.tabs.open_record(key(0), "Another title", desk.build)
    desk.root.update()
    assert desk.labels() == ["Home", *NAMES]
    assert desk.selected() == NAMES[0]
    assert len(desk.pages) == 3
    assert desk.pages[0].first.get() == "typed"


def test_other_kind_of_record_is_another_one(desk: Desk) -> None:
    """Only the kind and the ID together identify a record."""
    desk.tabs.open_record(key(0, "customer"), "Customer", desk.build)
    desk.tabs.open_record(key(0, "case"), "Case", desk.build)
    assert desk.labels() == ["Home", "Customer", "Case"]


def fail_to_build(parent: tk.Misc) -> RecordPage:
    """Fail after a part of the page exists."""
    ttk.Entry(parent).pack()
    raise LookupError("The record is gone")


def build_elsewhere(parent: tk.Misc) -> RecordPage:
    """Build a page that cannot be shown in its tab."""
    return Page(tk.Toplevel(parent))


@pytest.mark.parametrize(
    ("build", "error"), [(fail_to_build, LookupError), (build_elsewhere, tk.TclError)]
)
def test_page_that_cannot_be_built(
    build: Callable[[tk.Misc], RecordPage], error: type[Exception], desk: Desk
) -> None:
    """No empty tab stays behind, and the record can be opened later."""
    desk.open(NAMES[0])
    before = desk.notebook.winfo_children()
    with pytest.raises(error):
        desk.tabs.open_record(key(7), "Broken", build)
    desk.root.update()
    assert desk.labels() == ["Home", NAMES[0]]
    assert desk.selected() == NAMES[0]
    assert desk.notebook.winfo_children() == before
    desk.tabs.open_record(key(7), "Repaired", desk.build)
    assert desk.selected() == "Repaired"


# --- Close ---------------------------------------------------------------------------------


def press_with_caps_lock(desk: Desk) -> None:
    """Press Ctrl+W while Caps Lock is on.

    Tk cannot generate this event correctly, so this sends the same message as Windows.
    """
    user = ctypes.WinDLL("user32")
    # VK_CONTROL is pressed, and VK_CAPITAL is switched on.
    state = (ctypes.c_ubyte * 256)()
    state[0x11], state[0x14] = 0x80, 1
    focus = desk.focus()
    assert focus is not None
    user.SetKeyboardState(state)
    # WM_KEYDOWN with the key W.
    user.SendMessageW(wintypes.HWND(focus.winfo_id()), 0x0100, 0x57, 0x00110001)
    desk.root.update()
    user.SetKeyboardState((ctypes.c_ubyte * 256)())


def click_close(desk: Desk) -> None:
    """Use the button on the last page."""
    desk.header(2)[1].invoke()
    desk.root.update()


@pytest.mark.parametrize(
    "close",
    [
        click_close,
        lambda desk: desk.press("<Control-w>"),
        press_with_caps_lock,
        lambda desk: desk.click(3, "<ButtonPress-2>"),
    ],
    ids=["button", "ctrl-w", "caps-lock", "middle-button"],
)
def test_ways_to_close(close: Callable[[Desk], None], desk: Desk) -> None:
    """The page is destroyed and not only hidden, and nothing keeps its data in memory."""
    desk.open(*NAMES)
    page = weakref.ref(desk.pages[2])
    widget = desk.pages[2].widget
    close(desk)
    assert desk.labels() == ["Home", *NAMES[:2]]
    assert not widget.winfo_exists()
    assert len(desk.notebook.winfo_children()) == 3
    desk.pages.pop()
    gc.collect()
    assert page() is None


def test_first_tab_stays(desk: Desk) -> None:
    """The area has no record that could be closed. A click beside the tabs closes nothing too."""
    desk.open(NAMES[0])
    desk.click(0, "<ButtonPress-2>")
    assert desk.selected() == NAMES[0]
    desk.notebook.event_generate("<ButtonPress-2>", x=WINDOW_WIDTH // 2, y=ON_A_TAB)
    desk.root.update()
    desk.click(0)
    desk.press("<Control-w>")
    assert desk.labels() == ["Home", NAMES[0]]
    assert desk.home.winfo_viewable()


def test_last_used_tab_is_selected(desk: Desk) -> None:
    """The user returns to where they came from, and not to the neighbor."""
    desk.open(*NAMES)
    desk.click(1)
    for expected in (NAMES[2], NAMES[1], "Home"):
        desk.press("<Control-w>")
        assert desk.selected() == expected


@pytest.mark.parametrize("way", ["keyboard", "menu", "code"])
def test_every_way_to_switch_is_remembered(way: str, desk: Desk) -> None:
    """It does not matter how the user came to a tab."""
    desk.open(*NAMES)
    # To the first record, over the area, which was never used since then.
    desk.click(0)
    if way == "keyboard":
        desk.press("<Control-Tab>")
    elif way == "menu":
        desk.menu().invoke(0)
    else:
        desk.tabs.open_record(key(0), NAMES[0], desk.build)
    # Without an update in between, so Tk has not reported the change yet.
    desk.tabs.close_record(key(0))
    assert desk.selected() == "Home"


def test_closing_another_tab_changes_nothing(desk: Desk) -> None:
    """The user can close a tab without losing their place."""
    desk.open(*NAMES)
    desk.click(1, "<ButtonPress-2>")
    assert desk.labels() == ["Home", *NAMES[1:]]
    assert desk.selected() == NAMES[2]
    assert desk.pages[2].first.winfo_viewable()


def test_timers_of_a_closed_page_stop(desk: Desk) -> None:
    """A hidden page would go on working for a record that nobody sees."""
    desk.open(NAMES[0])
    ticks: list[int] = []

    def tick() -> None:
        """Count, and start again."""
        ticks.append(1)
        desk.pages[0].widget.after(1, tick)

    def wait() -> None:
        """Give the timer enough time for several rounds."""
        desk.root.after(30, desk.root.quit)
        desk.root.mainloop()

    tick()
    wait()
    assert len(ticks) > 1
    desk.press("<Control-w>")
    ticks.clear()
    wait()
    assert ticks == []


# --- Pages that refuse ---------------------------------------------------------------------


def test_page_refuses(desk: Desk) -> None:
    """The tab is visible while its page asks, and stays selected after a refusal."""
    desk.open(*NAMES)
    seen: list[str] = []

    def refuse() -> bool:
        """Remember what the user sees during the question."""
        seen.append(desk.selected())
        return False

    desk.pages[0].answer = refuse
    assert desk.tabs.close_record(key(0)) is False
    assert seen == [NAMES[0]]
    assert desk.labels() == ["Home", *NAMES]
    assert desk.selected() == NAMES[0]
    desk.pages[0].answer = lambda: True
    assert desk.tabs.close_record(key(0)) is True
    assert desk.labels() == ["Home", *NAMES[1:]]


def test_focus_after_a_refusal(desk: Desk) -> None:
    """The user can type in the page that has refused, and keeps the place in it."""
    desk.open(*NAMES)
    page = desk.pages[0]
    second = ttk.Entry(page.widget)
    second.pack()
    page.answer = lambda: False
    desk.click(1, "<ButtonPress-2>")
    assert desk.focus() is page.first
    second.focus_set()
    desk.press("<Control-w>")
    assert desk.focus() is second

    def ask_in_a_dialog() -> bool:
        """Ask like a real page, and get a no."""
        dialog = tk.Toplevel(desk.root)
        # Like every real dialog. Windows then returns the focus to the main window.
        dialog.transient(desk.root)
        button = ttk.Button(dialog, text="Keep open")
        button.pack()
        dialog.update()
        dialog.focus_force()
        button.focus_set()
        dialog.update()
        dialog.destroy()
        return False

    page.answer = ask_in_a_dialog
    desk.press("<Control-w>")
    assert desk.focus() is second


def test_record_that_is_not_open(desk: Desk) -> None:
    """A change can be saved after the user has closed the tab."""
    desk.open(NAMES[0])
    assert desk.tabs.close_record(key(5)) is True
    desk.tabs.rename(key(5), "New")
    assert desk.labels() == ["Home", NAMES[0]]


def test_nothing_else_closes_during_a_question(desk: Desk) -> None:
    """Lumara goes on working while a page asks the user, so more requests can arrive."""
    desk.open(*NAMES)
    answers: list[bool] = []

    def ask() -> bool:
        """Receive other requests before the user has answered."""
        answers.append(desk.tabs.close_record(key(0)))
        answers.append(desk.tabs.close_record(key(1)))
        answers.append(desk.tabs.close_all())
        return True

    desk.pages[0].answer = ask
    assert desk.tabs.close_record(key(0)) is True
    assert answers == [False] * 3
    assert desk.pages[1].asked == 0
    assert desk.labels() == ["Home", *NAMES[1:]]


def test_question_that_fails(desk: Desk) -> None:
    """Nothing is lost, and the tab can be closed later."""
    desk.open(NAMES[0])

    def fail() -> bool:
        """Fail like a mistake in a page."""
        raise LookupError

    desk.pages[0].answer = fail
    desk.click(0)
    with pytest.raises(LookupError):
        desk.tabs.close_record(key(0))
    assert desk.labels() == ["Home", NAMES[0]]
    assert desk.focus() is desk.pages[0].first
    desk.pages[0].answer = lambda: True
    assert desk.tabs.close_record(key(0)) is True


def test_close_all(desk: Desk) -> None:
    """One refusal keeps every tab. The pages after it are not asked any more."""
    desk.open(*NAMES)
    assert desk.pages[1].asked == 0
    desk.pages[1].answer = lambda: False
    assert desk.tabs.close_all() is False
    assert [page.asked for page in desk.pages] == [1, 1, 0]
    assert desk.labels() == ["Home", *NAMES]
    assert desk.selected() == NAMES[1]
    desk.pages[1].answer = lambda: True
    assert desk.tabs.close_all() is True
    assert desk.labels() == ["Home"]
    assert desk.home.winfo_viewable()
    assert desk.tabs.close_all() is True


def test_record_that_opens_while_all_close(desk: Desk) -> None:
    """It was not asked, so it stays, and the window must not close."""
    desk.open(NAMES[0])

    def open_another() -> bool:
        """Open a record before the user has answered."""
        desk.tabs.open_record(key(1), NAMES[1], desk.build)
        return True

    desk.pages[0].answer = open_another
    assert desk.tabs.close_all() is False
    assert desk.labels() == ["Home", NAMES[1]]


# --- Titles and many tabs ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("title", "label"),
    [
        ("A" * MAX_TAB_LETTERS, "A" * 24),
        ("A" * 25, "A" * 23 + "…"),
        ("An example with a name and more", "An example with a name…"),
    ],
)
def test_long_title(title: str, label: str, desk: Desk) -> None:
    """The tab is short, and the page and the menu have the full title."""
    desk.open(NAMES[0], title)
    desk.tabs.rename(key(0), title)
    desk.tabs.show_area(title, desk.home)
    assert desk.labels() == [label] * 3
    for number in (0, 1):
        assert desk.header(number)[0].cget("text") == title
        assert desk.menu().entrycget(number, "label") == title


def test_very_long_title_fits_on_the_page(desk: Desk) -> None:
    """It gets several lines. It does not hide the button or make the window wider."""
    desk.open(NAMES[0], "A name with many words " * 20)
    short, long = desk.header(0)[0], desk.header(1)[0]
    button = desk.header(1)[1]
    assert long.winfo_height() > 2 * short.winfo_reqheight()
    assert long.winfo_height() >= long.winfo_reqheight()
    assert button.winfo_rootx() + button.winfo_width() <= desk.root.winfo_rootx() + WINDOW_WIDTH
    assert desk.root.winfo_reqwidth() < WINDOW_WIDTH


def find_tabs(desk: Desk) -> dict[str, int]:
    """Return the last position of each tab that the mouse can reach."""
    positions = {desk.tab_at(x): x for x in range(WINDOW_WIDTH)}
    positions.pop("", None)
    return positions


@pytest.mark.parametrize("points", [9, 16])
def test_many_tabs(points: int, desk: Desk, themes: ThemeManager) -> None:
    """All 30 can be clicked, and none is below the menu button, in any font and theme."""
    desk.open(*(f"Customer number {number}" for number in range(30)))
    assert max(find_tabs(desk).values()) < desk.button.winfo_x()
    font.nametofont("TkDefaultFont", desk.root).configure(size=points)
    for theme in (Theme.DARK, Theme.LIGHT, Theme.DARK):
        themes.apply(theme)
        desk.root.update()
        tabs = find_tabs(desk)
        assert len(tabs) == 31
        assert max(tabs.values()) < desk.button.winfo_x()
        # Newer versions of Tk also take "3p", so the line above cannot find this mistake there.
        margins = ttk.Style(desk.root).lookup("Records.TNotebook", "tabmargins")
        assert all(str(margin).isdigit() for margin in margins)
    assert desk.button.winfo_x() + desk.button.winfo_width() == WINDOW_WIDTH


def test_menu_lists_every_record(desk: Desk) -> None:
    """Each of 30 records can be found by its full title, and the selected one is marked."""
    titles = [f"Customer with a long name, number {number}" for number in range(30)]
    desk.open(*titles)
    desk.menu()
    # The second time, the list must not be there twice.
    menu = desk.menu()
    assert [menu.entrycget(number, "label") for number in range(30)] == titles
    assert menu.index("end") == 29
    mark = menu.entrycget(0, "variable")
    assert desk.root.getvar(str(mark)) == menu.entrycget(29, "value")
    menu.invoke(4)
    desk.root.update()
    assert desk.pages[4].widget.winfo_viewable()
    assert desk.focus() is desk.pages[4].first


def test_menu_is_there_only_with_records(desk: Desk) -> None:
    """It can be reached with the keyboard. An empty list would only be confusing."""
    assert not desk.button.winfo_viewable()
    desk.open(NAMES[0])
    assert desk.button.winfo_viewable()
    desk.button.focus_set()
    desk.root.update()
    assert desk.focus() is desk.button
    desk.tabs.close_all()
    desk.root.update()
    assert not desk.button.winfo_viewable()


# --- Keyboard and areas --------------------------------------------------------------------


@pytest.mark.parametrize("place", ["sidebar", "text"])
def test_switch_with_the_keyboard(place: str, desk: Desk) -> None:
    """It works everywhere, starts again at the end, and the user can type at once."""
    desk.open(*NAMES)
    text = tk.Text(desk.pages[2].widget, height=2)
    text.pack()
    for keys, numbers in (("<Control-Tab>", (0, 1, 2, 3)), ("<Control-Shift-Tab>", (2, 1, 0, 3))):
        for number in numbers:
            # Text has a meaning of its own for these keys.
            start = desk.sidebar if place == "sidebar" else text
            if start.winfo_viewable():
                start.focus_set()
                desk.root.update()
            desk.press(keys)
            assert desk.notebook.index("current") == number
            fields = [desk.home, *(page.first for page in desk.pages)]
            assert desk.focus() is fields[number]


def test_focus_follows_the_page(desk: Desk) -> None:
    """Keys must never go into a page that is hidden or closed."""
    desk.home.focus_set()
    desk.open(NAMES[0])
    assert desk.focus() is desk.pages[0].first
    desk.press("<Control-w>")
    assert desk.focus() is desk.home


def test_focus_without_a_field(desk: Desk) -> None:
    """The focus is then on the button to close the page, and not in another part."""
    page = Page(desk.root)
    page.can_close()

    def build_empty(parent: tk.Misc) -> Page:
        """Build a page that only shows something."""
        page.widget = ttk.Label(parent, text="Text")
        return page

    desk.tabs.open_record(key(0), NAMES[0], build_empty)
    focus = desk.focus()
    assert isinstance(focus, ttk.Button)
    assert focus.cget("text") == "Close"
    desk.tabs.show_area("Empty", ttk.Label(desk.tabs.area_parent, text="Text"))
    assert desk.focus() is desk.tabs.area_parent


def test_area_is_kept(desk: Desk) -> None:
    """Another area replaces it in the first tab. Later, it is there as the user has left it."""
    desk.open(NAMES[0])
    desk.home.insert(0, "typed")
    settings = ttk.Entry(desk.tabs.area_parent)
    desk.tabs.show_area("Settings", settings)
    desk.root.update()
    assert desk.labels() == ["Settings", NAMES[0]]
    assert desk.selected() == "Settings"
    assert settings.winfo_viewable()
    assert not desk.home.winfo_viewable()
    desk.tabs.show_area("Home", desk.home)
    desk.root.update()
    assert not settings.winfo_viewable()
    assert desk.home.get() == "typed"


def test_area_leaves_the_focus_in_the_sidebar(desk: Desk) -> None:
    """The user can go through the areas with the arrow keys."""
    desk.open(NAMES[0])
    desk.sidebar.focus_set()
    desk.root.update()
    desk.tabs.show_area("Home", desk.home)
    desk.root.update()
    assert desk.focus() is desk.sidebar
    desk.click(1)
    desk.pages[0].first.focus_set()
    desk.root.update()
    desk.tabs.show_area("Home", desk.home)
    desk.root.update()
    assert desk.focus() is desk.home
