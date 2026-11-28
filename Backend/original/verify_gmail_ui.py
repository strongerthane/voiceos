"""Native Windows UI check with synthetic accounts; never signs in or sends mail."""
from pathlib import Path
import sys
import tkinter as tk
from unittest.mock import patch
from PIL import ImageGrab

from assistant import VoiceAssistant
from floating_ui import VoiceOSUI
import gmail_client
import gmail_ui


def main():
    output=Path(sys.argv[1]) if len(sys.argv)>1 else Path('artifacts/gmail-ui')
    output.mkdir(parents=True,exist_ok=True)
    ui=VoiceOSUI({'window_title':'VoiceOS Gmail UI verification','enable_workspace':False})
    ui.root.withdraw()
    ui.attach_assistant(VoiceAssistant(tts=False))
    errors=[]
    connection_patch=patch.object(gmail_client,'status',return_value={'configured':False,'connected':False,'email':''})
    status_mock=connection_patch.start()
    network=patch.object(gmail_client,'_json_request',side_effect=AssertionError('Live network is forbidden in this check'))
    network.start()
    send=patch.object(ui.assistant.gmail,'send_approved',return_value={'ok':True,'detail':'Synthetic send check passed.'})
    sender=send.start()
    def capture(window,name):
        window.deiconify()
        window.lift()
        window.focus_force()
        window.update_idletasks()
        assert window.winfo_ismapped()
        x,y=window.winfo_rootx(),window.winfo_rooty()
        ImageGrab.grab(bbox=(x,y,x+window.winfo_width(),y+window.winfo_height())).save(output/name)
    def guard(function):
        def wrapped():
            try:
                function()
            except Exception as error:
                errors.append(type(error).__name__+': '+str(error))
                ui.root.destroy()
        return wrapped
    def first():
        gmail_ui.show_connection(ui)
        ui.root.after(400,guard(connection))
    def connection():
        capture(ui._gmail_window,'connection-needed.png')
        ui._gmail_window.destroy()
        status_mock.return_value={'configured':True,'connected':True,'email':'sender@example.com'}
        ui.handle_command('Send email to recipient@example.com about A complete review saying Hello, this is an example message. Nothing will be sent by this UI test.')
        assert ui.ui_state=='confirm'
        ui._approve_pending()
        ui.root.after(400,guard(review))
    def review():
        window=ui._gmail_review
        capture(window,'full-message-review.png')
        # Windows may refuse foreground focus while the user works in another
        # app. Verify both protected actions are mapped and there is no default
        # Return binding that could send without explicit button activation.
        actions=[child for frame in window.winfo_children() for child in frame.winfo_children() if isinstance(child,tk.Button)]
        assert {child.cget('text') for child in actions}=={'Cancel','Send with Gmail'}
        assert all(child.winfo_viewable() and child.winfo_height()>1 for child in actions), (window.winfo_geometry(),[(child.winfo_class(),child.winfo_geometry(),child.winfo_reqheight(),child.pack_info()) for child in window.pack_slaves()])
        assert not window.bind('<Return>')
        assert sender.call_count==0
        ui._cancel_pending()
        window.destroy()
        assert not ui.assistant.gmail._pending
        ui.handle_command('Send email to recipient@example.com about Another review saying Synthetic test only.')
        ui._approve_pending()
        ui._gmail_review.deiconify()
        ui._gmail_review.update_idletasks()
        for frame in ui._gmail_review.winfo_children():
            for child in frame.winfo_children():
                if isinstance(child,tk.Button) and child.cget('text')=='Send with Gmail':
                    child.invoke()
                    ui._send_pending_email()  # A repeated UI event must be inert.
        ui.root.after(400,guard(done))
    def done():
        assert sender.call_count==1
        assert ui.ui_state=='complete'
        print('Native Gmail UI passed: connect state, exact review, visible actions, no default Return send, cancel invalidation, explicit send and duplicate suppression.',flush=True)
        ui.root.destroy()
    ui.root.after(100,guard(first))
    ui.root.after(8000,lambda:(errors.append('UI check timed out'),ui.root.destroy()))
    try:
        ui.root.mainloop()
    finally:
        send.stop()
        network.stop()
        connection_patch.stop()
    if errors:
        raise RuntimeError('; '.join(errors))


if __name__=='__main__':
    main()
