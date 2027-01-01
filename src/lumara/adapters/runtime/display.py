"""Settings of the Windows screen that Tkinter does not offer.

Nothing here is needed to work with Lumara. When Windows refuses or does not know a setting, the
window only looks a little worse, so no function raises an error.
"""

from __future__ import annotations

import ctypes
import logging

LOG = logging.getLogger(__name__)

# PROCESS_SYSTEM_DPI_AWARE: one scale for all screens. Tkinter does not change its sizes when a
# window moves to another screen, so a separate scale for each screen would give wrong sizes there.
_ONE_SCALE = 1
# E_ACCESSDENIED, as the signed number that ctypes returns. The setting was already made, for
# example by the .exe itself, and Windows allows it only once.
_ALREADY_SET = 0x80070005 - 2**32
# DWMWA_USE_IMMERSIVE_DARK_MODE, which Windows knows since Windows 10 version 2004.
_DARK_TITLE_BAR = 20


def use_full_resolution() -> None:
    """Draw at the real resolution of the screen. Call this before the first window exists.

    Otherwise, Windows enlarges a smaller picture on a screen with a scale above 100%, and all
    text looks blurry.
    """
    try:
        result = _open_library("shcore").SetProcessDpiAwareness(_ONE_SCALE)
    except (OSError, AttributeError):
        # Windows before version 8.1 has neither the library nor the function.
        LOG.info("This Windows version has no setting for the screen scale")
        return
    if result not in (0, _ALREADY_SET):
        LOG.warning("Windows did not accept the setting for the screen scale: %d", result)


def paint_title_bar(window_id: int, dark: bool) -> None:
    """Make the title bar of a window dark or light.

    Args:
        window_id: The number of the outer window, from `wm_frame()`. Windows refuses the number
            from `winfo_id()`, which is the area inside the title bar.
        dark: Whether the title bar is dark.
    """
    value = ctypes.c_int(dark)
    window = ctypes.c_void_p(window_id)
    try:
        set_attribute = _open_library("dwmapi").DwmSetWindowAttribute
    except (OSError, AttributeError):
        return
    # The result is ignored. An older Windows version refuses, and the title bar stays light.
    set_attribute(window, _DARK_TITLE_BAR, ctypes.byref(value), ctypes.sizeof(value))


def _open_library(name: str) -> ctypes.CDLL:
    """Return a library of Windows.

    Raises:
        OSError: If this Windows version does not have it.
        AttributeError: On another operating system.
    """
    return ctypes.WinDLL(name)
