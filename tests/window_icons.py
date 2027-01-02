"""Reads icon files, and the icons that Windows really has for a window."""

from __future__ import annotations

import ctypes
import struct
import zlib
from collections.abc import Callable
from ctypes import wintypes
from typing import Any

# GCLP_HICONSM for the title bar, and GCLP_HICON for Alt+Tab
SMALL, BIG = -34, -14


class _IconInfo(ctypes.Structure):
    """ICONINFO of Windows."""

    _fields_ = [
        ("is_icon", wintypes.BOOL),
        ("x", wintypes.DWORD),
        ("y", wintypes.DWORD),
        ("mask", ctypes.c_void_p),
        ("color", ctypes.c_void_p),
    ]


def read_icon_file(data: bytes) -> dict[int, bytes]:
    """Return the pixels of each size as blue, green, red, and opacity, from the first row on."""
    pictures = {}
    _, kind, count = struct.unpack_from("<HHH", data)
    assert kind == 1, "This is not an icon"
    for number in range(count):
        entry = struct.unpack_from("<BBBBHHII", data, 6 + 16 * number)
        length, place = entry[6:]
        content = data[place : place + length]
        assert len(content) == length
        size = entry[0] or 256
        pictures[size] = (_read_png if size == 256 else _read_bitmap)(content, size)
    return pictures


def _read_bitmap(content: bytes, size: int) -> bytes:
    """Return the pixels of a picture in the old format, where the last row comes first."""
    assert struct.unpack_from("<IiiHH", content) == (40, size, size * 2, 1, 32)
    step = size * 4
    return b"".join(content[40 + row * step :][:step] for row in reversed(range(size)))


def _read_png(content: bytes, size: int) -> bytes:
    """Return the pixels of a PNG file, if its rows are stored without a change."""
    parts, place = {}, 8
    while place < len(content):
        length, kind = struct.unpack_from(">I4s", content, place)
        parts[kind] = content[place + 8 : place + 8 + length]
        place += length + 12
    assert struct.unpack(">IIBB", parts[b"IHDR"][:10]) == (size, size, 8, 6)
    raw, step = zlib.decompress(parts[b"IDAT"]), size * 4 + 1
    result = bytearray()
    for start in range(0, len(raw), step):
        assert raw[start] == 0
        row = bytearray(raw[start + 1 : start + step])
        row[0::4], row[2::4] = row[2::4], row[0::4]
        result += row
    return bytes(result)


def load_icon(path: str, size: int) -> int | None:
    """Let Windows read one size of an icon file, and return the number of the icon."""
    load = ctypes.WinDLL("user32").LoadImageW
    load.restype = ctypes.c_void_p
    # IMAGE_ICON and LR_LOADFROMFILE
    number: int | None = load(None, ctypes.c_wchar_p(path), 1, size, size, 0x10)
    return number


def icon_of(window_id: int, place: int) -> int:
    """Return the number of the icon that all windows of this kind share."""
    read = ctypes.WinDLL("user32").GetClassLongPtrW
    read.restype = ctypes.c_void_p
    return read(ctypes.c_void_p(window_id), place) or 0


def pixels_of(icon: int) -> tuple[int, bytes]:
    """Return the size and the pixels of an icon of Windows, in the order of `read_icon_file`."""
    user, graphics = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    user.GetDC.restype = ctypes.c_void_p
    info = _IconInfo()
    assert user.GetIconInfo(ctypes.c_void_p(icon), ctypes.byref(info))
    picture = ctypes.c_void_p(info.color)
    screen = ctypes.c_void_p(user.GetDC(None))
    try:
        header = bytearray(struct.pack("<IiiHHIIiiII", 40, *[0] * 10))
        buffer = (ctypes.c_char * len(header)).from_buffer(header)
        # Without room for pixels, Windows only fills in the size.
        assert graphics.GetDIBits(screen, picture, 0, 0, None, buffer, 0)
        width, height = struct.unpack_from("<ii", header, 4)
        assert width == abs(height)
        pixels = ctypes.create_string_buffer(width * width * 4)
        wanted = struct.pack("<IiiHHIIiiII", 40, width, -width, 1, 32, 0, 0, 0, 0, 0, 0)
        assert graphics.GetDIBits(screen, picture, 0, width, pixels, wanted, 0) == width
    finally:
        user.ReleaseDC(None, screen)
        for bitmap in (info.mask, info.color):
            graphics.DeleteObject(ctypes.c_void_p(bitmap))
    return width, pixels.raw


class ScaledWindows:
    """Stands in for `user32` on a screen with another scale.

    Args:
        percent: The scale of the screen.
    """

    def __init__(self, percent: int) -> None:
        self._user = ctypes.WinDLL("user32", use_last_error=True)
        self.sizes = {49: 16 * percent // 100, 11: 32 * percent // 100}

    def GetSystemMetrics(self, number: int) -> int:  # noqa: N802
        """Return the size that Windows needs for an icon."""
        return self.sizes[number]

    def __getattr__(self, name: str) -> Callable[..., Any]:
        """Return every other function of Windows."""
        function: Callable[..., Any] = getattr(self._user, name)
        return function
