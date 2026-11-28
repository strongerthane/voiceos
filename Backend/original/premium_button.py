"""Premium rounded button widget with hover/press effects for VoiceOS UI.

tk.Button/Tkinter does not support rounded corners natively, so this widget
draws a rounded rectangle on a Canvas and overlays centered text. It provides
a modern, app-store-quality look with hover and active states.
"""

import tkinter as tk
from tkinter import font as tkfont
from typing import Callable, Optional


class PremiumButton(tk.Canvas):
    """A premium rounded button with hover and active states.

    Args:
        parent: Parent widget.
        text: Button label.
        command: Callback invoked on click/release.
        width: Button width in pixels.
        height: Button height in pixels.
        bg: Default background color.
        fg: Text color.
        hover_bg: Background color on mouse hover.
        active_bg: Background color when pressed.
        radius: Corner radius in pixels.
        font: (family, size, weight) tuple.
        cursor: Cursor name (e.g. "hand2").
        shadow: Whether to draw a drop shadow behind the button.
    """

    def __init__(
        self,
        parent,
        text: str = "",
        command: Optional[Callable] = None,
        width: int = 100,
        height: int = 36,
        bg: str = "#0061FF",
        fg: str = "#FFFFFF",
        hover_bg: str = "#0052CC",
        active_bg: str = "#004499",
        radius: int = 12,
        font=("Segoe UI", 10, "bold"),
        cursor: str = "hand2",
        shadow: bool = True,
        **kwargs,
    ):
        # Canvas is transparent by default; parent bg shows through.
        super().__init__(
            parent,
            width=width,
            height=height,
            highlightthickness=0,
            bd=0,
            bg=parent.cget("bg") if hasattr(parent, "cget") else kwargs.get("bg", "#08090d"),
        )
        self.command = command
        self.bg = bg
        self.fg = fg
        self.hover_bg = hover_bg
        self.active_bg = active_bg
        self.radius = radius
        self._text = text
        self._pressed = False
        self._shadow = shadow

        self.font = tkfont.Font(
            family=font[0],
            size=font[1],
            weight=font[2] if len(font) > 2 else "normal",
        )

        self._draw()

        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Configure>", self._on_resize)

        if cursor:
            self.configure(cursor=cursor)

    # ------------------------------------------------------------------
    # Drawing
    # ------------------------------------------------------------------
    def _draw(self):
        """Redraw the button (background + shadow + text)."""
        self.delete("all")
        w = self.winfo_width() or 100
        h = self.winfo_height() or 36
        r = min(self.radius, w // 2, h // 2)

        # Drop shadow (offset by 2px).
        if self._shadow:
            self._create_rounded_rect(2, 2, w, h, r, fill="#000000", outline="", stipple="gray50")

        # Main button face.
        self._create_rounded_rect(0, 0, w, h, r, fill=self.current_bg(), outline="")

        # Subtle inner highlight on top edge for a polished look.
        self._create_rounded_rect(0, 0, w, max(2, h // 4), r, fill="#FFFFFF", outline="", stipple="gray25")

        # Centered text.
        self.create_text(
            w // 2,
            h // 2,
            text=self._text,
            fill=self.fg,
            font=self.font,
            anchor="center",
        )

    def _create_rounded_rect(self, x1, y1, x2, y2, r, **kwargs):
        """Draw a rounded rectangle as a smooth polygon."""
        points = [
            x1 + r, y1,
            x2 - r, y1,
            x2, y1,
            x2, y1 + r,
            x2, y2 - r,
            x2, y2,
            x2 - r, y2,
            x1 + r, y2,
            x1, y2,
            x1, y2 - r,
            x1, y1 + r,
            x1, y1,
        ]
        return self.create_polygon(points, smooth=True, **kwargs)

    def current_bg(self):
        if self._pressed:
            return self.active_bg
        return self.hover_bg if getattr(self, "_hovered", False) else self.bg

    # ------------------------------------------------------------------
    # Event handlers
    # ------------------------------------------------------------------
    def _on_enter(self, event):
        self._hovered = True
        self._draw()

    def _on_leave(self, event):
        self._hovered = False
        self._pressed = False
        self._draw()

    def _on_press(self, event):
        self._pressed = True
        self._draw()

    def _on_release(self, event):
        was_pressed = self._pressed
        self._pressed = False
        self._hovered = True
        self._draw()
        if was_pressed and self.command:
            self.command()

    def _on_resize(self, event):
        self._draw()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def config(self, **kwargs):
        if "text" in kwargs:
            self._text = kwargs.pop("text")
        if "bg" in kwargs:
            self.bg = kwargs.pop("bg")
        if "fg" in kwargs:
            self.fg = kwargs.pop("fg")
        if "hover_bg" in kwargs:
            self.hover_bg = kwargs.pop("hover_bg")
        if "active_bg" in kwargs:
            self.active_bg = kwargs.pop("active_bg")
        if "radius" in kwargs:
            self.radius = kwargs.pop("radius")
        super().config(**kwargs)
        self._draw()

    def configure(self, **kwargs):
        self.config(**kwargs)

    def invoke(self):
        """Programmatically invoke the button's command."""
        if self.command:
            self.command()
