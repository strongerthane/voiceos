"""Compact, desktop-integrated VoiceOS overlay.

This is the active user interface used by ``ui_engine_final``. It keeps the
original VoiceAssistant contract but moves it to a small borderless bar that
expands only while VoiceOS is listening or working.
"""

from __future__ import annotations

import re
import threading
import time
from typing import Any, Dict, Optional
import tkinter as tk
from PIL import ImageTk
from aperture_renderer import ApertureRenderer
import ctypes
from ctypes import wintypes

# --- Desktop control (screen pointer) ---
from desktop_control import DesktopController, desktop_intent
from desktop_ui import review_action
from screen_pointer_overlay import ScreenPointerOverlay
from premium_button import PremiumButton

# --- Adopted VoiceOS architecture modules ---
from config.config_manager import load_config
from core.event_bus import get_event_bus
from core.orchestrator import get_orchestrator
from core.guardrails.guardrails import get_guardrail_engine
from audio.voice_pipeline import VoicePipeline
from tts.engine_factory import get_default_engine, create_engine
from interrupt.interrupt_controller import get_interrupt_controller
from core.session_shell import get_session_shell
from core.distributed.worker import get_worker
from sandbox.sandbox import get_sandbox


# ------------------------------------------------------------------
# System-wide global hotkeys via RegisterHotKey.
# More reliable than WH_KEYBOARD_LL low-level hooks on this machine.
# Runs in a daemon thread with a message-only window and GetMessage loop.
# ------------------------------------------------------------------
_user32 = ctypes.windll.user32
_kernel32 = ctypes.windll.kernel32

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004

# Hotkey IDs
HK_CAD = 1   # Ctrl+Alt+D  -> voice-to-text
HK_CSD = 2   # Ctrl+Shift+D -> voice-to-action
HK_ESC = 3   # Esc -> toggle screen-highlight (illumination)

VK_D = 0x44
VK_ESCAPE = 0x1B

_hotkey_hwnd = None
_hotkey_thread = None
_hotkey_stop = threading.Event()


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("style", wintypes.UINT),
        ("lpfnWndProc", ctypes.c_void_p),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HCURSOR),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
        ("hIconSm", wintypes.HICON),
    ]


def _hotkey_thread_fn(root, on_hotkey):
    """Create a message-only window, register global hotkeys, and pump messages.

    ``on_hotkey(hotkey_id)`` is called on the Tk thread (via root.after) when a
    registered hotkey is pressed.
    """
    global _hotkey_hwnd

    hinst = _kernel32.GetModuleHandleW(None)
    class_name = "VoiceOSHotkeyWnd"

    wndclass = WNDCLASSEXW()
    wndclass.cbSize = ctypes.sizeof(wndclass)
    wndclass.lpfnWndProc = ctypes.c_void_p(ctypes.cast(_user32.DefWindowProcW, ctypes.c_void_p).value)
    wndclass.hInstance = hinst
    wndclass.lpszClassName = class_name

    if not _user32.RegisterClassExW(ctypes.byref(wndclass)):
        err = _kernel32.GetLastError()
        print(f"[VoiceOS] RegisterClassExW failed (error {err})", flush=True)
        return

    _hotkey_hwnd = _user32.CreateWindowExW(
        0, class_name, "VoiceOSHotkey", 0,
        0, 0, 0, 0,
        0, 0, hinst, 0,
    )
    if not _hotkey_hwnd:
        err = _kernel32.GetLastError()
        print(f"[VoiceOS] CreateWindowExW failed (error {err})", flush=True)
        return

    # Register global hotkeys (work regardless of which window has focus).
    registered = []
    for hid, mods, vk in (
        (HK_CAD, MOD_CONTROL | MOD_ALT, VK_D),
        (HK_CSD, MOD_CONTROL | MOD_SHIFT, VK_D),
        (HK_ESC, 0, VK_ESCAPE),
    ):
        if _user32.RegisterHotKey(_hotkey_hwnd, hid, mods, vk):
            registered.append(hid)
        else:
            err = _kernel32.GetLastError()
            print(f"[VoiceOS] RegisterHotKey id={hid} failed (error {err})", flush=True)

    print(f"[VoiceOS] Global hotkeys registered: {registered}", flush=True)

    msg = wintypes.MSG()
    while not _hotkey_stop.is_set():
        ret = _user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
        if ret == 0:  # WM_QUIT
            break
        if ret == -1:  # error
            continue
        if msg.message == WM_HOTKEY:
            root.after(0, lambda hid=msg.wParam: on_hotkey(hid))
        _user32.TranslateMessage(ctypes.byref(msg))
        _user32.DispatchMessageW(ctypes.byref(msg))

    # Unregister and clean up.
    for hid in (HK_CAD, HK_CSD, HK_ESC):
        try:
            _user32.UnregisterHotKey(_hotkey_hwnd, hid)
        except Exception:
            pass
    if _hotkey_hwnd:
        _user32.DestroyWindow(_hotkey_hwnd)
        _hotkey_hwnd = None
    try:
        _user32.UnregisterClassW(class_name, hinst)
    except Exception:
        pass
    print("[VoiceOS] Hotkey thread stopped", flush=True)


def _stop_hotkey_thread():
    """Signal the hotkey thread to stop."""
    _hotkey_stop.set()
    # Post a quit message to unblock GetMessageW if it is blocked.
    if _hotkey_hwnd:
        _user32.PostMessageW(_hotkey_hwnd, 0x0012, 0, 0)  # WM_QUIT


class VoiceOSUI:
    """A compact floating VoiceOS interface with listening/task states."""

    IDLE_SIZE = (236, 30)
    ACTIVE_SIZE = (340, 42)
    CONFIRM_SIZE = (380, 262)
    RESULT_SIZE = (380, 220)
    TASK_SIZE = (380, 92)
    TEXT_SIZE = (440, 128)
    TOP_MARGIN = 0
    KEY_COLOR = "#000001"
    PANEL = "#08090d"
    PANEL_LIGHT = "#11131b"
    HEADER = "#181b26"
    BORDER = "#2a3040"
    TEXT = "#f7f8fc"
    MUTED = "#a8afbd"
    ELECTRIC_CYAN = "#00E5FF"
    VIBRANT_BLUE = "#0061FF"
    NEON_VIOLET = "#8A2BE2"
    MAGENTA = "#FF1B6B"
    GREEN = "#66e6c4"
    RED = "#ff8a99"

    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.theme = config.get("theme", "dark")
        self.background_color = self.PANEL
        self.text_color = config.get("text_color", self.TEXT)
        self.accent_color = config.get("accent_color", self.ELECTRIC_CYAN)
        self.assistant = None
        self.current_mode = "compact"
        self.is_compact = True
        self.is_expanded = False
        self.ui_state = "idle"
        self.status_card_hidden = True
        self._level = 0.0
        self._phase = 0.0
        self._status_message = "Ready when you are"
        self._status_kind = "info"
        self._pending_command: Optional[str] = None
        self._active_request = ""
        self._drag_origin: Optional[tuple[int, int]] = None
        self._collapse_job = None
        self._resize_job = None
        self._text_mode = False
        self._renderer = ApertureRenderer()
        self._scene = None
        self._frame_photo = None
        self._display_level = 0.0
        self._last_tick = time.perf_counter()
        self._hover_action = None
        self._focus_action = None
        self._native = None
        self._last_box_key = None

        # Global hotkey state (RegisterHotKey; works without focus).
        self._hotkey_stop = threading.Event()

        # Toggle state for Esc screen-highlight (RegisterHotKey fires on
        # press only, so we toggle rather than detect hold).
        self._esc_toggle = False

        # Chord edge-detection state (prevents rapid-fire re-triggering).
        self._cad_active = False   # Ctrl+Alt+D -> voice-to-text
        self._csd_active = False   # Ctrl+Shift+D -> voice-to-action

        # Screen-highlight (Esc toggle) mode: fullscreen transparent overlay
        # with a small laser-pointer dot that follows the mouse. When the user
        # circles an area, the bounding box is captured as screen context so a
        # subsequent voice command can reference "what I just circled".
        self._highlight_active = False
        self._highlight_overlay = None
        self._highlight_canvas = None
        self._highlight_job = None
        self._overlay_bg = None
        self._trail_points = []

        self._screen_context = None   # {"box": (x1,y1,x2,y2), "center": (cx,cy), "image_b64": str}
        self.HIGHLIGHT_COLOR = "#00CED1"   # turquoise / transparent blue
        # Per-frame canvas item IDs — updated in-place via coords, not delete+recreate.
        self._dot_item = None
        self._tail_item = None
        # Change detection + adaptive interval (proxeen-style speed).
        self._last_mouse_pos = None
        self._redraw_interval = 33   # ms, starts at ~30fps
        self._min_interval = 16      # ~60fps when moving fast
        self._max_interval = 66      # ~15fps when still

        # --- Adopted architecture modules ---
        self.cfg = load_config()                       # YAML config + env overrides
        self.bus = get_event_bus()                     # async event bus
        self.orch = get_orchestrator()                 # request lifecycle + metrics
        self.guardrails = get_guardrail_engine(        # safety policies
            safety_mode=self.cfg.get("guardrails", "safety_mode", "warn"),
            blocked_domains=self.cfg.get("guardrails", "blocked_domains", []),
            require_confirmation=self.cfg.get("guardrails", "require_confirmation", False),
        )
        self.voice_pipeline = VoicePipeline(           # capture → VAD → STT
            on_level=self._set_level_threadsafe,
        )
        self.tts_engine = get_default_engine()         # SAPI TTS (zero install)
        self.interrupt = get_interrupt_controller()    # barge-in / stop
        self.session = get_session_shell()             # wake word + session
        self.worker = get_worker()                     # distributed workers
        self.sandbox = get_sandbox()                   # isolated execution

        from native_glass import enable_dpi_awareness
        enable_dpi_awareness()
        self.root = tk.Tk()

        # --- Screen pointer overlay + DesktopController (wired into production) ---
        self._desktop_overlay = ScreenPointerOverlay(self.root)
        self._desktop_controller = DesktopController(overlay=self._desktop_overlay)

        self.root.title(config.get("window_title", "VoiceOS"))
        self.root.configure(bg=self.KEY_COLOR)
        self.root.overrideredirect(True)
        self.root.wm_attributes("-topmost", True)
        try:
            self.root.wm_attributes("-transparentcolor", self.KEY_COLOR)
        except tk.TclError:
            pass
        try:
            self.root.wm_attributes("-alpha", 1.0)
        except tk.TclError:
            pass
        self.root.bind("<Return>", self._activate_action)
        self.root.bind("<Tab>", self._tab_action)
        self.root.bind("<space>", lambda event: self._activate_action(event)
                       if self.ui_state == "confirm" else None)
        self.root.bind("<Control-t>", self._show_text_command)
        # Voice shortcuts (Ctrl+Alt+D voice-to-text, Ctrl+Shift+D voice-to-action)
        # and screen-highlight (Esc toggle) are handled system-wide by the
        # RegisterHotKey hotkey thread started below. Tk key bindings do not
        # fire on this borderless transparent window, so they are intentionally
        # omitted. (Esc is registered globally below; do not bind it here.)
        self.root.focus_force()
        self._start_hotkey()

        self.canvas = tk.Canvas(self.root, bg=self.KEY_COLOR, highlightthickness=0,
                                bd=0, takefocus=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.bind("<Button-1>", self._on_canvas_click)
        self.canvas.bind("<Motion>", self._on_pointer)
        self.canvas.bind("<Leave>", lambda _event: setattr(self, "_hover_action", None))
        self.canvas.bind("<ButtonPress-3>", self._start_drag)
        self.canvas.bind("<B3-Motion>", self._drag)

        # Retained public widgets keep integration with the existing main/test
        # code, but they live inside the expanded overlay rather than a window.
        self.command_entry = tk.Entry(self.root, bd=0, relief=tk.FLAT,
                                      bg=self.PANEL_LIGHT, fg=self.TEXT,
                                      insertbackground=self.TEXT,
                                      font=("Segoe UI", 10))
        self.run_button = PremiumButton(self.root, text="Run", command=self._on_run_command,
                                        width=44, height=28,
                                        bg="#303c56", fg="#ffffff",
                                        hover_bg="#465676", active_bg="#2a3348",
                                        radius=8, font=("Segoe UI", 9, "bold"),
                                        shadow=False)
        self.mic_button = PremiumButton(self.root, text="Mic", command=self._on_mic_command,
                                        width=44, height=28,
                                        bg=self.HEADER, fg=self.TEXT,
                                        hover_bg=self.BORDER, active_bg="#2a3040",
                                        radius=8, font=("Segoe UI", 9),
                                        shadow=False)
        self._entry_window = self.canvas.create_window(210, 128, window=self.command_entry,
                                                        width=168, height=28,
                                                        state="hidden")
        self._run_window = self.canvas.create_window(376, 128, window=self.run_button,
                                                      width=44, height=28, state="hidden")
        self._mic_window = self.canvas.create_window(447, 128, window=self.mic_button,
                                                      width=44, height=28, state="hidden")

        # Compatibility status objects used by current feedback integrations.
        self.status_card = tk.Frame(self.root, bg=self.PANEL)
        self.status_text = tk.Label(self.status_card, text="", bg=self.PANEL, fg=self.TEXT)
        self.transcript = tk.Text(self.root, height=1, state=tk.DISABLED)
        self._position_window(*self.IDLE_SIZE)
        self.root.update_idletasks()
        try:
            from native_glass import LayeredGlass
            self._native = LayeredGlass(self.root)
        except (OSError, AttributeError):
            pass
        self.root.bind("<Destroy>", self._release_native, add="+")
        self.root.focus_force()

        # Start system-wide global hotkey thread (RegisterHotKey daemon thread
        # with a message-only window). Works regardless of which window has focus.
        self._hotkey_thread = threading.Thread(target=self._run_hotkey_thread, daemon=True)
        self._hotkey_thread.start()

        self._draw()
        self.root.after(33, self._tick)

    def _position_window(self, width: int, height: int):
        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()
        x = max(16, (screen_width - width) // 2)
        y = self.TOP_MARGIN
        self.root.geometry(f"{width}x{height}+{x}+{y}")
        self.canvas.config(width=width, height=height)

    def _animate_to_size(self, width: int, height: int):
        """Ease the overlay between its compact and active dimensions."""
        if self._resize_job:
            self.root.after_cancel(self._resize_job)
        self.root.update_idletasks()
        start_width = max(1, self.root.winfo_width())
        start_height = max(1, self.root.winfo_height())
        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()

        def step(frame: int):
            progress = frame / 12
            eased = 1 - (1 - progress) ** 3
            current_width = round(start_width + (width - start_width) * eased)
            current_height = round(start_height + (height - start_height) * eased)
            x = max(16, (screen_width - current_width) // 2)
            y = self.TOP_MARGIN
            self.root.geometry(f"{current_width}x{current_height}+{x}+{y}")
            self.canvas.config(width=current_width, height=current_height)
            self._draw()
            if frame < 12:
                self._resize_job = self.root.after(16, lambda: step(frame + 1))
            else:
                self._resize_job = None

        step(1)

    def _draw(self):
        width = max(1, self.root.winfo_width())
        height = max(1, self.root.winfo_height())
        render_width, render_height = self._target_size()
        recipient, subject, body = self._confirm_details()
        frame = self._renderer.render(
            render_width, render_height, self.ui_state, self._phase, self._display_level,
            recipient=recipient, subject=subject, body=body,
            request=self._active_request,
            message=self._status_message, hover=self._hover_action,
            focus=self._focus_action, text_mode=self._text_mode,
        )
        # Cache the final material once per state, rather than rebuilding its
        # high-resolution geometry at every intermediate animation size.
        if width != render_width:
            frame = frame.resize((width, render_height))
        if height != render_height:
            frame = frame.crop((0, 0, width, height))
        visible = self._text_mode and self.ui_state != "confirm"
        native_drawn = False
        if self._native and not visible:
            try:
                self._native.present(frame)
                native_drawn = True
            except OSError as exc:
                print(f"Native glass fallback: {exc}")
                self._native.disable()
                self._native.close()
                self._native = None
                self.root.wm_attributes("-transparentcolor", self.KEY_COLOR)
        if not native_drawn:
            if self._native and self._native.active:
                self._native.disable()
                self.root.wm_attributes("-transparentcolor", self.KEY_COLOR)
            self._frame_photo = ImageTk.PhotoImage(frame)
            if self._scene is None:
                self._scene = self.canvas.create_image(0, 0, image=self._frame_photo, anchor="nw")
                self.canvas.tag_lower(self._scene)
            else:
                self.canvas.itemconfigure(self._scene, image=self._frame_photo)
        for item in (self._entry_window, self._run_window, self._mic_window):
            self.canvas.itemconfigure(item, state="normal" if visible else "hidden")
        if visible:
            self.canvas.coords(self._entry_window, width / 2 - 54, 91)
            self.canvas.coords(self._run_window, width / 2 + 60, 91)
            self.canvas.coords(self._mic_window, width / 2 + 115, 91)

    def _release_native(self, event):
        if event.widget is self.root and self._native:
            self._native.close()
            self._native = None
        self._stop_hotkey()

    def _on_pointer(self, event):
        self._hover_action = self._action_at(event.x, event.y)
        self.canvas.configure(cursor="hand2" if self._hover_action or self.ui_state == "idle" else "")

    def _action_at(self, x, y):
        if self.ui_state == "confirm":
            for action, (left, top, right, bottom) in self._renderer.controls(self.root.winfo_width()).items():
                if left <= x <= right and top <= y <= bottom:
                    return action
        return None

    def _tab_action(self, _event=None):
        if self.ui_state == "confirm":
            self._focus_action = "cancel" if self._focus_action == "approve" else "approve"
            self._draw()
            return "break"

    def _activate_action(self, _event=None):
        if self.ui_state == "confirm":
            if self._focus_action == "approve":
                self._approve_pending()
            elif self._focus_action == "cancel":
                self._cancel_pending()
            return "break"
        self._on_run_command()
        return "break"

    @staticmethod
    def _extract_recipient(command: str) -> str:
        match = re.search(r"\bto\s+(.+?)(?:\s+(?:about|subject|with|saying)\b|$)", command, re.I)
        if not match:
            return "Recipient to be resolved"
        recipient = match.group(1).strip()
        return recipient if "@" in recipient else recipient.title()

    @staticmethod
    def _extract_subject(command: str) -> str:
        match = re.search(r"\b(?:about|subject)\s+(.+?)(?:\s+(?:saying|with body)\b|$)", command, re.I)
        return match.group(1).strip() if match else "Draft requested by voice"

    @staticmethod
    def _extract_body(command: str) -> str:
        match = re.search(r"\b(?:saying|with body)\s+(.+)$", command, re.I)
        return match.group(1).strip() if match else ""

    def _confirm_details(self) -> tuple[str, str, str]:
        """Extract general confirmation details for any pending action.

        Returns (recipient, subject, body) where:
          - recipient = the target/app being acted on
          - subject = short description of what will happen
          - body = fuller description shown below
        """
        cmd = self._pending_command or ""
        if not cmd:
            return ("", "", "Review before continuing.")

        # Try email-style extraction first (works for email confirmations)
        recipient = self._extract_recipient(cmd)
        subject = self._extract_subject(cmd)
        body = self._extract_body(cmd)

        # If no email-style parts found, use the whole command as the action
        if not recipient and not subject and not body:
            recipient = cmd
            subject = "Execute this command"
            body = "Review the action before continuing."
        elif recipient and not subject:
            subject = f"Act on {recipient}"
            body = body or f"This will run: {cmd}"
        elif subject and not recipient:
            recipient = "Action"
            body = body or f"This will run: {cmd}"

        return (recipient, subject, body)

    def _tick(self):
        started = time.perf_counter()
        self._phase += min(.1, started - self._last_tick)
        self._last_tick = started
        self._display_level += (self._level - self._display_level) * .24

        self._draw()
        delay = max(10, 33 - round((time.perf_counter() - started) * 1000))
        self.root.after(delay, self._tick)

    def _set_state(self, state: str, message: str, kind: str = "info"):
        if self._collapse_job:
            self.root.after_cancel(self._collapse_job)
            self._collapse_job = None
        self.ui_state = state
        self._hover_action = None
        self._focus_action = None
        self._status_message = message
        self._status_kind = kind
        self.status_text.config(text=message)
        self.status_card_hidden = state == "idle"
        self.current_mode = "compact" if state == "idle" else "expanded"
        self.is_compact = state == "idle"
        self.is_expanded = not self.is_compact
        self._animate_to_size(*self._target_size())
        self._draw()

    def _target_size(self):
        return (self.IDLE_SIZE if self.ui_state == "idle" else self.CONFIRM_SIZE if self.ui_state == "confirm"
                else self.RESULT_SIZE if self.ui_state in {"complete", "error"}
                else self.TEXT_SIZE if self._text_mode
                else self.TASK_SIZE if self._active_request and self.ui_state in {"thinking", "executing"}
                else self.ACTIVE_SIZE)

    def _collapse(self):
        self._text_mode = False
        self._active_request = ""
        self._set_state("idle", "Ready when you are")

    def _schedule_collapse(self, milliseconds: int = 2600):
        self._collapse_job = self.root.after(milliseconds, self._collapse)

    def _on_canvas_click(self, event):
        self.root.focus_set()
        if self.ui_state == "confirm":
            action = self._action_at(event.x, event.y)
            if action == "approve":
                self._approve_pending()
            elif action == "cancel":
                self._cancel_pending()
            return
        if self.ui_state in {"complete", "error"}:
            # Dismiss the result card so it doesn't linger on screen.
            self._collapse()
            return
        if self.ui_state == "idle":
            self._on_mic_command()

    def _start_drag(self, event):
        self._drag_origin = (event.x_root, event.y_root)

    def _drag(self, event):
        if not self._drag_origin:
            return
        dx = event.x_root - self._drag_origin[0]
        dy = event.y_root - self._drag_origin[1]
        x, y = self.root.winfo_x() + dx, self.root.winfo_y() + dy
        self.root.geometry(f"+{x}+{y}")
        self._drag_origin = (event.x_root, event.y_root)

    def _set_level_threadsafe(self, level: float):
        self.root.after(0, lambda: setattr(self, "_level", level))

    def set_mode(self, mode: str):
        if mode not in {"compact", "expanded"}:
            return
        if mode == "compact":
            self._collapse()
        elif self.ui_state == "idle":
            self._set_state("thinking", "Ready for a command")

    def set_mode_compact(self):
        self.set_mode("compact")

    def set_mode_expanded(self):
        self.set_mode("expanded")

    def toggle_mode(self) -> str:
        self.set_mode("expanded" if self.is_compact else "compact")
        return self.current_mode

    toggle_expanded_mode = toggle_mode

    def show_status_card(self, message: str, card_type: str = "success"):
        state = "complete" if card_type == "success" else "error" if card_type == "error" else "thinking"
        self._set_state(state, message, card_type)
        # Give the user enough time to read the full response before collapsing.
        # Clicking anywhere on the card dismisses it immediately.
        self._schedule_collapse(8000 if state in {"complete", "error"} else 10000)

    def animate_ui_element(self, element: str, effect: str = "fade", duration: float = 0.5):
        self._draw()

    def trigger_animation(self, event: str, duration: float = 1.0):
        self.animate_ui_element(event, "fade", duration)

    def trigger_voice_feedback(self):
        self._set_state("listening", "Speak naturally — I’m listening")

    def attach_assistant(self, assistant):
        self.assistant = assistant
        return self

    def _show_text_command(self, _event=None):
        if self.ui_state == "confirm":
            return "break"
        self._text_mode = True
        self._set_state("thinking", "Type a request")
        self._draw()
        self.command_entry.focus_set()
        return "break"

    def _on_run_command(self):
        text = self.command_entry.get().strip()
        if text:
            self._text_mode = False
            self.command_entry.delete(0, tk.END)
            self.handle_command(text)

    def _on_mic_command(self):
        if self.ui_state == "listening":
            return
        self._text_mode = False
        self._set_state("listening", "Speak naturally — I’m listening")
        threading.Thread(target=self._mic_worker, daemon=True).start()

    def _voice_to_text(self):
        """Listen and insert transcribed text into the command entry without executing."""
        print(f"[VoiceOS] _voice_to_text called ui_state={self.ui_state}", flush=True)
        if self.ui_state in ("listening", "confirm"):
            print("[VoiceOS] _voice_to_text blocked by ui_state", flush=True)
            return
        self._text_mode = True
        self._set_state("listening", "Speak — text will appear in the bar")
        print("[VoiceOS] starting _mic_worker(execute=False)", flush=True)
        threading.Thread(target=self._mic_worker, args=(False,), daemon=True).start()

    def _voice_to_action(self):
        """Listen and immediately execute the transcribed command."""
        print(f"[VoiceOS] _voice_to_action called ui_state={self.ui_state}", flush=True)
        if self.ui_state in ("listening", "confirm"):
            print("[VoiceOS] _voice_to_action blocked by ui_state", flush=True)
            return
        self._text_mode = False
        self._set_state("listening", "Speak naturally — I’m listening")
        print("[VoiceOS] starting _mic_worker(execute=True)", flush=True)
        threading.Thread(target=self._mic_worker, args=(True,), daemon=True).start()

    def _on_mic_command(self):
        if self.ui_state in ("listening", "confirm"):
            return
        self._text_mode = False
        self._set_state("listening", "Speak naturally — I’m listening")
        threading.Thread(target=self._mic_worker, args=(True,), daemon=True).start()

    def _mic_worker(self, execute: bool = True):
        try:
            text = self.voice_pipeline.listen(on_level=self._set_level_threadsafe)
        except Exception as exc:
            print(f"mic error: {exc}")
            text = None
        finally:
            # Allow the hotkey to fire again after the voice session ends.
            self._cad_active = False
            self._csd_active = False

        # Capture screen context (what the user circled) if highlight mode is
        # active or was recently used. This gets sent with the voice command.
        screen_context = None
        if self._screen_context is not None:
            screen_context = self._screen_context
        elif self._highlight_active and self._trail_points:
            xs = [p[0] for p in self._trail_points]
            ys = [p[1] for p in self._trail_points]
            screen_context = {
                "box": (min(xs), min(ys), max(xs), max(ys)),
                "center": (
                    (min(xs) + max(xs)) / 2,
                    (min(ys) + max(ys)) / 2,
                ),
            }

        if text:
            self.root.after(0, lambda: self._handle_voice_result(text, execute, screen_context))
        else:
            self.root.after(0, lambda: self.show_status_card("No speech was captured. Try again when ready.", "error"))

    def _handle_voice_result(self, text: str, execute: bool, screen_context: Optional[Dict[str, Any]] = None):
        if execute:
            # Pass screen context separately — don't mangle the command text.
            self.handle_command(text, screen_context=screen_context)
        else:
            # Voice-to-text: just insert into the entry field, don't execute
            self.command_entry.delete(0, tk.END)
            self.command_entry.insert(0, text)
            self._text_mode = True
            self._set_state("thinking", "Text captured — press Enter to run")
            self.command_entry.focus_set()

    @staticmethod
    def _needs_confirmation(text: str) -> bool:
        lowered = text.lower()
        return any(term in lowered for term in ("send email", "draft email", "compose email", "email to"))

    def handle_command(self, text: str, screen_context: Optional[Dict[str, Any]] = None):
        if not text or not text.strip():
            return None
        command = text.strip()
        self._active_request = command
        self._log_transcript(f"You: {command}")
        if screen_context:
            box = screen_context.get("box")
            if box:
                self._log_transcript(f"[Screen context: circled area {box}]")
        if self._needs_confirmation(command):
            self._pending_command = command
            self._set_state("confirm", "Review the action before continuing")
            return None
        self._execute_command(command, screen_context=screen_context)
        return None

    def _approve_pending(self):
        command, self._pending_command = self._pending_command, None
        if command:
            self._execute_command(command)

    def _cancel_pending(self):
        self._pending_command = None
        self.show_status_card("Action cancelled", "error")

    def _execute_command(self, text: str, screen_context: Optional[Dict[str, Any]] = None):
        # --- Route desktop commands (click at X,Y, click Save, show controls, ...) ---
        dintent = desktop_intent(text)
        if dintent is not None:
            if dintent['kind'] == 'observe':
                self._handle_desktop_observe()
                return
            if dintent['kind'] == 'cancel':
                self._desktop_controller.cancel()
                self.show_status_card("Desktop task cancelled", "info")
                return
            if dintent['kind'] == 'steps':
                context = {}
                if screen_context:
                    context['screen_pointer'] = True
                review = self._desktop_controller.prepare(dintent['steps'], context=context)
                if review.get('ok') and review.get('ui_action') == 'desktop-review':
                    self._show_desktop_review(review)
                    return
                self.show_status_card(review.get('detail', 'Desktop action failed'), "error")
                return

        if self.assistant is None:
            self.show_status_card("AI layer not attached — launch with ui_engine_final.py", "error")
            return
        self._set_state("thinking", "Understanding your request")
        threading.Thread(target=self._command_worker, args=(text, screen_context), daemon=True).start()

    def _handle_desktop_observe(self):
        """Handle 'show controls' — observe the desktop and list clickable controls."""
        try:
            obs = self._desktop_controller.observe(context={})
            from desktop_ui import controls_window
            controls_window(self, obs)
            self.show_status_card(f"Observed {len(obs.get('controls', []))} controls in {obs.get('app','?')}", "info")
        except Exception as exc:
            self.show_status_card(f"Desktop observe failed: {exc}", "error")

    def _show_desktop_review(self, review):
        """Show the desktop-action review dialog with crosshair overlay."""
        token = review['review']['approval']

        def approve():
            try:
                result = self._desktop_controller.approve(token)
                if result.get('ok'):
                    self.show_status_card("Desktop action completed", "success")
                else:
                    self.show_status_card(f"Desktop action: {result.get('detail', 'done')}", "info")
            except Exception as exc:
                self.show_status_card(f"Desktop action failed: {exc}", "error")

        def cancel():
            self._desktop_controller.cancel(token=token)
            self.show_status_card("Desktop action cancelled", "info")

        # Flatten the nested review dict for review_action (which reads top-level keys).
        flat = dict(review['review'])
        flat['approval'] = token
        review_action(ui=self, review=flat, approve=approve, cancel=cancel,
                      overlay=self._desktop_overlay)

    def _command_worker(self, text: str, screen_context: Optional[Dict[str, Any]] = None):
        request_id = f"req-{int(time.time()*1000)}"
        self.orch.start_request(request_id, text)
        try:
            self.root.after(0, lambda: self._set_state("executing", "Executing your request"))

            # Guardrails check before executing potentially sensitive actions.
            intent = self.assistant.parser.parse(text) if self.assistant else None
            if intent:
                gr = self.guardrails.evaluate(intent)
                if gr.action is not None and gr.action.value == "hard-stop":
                    self.root.after(0, lambda: self.show_status_card(
                        f"Blocked: {gr.reason}", "error"))
                    self.orch.finish_request(request_id, False, gr.reason)
                    return
                if gr.action is not None and gr.action.value == "warn":
                    print(f"[VoiceOS] guardrail warn: {gr.reason}", flush=True)

            result = self.assistant.handle(text, screen_context=screen_context)
            ok = bool(result.get("ok"))
            detail = " ".join(str(result.get("detail", "")).split())
            self.orch.record_action(request_id, result if ok else {"ok": False, "detail": detail})
            self.orch.finish_request(request_id, ok)
        except Exception as exc:
            ok, detail = False, f"Error: {exc}"
            self.orch.finish_request(request_id, False, str(exc))
        self.root.after(0, lambda: self._show_command_result(ok, detail))

    def _show_command_result(self, ok: bool, detail: str):
        self._log_transcript(("Done: " if ok else "Failed: ") + (detail or "No detail returned"))
        self.show_status_card(detail or ("Done" if ok else "Failed"), "success" if ok else "error")

    def _log_transcript(self, line: str):
        self.transcript.config(state=tk.NORMAL)
        self.transcript.insert(tk.END, line + "\n")
        self.transcript.see(tk.END)
        self.transcript.config(state=tk.DISABLED)

    # ------------------------------------------------------------------
    # Screen-highlight mode: Esc toggle to show a small turquoise laser-pointer
    # dot that follows the mouse across the whole screen. The overlay covers the
    # entire screen so the pointer can work anywhere without breaking the desktop.
    # ------------------------------------------------------------------
    @staticmethod
    def _fade_color(hex_color: str, alpha: float) -> str:
        """Return ``hex_color`` darkened toward black by ``alpha`` (0-1).
        Simulates translucency on a Tk canvas that has no per-pixel alpha."""
        hex_color = hex_color.lstrip("#")
        r = int(hex_color[0:2], 16)
        g = int(hex_color[2:4], 16)
        b = int(hex_color[4:6], 16)
        r = int(r * alpha)
        g = int(g * alpha)
        b = int(b * alpha)
        return f"#{r:02x}{g:02x}{b:02x}"

    def _start_screen_highlight(self):
        """Show a fullscreen transparent overlay with a small laser-pointer dot
        that follows the mouse. Circle an area with the mouse, then speak — the
        circled region is sent as context with your voice command. Center stays
        transparent so the desktop shows through everywhere else."""
        if self._highlight_active:
            return
        self._highlight_active = True
        self._trail_points = []
        self._screen_context = None

        ov = tk.Toplevel(self.root)
        ov.overrideredirect(True)
        ov.wm_attributes("-topmost", True)
        # Make the window background fully transparent so the desktop shows
        # through everywhere. Only the laser-pointer dot and circled-area box
        # are drawn on top.
        try:
            ov.wm_attributes("-transparentcolor", "#000001")
        except tk.TclError:
            pass
        sw = ov.winfo_screenwidth()
        sh = ov.winfo_screenheight()
        ov.geometry(f"{sw}x{sh}+0+0")
        ov.configure(bg="#000001")

        canvas = tk.Canvas(ov, bg="#000001", highlightthickness=0, bd=0)
        canvas.place(x=0, y=0, width=sw, height=sh)

        # Center stays transparent — no fill, desktop shows through entirely.
        # Only the laser-pointer dot is drawn by the redraw loop; no boxes.
        # When Esc is pressed again, VoiceOS captures the screen area around
        # the current mouse position as context for your voice command.

        canvas.bind("<Escape>", lambda _event: self._stop_screen_highlight())
        canvas.bind("<Button-1>", lambda _event: self._stop_screen_highlight())
        # Also bind Motion as a fallback; primary tracking is via
        # winfo_pointerxy() polling in _redraw_highlight because a fullscreen
        # transparent window on Windows often does not deliver mouse motion
        # events (they pass through to the desktop).
        canvas.bind("<Motion>", self._on_highlight_motion)

        self._highlight_overlay = ov
        self._highlight_canvas = canvas
        self._redraw_highlight()

        # Keep VoiceOS on top so it stays responsive during highlight mode.
        try:
            self.root.attributes("-topmost", True)
        except tk.TclError:
            pass

    def _stop_screen_highlight(self):
        """Hide the screen-highlight overlay, capturing the circled region
        (bounding box of all trail points) as screen context so a following
        voice command can reference it. No expansion boxes are left on screen,
        and no screenshot is captured or sent to the AI."""
        self._screen_context = None
        if self._trail_points:
            xs = [p[0] for p in self._trail_points]
            ys = [p[1] for p in self._trail_points]
            pad = 16
            sw = self._highlight_overlay.winfo_screenwidth()
            sh = self._highlight_overlay.winfo_screenheight()
            x1 = max(0, min(xs) - pad)
            y1 = max(0, min(ys) - pad)
            x2 = min(sw, max(xs) + pad)
            y2 = min(sh, max(ys) + pad)
            cx = (min(xs) + max(xs)) / 2
            cy = (min(ys) + max(ys)) / 2
            self._screen_context = {
                "box": (x1, y1, x2, y2),
                "center": (cx, cy),
            }

        self._highlight_active = False
        self._last_box_key = None
        # Cancel any pending redraw so no new dots are created.
        if self._highlight_job is not None:
            try:
                self.root.after_cancel(self._highlight_job)
            except tk.TclError:
                pass
            self._highlight_job = None
        # Clear all drawn items from the canvas before destroying it,
        # so no stray dots can linger on screen.
        if self._highlight_canvas is not None:
            try:
                self._highlight_canvas.delete("all")
            except tk.TclError:
                pass
        if self._highlight_overlay is not None:
            try:
                self._highlight_overlay.destroy()
            except tk.TclError:
                pass
            self._highlight_overlay = None
        self._highlight_canvas = None
        self._trail_points = []
        try:
            self.root.attributes("-topmost", True)
        except tk.TclError:
            pass

    def _on_highlight_motion(self, event):
        """Record a mouse point for the fading blue trail."""
        if not self._highlight_active:
            return
        now = time.perf_counter()
        self._trail_points.append((event.x, event.y, now))
        cutoff = now - 1.5
        self._trail_points = [p for p in self._trail_points if p[2] > cutoff]

    def _redraw_highlight(self):
        """Draw a small laser-pointer dot at the latest mouse position with a
        short fading tail behind it. No expansion box is drawn — the user
        circles an area to capture it as context, but nothing is left on
        screen. Center stays transparent so only the pointer + tail are visible."""
        canvas = self._highlight_canvas
        if not self._highlight_active or canvas is None:
            # Safety: clear any lingering items so boxes/dots never persist
            # on screen after the highlight is stopped.
            if canvas is not None:
                try:
                    canvas.delete("all")
                except tk.TclError:
                    pass
            self._dot_item = None
            self._tail_item = None
            return

        now = time.perf_counter()
        color = self.HIGHLIGHT_COLOR

        # Get the current mouse position. Prefer polling winfo_pointerxy()
        # because a fullscreen transparent window on Windows often does not
        # deliver <Motion> events (they pass through to the desktop).
        mx = my = None
        try:
            mx, my = self._highlight_canvas.winfo_pointerxy()
        except tk.TclError:
            pass

        # Fall back to the last recorded <Motion> point if polling fails.
        if (mx is None or my is None) and self._trail_points:
            mx, my, _t = self._trail_points[-1]

        # --- Change detection: skip redraw when mouse hasn't moved ---
        if mx is not None and my is not None:
            if self._last_mouse_pos == (mx, my):
                # No movement — keep the same interval, reschedule.
                self._highlight_job = self.root.after(self._redraw_interval, self._redraw_highlight)
                return
            self._last_mouse_pos = (mx, my)
        else:
            self._last_mouse_pos = None

        # Record the point for the fading tail.
        self._trail_points.append((mx, my, now))
        cutoff = now - 1.5
        self._trail_points = [p for p in self._trail_points if p[2] > cutoff]

        # Adaptive interval: faster when moving, slower when still.
        # If we have at least 2 points, estimate recent speed.
        if len(self._trail_points) >= 2:
            (px, py, pt), (cx, cy, ct) = self._trail_points[-2], self._trail_points[-1]
            dt = ct - pt
            if dt > 0:
                speed = ((cx - px) ** 2 + (cy - py) ** 2) ** 0.5 / dt  # px/ms
                if speed > 2.0:   # moving fast -> 60fps
                    self._redraw_interval = self._min_interval
                elif speed > 0.5: # moderate -> 30fps
                    self._redraw_interval = 33
                else:             # still -> 15fps
                    self._redraw_interval = self._max_interval

        # --- Draw dot + tail, updating canvas items in-place (coords) ---
        # Small laser-pointer dot at the most recent mouse position.
        # Bright turquoise, compact (~10px), with a tiny fading tail.
        x, y = mx, my
        dot_size = 10
        if self._dot_item is None:
            self._dot_item = canvas.create_oval(
                x - dot_size, y - dot_size, x + dot_size, y + dot_size,
                fill=color, outline="", tags="dot",
            )
        else:
            canvas.coords(self._dot_item,
                          x - dot_size, y - dot_size, x + dot_size, y + dot_size)

        # Connecting line to the previous point for a subtle tail.
        if len(self._trail_points) >= 2:
            px, py, _pt = self._trail_points[-2]
            if self._tail_item is None:
                self._tail_item = canvas.create_line(
                    px, py, x, y, fill=color, width=2, capstyle=tk.ROUND,
                    joinstyle=tk.ROUND, tags="dot",
                )
            else:
                canvas.coords(self._tail_item, px, py, x, y)
        elif self._tail_item is not None:
            try:
                canvas.delete(self._tail_item)
            except tk.TclError:
                pass
            self._tail_item = None

        # No expansion box is drawn — the user wants a clean laser-pointer dot
        # only. Trail points are still recorded so VoiceOS can capture the
        # circled region on stop without leaving any boxes on screen.

        self._highlight_job = self.root.after(self._redraw_interval, self._redraw_highlight)

    # ------------------------------------------------------------------
    # System-wide global hotkey handling (RegisterHotKey).
    # ------------------------------------------------------------------
    def on_hotkey(self, hotkey_id: int):
        """Called on the Tk thread when a registered global hotkey fires."""
        print(f"[VoiceOS] on_hotkey id={hotkey_id} ui_state={self.ui_state}", flush=True)
        if hotkey_id == HK_CAD:
            if not self._cad_active:
                self._cad_active = True
                print("[VoiceOS] Ctrl+Alt+D -> voice-to-text", flush=True)
                self.root.after(0, self._voice_to_text)
        elif hotkey_id == HK_CSD:
            if not self._csd_active:
                self._csd_active = True
                print("[VoiceOS] Ctrl+Shift+D -> voice-to-action", flush=True)
                self.root.after(0, self._voice_to_action)
        elif hotkey_id == HK_ESC:
            self._esc_toggle = not self._esc_toggle
            if self._esc_toggle:
                print("[VoiceOS] Esc -> start screen highlight", flush=True)
                self.root.after(0, self._start_screen_highlight)
            else:
                print("[VoiceOS] Esc -> stop screen highlight", flush=True)
                self.root.after(0, self._stop_screen_highlight)

    def _run_hotkey_thread(self):
        """Run the module-level hotkey thread in this instance's context."""
        _hotkey_thread_fn(self.root, self.on_hotkey)

    def _start_hotkey(self):
        """Start the system-wide global hotkey daemon thread."""
        self._hotkey_stop.clear()
        self._hotkey_thread = threading.Thread(target=self._run_hotkey_thread, daemon=True)
        self._hotkey_thread.start()
        print("[VoiceOS] Hotkey thread started", flush=True)

    def _stop_hotkey(self):
        """Signal the hotkey thread to stop."""
        _stop_hotkey_thread()


class RPY:
    """Compatibility placeholder retained for old test scripts."""
    pass
