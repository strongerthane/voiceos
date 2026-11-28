"""Crosshair overlay for screen pointer mode — absolute screen coordinates with visual feedback."""

import tkinter as tk


class ScreenPointerOverlay:
    """Borderless, topmost, transparent overlay showing a crosshair at screen coordinates."""

    CROSSHAIR_COLOR = '#ff0000'
    CROSSHAIR_SIZE = 24
    CROSSHAIR_THICKNESS = 2

    def __init__(self, root):
        self._root = root
        self._window = None
        self._canvas = None
        self._label = None
        self._after_id = None

    def show(self, x, y, text=None, duration_ms=None):
        """Show crosshair at absolute screen coordinates (x, y)."""
        self.hide()

        self._window = tk.Toplevel(self._root)
        self._window.overrideredirect(True)
        self._window.attributes('-topmost', True)
        self._window.attributes('-transparentcolor', '#000000')
        self._window.configure(bg='#000000')

        size = self.CROSSHAIR_SIZE
        mid = size // 2

        self._canvas = tk.Canvas(
            self._window, width=size, height=size,
            bg='#000000', highlightthickness=0, bd=0
        )
        self._canvas.pack()

        # Vertical and horizontal crosshair lines
        self._canvas.create_line(mid, 0, mid, size, fill=self.CROSSHAIR_COLOR, width=self.CROSSHAIR_THICKNESS)
        self._canvas.create_line(0, mid, size, mid, fill=self.CROSSHAIR_COLOR, width=self.CROSSHAIR_THICKNESS)
        # Center dot
        self._canvas.create_oval(mid - 3, mid - 3, mid + 3, mid + 3, fill=self.CROSSHAIR_COLOR, outline='')

        # Position so crosshair center is exactly at (x, y)
        self._window.geometry(f'{size}x{size}+{x - mid}+{y - mid}')

        # Coordinate label below the crosshair
        if text:
            self._label = tk.Label(
                self._window, text=text, bg=self.CROSSHAIR_COLOR, fg='white',
                font=('Segoe UI', 9, 'bold'), padx=4, pady=2
            )
            self._label.place(x=0, y=size + 2)

        # Click-through: the overlay must not intercept input
        self._window.attributes('-disabled', True)
        self._window.lift()

        if duration_ms:
            self._after_id = self._window.after(duration_ms, self.hide)

    def flash(self, x, y, text='Clicked', duration_ms=300):
        """Flash confirmation at the click location."""
        self.show(x, y, text=text, duration_ms=duration_ms)

    def hide(self):
        if self._after_id is not None:
            try:
                self._root.after_cancel(self._after_id)
            except (ValueError, tk.TclError):
                pass
            self._after_id = None
        if self._window is not None:
            try:
                self._window.destroy()
            except tk.TclError:
                pass
            self._window = None
        self._canvas = None
        self._label = None
