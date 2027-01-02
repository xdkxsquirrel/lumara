r"""Makes `packaging/assets/lumara.ico` from the symbol in `packaging/logo.png`.

Run this again after the logo has changed, and commit both files:

    .venv\Scripts\python.exe packaging/make_icon.py

It uses the standard library only, so Lumara needs no image library. All numbers are whole, so
every version of Python makes the same pictures.
"""

from __future__ import annotations

import struct
import zlib
from collections.abc import Callable
from operator import mul
from pathlib import Path
from typing import NamedTuple

FOLDER = Path(__file__).parent
LOGO = FOLDER / "logo.png"
ICON = FOLDER / "assets" / "lumara.ico"

# Windows shows 16 pixels in a title bar and 32 for Alt+Tab at a scale of 100%, and up to 32 and 64
# at 200%. A size that is missing would look blurry. 256 is for large symbols on the desktop.
SIZES = (16, 20, 24, 28, 32, 40, 48, 56, 64, 256)
# Windows expects the largest picture as PNG, which needs a tenth of the space.
_PNG_FROM = 256

# The part of the logo with the symbol, without the name below it: left, top, right, bottom.
_SYMBOL = (336, 273, 688, 552)
_WHITE = 255
# The white of the logo is not quite even. This is less than any eye can see.
_NEARLY_WHITE = 6
# Every color of the symbol has one part below this. The palest pixel inside a stroke has 142. The
# file also has pale smudges next to some strokes, and they are no color of the symbol.
_PALEST = 150
# The logo has soft edges of up to three pixels, where the color is mixed with the white paper.
_EDGE = 3
# The tip of a stroke can be this far away from a pixel that has no white in it.
_FARTHEST = 12

Color = tuple[int, int, int]
Plane = list[list[int]]


class Cutout(NamedTuple):
    """A square picture without its background, one table for each part of the color.

    Red, green, and blue are already multiplied with the opacity. Otherwise, the invisible pixels
    would change the color of their neighbors when the picture shrinks.
    """

    red: Plane
    green: Plane
    blue: Plane
    opacity: Plane


def read_png(data: bytes, height: int) -> list[list[Color]]:
    """Return the first rows of a PNG file.

    Args:
        data: The content of the file.
        height: The number of rows. Reading is the slowest step, so leave out what nobody needs.

    Raises:
        ValueError: If the file is not a PNG with 8 bits for each of red, green, and blue.
    """
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("The logo is not a PNG file")
    place, packed, header = 8, b"", b""
    while place < len(data):
        length, kind = struct.unpack_from(">I4s", data, place)
        content = data[place + 8 : place + 8 + length]
        if kind == b"IHDR":
            header = content
        elif kind == b"IDAT":
            packed += content
        # Each part also has its length, its name, and a checksum, with four bytes each.
        place += length + 12
    width, _, *layout = struct.unpack(">IIBBBBB", header)
    if layout != [8, 2, 0, 0, 0]:
        raise ValueError("Save the logo as a PNG with 8-bit RGB, no transparency, not interlaced")
    raw, step = zlib.decompress(packed), width * 3 + 1
    rows: list[list[Color]] = []
    before = bytes(width * 3)
    for start in range(0, min(len(raw), height * step), step):
        before = _restore_row(raw[start], raw[start + 1 : start + step], before)
        rows.append(list(zip(before[::3], before[1::3], before[2::3], strict=True)))
    return rows


def _restore_row(method: int, row: bytes, above: bytes) -> bytes:
    """Undo how PNG stores a row, which is as the difference to the pixels around it."""
    guess = _GUESSES[method]
    # Three zeros on the left, because the first pixel has no neighbor there.
    result, above = bytearray(3), bytes(3) + above
    for i, difference in enumerate(row):
        result.append((difference + guess(result[i], above[i + 3], above[i])) % 256)
    return bytes(result[3:])


def _nearest(left: int, above: int, corner: int) -> int:
    """Return the neighbor that is most like the pixel, by the rule of the PNG format."""
    to_left, to_above = abs(above - corner), abs(left - corner)
    to_corner = abs(left + above - 2 * corner)
    if to_left <= to_above and to_left <= to_corner:
        return left
    return above if to_above <= to_corner else corner


# How PNG guesses a pixel from the ones at its left, above it, and in the corner between them. The
# number before each row says which guess it uses.
_GUESSES: tuple[Callable[[int, int, int], int], ...] = (
    lambda left, above, corner: 0,
    lambda left, above, corner: left,
    lambda left, above, corner: above,
    lambda left, above, corner: (left + above) // 2,
    _nearest,
)


def cut_out(logo: list[list[Color]]) -> Cutout:
    """Return the symbol in the middle of a square, without the white around and inside it."""
    left, top, right, bottom = _SYMBOL
    side = right - left
    margin = (side - (bottom - top)) // 2
    planes = Cutout(*([[0] * side for _ in range(side)] for _ in range(4)))
    offsets = sorted(
        (
            (x, y)
            for x in range(-_FARTHEST, _FARTHEST + 1)
            for y in range(-_FARTHEST, _FARTHEST + 1)
        ),
        key=lambda offset: (offset[0] ** 2 + offset[1] ** 2, offset),
    )
    pure = _find_pure(logo)
    for y in range(top, bottom):
        for x in range(left, right):
            if _is_white(logo[y][x]):
                continue
            near = next(((x + i, y + j) for i, j in offsets if (x + i, y + j) in pure), (x, y))
            color = logo[near[1]][near[0]]
            opacity = _find_opacity(logo[y][x], color)
            values = (*(part * opacity for part in color), opacity)
            for plane, value in zip(planes, values, strict=True):
                plane[y - top + margin][x - left] = value
    return planes


def _is_white(color: Color) -> bool:
    """Return True for a pixel of the background."""
    return min(color) >= _WHITE - _NEARLY_WHITE


def _find_pure(logo: list[list[Color]]) -> set[tuple[int, int]]:
    """Return the places in the symbol that are too far inside to have any white in them."""
    left, top, right, bottom = _SYMBOL
    inside = {
        (x, y) for y in range(top, bottom) for x in range(left, right) if min(logo[y][x]) < _PALEST
    }
    around = range(-_EDGE, _EDGE + 1)
    rows = {(x, y) for x, y in inside if all((x + i, y) in inside for i in around)}
    return {(x, y) for x, y in rows if all((x, y + i) in rows for i in around)}


def _find_opacity(mixed: Color, pure: Color) -> int:
    """Return how much of the pure color is in a mix with white, from 0 to 255."""
    share = sum((_WHITE - m) * (_WHITE - p) for m, p in zip(mixed, pure, strict=True))
    whole = sum((_WHITE - p) ** 2 for p in pure)
    return min(255, _divide(share * 255, whole))


def _divide(value: int, by: int) -> int:
    """Divide, and round to the nearest whole number."""
    return (2 * value + by) // (2 * by)


def shrink(picture: Cutout, size: int) -> bytes:
    """Return the picture with this many pixels on each side, as blue, green, red, and opacity."""
    side = len(picture.opacity)
    red, green, blue, opacity = (_shrink_plane(plane, size) for plane in picture)
    result = bytearray()
    for y in range(size):
        for x in range(size):
            total = opacity[y][x]
            parts = (_divide(plane[y][x], total or 1) for plane in (blue, green, red))
            result += bytes((*parts, _divide(total, side * side)))
    return bytes(result)


def _shrink_plane(plane: Plane, size: int) -> Plane:
    """Add up the pixels below each new pixel, first in the rows and then in the columns."""
    shares = _find_shares(len(plane), size)
    for _ in range(2):
        rows = [
            [sum(map(mul, row[first : first + len(parts)], parts)) for first, parts in shares]
            for row in plane
        ]
        plane = [list(column) for column in zip(*rows, strict=True)]
    return plane


def _find_shares(side: int, size: int) -> list[tuple[int, list[int]]]:
    """Return the first old pixel below each new one, and how much of each old pixel it covers.

    A pixel below two new ones counts for both in part. All shares of a new pixel add up to `side`.
    """
    result = []
    for new in range(size):
        start, end = new * side, (new + 1) * side
        old = range(start // size, (end + size - 1) // size)
        parts = [min(end, (i + 1) * size) - max(start, i * size) for i in old]
        result.append((old[0], parts))
    return result


def pack_bitmap(pixels: bytes, size: int) -> bytes:
    """Return a picture in the old format of Windows, with the last row first."""
    step = size * 4
    rows = [pixels[start : start + step] for start in range(0, len(pixels), step)]
    # Programs that do not know opacity use this second picture. Its rows end at 32 bits.
    mask_step = (size + 31) // 32 * 4
    mask = bytearray()
    for row in reversed(rows):
        bits = "".join("1" if opacity == 0 else "0" for opacity in row[3::4])
        mask += int(bits.ljust(mask_step * 8, "0"), 2).to_bytes(mask_step, "big")
    # The height counts both pictures.
    header = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    return header + b"".join(reversed(rows)) + bytes(mask)


def pack_png(pixels: bytes, size: int) -> bytes:
    """Return a picture as a PNG file."""
    raw = bytearray()
    for start in range(0, len(pixels), size * 4):
        row = pixels[start : start + size * 4]
        # Each row begins with the way it is stored, and 0 means without a change.
        raw.append(0)
        for i in range(0, len(row), 4):
            blue, green, red, opacity = row[i : i + 4]
            raw += bytes((red, green, blue, opacity))
    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    parts = ((b"IHDR", header), (b"IDAT", zlib.compress(bytes(raw), 9)), (b"IEND", b""))
    result = b"\x89PNG\r\n\x1a\n"
    for kind, content in parts:
        check = zlib.crc32(kind + content)
        result += struct.pack(">I", len(content)) + kind + content + struct.pack(">I", check)
    return result


def make_icon(logo: bytes) -> bytes:
    """Return the content of the icon file.

    Args:
        logo: The content of the logo file.
    """
    symbol = cut_out(read_png(logo, _SYMBOL[3]))
    pictures = []
    for size in SIZES:
        pack = pack_png if size >= _PNG_FROM else pack_bitmap
        pictures.append(pack(shrink(symbol, size), size))
    # The list at the beginning has 6 bytes, and 16 more for each picture.
    place = 6 + 16 * len(SIZES)
    entries = struct.pack("<HHH", 0, 1, len(SIZES))
    for size, picture in zip(SIZES, pictures, strict=True):
        # One byte is too small for 256, so the format uses 0 for it.
        side = size % 256
        entries += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(picture), place)
        place += len(picture)
    return entries + b"".join(pictures)


if __name__ == "__main__":
    ICON.write_bytes(make_icon(LOGO.read_bytes()))
    print(f"Wrote {ICON}")
