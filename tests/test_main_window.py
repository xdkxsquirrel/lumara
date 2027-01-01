"""Checks the main window with real mouse, keyboard, and close events, and with real jobs."""

from __future__ import annotations

import ctypes
import threading
import time
import tkinter as tk
from collections.abc import Callable, Iterator
from ctypes import wintypes
from tkinter import font, ttk
from uuid import UUID

import pytest

from lumara.engine.settings import Theme
from lumara.ui.main_window import MainWindow
from lumara.ui.record_tabs import RecordKey
from lumara.ui.sidebar import Area, Sidebar
from lumara.ui.status_bar import MessageKind
from lumara.ui.theme import ThemeManager
from lumara.ui.worker import JobControl, JobHandlers, WorkerController

# As many areas as the milestones plan, with their longest names.
TITLES = ("Home", "Customers", "Tasks", "Calendar", "Documents", "Communication")
TITLES += ("Questionnaires", "Reports", "Administration", "Settings")
RECORD = RecordKey("customer", UUID(int=1))
LONG_MESSAGE = (
    "The customer could not be saved, because someone else has changed it. Open it again."
)


class Gate:
    """A job that runs until the test lets it end, or until it is cancelled."""

    def __init__(self, *progress: int) -> None:
        """Remember the progress to report: how much is finished, and the total."""
        self.progress = progress
        self.is_open = threading.Event()
        self.was_cancelled = False

    def work(self, control: JobControl) -> None:
        """Wait, like a slow job that listens to a cancel."""
        if self.progress:
            control.report(*self.progress)
        try:
            while not self.is_open.wait(0.005):
                control.check_cancelled()
        except BaseException:
            self.was_cancelled = True
            raise


class Page:
    """An open record that gives the chosen answer when it is closed."""

    def __init__(self, parent: tk.Misc) -> None:
        """Build the page."""
        self.widget: tk.Widget = ttk.Frame(parent)
        self.field = ttk.Entry(self.widget)
        self.field.pack()
        self.answer: Callable[[], bool] = lambda: True

    def can_close(self) -> bool:
        """Give the answer."""
        return self.answer()


class Office:
    """A main window with its jobs, and everything that was built in it."""

    def __init__(self, root: tk.Tk) -> None:
        """Open the window."""
        self.root = root
        self.worker = WorkerController(root)
        self.fields: dict[str, ttk.Entry] = {}
        self.built: list[str] = []
        self.gates: list[Gate] = []
        self.window = MainWindow(root, [self.area(title) for title in TITLES], self.worker)
        root.update()
        # As when the user opens the program: Windows activates the window, and Tk gives the
        # keyboard focus to the widget that has asked for it.
        root.nametowidget(root.tk.call("focus", "-lastfor", ".")).focus_force()
        root.update()

    def area(self, title: str) -> Area:
        """Return an area with one field."""

        def build(parent: tk.Misc) -> ttk.Frame:
            """Build the page."""
            self.built.append(title)
            page = ttk.Frame(parent)
            self.fields[title] = ttk.Entry(page)
            self.fields[title].pack()
            return page

        return Area(title.lower(), title, build)

    def find(self, kind: type[tk.Widget], text: str | None = None) -> list[tk.Widget]:
        """Return all visible widgets of a kind, or only those with this text."""
        found, waiting = [], list(self.root.winfo_children())
        while waiting:
            widget = waiting.pop(0)
            waiting.extend(widget.winfo_children())
            if isinstance(widget, kind) and widget.winfo_viewable():
                found.append(widget)
        return [w for w in found if text is None or w.cget("text") == text]

    def button(self, text: str) -> ttk.Button:
        """Return the visible button with this text."""
        (button,) = self.find(ttk.Button, text)
        assert isinstance(button, ttk.Button)
        return button

    def texts(self) -> list[str]:
        """Return the texts of the status bar, from left to right."""
        labels = [w for w in self.find(ttk.Label) if str(w).startswith(f"{self.window.status}.")]
        labels.sort(key=lambda label: label.winfo_rootx())
        return [str(w.cget("text")) for w in labels if w.cget("text")]

    def click(self, text: str) -> None:
        """Click on a button with the mouse."""
        button = self.button(text)
        for event in ("<Enter>", "<ButtonPress-1>", "<ButtonRelease-1>", "<Leave>"):
            button.event_generate(event, x=5, y=5)
        self.root.update()

    def press(self, *keys: str) -> None:
        """Press keys in the widget that has the keyboard focus."""
        for key in keys:
            focus = self.root.focus_get()
            assert focus is not None, "the test window has lost the keyboard focus"
            focus.event_generate(key)
            self.root.update()

    def focused(self) -> str:
        """Return the text of the button that has the keyboard focus."""
        focus = self.root.focus_get()
        assert isinstance(focus, ttk.Button)
        return str(focus.cget("text"))

    def start(self, label: str, *progress: int) -> Gate:
        """Start a job, and wait until the status bar can show its progress."""
        gate = Gate(*progress)
        self.gates.append(gate)
        self.worker.submit_job(label, gate.work, JobHandlers(lambda _: None, lambda _: None))
        if progress:
            self.wait(lambda: self.worker.jobs[-1].progress is not None)
        # One more look of the worker at its jobs.
        self.wait_for(0.12)
        return gate

    def wait(self, condition: Callable[[], bool]) -> None:
        """Let the window work until something has happened."""
        # Far longer than it takes, also on a busy computer.
        deadline = time.monotonic() + 20
        while not condition():
            assert time.monotonic() < deadline, "it never happened"
            self.wait_for(0.005)

    def wait_for(self, seconds: float) -> None:
        """Let the window work for some time."""
        self.root.after(round(seconds * 1000), self.root.quit)
        self.root.mainloop()
        self.root.update()

    def open_record(self) -> Page:
        """Open one record."""
        pages: list[Page] = []

        def build(parent: tk.Misc) -> Page:
            """Build its page."""
            pages.append(Page(parent))
            return pages[0]

        self.window.tabs.open_record(RECORD, "Example Bakery", build)
        self.root.update()
        return pages[0]

    def is_open(self) -> bool:
        """Return True while the window exists."""
        try:
            return bool(self.root.winfo_exists())
        except tk.TclError:
            return False


@pytest.fixture
def themes(tk_root: tk.Tk) -> ThemeManager:
    """Return the themes, with the light one in use."""
    themes = ThemeManager(tk_root, lambda *_: None)
    themes.apply(Theme.LIGHT)
    return themes


@pytest.fixture
def errors(tk_root: tk.Tk) -> Iterator[list[BaseException]]:
    """Return the errors from clicks and keys. A test that expects one must remove it."""
    errors: list[BaseException] = []
    tk_root.report_callback_exception = lambda _kind, error, _trace: errors.append(error)
    yield errors
    assert errors == []


@pytest.fixture
def office(tk_root: tk.Tk, themes: ThemeManager, errors: list[BaseException]) -> Iterator[Office]:
    """Return an open main window. Every job ends after the test."""
    office = Office(tk_root)
    yield office
    for gate in office.gates:
        gate.is_open.set()
    if office.is_open():
        office.worker.close()


def is_complete(widget: tk.Misc) -> bool:
    """Return True if a widget has all the space that it needs, and nothing covers a part of it."""
    left, top = widget.winfo_rootx(), widget.winfo_rooty()
    right, bottom = left + widget.winfo_width(), top + widget.winfo_height()
    has_space = (
        widget.winfo_width() >= widget.winfo_reqwidth()
        and widget.winfo_height() >= widget.winfo_reqheight()
    )
    parent = widget.master
    while parent is not None and has_space:
        has_space = (
            parent.winfo_rootx() <= left
            and parent.winfo_rooty() <= top
            and right <= parent.winfo_rootx() + parent.winfo_width()
            and bottom <= parent.winfo_rooty() + parent.winfo_height()
        )
        parent = parent.master
    return has_space and bool(widget.winfo_viewable())


# --- Open ----------------------------------------------------------------------------------


def test_window_opens_with_the_first_area(office: Office) -> None:
    """Only this area is built, and the arrow keys work at once."""
    assert office.root.title() == "Lumara"
    assert office.root.winfo_viewable()
    assert office.built == ["Home"]
    assert office.fields["Home"].winfo_viewable()
    assert office.focused() == "Home"


@pytest.mark.parametrize(
    ("screen", "scale"),
    [
        ((2560, 1600), 1.25),
        ((1920, 1080), 1.0),
        ((1920, 1080), 1.5),
        ((1366, 768), 1.0),
        ((1024, 768), 1.0),
        # Less space than the smallest size of the window.
        ((1280, 720), 2.0),
    ],
)
def test_window_fits_on_every_screen(
    screen: tuple[int, int],
    scale: float,
    tk_root: tk.Tk,
    set_scale: Callable[[float], None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """It is in the middle, and covers neither the taskbar nor its own title bar."""
    width, height = screen
    set_scale(scale)
    # Tk rounds the scale, and how much depends on the real screen. Calculate with the result.
    scale = tk_root.winfo_fpixels("1i") / 96
    places: list[str] = []
    monkeypatch.setattr(tk_root, "winfo_screenwidth", lambda: width)
    monkeypatch.setattr(tk_root, "winfo_screenheight", lambda: height)
    # Tk would cut the window off at the size of the real screen.
    monkeypatch.setattr(tk_root, "geometry", places.append)
    ThemeManager(tk_root, lambda *_: None).apply(Theme.LIGHT)
    Office(tk_root)
    size, left, top = places[0].split("+")
    window_width, window_height = (int(number) for number in size.split("x"))
    # The sizes of Windows 11 at 100%.
    taskbar, title_bar = 48 * scale, 31 * scale
    assert abs(2 * int(left) + window_width - width) <= 1
    # The window plans one pixel more for the title bar, at 100%. The rest is rounding.
    assert abs(2 * int(top) + window_height + title_bar - height) <= scale + 2.5
    assert int(left) >= taskbar - 1
    assert int(top) >= taskbar - 1
    # Each size and each margin is rounded to a whole pixel.
    assert window_width == pytest.approx(min(1100 * scale, width - 2 * taskbar), abs=1.5)
    free_height = height - 2 * taskbar - 32 * scale
    assert window_height == pytest.approx(min(720 * scale, free_height), abs=2)
    smallest_width, smallest_height = tk_root.minsize()
    assert smallest_width == pytest.approx(min(720 * scale, window_width), abs=1)
    assert smallest_height == pytest.approx(min(480 * scale, window_height), abs=1)


def test_real_window_is_on_the_screen(office: Office) -> None:
    """The title bar is not higher than expected, and the window does not move by itself."""
    root = office.root
    assert root.winfo_rooty() - root.winfo_y() <= root.winfo_pixels("24p")
    assert root.winfo_y() >= root.winfo_pixels("36p") - 1
    assert root.winfo_rooty() + root.winfo_height() <= root.winfo_screenheight()
    assert root.winfo_rootx() + root.winfo_width() <= root.winfo_screenwidth()


@pytest.mark.parametrize("points", [9, 12])
def test_smallest_size_shows_everything(
    points: int, tk_root: tk.Tk, themes: ThemeManager, office: Office
) -> None:
    """Also with every area, a long message, three jobs, and a larger font.

    Only the name of the job may lose its end when the font is larger.
    """
    font.nametofont("TkDefaultFont", tk_root).configure(size=points)
    themes.apply(Theme.LIGHT)
    office.window.status.show(LONG_MESSAGE, MessageKind.WARNING)
    office.start("Importing customers", 1234, 5000)
    office.start("Another")
    office.start("Another")
    smallest = tk_root.minsize()
    tk_root.geometry("{}x{}".format(*smallest))
    office.wait_for(0.05)
    assert (tk_root.winfo_width(), tk_root.winfo_height()) == smallest
    for text in (*TITLES, "Cancel"):
        assert is_complete(office.button(text)), text
    assert office.texts() == [
        "Warning",
        LONG_MESSAGE,
        "Importing customers",
        "1,234 of 5,000 and 2 more",
    ]
    for label in office.find(ttk.Label):
        is_name = label.cget("text") == "Importing customers"
        assert is_complete(label) or (is_name and points > 9), label.cget("text")


# --- Sidebar -------------------------------------------------------------------------------


def bars(office: Office) -> list[bool]:
    """Return for each row whether the accent bar beside it is visible."""
    style = ttk.Style(office.root)
    accent = style.lookup("Accent.TButton", "background")
    result = []
    for title in TITLES:
        button = office.button(title)
        (mark,) = (
            widget
            for widget in office.find(ttk.Frame)
            if widget.master is button.master and widget.winfo_y() == button.winfo_y()
        )
        assert mark.winfo_width() >= 3
        assert mark.winfo_height() == button.winfo_height()
        assert mark.winfo_rootx() + mark.winfo_width() == button.winfo_rootx()
        result.append(style.lookup(str(mark.cget("style")), "background") == accent)
    return result


def bold_titles(office: Office) -> list[str]:
    """Return the areas with bold text."""
    style = ttk.Style(office.root)
    fonts = {
        title: style.lookup(str(office.button(title).cget("style")), "font") for title in TITLES
    }
    return [
        title
        for title, name in fonts.items()
        if font.Font(office.root, font=name).actual("weight") == "bold"
    ]


def test_every_area_with_the_mouse(office: Office) -> None:
    """The selected one has a bar and bold text, and not only another color."""
    for title in reversed(TITLES):
        office.click(title)
        assert office.fields[title].winfo_viewable()
        assert sum(field.winfo_viewable() for field in office.fields.values()) == 1
        assert bold_titles(office) == [title]
        assert bars(office) == [other == title for other in TITLES]


def test_every_area_with_the_keyboard(office: Office) -> None:
    """The arrows only move, so the user can pass an area that is slow to open."""
    for title in TITLES[1:]:
        office.press("<Down>")
        assert office.focused() == title
        assert not office.fields.get(title)
        office.press("<Return>")
        assert office.fields[title].winfo_viewable()
        assert office.focused() == title
    office.press("<Down>")
    assert office.focused() == TITLES[-1]
    for title in reversed(TITLES[:-1]):
        office.press("<Up>")
        assert office.focused() == title
    office.press("<Up>")
    assert office.focused() == TITLES[0]
    assert bold_titles(office) == [TITLES[-1]]


def test_tab_key_stops_once_in_the_sidebar(office: Office) -> None:
    """Nobody wants to press it ten times to reach the page, and it returns to the same area."""
    office.click("Tasks")
    office.press("<Tab>")
    assert office.root.focus_get() is not office.button("Calendar")
    for _ in range(20):
        if office.root.focus_get() is office.button("Tasks"):
            break
        focus = office.root.focus_get()
        assert str(focus).startswith((f"{office.window.tabs}.", f"{office.window.status}."))
        office.press("<Tab>")
    assert office.focused() == "Tasks"


def test_focus_after_a_click(office: Office) -> None:
    """The arrow keys go on from the clicked area, and a user who was typing can go on typing."""
    office.click("Documents")
    assert office.focused() == "Documents"
    office.open_record().field.focus_set()
    office.root.update()
    office.click("Reports")
    assert office.root.focus_get() is office.fields["Reports"]


@pytest.mark.parametrize("points", [9, 16])
def test_sidebar_keeps_its_width(
    points: int, tk_root: tk.Tk, themes: ThemeManager, office: Office
) -> None:
    """Bold text is wider, and the page beside it must not move. No title is cut off."""
    font.nametofont("TkDefaultFont", tk_root).configure(size=points)
    themes.apply(Theme.LIGHT)
    tk_root.update()
    places = set()
    for title in TITLES:
        office.click(title)
        places.add(office.window.tabs.winfo_x())
        button = office.button(title)
        style = ttk.Style(tk_root)
        bold = font.Font(tk_root, font=style.lookup(str(button.cget("style")), "font"))
        assert bold.measure(title) + 2 * tk_root.winfo_pixels("7p") <= button.winfo_width()
    assert len(places) == 1


def test_long_title_of_an_area(tk_root: tk.Tk, themes: ThemeManager) -> None:
    """The sidebar gets wider when a title needs more space than the others."""
    title = "Customer management"
    sidebar = Sidebar(tk_root, [Area("long", title, ttk.Frame)], str)
    sidebar.select("long")
    (button,) = (widget for widget in sidebar.winfo_children() if isinstance(widget, ttk.Button))
    bold = font.Font(tk_root, font=ttk.Style(tk_root).lookup("Selected.Area.TButton", "font"))
    assert bold.measure(title) + 2 * tk_root.winfo_pixels("7p") <= button.winfo_reqwidth()


# --- Areas ---------------------------------------------------------------------------------


def test_area_is_built_once(office: Office) -> None:
    """It keeps what the user has typed there, and returns from an open record."""
    office.fields["Home"].insert(0, "typed")
    office.click("Settings")
    office.open_record()
    office.click("Home")
    assert office.fields["Home"].winfo_viewable()
    assert office.fields["Home"].get() == "typed"
    assert office.built == ["Home", "Settings"]


def fail_to_build(parent: tk.Misc) -> ttk.Frame:
    """Fail after a part of the area exists."""
    ttk.Entry(parent).pack()
    raise LookupError("The area cannot be built")


@pytest.mark.parametrize(
    ("build", "error"),
    [(fail_to_build, LookupError), (lambda parent: ttk.Frame(tk.Toplevel(parent)), tk.TclError)],
)
def test_area_that_cannot_be_built(
    build: Callable[[tk.Misc], ttk.Frame],
    error: type[Exception],
    tk_root: tk.Tk,
    themes: ThemeManager,
    errors: list[BaseException],
) -> None:
    """The current area stays, nothing else is left, and the user can try again."""
    builders = [build, lambda parent: ttk.Frame(parent)]
    areas = [
        Area("home", "Home", ttk.Frame),
        Area("broken", "Broken", lambda parent: builders.pop(0)(parent)),
    ]
    worker = WorkerController(tk_root)
    window = MainWindow(tk_root, areas, worker)
    tk_root.update()
    (page,) = window.tabs.area_parent.winfo_children()
    with pytest.raises(error):
        window.show_area("broken")
    tk_root.update()
    assert window.tabs.area_parent.winfo_children() == [page]
    assert page.winfo_viewable()
    styles = [str(tk_root.nametowidget(path).cget("style")) for path in sidebar_buttons(window)]
    assert styles == ["Selected.Area.TButton", "Area.TButton"]
    window.show_area("broken")
    tk_root.update()
    assert not page.winfo_viewable()
    worker.close()


def sidebar_buttons(window: MainWindow) -> list[str]:
    """Return the paths of the rows, from top to bottom."""
    root = window.tabs.winfo_toplevel()
    (sidebar,) = (
        c
        for c in root.winfo_children()
        if c.winfo_class() == "TFrame" and c.winfo_x() == 0 and c.winfo_y() == 0
    )
    return [str(c) for c in sidebar.winfo_children() if isinstance(c, ttk.Button)]


def test_first_area_that_cannot_be_built(tk_root: tk.Tk, themes: ThemeManager) -> None:
    """The caller hears about it, and no empty window stays on the screen."""
    tk_root.deiconify()
    tk_root.update()
    with pytest.raises(LookupError):
        MainWindow(tk_root, [Area("home", "Home", fail_to_build)], WorkerController(tk_root))
    tk_root.update()
    assert not tk_root.winfo_viewable()


# --- Status bar ----------------------------------------------------------------------------


def test_each_message_replaces_the_last_one(office: Office) -> None:
    """The word says what it is about, for everyone who cannot see the color."""
    assert office.texts() == []
    words = {
        MessageKind.INFO: "Info",
        MessageKind.SUCCESS: "Done",
        MessageKind.WARNING: "Warning",
        MessageKind.ERROR: "Error",
    }
    assert set(words) == set(MessageKind)
    style = ttk.Style(office.root)
    colors = set()
    for kind, word in words.items():
        office.window.status.show(f"A message of the kind {word}", kind)
        office.root.update()
        assert office.texts() == [word, f"A message of the kind {word}"]
        (label,) = office.find(ttk.Label, word)
        colors.add(style.lookup(str(label.cget("style")), "foreground"))
    assert len(colors) == 4


def test_message_uses_the_free_width(office: Office) -> None:
    """It needs several lines only while the window is small."""
    office.window.status.show(LONG_MESSAGE, MessageKind.ERROR)
    office.root.update()
    (message,) = office.find(ttk.Label, LONG_MESSAGE)
    heights = [message.winfo_height()]
    # Long enough that both cannot fit in one line of the smallest window.
    office.start("Importing customers", 123456, 500000)
    smallest = office.root.minsize()
    for width in (smallest[0], office.root.winfo_width()):
        office.root.geometry(f"{width}x{smallest[1]}")
        office.wait_for(0.05)
        heights.append(message.winfo_height())
    assert heights[1] > heights[0] == heights[2]


def progress_bar(office: Office) -> ttk.Progressbar:
    """Return the visible progress bar."""
    (bar,) = office.find(ttk.Progressbar)
    assert isinstance(bar, ttk.Progressbar)
    return bar


def share(office: Office) -> float:
    """Return how much of the progress bar is filled, from 0 to 1."""
    bar = progress_bar(office)
    assert str(bar.cget("mode")) == "determinate"
    return float(str(bar.cget("value"))) / float(str(bar.cget("maximum")))


def test_job_with_progress(office: Office) -> None:
    """The message stays beside it. After the job, everything about it is gone."""
    office.window.status.show("Saved", MessageKind.SUCCESS)
    assert office.find(ttk.Progressbar) == []
    gate = office.start("Importing", 3, 20)
    assert office.texts() == ["Done", "Saved", "Importing", "3 of 20"]
    assert share(office) == pytest.approx(0.15)
    gate.is_open.set()
    office.wait(lambda: not office.worker.jobs)
    assert office.texts() == ["Done", "Saved"]
    assert office.find(ttk.Progressbar) == office.find(ttk.Button, "Cancel") == []


def test_progress_follows_the_job(office: Office) -> None:
    """A wrong number must not draw outside of the bar."""
    steps = [threading.Event() for _ in range(3)]
    reports = ((1, 4), (4, 4), (9, 4))

    def work(control: JobControl) -> None:
        """Report each step when the test asks for it."""
        for step, report in zip(steps, reports, strict=True):
            step.wait(20)
            control.report(*report)
        office.gates[0].work(control)

    office.gates.append(Gate())
    office.worker.submit_job("Importing", work, JobHandlers(lambda _: None, lambda _: None))
    office.root.update()
    assert str(progress_bar(office).cget("mode")) == "indeterminate"
    for step, text, filled in zip(steps, ("1 of 4", "4 of 4", "9 of 4"), (0.25, 1, 1), strict=True):
        step.set()
        office.wait(lambda text=text: text in office.texts())  # type: ignore[misc]
        assert share(office) == pytest.approx(filled)


@pytest.mark.parametrize("progress", [(), (0, 0)])
def test_job_without_a_known_end(progress: tuple[int, ...], office: Office) -> None:
    """The bar moves, so the user sees that Lumara is working. Another job does not stop it."""
    office.start("Importing", *progress)
    assert office.texts() == ["Importing"]
    bar = progress_bar(office)
    assert str(bar.cget("mode")) == "indeterminate"
    office.wait(lambda: float(str(bar.cget("value"))) > 8)
    office.start("Another")
    assert float(str(bar.cget("value"))) > 8


def test_cancel(office: Office) -> None:
    """The user sees at once that the click has worked, and cannot click again."""
    gate = Gate(3, 20)
    office.gates.append(gate)
    may_stop = threading.Event()

    def work(control: JobControl) -> None:
        """Finish a step before the next look at the cancel."""
        control.report(3, 20)
        may_stop.wait(20)
        gate.work(control)

    office.worker.submit_job("Importing", work, JobHandlers(lambda _: None, lambda _: None))
    office.wait(lambda: "3 of 20" in office.texts())
    office.click("Cancel")
    assert office.texts() == ["Importing", "Cancelling"]
    assert office.button("Cancel").instate(["disabled"])
    may_stop.set()
    office.wait(lambda: not office.worker.jobs)
    assert gate.was_cancelled
    assert office.texts() == []
    office.start("Next", 1, 2)
    assert office.texts() == ["Next", "1 of 2"]
    assert office.button("Cancel").instate(["!disabled"])


def test_several_jobs(office: Office) -> None:
    """The oldest is shown, and its button cancels no other one."""
    gates = [office.start(name, number, 9) for number, name in enumerate(("First", "Second"), 1)]
    office.start("Third")
    assert office.texts() == ["First", "1 of 9 and 2 more"]
    office.click("Cancel")
    office.wait(lambda: len(office.worker.jobs) == 2)
    assert [gate.was_cancelled for gate in gates] == [True, False]
    assert office.texts() == ["Second", "2 of 9 and 1 more"]
    gates[1].is_open.set()
    office.wait(lambda: len(office.worker.jobs) == 1)
    assert office.texts() == ["Third"]


def test_long_name_of_a_job(office: Office) -> None:
    """It is cut off where the user can see it, and the message keeps its space."""
    office.start("Importing customers from a very long file name")
    assert office.texts() == ["Importing customers fro…"]


def test_window_does_not_jump_with_a_job(office: Office) -> None:
    """A short job would otherwise move the whole page up and down again."""
    office.window.status.show("Saved", MessageKind.SUCCESS)
    office.root.update()
    before = office.window.tabs.winfo_height()
    office.start("Importing", 1, 2)
    assert office.window.tabs.winfo_height() == before


def test_focus_after_a_job(office: Office) -> None:
    """The button disappears, and the keys must still do something."""
    gate = office.start("Importing")
    office.button("Cancel").focus_set()
    office.root.update()
    gate.is_open.set()
    office.wait(lambda: not office.worker.jobs)
    assert office.focused() == "Home"
    office.fields["Home"].focus_set()
    office.start("Importing").is_open.set()
    office.wait(lambda: not office.worker.jobs)
    assert office.root.focus_get() is office.fields["Home"]


# --- Close ---------------------------------------------------------------------------------


def close_with_windows(office: Office) -> None:
    """Send what Windows sends for the close button and for Alt+F4."""
    handle = wintypes.HWND(int(office.root.wm_frame(), 16))
    # WM_SYSCOMMAND with SC_CLOSE.
    ctypes.WinDLL("user32").PostMessageW(handle, 0x0112, 0xF060, 0)
    office.root.update()


def test_close_button_and_alt_f4(office: Office) -> None:
    """The jobs are stopped, and the window is gone."""
    gate = office.start("Importing")
    office.open_record()
    close_with_windows(office)
    assert not office.is_open()
    assert gate.was_cancelled
    with pytest.raises(RuntimeError):
        office.worker.submit_job("Late", gate.work, JobHandlers(lambda _: None, lambda _: None))


def test_record_refuses_to_close(office: Office) -> None:
    """Everything goes on as before, and the user can close the window later."""
    gate = office.start("Importing")
    page = office.open_record()
    questions: list[int] = []

    def refuse() -> bool:
        """Remember the question."""
        questions.append(1)
        return False

    page.answer = refuse
    close_with_windows(office)
    assert office.window.close() is False
    assert len(questions) == 2
    assert page.field.winfo_viewable()
    assert [job.cancelling for job in office.worker.jobs] == [False]
    office.click("Settings")
    assert office.fields["Settings"].winfo_viewable()
    page.answer = lambda: True
    assert office.window.close() is True
    assert not office.is_open()
    assert gate.was_cancelled


def test_close_twice(office: Office) -> None:
    """The second call does nothing, also while a record asks the user."""
    answers: list[bool] = []

    def ask() -> bool:
        """Receive another click on the close button before the user has answered."""
        answers.append(office.window.close())
        return True

    office.open_record().answer = ask
    assert office.window.close() is True
    assert answers == [False]
    assert office.window.close() is True


def test_window_disappears_at_once(office: Office, monkeypatch: pytest.MonkeyPatch) -> None:
    """A job can need a second to stop. The user would see a window that does not react."""
    close, seen = office.worker.close, []

    def look_and_close() -> None:
        """Remember what the user sees while the jobs stop."""
        seen.append(office.root.winfo_viewable())
        close()

    monkeypatch.setattr(office.worker, "close", look_and_close)
    assert office.window.close() is True
    assert seen == [False]


def test_window_closes_even_if_the_jobs_cannot(
    office: Office, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An empty window that cannot be closed any more would be worse than the error."""
    close = office.worker.close
    monkeypatch.setattr(office.worker, "close", lambda: [].pop())
    with pytest.raises(IndexError):
        office.window.close()
    assert not office.is_open()
    close()
