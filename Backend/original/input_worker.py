"""Warm, serialized UIA transport; no spoken text in process arguments or logs."""
import atexit
import json
import os
import queue
import subprocess
import threading
from windows_input_bridge import SCRIPT


class InputBridge:
    def __init__(self):
        self._lock=threading.Lock()
        self._process=None
        self._messages=None

    def _start(self):
        if self._process and self._process.poll() is None:
            return
        self._messages=queue.Queue()
        self._process=subprocess.Popen(['powershell.exe','-NoProfile','-NonInteractive','-Command',SCRIPT],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding='utf-8',bufsize=1,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        process,messages=self._process,self._messages
        def read():
            try:
                for line in process.stdout:
                    try: messages.put(json.loads(line))
                    except ValueError: continue
            finally:
                process.stdout.close()
                messages.put({'ok':False,'error':'Windows input helper stopped. Try again.'})
        threading.Thread(target=read,name='VoiceOS-input-results',daemon=True).start()
        if not messages.get(timeout=6).get('ready'):
            raise OSError('Windows input helper could not start.')

    def request(self,operation,payload=None):
        if os.name!='nt':
            return {'ok':False,'error':'Cross-app input is available on Windows only.'}
        with self._lock:
            try:
                self._start()
                if operation=='desktop_act':
                    # Only the foreground VoiceOS client can grant its helper
                    # permission to restore the explicitly reviewed target.
                    import ctypes
                    ctypes.windll.user32.AllowSetForegroundWindow(self._process.pid)
                self._process.stdin.write(json.dumps({'operation':operation,'payload':payload or {}},ensure_ascii=True)+'\n')
                self._process.stdin.flush()
                return self._messages.get(timeout=4)
            except (OSError,ValueError,queue.Empty):
                self.close()
                return {'ok':False,'error':'Windows input did not confirm completion. Check the field before retrying; no automatic retry was made.'}

    def close(self):
        process,self._process=self._process,None
        if process:
            try:
                process.stdin.close()
                process.terminate()
                process.wait(timeout=1)
            except (OSError,subprocess.TimeoutExpired):
                process.kill()


bridge=InputBridge()
atexit.register(bridge.close)
