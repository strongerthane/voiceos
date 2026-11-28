"""Windows Alt+V registration. Selection is read once, only on explicit activation."""
import ctypes
from ctypes import wintypes
import os
import threading


def selected_text():
    from focused_input import capture_context
    return capture_context().get('selection','')


class VoiceShortcut:
    """Callback runs on a worker; consumer must queue UI work to its main loop."""
    def __init__(self,callback):
        self.callback=callback
        self._thread_id=None
        self.registered=False
        self.error=''
        self.ready=threading.Event()
        self._busy=threading.Lock()
        self._thread=threading.Thread(target=self._run,name='VoiceOS-Alt-V',daemon=True)

    def start(self):
        from focused_input import warmup
        threading.Thread(target=warmup,name='VoiceOS-input-warmup',daemon=True).start()
        self._thread.start()

    def _run(self):
        if os.name!='nt':
            self.ready.set()
            return
        user32=ctypes.WinDLL('user32',use_last_error=True)
        user32.GetForegroundWindow.restype=wintypes.HWND
        kernel32=ctypes.WinDLL('kernel32',use_last_error=True)
        self._thread_id=kernel32.GetCurrentThreadId()
        identifier=0x564F
        self.registered=bool(user32.RegisterHotKey(None,identifier,0x0001|0x4000,0x56))  # ALT + NOREPEAT + V
        if not self.registered:
            self.error='Alt+V is unavailable. Another VoiceOS instance or app may be using it. Close the other instance, then restart VoiceOS.'
        self.ready.set()
        if not self.registered:
            return
        message=wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(message),None,0,0)>0:
                if message.message==0x0312 and self._busy.acquire(blocking=False):
                    foreground=int(user32.GetForegroundWindow() or 0)
                    def activate(expected=foreground):
                        try:
                            from focused_input import capture_context
                            # Capture before UI work, and publish an immutable completed
                            # snapshot. The old shared mutable dict could race transcription.
                            context=capture_context(expected)
                            context['source']='shortcut'
                            self.callback(context)
                        finally:
                            self._busy.release()
                    threading.Thread(target=activate,daemon=True).start()
        finally:
            user32.UnregisterHotKey(None,identifier)
            self.registered=False

    def close(self):
        if os.name=='nt' and self._thread_id:
            ctypes.WinDLL('user32').PostThreadMessageW(self._thread_id,0x0012,0,0)
