"""Synthetic usability paths. No microphone, app actions or account connections."""
import argparse
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
import threading
import traceback
import tkinter as tk
from tkinter import ttk
from PIL import ImageGrab
from floating_ui import VoiceOSUI
from command_center import command_center,response_details
from workspace_ui import search_panel

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--scale',type=float);args=parser.parse_args()
    output=Path(__file__).resolve().parents[2]/'.impeccable/review/usability'
    if args.scale: output=output/('scale-'+str(round(args.scale*100)))
    output.mkdir(parents=True,exist_ok=True)
    original_tk=tk.Tk
    def create_root():
        root=original_tk()
        if args.scale: root.tk.call('tk','scaling',args.scale*96/72)
        return root
    with patch('floating_ui.tk.Tk',side_effect=create_root):
        ui=VoiceOSUI({'enable_workspace':False,'window_title':'VoiceOS isolated usability check'})
    ui.root.withdraw()
    ui._show_gmail_connection=Mock()
    gate=threading.Event()
    errors=[]
    def descendants(parent):
        for child in parent.winfo_children():
            yield child
            yield from descendants(child)
    def find_button(window,text):
        return next(child for child in descendants(window) if isinstance(child,tk.Button) and child.cget('text')==text)
    def capture(window,name):
        window.update_idletasks()
        x,y=window.winfo_rootx(),window.winfo_rooty()
        ImageGrab.grab(bbox=(x,y,x+window.winfo_width(),y+window.winfo_height())).save(output/(name+'.png'))
    def later(function,delay=250):
        def run():
            try: function()
            except Exception: errors.append(traceback.format_exc());gate.set();ui.root.destroy()
        ui.root.after(delay,run)
    def first():
        window=command_center(ui)
        later(lambda:command_default(window))
    def command_default(window):
        capture(window,'commands')
        window._filter.insert(0,'email');window._filter.event_generate('<KeyRelease>',keysym='l')
        later(lambda:command_filtered(window))
    def command_filtered(window):
        capture(window,'commands-filtered')
        find_button(window,'Open feature').invoke()
        assert ui._show_gmail_connection.call_count==1
        window=command_center(ui)
        window._filter.insert(0,'no such feature 你好');window._filter.event_generate('<KeyRelease>',keysym='x')
        later(lambda:command_empty(window))
    def command_empty(window):
        assert find_button(window,'Open feature').cget('state')=='disabled'
        capture(window,'commands-empty');window.destroy()
        ui._last_result={'kind':'error','message':'Synthetic error — café 你好\n'+('Complete recovery information. '*120)}
        window=response_details(ui)
        later(lambda:response_done(window))
    def response_done(window):
        content=next(child for child in descendants(window) if isinstance(child,tk.Text))
        assert content.get('1.0','end-1c')==ui._last_result['message']
        assert content.cget('state')=='disabled'
        capture(window,'full-response');window.destroy()
        def search(source,term):
            assert gate.wait(4)
            return {'results':[{'title':'Synthetic mail result','detail':'Test sender · Fixture only','source':source}], 'notice':'Synthetic search completed.'}
        ui.assistant=SimpleNamespace(search_workspace=Mock(side_effect=search),open_workspace_result=Mock())
        window=search_panel(ui,{'source':'Files','query':'example','results':[{'title':'Old file result','detail':'Synthetic location'}],'notice':'Synthetic initial results.'})
        find_button(window,'Gmail').invoke()
        tree=next(child for child in descendants(window) if isinstance(child,ttk.Treeview))
        assert not tree.get_children()
        assert find_button(window,'Open selected').cget('state')=='disabled'
        find_button(window,'Search').invoke()
        find_button(window,'Search').invoke()
        later(lambda:search_pending(window,tree))
    def search_pending(window,tree):
        assert ui.assistant.search_workspace.call_count==1
        assert not tree.get_children()
        find_button(window,'Open selected').invoke()
        ui.assistant.open_workspace_result.assert_not_called()
        capture(window,'search-pending');gate.set()
        later(lambda:search_done(window,tree),350)
    def search_done(window,tree):
        assert len(tree.get_children())==1
        tree.selection_set('0');tree.event_generate('<<TreeviewSelect>>')
        later(lambda:search_selected(window))
    def search_selected(window):
        capture(window,'search-ready')
        tree=next(child for child in descendants(window) if isinstance(child,ttk.Treeview))
        window.focus_force();tree.focus_force();window.update()
        tree.event_generate('<Control-Return>')
        assert ui.assistant.open_workspace_result.call_count==1
        assert ui.assistant.open_workspace_result.call_args.args[0]['source']=='Gmail'
        ui.assistant.search_workspace.side_effect=None
        ui.assistant.search_workspace.return_value=None
        find_button(window,'Search').invoke()
        later(lambda:malformed_done(window),350)
    def malformed_done(window):
        assert find_button(window,'Search').cget('state')=='normal'
        labels=[child.cget('text') for child in descendants(window) if isinstance(child,tk.Label)]
        assert any('unreadable response' in value for value in labels)
        ui.assistant.search_workspace.return_value={'results':[],'notice':None}
        find_button(window,'Search').invoke()
        later(lambda:malformed_notice_done(window),350)
    def malformed_notice_done(window):
        assert find_button(window,'Search').cget('state')=='normal'
        labels=[child.cget('text') for child in descendants(window) if isinstance(child,tk.Label)]
        assert any('unreadable status information' in value for value in labels)
        ui.assistant.search_workspace.return_value={'results':[],'notice':'Recovered synthetic search.'}
        find_button(window,'Search').invoke()
        later(lambda:recovered_done(window),350)
    def recovered_done(window):
        assert find_button(window,'Search').cget('state')=='normal'
        labels=[child.cget('text') for child in descendants(window) if isinstance(child,tk.Label)]
        assert any('Recovered synthetic search' in value for value in labels)
        window.destroy();ui.root.destroy()
    later(first,100)
    ui.root.after(9000,lambda:(errors.append('Timed out'),gate.set(),ui.root.destroy()))
    ui.root.mainloop()
    if errors: raise RuntimeError('; '.join(errors))
    print('Usability UI passed: feature filtering/dispatch, empty state, full Unicode response, provider reset, one pending search, stale-open rejection and malformed-result recovery.')

if __name__=='__main__': main()
