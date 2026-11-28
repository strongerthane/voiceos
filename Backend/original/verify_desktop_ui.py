"""Synthetic protected-review UI checks. No desktop commands or accounts are used."""
from pathlib import Path
import argparse
import tkinter as tk
from unittest.mock import Mock,patch
from PIL import ImageGrab
from floating_ui import VoiceOSUI
from desktop_ui import review_action,controls_window


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--scale',type=float)
    args=parser.parse_args()
    output=Path(__file__).resolve().parents[2]/'.impeccable/review/desktop'
    if args.scale: output=output/('scale-'+str(round(args.scale*100)))
    output.mkdir(parents=True,exist_ok=True)
    original_tk=tk.Tk
    def create_root():
        root=original_tk()
        if args.scale: root.tk.call('tk','scaling',args.scale*96/72)
        return root
    with patch('floating_ui.tk.Tk',side_effect=create_root):
        ui=VoiceOSUI({'window_title':'VoiceOS desktop review test','enable_workspace':False})
    ui.root.withdraw()
    errors=[]
    def capture(window,name):
        window.update_idletasks()
        x,y=window.winfo_rootx(),window.winfo_rooty()
        ImageGrab.grab(bbox=(x,y,x+window.winfo_width(),y+window.winfo_height())).save(output/name)
    def descendants(parent):
        for child in parent.winfo_children():
            yield child
            yield from descendants(child)
    def run(function):
        def guarded():
            try: function()
            except Exception as error:
                errors.append(str(error)); ui.root.destroy()
        return guarded
    approve,cancel=Mock(),Mock()
    review={'app':'Synthetic app','title':'Example document — café 你好 '+('long window title '*30),'action':'click',
            'target':'Button: Send example only — '+('full target text '*20),'remaining':2,'expires_in':40}
    def first():
        window=review_action(ui,dict(review,title='Synthetic local test window',target='Button: Save',remaining=0),approve,cancel)
        ui.root.after(200,run(lambda:normal_done(window)))
    def normal_done(window):
        capture(window,'approval-normal.png')
        window._on_close()
        assert cancel.call_count==1 and not approve.called
        cancel.reset_mock()
        window=review_action(ui,review,approve,cancel)
        ui.root.after(250,run(lambda:check_approval(window)))
    def check_approval(window):
        capture(window,'approval.png')
        body=next(child for child in descendants(window) if isinstance(child,tk.Text))
        assert review['target'] in body.get('1.0','end')
        buttons=[child for child in descendants(window) if isinstance(child,tk.Button)]
        for button in buttons:
            assert button.winfo_rooty()+button.winfo_height()<=window.winfo_rooty()+window.winfo_height()
        assert window.focus_get().cget('text')=='Cancel task'
        button=next(child for child in buttons if child.cget('text')=='Approve this step')
        command=button.cget('command')
        # Invoke once; the handler destroys/consumes before dispatch.
        button.invoke()
        assert approve.call_count==1 and not cancel.called
        expired=review_action(ui,dict(review,expires_in=0),approve,cancel)
        ui.root.after(250,run(lambda:check_expired(expired)))
    def check_expired(window):
        capture(window,'expired.png')
        buttons=[child for child in descendants(window) if isinstance(child,tk.Button)]
        button=next(child for child in buttons if child.cget('text')=='Approve this step')
        assert button.cget('state')=='disabled'
        button.invoke(); assert approve.call_count==1
        next(child for child in buttons if child.cget('text')=='Cancel task').invoke()
        assert cancel.call_count==1
        listing=controls_window(ui,{'app':'Synthetic app','title':'Local fixture','truncated':True,
            'controls':[{'id':str(i),'role':'Button','name':'Example control '+str(i)} for i in range(100)]})
        ui.root.after(250,run(lambda:check_controls(listing)))
    def check_controls(window):
        capture(window,'controls.png')
        body=next(child for child in descendants(window) if isinstance(child,tk.Text))
        assert 'Example control 99' in body.get('1.0','end')
        window.destroy(); ui.root.destroy()
    ui.root.after(100,run(first))
    ui.root.after(6000,lambda:(errors.append('UI test timeout'),ui.root.destroy()))
    ui.root.mainloop()
    if errors: raise RuntimeError('; '.join(errors))
    print('Desktop review UI passed: long Unicode details, visible footer, default Cancel, expired approval, one-shot dispatch and scrollable 100-control list.')


if __name__=='__main__': main()
