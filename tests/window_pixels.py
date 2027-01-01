"""Reads the colors that a window really shows.

Asking a ttk style for its colors is not enough. Where a style leaves one out, Tk draws a color
that is built in, and the style does not mention it.
"""

from __future__ import annotations

import ctypes
import struct
import tkinter as tk
from collections import Counter
from ctypes import wintypes
from dataclasses import dataclass

# PW_CLIENTONLY and PW_RENDERFULLCONTENT: without the title bar, and also when nobody can see it.
_CONTENT_ONLY = 1 | 2
# Red, green, and blue. The fourth byte of a pixel has no meaning here.
_COLOR_BITS = 0xFFFFFF


@dataclass(frozen=True)
class Picture:
    """The content of a window.

    Attributes:
        width: The number of pixels in a row.
        height: The number of rows.
        pixels: All pixels, row by row, as 0xRRGGBB.
    """

    width: int
    height: int
    pixels: tuple[int, ...]


def show_unseen(root: tk.Tk) -> None:
    """Open a window for a test without showing it to the person at the computer.

    Tk draws only windows that are open. This one is fully transparent and left of the screen.
    """
    root.attributes("-alpha", 0)
    root.update_idletasks()
    # Tk cuts a window off at the size of the screen, and the one on GitHub is small.
    root.maxsize(root.winfo_reqwidth(), root.winfo_reqheight())
    root.geometry("+-4000+0")
    root.deiconify()
    root.update()


def take_picture(root: tk.Tk) -> Picture:
    """Return what an open window shows. It may be covered, transparent, or outside the screen."""
    root.update()
    user, graphics = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    # ctypes would cut these numbers off after 32 bits.
    user.GetDC.restype = graphics.CreateCompatibleDC.restype = ctypes.c_void_p
    graphics.CreateCompatibleBitmap.restype = graphics.SelectObject.restype = ctypes.c_void_p
    width, height = root.winfo_width(), root.winfo_height()
    screen = ctypes.c_void_p(user.GetDC(None))
    memory = ctypes.c_void_p(graphics.CreateCompatibleDC(screen))
    bitmap = ctypes.c_void_p(graphics.CreateCompatibleBitmap(screen, width, height))
    before = ctypes.c_void_p(graphics.SelectObject(memory, bitmap))
    window = wintypes.HWND(int(root.wm_frame(), 16))
    assert user.PrintWindow(window, memory, _CONTENT_ONLY), "Windows could not draw the window"
    graphics.SelectObject(memory, before)
    # A BITMAPINFOHEADER: 32 bits for each pixel. The negative height puts the first row on top.
    header = struct.pack("<IiiHHIIiiII", 40, width, -height, 1, 32, 0, 0, 0, 0, 0, 0)
    buffer = (ctypes.c_uint32 * (width * height))()
    assert graphics.GetDIBits(memory, bitmap, 0, height, buffer, header, 0) == height
    graphics.DeleteObject(bitmap)
    graphics.DeleteDC(memory)
    user.ReleaseDC(None, screen)
    return Picture(width, height, tuple(pixel & _COLOR_BITS for pixel in buffer))


def find_same_colors(widget: tk.Misc, first: Picture, second: Picture) -> Counter[str]:
    """Return the colors of a widget that did not change between two pictures, with their number.

    Fails when the widget is not completely in the pictures, because nothing could be said about
    the rest of it.
    """
    root = widget.winfo_toplevel()
    left = widget.winfo_rootx() - root.winfo_rootx()
    top = widget.winfo_rooty() - root.winfo_rooty()
    for picture in (first, second):
        assert 0 <= left <= picture.width - widget.winfo_width(), f"{widget} is cut off"
        assert 0 <= top <= picture.height - widget.winfo_height(), f"{widget} is cut off"
    same: Counter[str] = Counter()
    for y in range(top, top + widget.winfo_height()):
        for index in range(y * first.width + left, y * first.width + left + widget.winfo_width()):
            if first.pixels[index] == second.pixels[index]:
                same[f"#{first.pixels[index]:06x}"] += 1
    return same
