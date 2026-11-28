"""Native workspace smoke check; synthetic local files, no cloud reads or UIA capture."""
from pathlib import Path
import argparse
import os
import queue
import tempfile
import threading
import time
import tkinter as tk
from unittest.mock import patch
from PIL import ImageGrab
from tkinter import ttk
from unittest.mock import patch as mock_patch

from assistant import VoiceAssistant
from floating_ui import VoiceOSUI
from workspace_actions import LocalFileIndex
from workspace_ui import search_panel,reminder_panel,reminder_notice


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--scale',type=float)
    args=parser.parse_args()
    output=Path(__file__).resolve().parents[2]/'.impeccable/review/workspace'
    if args.scale: output=output/('scale-'+str(round(args.scale*100)))
    output.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='VoiceOS-workspace-check-') as folder,patch.dict(os.environ,{'VOICEOS_CONFIG_DIR':folder}):
        root=Path(folder)
        (root/'Example tax returns 2025.txt').write_text('Synthetic fixture; do not send anywhere.')
        assistant=VoiceAssistant(tts=False)
        assistant._workspace=LocalFileIndex([root])
        assistant._workspace._build()
        original_tk=tk.Tk
        def create_root():
            root=original_tk()
            if args.scale: root.tk.call('tk','scaling',args.scale*96/72)
            return root
        with mock_patch('floating_ui.tk.Tk',side_effect=create_root):
            ui=VoiceOSUI({'window_title':'VoiceOS workspace test','enable_workspace':False})
        ui.root.withdraw()
        ui.attach_assistant(assistant)
        errors=[]
        def capture(window,name):
            window.deiconify()
            window.lift()
            window.update_idletasks()
            x,y=window.winfo_rootx(),window.winfo_rooty()
            ImageGrab.grab(bbox=(x,y,x+window.winfo_width(),y+window.winfo_height())).save(output/name)
        def buttons(window):
            rows=[]
            for child in window.winfo_children():
                if isinstance(child,tk.Button):
                    rows.append(child)
                rows.extend(buttons(child))
            return rows
        def guarded(function):
            def run():
                try:
                    function()
                except Exception as error:
                    errors.append(type(error).__name__+': '+str(error))
                    ui.root.destroy()
            return run
        def first():
            found=assistant.handle('find files tax returns')
            assert len(found['results'])==1
            window=search_panel(ui,found)
            ui.root.after(300,guarded(lambda:search_done(window)))
        def search_done(window):
            def descendants(parent):
                for child in parent.winfo_children():
                    yield child
                    yield from descendants(child)
            listing=next(child for child in descendants(window) if isinstance(child,ttk.Treeview))
            listing.selection_set('0')
            listing.event_generate('<<TreeviewSelect>>')
            window.update()
            with mock_patch.object(assistant,'open_workspace_result') as opened:
                next(button for button in buttons(window) if button.cget('text')=='Open selected').invoke()
                assert opened.call_args.args[0]['title']=='Example tax returns 2025.txt'
            ui.root.after(250,guarded(lambda:search_capture_done(window)))
        def search_capture_done(window):
            capture(window,'files-search.png')
            assert all(button.winfo_viewable() for button in buttons(window))
            window.destroy()
            window=search_panel(ui,{'source':'Files','query':'no match fixture','results':[],'notice':'Filenames only. No file contents were read.'})
            ui.root.after(200,guarded(lambda:empty_done(window)))
        def empty_done(window):
            assert next(button for button in buttons(window) if button.cget('text')=='Open selected').cget('state')=='disabled'
            capture(window,'search-empty.png')
            window.destroy()
            result=assistant.handle('remind me in 10 minutes to send Maya the deck')
            assert result['reminder']['due']>time.time()
            assistant.handle('remind me to check the example document')
            for index in range(16):
                assistant.reminders.add(f'Example reminder {index+1}: '+('a complete long message for inspection. '*12)[:460],time.time()+3600+index)
            window=reminder_panel(ui)
            ui.root.after(300,guarded(lambda:reminders_done(window)))
        def reminders_done(window):
            def descendants(parent):
                for child in parent.winfo_children():
                    yield child
                    yield from descendants(child)
            listing=next(child for child in descendants(window) if isinstance(child,tk.Listbox))
            preview=next(child for child in descendants(window) if isinstance(child,tk.Text))
            listing.selection_set(2)
            listing.event_generate('<<ListboxSelect>>')
            window.update_idletasks()
            assert len(preview.get('1.0','end-1c'))>450
            capture(window,'reminders.png')
            assert all(button.winfo_viewable() for button in buttons(window))
            assert len(assistant.reminders.list())==18
            for button in buttons(window):
                if button.cget('text')=='In 10 minutes':
                    listing.selection_clear(0,'end')
                    listing.selection_set('end')
                    listing.event_generate('<<ListboxSelect>>')
                    window.update_idletasks()
                    button.invoke()
            assert all(item['due'] is not None for item in assistant.reminders.list())
            window.destroy()
            item=assistant.reminders.add('Send Maya the deck',time.time()-1)
            notice=reminder_notice(ui,item)
            ui.root.after(250,guarded(lambda:notice_done(notice,item)))
        def notice_done(window,item):
            capture(window,'reminder-notice.png')
            for action in buttons(window):
                if action.cget('text')=='Snooze 10 min':
                    action.invoke()
                    break
            saved=next(row for row in assistant.reminders.list() if row['id']==item['id'])
            assert saved['due']>time.time()+590
            notice=reminder_notice(ui,item)
            next(action for action in buttons(notice) if action.cget('text')=='Done').invoke()
            assert all(row['id']!=item['id'] for row in assistant.reminders.list())
            ui.root.deiconify()
            ui._set_state('listening','Speak naturally')
            ui._level=.25
            ui.root.after(450,guarded(listening_done))
        def listening_done():
            capture(ui.root,'listening.png')
            assert ui.root.winfo_height()==ui.ACTIVE_SIZE[1]
            print('Native workspace passed: filename search, long reminders, scheduling, toast snooze/done and live listening composer.',flush=True)
            ui.root.destroy()
        ui.root.after(100,guarded(first))
        ui.root.after(7000,lambda:(errors.append('Timed out'),ui.root.destroy()))
        ui.root.mainloop()
        assistant.reminders.close()
        if errors:
            raise RuntimeError('; '.join(errors))


if __name__=='__main__':
    main()
