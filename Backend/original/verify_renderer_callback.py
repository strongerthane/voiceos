"""Exercise real worker completion, Tk callbacks and animation with multiline data."""
from pathlib import Path
from types import SimpleNamespace
import threading
import tkinter as tk
from PIL import ImageGrab
from floating_ui import VoiceOSUI
from command_center import response_details

def main():
    ui=VoiceOSUI({'enable_workspace':False,'window_title':'VoiceOS multiline regression test'})
    errors=[]
    ui.root.report_callback_exception=lambda kind,value,tb:errors.append(str(value))
    text='First line — café 你好\n\nSecond line\r\n'+('Complete response details.\n'*120)
    ui.assistant=SimpleNamespace(handle=lambda *args,**kwargs:{'ok':True,'detail':text})
    output=Path(__file__).resolve().parents[2]/'.impeccable/review/renderer-fix'
    output.mkdir(parents=True,exist_ok=True)
    def capture(window,name):
        x,y=window.winfo_rootx(),window.winfo_rooty()
        ImageGrab.grab(bbox=(x,y,x+window.winfo_width(),y+window.winfo_height())).save(output/name)
    def check():
        try:
            assert not errors,errors
            assert ui._last_result['message']==text
            assert ui._phase>.2,'animation timer stopped'
            assert ui.ui_state=='complete'
            capture(ui.root,'compact.png')
            panel=response_details(ui)
            ui.root.after(250,lambda:finish(panel))
        except Exception as error: errors.append(str(error));ui.root.destroy()
    def finish(panel):
        try:
            def descendants(parent):
                for child in parent.winfo_children():
                    yield child
                    yield from descendants(child)
            body=next(child for child in descendants(panel) if isinstance(child,tk.Text))
            assert body.get('1.0','end-1c')==text
            capture(panel,'full-response.png')
        except Exception as error: errors.append(str(error))
        finally: ui.root.destroy()
    ui.root.after(100,lambda:threading.Thread(target=ui._command_worker,args=('synthetic fixture',),daemon=True).start())
    ui.root.after(800,check)
    ui.root.after(5000,lambda:(errors.append('Timeout'),ui.root.destroy()))
    ui.root.mainloop()
    if errors: raise RuntimeError('; '.join(errors))
    print('Passed: real command worker -> Tk completion -> animation -> single-line compact preview, with full multiline Unicode response preserved.')

if __name__=='__main__': main()
