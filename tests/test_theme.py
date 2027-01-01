"""Checks the real colors of real widgets in both themes."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable, Mapping
from tkinter import font, ttk

import pytest

from color_checks import MINIMUM_SHAPE_CONTRAST, MINIMUM_TEXT_CONTRAST, contrast
from lumara.engine.settings import Theme
from lumara.ui.palettes import PALETTES, Palette
from lumara.ui.styles import Sizes, mix, ttk_styles
from lumara.ui.theme import ThemeManager
from window_pixels import find_same_colors, show_unseen, take_picture

# The soft edge of a letter can have the same gray in both themes by chance. A forgotten line or
# area has far more pixels.
CHANCE_PIXELS = 4
BOTH_DIRECTIONS = [
    pytest.param([Theme.LIGHT, Theme.DARK], id="to-dark"),
    pytest.param([Theme.DARK, Theme.LIGHT], id="to-light"),
]


class TitleBars:
    """Stands in for the function of Windows, and remembers the last color of each window."""

    def __init__(self) -> None:
        self.dark: dict[int, bool] = {}

    def paint(self, window_id: int, dark: bool) -> None:
        """Remember the color."""
        self.dark[window_id] = dark

    def is_dark(self, window: tk.Tk | tk.Toplevel) -> bool | None:
        """Return the color of a window as it is now, or None when it was never painted."""
        return self.dark.get(int(window.wm_frame(), 16))


@pytest.fixture
def title_bars() -> TitleBars:
    """Return title bars that were not painted yet."""
    return TitleBars()


@pytest.fixture
def themes(tk_root: tk.Tk, title_bars: TitleBars) -> ThemeManager:
    """Return a theme manager for the hidden main window."""
    return ThemeManager(tk_root, title_bars.paint)


# --- Every ttk widget, in every state ------------------------------------------------------


def make_field(kind: type[ttk.Entry]) -> Callable[[tk.Misc], ttk.Widget]:
    """Return a function that makes a field with text in it."""

    def make(parent: tk.Misc) -> ttk.Widget:
        """Make the field."""
        field = kind(parent, width=8)
        field.insert(0, "Text")
        return field

    return make


def make_notebook(parent: tk.Misc) -> ttk.Widget:
    """Make pages with a selected, a normal, and a disabled tab."""
    notebook = ttk.Notebook(parent, width=200, height=40)
    for state in ("normal", "normal", "disabled"):
        notebook.add(ttk.Frame(notebook), text="Tab", state=state)
    return notebook


def make_tree(parent: tk.Misc) -> ttk.Widget:
    """Make a list with headings, a selected row, and rows that can be opened."""
    tree = ttk.Treeview(parent, columns=("status",), height=4)
    tree.heading("#0", text="Name")
    for is_open in (True, False):
        row = tree.insert("", "end", text="Row", values=("Open",), open=is_open)
        tree.insert(row, "end", text="Row", values=("New",))
    tree.selection_set(tree.get_children()[1])
    return tree


def make_scrollbar(parent: tk.Misc) -> ttk.Widget:
    """Make a scroll bar with a handle in the middle."""
    scrollbar = ttk.Scrollbar(parent, orient="horizontal")
    scrollbar.set(0.3, 0.6)
    return scrollbar


def make_panes(parent: tk.Misc) -> ttk.Widget:
    """Make two areas with a line between them that the user can move."""
    panes = ttk.Panedwindow(parent, orient="horizontal", width=120, height=30)
    for _ in range(2):
        panes.add(ttk.Frame(panes, width=50))
    return panes


BUTTON_STATES = ("", "active", "pressed active", "focus", "disabled")
FIELD_STATES = ("", "focus", "readonly", "active", "disabled", "pressed")
CHOICE_STATES = (
    "!alternate",
    "!alternate selected",
    "alternate",
    "!alternate active",
    "!alternate focus",
    "!alternate disabled",
    "selected disabled",
    "!alternate pressed",
)
BAR_STATES = ("", "active", "pressed", "disabled")
# How to make each widget, and the states in which it can look different.
WIDGETS: Mapping[str, tuple[Callable[[tk.Misc], ttk.Widget], tuple[str, ...]]] = {
    "Button": (lambda parent: ttk.Button(parent, text="Text"), BUTTON_STATES),
    "Accent.Button": (
        lambda parent: ttk.Button(parent, text="Text", style="Accent.TButton"),
        BUTTON_STATES,
    ),
    "Area.Button": (
        lambda parent: ttk.Button(parent, text="Text", style="Area.TButton"),
        BUTTON_STATES,
    ),
    "Selected.Area.Button": (
        lambda parent: ttk.Button(parent, text="Text", style="Selected.Area.TButton"),
        BUTTON_STATES,
    ),
    "Menubutton": (lambda parent: ttk.Menubutton(parent, text="Text"), BUTTON_STATES),
    "Checkbutton": (lambda parent: ttk.Checkbutton(parent, text="Text"), CHOICE_STATES),
    "Radiobutton": (lambda parent: ttk.Radiobutton(parent, text="Text"), CHOICE_STATES),
    "Entry": (make_field(ttk.Entry), FIELD_STATES),
    "Combobox": (make_field(ttk.Combobox), FIELD_STATES),
    "Spinbox": (make_field(ttk.Spinbox), FIELD_STATES),
    "Frame": (lambda parent: ttk.Frame(parent, width=20, height=20), ("",)),
    "Sidebar.Frame": (
        lambda parent: ttk.Frame(parent, width=20, height=20, style="Sidebar.TFrame"),
        ("",),
    ),
    "Line.Frame": (
        lambda parent: ttk.Frame(parent, width=20, height=20, style="Line.TFrame"),
        ("",),
    ),
    "Mark.Frame": (
        lambda parent: ttk.Frame(parent, width=20, height=20, style="Mark.TFrame"),
        ("",),
    ),
    "Label": (lambda parent: ttk.Label(parent, text="Text"), ("", "disabled")),
    "Labelframe": (lambda parent: ttk.Labelframe(parent, text="Text", width=90, height=40), ("",)),
    "Notebook": (make_notebook, ("",)),
    "Panedwindow": (make_panes, ("",)),
    "Progressbar": (lambda parent: ttk.Progressbar(parent, value=40), ("",)),
    "Scale": (lambda parent: ttk.Scale(parent, value=0.4), BAR_STATES),
    "Scrollbar": (make_scrollbar, BAR_STATES),
    "Separator": (lambda parent: ttk.Separator(parent), ("",)),
    "Sizegrip": (lambda parent: ttk.Sizegrip(parent), ("",)),
    "Treeview": (make_tree, ("", "focus", "disabled")),
}


def fill_window(root: tk.Tk) -> dict[str, ttk.Widget]:
    """Put each widget into the window once for each state, and return them by description."""
    widgets: dict[str, ttk.Widget] = {}
    for row, (name, (make, states)) in enumerate(WIDGETS.items()):
        for column, state in enumerate(states):
            widget = make(root)
            widget.grid(row=row, column=column, sticky="ew", padx=2, pady=2)
            widget.state(state.split())
            widgets[f"{name} {state}".strip()] = widget
    return widgets


def find_unchanged(
    root: tk.Tk, themes: ThemeManager, widgets: Mapping[str, ttk.Widget]
) -> dict[str, dict[str, int]]:
    """Return the colors of each widget that are the same in both themes."""
    pictures = []
    for theme in Theme:
        themes.apply(theme)
        show_unseen(root)
        pictures.append(take_picture(root))
    unchanged = {}
    for name, widget in widgets.items():
        same = find_same_colors(widget, pictures[0], pictures[1])
        if same.total() > CHANCE_PIXELS:
            unchanged[name] = dict(same)
    return unchanged


def test_every_ttk_widget_is_checked() -> None:
    """A widget that Tkinter adds later is noticed here."""
    kinds = {name for name in ttk.__all__ if isinstance(getattr(ttk, name), type)}
    # These are a class without a look of its own, and two that are made of other widgets.
    kinds -= {"Widget", "Style", "LabeledScale", "OptionMenu"}
    # Older names for the same widgets.
    kinds -= {"LabelFrame", "PanedWindow"}
    assert kinds == {name for name in WIDGETS if "." not in name}


def test_no_color_of_the_base_theme_is_left(tk_root: tk.Tk, themes: ThemeManager) -> None:
    """Both themes have no color in common, so each pixel must change."""
    assert find_unchanged(tk_root, themes, fill_window(tk_root)) == {}


@pytest.mark.parametrize("name", ["Button", "Entry pressed", "Treeview disabled"])
def test_check_finds_a_forgotten_color(name: str, tk_root: tk.Tk, themes: ThemeManager) -> None:
    """One thin line that stays beige is enough, also at the edges of a window on a small screen."""
    tk_root.maxsize(400, 300)
    widgets = fill_window(tk_root)
    line = tk.Frame(tk_root, background="#dcdad5", height=1)
    line.place(in_=widgets[name], x=0, y=5, width=20)
    assert find_unchanged(tk_root, themes, widgets) == {name: {"#dcdad5": 20}}


def test_check_refuses_a_widget_outside_the_picture(tk_root: tk.Tk) -> None:
    """It would otherwise say that all is well without having seen the widget."""
    inside = ttk.Label(tk_root, text="Text")
    inside.pack()
    show_unseen(tk_root)
    picture = take_picture(tk_root)
    find_same_colors(inside, picture, picture)
    for x, y in ((picture.width - 5, 0), (0, picture.height - 5), (-5, 0), (0, -5)):
        outside = ttk.Label(tk_root, text="Text")
        outside.place(x=x, y=y)
        tk_root.update()
        with pytest.raises(AssertionError, match="cut off"):
            find_same_colors(outside, picture, picture)


# --- Classic widgets -----------------------------------------------------------------------

# What each widget must show, as the names of Palette fields.
CLASSIC_COLORS: Mapping[str, Mapping[str, str]] = {
    "Toplevel": {"background": "canvas"},
    "Canvas": {"background": "canvas", "selectbackground": "accent"},
    "Text": {
        "background": "surface",
        "foreground": "text",
        "insertbackground": "text",
        "selectbackground": "accent",
        "selectforeground": "on_accent",
        # A selection in a text without the keyboard focus must stay readable as well.
        "inactiveselectbackground": "accent",
        "highlightbackground": "border",
        "highlightcolor": "accent",
    },
    "Listbox": {
        "background": "surface",
        "foreground": "text",
        "selectbackground": "accent",
        "selectforeground": "on_accent",
        "highlightbackground": "border",
        "highlightcolor": "accent",
    },
    "Menu": {
        "background": "surface",
        "foreground": "text",
        "activebackground": "accent",
        "activeforeground": "on_accent",
        "selectcolor": "text",
    },
}


def check_colors(widget: tk.Misc, kind: str, palette: Palette) -> None:
    """Fail unless a widget shows the colors of the palette."""
    for option, field in CLASSIC_COLORS[kind].items():
        assert str(widget.cget(option)) == getattr(palette, field), f"{kind} {option}"


@pytest.mark.parametrize("order", BOTH_DIRECTIONS)
@pytest.mark.parametrize("kind", CLASSIC_COLORS)
def test_classic_widget_changes(
    kind: str, order: list[Theme], tk_root: tk.Tk, themes: ThemeManager
) -> None:
    """Widgets that were open before the change and new ones look the same."""
    before = getattr(tk, kind)(ttk.Frame(tk_root))
    for theme in [*order, *order]:
        themes.apply(theme)
        new = getattr(tk, kind)(ttk.Frame(tk_root))
        check_colors(before, kind, PALETTES[theme])
        check_colors(new, kind, PALETTES[theme])
        assert themes.palette == PALETTES[theme]


def test_windows_of_any_class_change(tk_root: tk.Tk, themes: ThemeManager) -> None:
    """The main window has the name of the program as its class."""
    dialog = tk.Toplevel(tk_root, class_="Dialog")
    for theme in (Theme.LIGHT, Theme.DARK):
        themes.apply(theme)
        assert tk_root.cget("background") == PALETTES[theme].canvas
        assert dialog.cget("background") == PALETTES[theme].canvas


@pytest.mark.parametrize("order", BOTH_DIRECTIONS)
def test_list_of_an_open_combobox_changes(
    order: list[Theme], tk_root: tk.Tk, themes: ThemeManager
) -> None:
    """Tk makes this list the first time it opens, and Tkinter does not know it."""

    def list_colors(combobox: ttk.Combobox) -> tuple[str, str]:
        """Return the background and the text color of the list."""
        popdown = tk_root.tk.call("ttk::combobox::PopdownWindow", combobox)
        call = tk_root.tk.call
        background = call(f"{popdown}.f.l", "cget", "-background")
        return str(background), str(call(f"{popdown}.f.l", "cget", "-foreground"))

    themes.apply(order[0])
    combobox = ttk.Combobox(tk_root, values=["One"])
    for theme in [*order, *order]:
        themes.apply(theme)
        expected = (PALETTES[theme].surface, PALETTES[theme].text)
        assert list_colors(combobox) == expected
        assert list_colors(ttk.Combobox(tk_root)) == expected


def test_drawing_follows_the_theme(tk_root: tk.Tk, themes: ThemeManager) -> None:
    """Two events together reach a drawing that is visible, and one in a tab nobody has opened."""
    themes.apply(Theme.LIGHT)
    notebook = ttk.Notebook(tk_root)
    notebook.pack()
    drawn: dict[str, Palette] = {}
    for name in ("open tab", "other tab"):
        canvas = tk.Canvas(notebook)
        notebook.add(canvas, text=name)
        for event in ("<Map>", "<<ThemeChanged>>"):
            canvas.bind(event, lambda _, name=name: drawn.update({name: themes.palette}))
    show_unseen(tk_root)
    assert drawn == {"open tab": PALETTES[Theme.LIGHT]}
    themes.apply(Theme.DARK)
    tk_root.update()
    assert drawn == {"open tab": PALETTES[Theme.DARK]}
    notebook.select(1)
    tk_root.update()
    assert drawn == dict.fromkeys(("open tab", "other tab"), PALETTES[Theme.DARK])


# --- Readable text -------------------------------------------------------------------------


@pytest.mark.parametrize("theme", Theme)
def test_text_is_readable_in_every_state(
    theme: Theme, tk_root: tk.Tk, themes: ThemeManager
) -> None:
    """The colors for hover and pressed are calculated, so the palette test does not see them."""
    themes.apply(theme)
    style = ttk.Style(tk_root)
    names = ["TLabel", "TButton", "Accent.TButton", "TMenubutton", "TCheckbutton", "TRadiobutton"]
    names += ["TNotebook.Tab", "Treeview", "Treeview.Heading"]
    names += ["Area.TButton", "Selected.Area.TButton"]
    names += ["Info.TLabel", "Success.TLabel", "Warning.TLabel", "Error.TLabel"]
    names += ["Title.TLabel", "Muted.TLabel"]
    for name in names:
        for state in ((), ("active",), ("pressed", "active"), ("focus",), ("selected",)):
            text = style.lookup(name, "foreground", state)
            background = style.lookup(name, "background", state)
            assert contrast(text, background) >= MINIMUM_TEXT_CONTRAST, (name, state)
    for name in ("TEntry", "TCombobox", "TSpinbox"):
        for state in ((), ("focus",), ("readonly",)):
            text = style.lookup(name, "foreground", state)
            background = style.lookup(name, "fieldbackground", state)
            assert contrast(text, background) >= MINIMUM_TEXT_CONTRAST, (name, state)


@pytest.mark.parametrize("theme", Theme)
def test_edges_are_visible(theme: Theme, tk_root: tk.Tk, themes: ThemeManager) -> None:
    """A field or button can be found, and the one with the keyboard focus stands out."""
    themes.apply(theme)
    style = ttk.Style(tk_root)
    canvas = PALETTES[theme].canvas
    for name in ("TButton", "TMenubutton", "TEntry", "TCombobox", "TSpinbox"):
        normal = style.lookup(name, "bordercolor")
        focus = style.lookup(name, "bordercolor", ("focus",))
        assert contrast(normal, canvas) >= MINIMUM_SHAPE_CONTRAST, name
        assert focus == PALETTES[theme].accent != normal, name
    assert str(style.lookup("TButton", "relief")) == "raised", "clam draws no edge without it"


def test_mix() -> None:
    """Both ends and the middle are exact."""
    assert mix("#102030", "#ffffff", 0) == "#102030"
    assert mix("#102030", "#ffffff", 1) == "#ffffff"
    assert mix("#000000", "#ff8040", 0.5) == "#804020"


# --- Fonts and sizes -----------------------------------------------------------------------


@pytest.mark.parametrize("points", [6, 9, 14, 30])
def test_rows_are_tall_enough(points: int, tk_root: tk.Tk, themes: ThemeManager) -> None:
    """A larger font, from the screen scale or the Windows text settings, is not cut off."""
    normal = font.nametofont("TkDefaultFont", tk_root)
    for name in ("TkDefaultFont", "TkTextFont"):
        font.nametofont(name, tk_root).configure(size=points)
    themes.apply(Theme.LIGHT)
    height = int(str(ttk.Style(tk_root).lookup("Treeview", "rowheight")))
    assert normal.metrics("linespace") < height <= 2 * normal.metrics("linespace") + 10


@pytest.mark.parametrize("scale", [1.0, 1.25, 1.5, 2.0, 3.0])
def test_sizes_follow_the_screen(
    scale: float, tk_root: tk.Tk, set_scale: Callable[[float], None], themes: ThemeManager
) -> None:
    """Boxes, arrows, and spaces grow together with the text."""
    set_scale(scale)
    themes.apply(Theme.LIGHT)
    style = ttk.Style(tk_root)
    for name, option, size in (
        ("TCheckbutton", "indicatorsize", 13),
        ("TScrollbar", "arrowsize", 13),
        ("TEntry", "padding", 4),
    ):
        # Half a pixel can be rounded either way, and the scale itself is not quite exact.
        assert abs(int(str(style.lookup(name, option))) - size * scale) < 0.51, name


def test_sizes_never_disappear() -> None:
    """A thin line stays visible at every scale."""
    assert Sizes(0.1, 15).pixels(1) == 1


def test_only_windows_fonts_are_used(tk_root: tk.Tk, themes: ThemeManager) -> None:
    """A person who needs larger text sets it once in Windows."""
    styles = ttk_styles(PALETTES[Theme.LIGHT], Sizes(1.0, 15))
    fonts = {
        style["configure"]["font"] for style in styles.values() if "font" in style["configure"]
    }
    assert fonts == {"TkDefaultFont", "TkHeadingFont"}
    assert fonts <= set(font.names(tk_root))
    assert str(tk.Text(tk_root).cget("font")) == "TkTextFont"


def test_menu_has_no_dashed_line(tk_root: tk.Tk, themes: ThemeManager) -> None:
    """Tk would offer to turn each menu into a small window."""
    assert int(tk.Menu(tk_root).cget("tearoff")) == 0


# --- Title bars ----------------------------------------------------------------------------


def test_every_title_bar_changes(
    tk_root: tk.Tk, themes: ThemeManager, title_bars: TitleBars
) -> None:
    """Open windows change at once. A later one needs no call from the screen that opens it."""
    show_unseen(tk_root)
    first = tk.Toplevel(tk_root)
    first.attributes("-alpha", 0)
    tk_root.update()
    for theme in (Theme.DARK, Theme.LIGHT, Theme.DARK):
        themes.apply(theme)
        later = tk.Toplevel(tk_root)
        later.attributes("-alpha", 0)
        tk_root.update()
        expected = theme is Theme.DARK
        assert [title_bars.is_dark(window) for window in (tk_root, first, later)] == [expected] * 3


@pytest.mark.parametrize(
    "change",
    [
        lambda dialog, root: dialog.transient(root),
        lambda dialog, root: dialog.resizable(False, False),
        lambda dialog, root: dialog.attributes("-toolwindow", True),
    ],
    ids=["dialog", "fixed-size", "small-title"],
)
def test_title_bar_survives_a_new_window_number(
    change: Callable[[tk.Toplevel, tk.Tk], None],
    tk_root: tk.Tk,
    themes: ThemeManager,
    title_bars: TitleBars,
) -> None:
    """Windows makes a new window for each of these changes, and it starts with a light title."""
    show_unseen(tk_root)
    themes.apply(Theme.DARK)
    dialog = tk.Toplevel(tk_root)
    dialog.attributes("-alpha", 0)
    tk_root.update()
    number = dialog.wm_frame()
    change(dialog, tk_root)
    tk_root.update()
    assert dialog.wm_frame() != number, "this change no longer needs a test"
    assert title_bars.is_dark(dialog) is True
