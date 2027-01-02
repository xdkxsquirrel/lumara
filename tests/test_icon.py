"""Checks the icon file, and that the windows of Lumara show it sharply."""

from __future__ import annotations

import ctypes
import importlib.util
import logging
import struct
import tkinter as tk
import zlib
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from types import ModuleType

import pytest

from color_checks import contrast
from lumara import app
from lumara.adapters.runtime import display
from lumara.adapters.runtime.display import name_program, show_icon
from lumara.adapters.runtime.paths import RunContext, resolve_paths
from lumara.ui.main_window import MainWindow
from real_starts import ICON, close_window, run_script
from window_icons import (
    BIG,
    SMALL,
    ScaledWindows,
    icon_of,
    load_icon,
    pixels_of,
    read_icon_file,
)

PACKAGING = Path(__file__).parents[1] / "packaging"
# The title bars of Windows 11 in both themes.
TITLE_BARS = ("#f3f3f3", "#202020")


@pytest.fixture(scope="module")
def pictures() -> dict[int, bytes]:
    """Return the pixels of each size in the icon file."""
    return read_icon_file(ICON.read_bytes())


@pytest.fixture(scope="module")
def script() -> ModuleType:
    """Return the script that makes the icon. It is no part of the package."""
    spec = importlib.util.spec_from_file_location("make_icon", PACKAGING / "make_icon.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# --- The file ------------------------------------------------------------------------------


def test_file_is_what_the_script_makes(script: ModuleType, pictures: dict[int, bytes]) -> None:
    """A changed logo or script needs a new icon. Each Python version packs a PNG differently."""
    made = script.make_icon((PACKAGING / "logo.png").read_bytes())
    assert read_icon_file(made) == pictures


def test_windows_reads_every_size(pictures: dict[int, bytes]) -> None:
    """Windows shows exactly the pixels from the file, and enlarges none of them."""
    # Title bar and Alt+Tab at 100%, 125%, 150%, 175%, and 200%, and a large symbol.
    assert list(pictures) == [16, 20, 24, 28, 32, 40, 48, 56, 64, 256]
    for size, pixels in pictures.items():
        icon = load_icon(str(ICON), size)
        assert icon
        assert pixels_of(icon) == (size, pixels)
        ctypes.WinDLL("user32").DestroyIcon(ctypes.c_void_p(icon))


def color_at(pixels: bytes, place: int) -> tuple[str, int]:
    """Return the color and the opacity of one pixel."""
    blue, green, red, opacity = pixels[place * 4 : place * 4 + 4]
    return f"#{red:02x}{green:02x}{blue:02x}", opacity


def test_background_is_transparent(pictures: dict[int, bytes]) -> None:
    """No size has a white box around the symbol, and none is empty or cut off."""
    for size, pixels in pictures.items():
        opacities = pixels[3::4]
        corners = (0, size - 1, size * (size - 1), size * size - 1)
        assert [opacities[corner] for corner in corners] == [0, 0, 0, 0]
        # The symbol covers a bit more than a third of the square, and reaches both sides.
        assert 0.33 < sum(opacities) / 255 / size**2 < 0.43
        assert any(opacities[0::size])
        assert any(opacities[size - 1 :: size])


def test_symbol_is_clear_at_the_smallest_size(pictures: dict[int, bytes]) -> None:
    """Both halves stay visible in the title bar of each theme."""
    pixels = pictures[16]
    solid = [color for color, opacity in map(color_at, [pixels] * 256, range(256)) if opacity > 200]
    blue = [color for color in solid if int(color[5:], 16) > int(color[1:3], 16)]
    orange = [color for color in solid if color not in blue]
    for half in (blue, orange):
        assert len(half) >= 15
        for title_bar in TITLE_BARS:
            # The light orange of the logo is close to white, so the blue half must carry it there.
            least = 1.3 if half is orange else 1.5
            assert min(contrast(color, title_bar) for color in half) > least


def test_no_white_is_left_at_the_edges(pictures: dict[int, bytes]) -> None:
    """A rest of the white paper would glow in a dark title bar."""
    # Below this opacity, rounding changes the color, and nobody sees it anyway.
    visible = 10
    for pixels in pictures.values():
        for blue, green, red, opacity in zip(*(pixels[i::4] for i in range(4)), strict=True):
            assert opacity < visible or min(blue, green, red) <= 150


# --- The script ----------------------------------------------------------------------------


def make_png(rows: list[bytes], layout: bytes = b"\x08\x02\x00\x00\x00") -> bytes:
    """Return a PNG file with these stored rows."""
    header = struct.pack(">II", 2, len(rows)) + layout
    result = b"\x89PNG\r\n\x1a\n"
    for kind, content in ((b"IHDR", header), (b"IDAT", zlib.compress(b"".join(rows)))):
        result += struct.pack(">I", len(content)) + kind + content + b"sum!"
    return result


def test_every_kind_of_stored_row_is_read(script: ModuleType) -> None:
    """A program that saves the logo again can choose a different kind for each row."""
    rows = [
        # As it is, then the differences to the left, above, to the middle, and to the nearest.
        bytes([0, 10, 20, 30, 40, 50, 60]),
        bytes([1, 1, 2, 3, 1, 1, 1]),
        bytes([2, 5, 5, 5, 250, 0, 1]),
        bytes([3, 1, 1, 1, 2, 2, 2]),
        # In the last pixel, the nearest ones are the one above, at the left, and in the corner.
        bytes([4, 1, 253, 254, 1, 1, 1]),
    ]
    assert script.read_png(make_png(rows), 5) == [
        [(10, 20, 30), (40, 50, 60)],
        [(1, 2, 3), (2, 3, 4)],
        [(6, 7, 8), (252, 3, 5)],
        [(4, 4, 5), (130, 5, 7)],
        [(5, 1, 3), (131, 2, 6)],
    ]


@pytest.mark.parametrize(
    ("logo", "message"),
    [
        (b"not a picture", "not a PNG file"),
        # With transparency, with 16 bits, and interlaced.
        (make_png([bytes(9)], b"\x08\x06\x00\x00\x00"), "8-bit RGB"),
        (make_png([bytes(13)], b"\x10\x02\x00\x00\x00"), "8-bit RGB"),
        (make_png([bytes(7)], b"\x08\x02\x00\x00\x01"), "8-bit RGB"),
    ],
)
def test_other_files_are_refused(logo: bytes, message: str, script: ModuleType) -> None:
    """The script would otherwise make an icon out of noise."""
    with pytest.raises(ValueError, match=message):
        script.read_png(logo, 1)


# --- The windows ---------------------------------------------------------------------------


def icons_of(window: tk.Misc) -> dict[int, tuple[int, bytes]]:
    """Return the size and the pixels of both icons of a window."""
    window_id = int(window.winfo_toplevel().wm_frame(), 16)
    return {place: pixels_of(icon_of(window_id, place)) for place in (SMALL, BIG)}


@pytest.mark.parametrize("percent", [100, 125, 150, 175, 200])
def test_every_window_has_a_sharp_icon(
    percent: int,
    hidden_desktop: None,
    pictures: dict[int, bytes],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """At each scale, Windows gets a picture in exactly the size that it needs."""
    windows = ScaledWindows(percent)
    original = display._open_library
    monkeypatch.setattr(
        display, "_open_library", lambda name: windows if name == "user32" else original(name)
    )
    small, big = windows.sizes.values()
    expected = {SMALL: (small, pictures[small]), BIG: (big, pictures[big])}
    seen = []

    def look(window: MainWindow) -> None:
        """Compare the icons of the main window, a second window, and a dialog."""
        root = window.tabs.winfo_toplevel()
        other, dialog = tk.Toplevel(root), tk.Toplevel(root)
        dialog.transient(root)
        dialog.resizable(False, False)
        root.update()
        seen.extend(icons_of(each) for each in (root, other, dialog))
        window.close()

    assert app.main([], on_ready=look) == app.EXIT_OK
    assert seen == [expected] * 3


def test_icon_comes_before_the_window_is_visible(
    hidden_desktop: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Otherwise, the taskbar would show the icon of Tk for a moment."""
    calls: list[tuple[str, bool]] = []

    def watch(window_id: int, path: Path) -> None:
        """Ask Windows about the window at this moment."""
        user, name = ctypes.WinDLL("user32"), ctypes.create_unicode_buffer(50)
        window = ctypes.c_void_p(window_id)
        user.GetClassNameW(window, name, len(name))
        calls.append((name.value, bool(user.IsWindowVisible(window))))
        assert path == ICON

    monkeypatch.setattr(app, "show_icon", watch)
    assert app.main([], on_ready=close_window) == app.EXIT_OK
    # The name of the frame around the window, and not of the area inside it.
    assert calls == [("TkTopLevel", False)]


@pytest.mark.parametrize(
    ("damage", "answer"),
    # ERROR_FILE_NOT_FOUND and ERROR_FILE_INVALID. For other content, Windows gives no reason.
    [
        (None, 2),
        (lambda data: b"", 1006),
        (lambda data: b"not an icon", 0),
        (lambda data: data[:9000], 0),
    ],
    ids=["missing", "empty", "other-file", "cut-off"],
)
def test_bad_icon_does_not_stop_the_start(
    damage: Callable[[bytes], bytes] | None,
    answer: int,
    hidden_desktop: None,
    tmp_path: Path,
    message_boxes: list[tuple[str, str]],
) -> None:
    """The log has a warning, and the window keeps the icon that it has."""
    assets = tmp_path / "bundle" / "assets"
    assets.mkdir(parents=True)
    if damage is not None:
        (assets / app.ICON_NAME).write_bytes(damage(ICON.read_bytes()))
    good = RunContext.current()
    context = replace(good, frozen=True, bundle_dir=tmp_path / "bundle")
    opened: list[dict[int, int]] = []

    def look(window: MainWindow) -> None:
        """Remember the icons of the window."""
        window_id = int(window.tabs.winfo_toplevel().wm_frame(), 16)
        opened.append({place: icon_of(window_id, place) for place in (SMALL, BIG)})
        window.close()

    # A good start first. Afterwards, the icons must not be a mix of two files.
    for each in (good, context):
        assert app.main([], each, look) == app.EXIT_OK
    assert opened[1] == opened[0]
    assert message_boxes == []
    log = (resolve_paths(context).logs_dir / "lumara.log").read_text(encoding="utf-8")
    warning = f" WARNING lumara.adapters.runtime.display Windows cannot use the icon: {answer}\n"
    assert log.count(" WARNING ") == log.count(warning) == 1


@pytest.mark.parametrize("error", [OSError, AttributeError])
def test_old_windows_is_no_problem(
    error: type[Exception], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Nothing here is worth a message to the user."""

    def refuse(name: str) -> ctypes.CDLL:
        """Fail like a Windows version without the library or the function."""
        raise error(name)

    monkeypatch.setattr(display, "_open_library", refuse)
    caplog.set_level(logging.DEBUG)
    name_program()
    show_icon(0, ICON)
    assert caplog.messages == []


NAME_PROGRAM = """
import ctypes

def show_name(window):
    name = ctypes.c_wchar_p()
    ask = ctypes.WinDLL("shell32").GetCurrentProcessExplicitAppUserModelID
    print(ask(ctypes.byref(name)), name.value)
    window.close()

sys.exit(app.main([], on_ready=show_name))
"""


def test_taskbar_knows_the_name(tmp_path: Path) -> None:
    """A run from source is otherwise grouped with Python. Windows keeps the name until the end."""
    result = run_script(tmp_path, NAME_PROGRAM)
    assert (result.returncode, result.stdout, result.stderr) == (0, "0 Lumara.Lumara\n", "")
