"""The main window: the sidebar with all areas, the tabs, and the status bar."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Sequence
from tkinter import ttk

from lumara.ui.record_tabs import RecordTabs
from lumara.ui.sidebar import Area, Sidebar
from lumara.ui.status_bar import StatusBar
from lumara.ui.worker import WorkerController

# 1100 x 720 pixels at 100% scale: a list with several columns fits beside the sidebar. All sizes
# are in points, which grow with the scale of the screen.
_WIDTH, _HEIGHT = "825p", "540p"
# 720 x 480 pixels at 100% scale. The sidebar, a job, and a short message still fit.
_MIN_WIDTH, _MIN_HEIGHT = "540p", "360p"
# One pixel at 100% scale.
_LINE = "0.75p"
# As high as the taskbar of Windows, which can be at any side of the screen.
_SCREEN_MARGIN = "36p"
# A little more than the title bar needs. Tk does not count it as a part of the window.
_TITLE_BAR = "24p"


class MainWindow:
    """Shows the areas, the open records, and what Lumara is doing.

    Apply the theme first. The window opens with the first area.

    Args:
        root: The window to fill.
        areas: The areas from top to bottom. Each of them must work, and not be a plan only.
        worker: Runs the jobs. It is closed together with the window.

    Attributes:
        tabs: The open records.
        status: The bar for messages.
        worker: Runs the jobs.
    """

    def __init__(self, root: tk.Tk, areas: Sequence[Area], worker: WorkerController) -> None:
        self._root = root
        self.worker = worker
        self._areas = {area.key: area for area in areas}
        self._pages: dict[str, ttk.Frame] = {}
        self._is_closed = False
        root.withdraw()
        root.title("Lumara")
        root.protocol("WM_DELETE_WINDOW", self.close)
        # The Tab key goes through the parts in this order.
        self._sidebar = Sidebar(root, areas, self.show_area)
        self.tabs = RecordTabs(root)
        self.status = StatusBar(root, worker)
        # Here, the first ones get their space first when the window is small.
        self.status.pack(side="bottom", fill="x")
        ttk.Frame(root, style="Line.TFrame", height=_LINE).pack(side="bottom", fill="x")
        self._sidebar.pack(side="left", fill="y")
        self.tabs.pack(side="left", fill="both", expand=True)
        self.show_area(areas[0].key)
        _place_window(root)
        root.deiconify()
        self._sidebar.focus_selected(areas[0].key)

    @property
    def area_keys(self) -> tuple[str, ...]:
        """The keys of all areas, from top to bottom."""
        return tuple(self._areas)

    def show_area(self, key: str) -> None:
        """Show an area in the first tab. It is built only once, and then keeps its content.

        Args:
            key: The key of the area. An error while it is built is raised again, and the area
                before it stays visible.
        """
        area = self._areas[key]
        if key not in self._pages:
            self._pages[key] = self._build_page(area)
        self.tabs.show_area(area.title, self._pages[key])
        self._sidebar.select(key)

    def close(self) -> bool:
        """Close the window and stop all jobs, unless an open record refuses.

        Returns:
            True if the window is closed.
        """
        if self._is_closed:
            return True
        if not self.tabs.close_all():
            return False
        self._is_closed = True
        # The jobs can need a moment to stop, and the window would not react any more.
        self._root.withdraw()
        try:
            self.worker.close()
        finally:
            self._root.destroy()
        return True

    def _build_page(self, area: Area) -> ttk.Frame:
        """Build an area in a frame of its own, so that nothing is left if it fails."""
        frame = ttk.Frame(self.tabs.area_parent)
        try:
            area.build(frame).pack(in_=frame, fill="both", expand=True)
        except BaseException:
            frame.destroy()
            raise
        return frame


def _place_window(root: tk.Tk) -> None:
    """Put the window in the middle of the screen. It is smaller on a small screen."""
    margin, title_bar = root.winfo_pixels(_SCREEN_MARGIN), root.winfo_pixels(_TITLE_BAR)
    free_width = root.winfo_screenwidth() - 2 * margin
    free_height = root.winfo_screenheight() - 2 * margin - title_bar
    width = min(root.winfo_pixels(_WIDTH), free_width)
    height = min(root.winfo_pixels(_HEIGHT), free_height)
    root.minsize(
        min(root.winfo_pixels(_MIN_WIDTH), width), min(root.winfo_pixels(_MIN_HEIGHT), height)
    )
    left = margin + (free_width - width) // 2
    top = margin + (free_height - height) // 2
    root.geometry(f"{width}x{height}+{left}+{top}")
