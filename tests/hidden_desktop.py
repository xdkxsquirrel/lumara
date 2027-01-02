"""Keeps test windows away from the person at the computer, and from other tests.

Only one program can have the keyboard focus. A test that needs it would take it from the person,
whose next key presses then go to an invisible window. Two test runs at the same time would also
take it from each other. Windows can have several desktops, each with a focus of its own.
"""

from __future__ import annotations

import ctypes
import os
from ctypes import wintypes

# GENERIC_ALL: everything that a program can do on its normal desktop.
_ALL_RIGHTS = 0x10000000
# The number of the process keeps two test runs apart.
DESKTOP_NAME = f"lumara-tests-{os.getpid()}"


def use_hidden_desktop() -> None:
    """Open all later windows of this thread on a desktop that nobody sees.

    Call this before the first window. Windows removes the desktop when the program ends.

    Raises:
        OSError: If Windows refuses it. The thread may have a window already.
    """
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.CreateDesktopW.restype = wintypes.HANDLE
    created = user.CreateDesktopW(DESKTOP_NAME, None, None, 0, _ALL_RIGHTS, None)
    desktop = wintypes.HANDLE(created)
    if not desktop or not user.SetThreadDesktop(desktop):
        raise ctypes.WinError(ctypes.get_last_error())
    # Windows would look for its help with Asian keyboards, which does not run on this desktop,
    # and wait two seconds for it at almost every new window. 0 stands for this thread.
    ctypes.WinDLL("imm32").ImmDisableIME(0)
