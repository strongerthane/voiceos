"""Discoverable local UI navigation. No command execution or cloud requests."""
import tkinter as tk
from tkinter import ttk
from workspace_shell import workspace_window,label,button,SURFACE,FIELD,MUTED

COMMANDS=(
    ('Find your work','Files, Gmail, Drive and Notion','Ctrl+F','_show_search'),
    ('Reminders','View and schedule your reminders','Ctrl+R','_show_reminders'),
    ('Type a request','Use the keyboard instead of your microphone','Ctrl+T','_show_text_command'),
    ('Connect Gmail','Email permissions and account connection','Ctrl+G','_show_gmail_connection'),
    ('Last response','Read the full most recent result or error','F2','_show_last_response'),
)

def matching_commands(term):
    term=term.strip().casefold()
    return [item for item in COMMANDS if term in ' '.join(item[:3]).casefold()]

def command_center(ui):
    previous=getattr(ui,'_command_window',None)
    if previous is not None and previous.winfo_exists():
        previous.lift(); previous._filter.focus_set(); return previous
    window,panel=workspace_window(ui,'VoiceOS · Commands','420x410')
    ui._command_window=window
    label(ui,panel,'What would you like to do?').configure(font=('Segoe UI',12,'bold'))
    filter_text=tk.StringVar()
    window._filter_text=filter_text
    query=tk.Entry(panel,textvariable=filter_text,font=('Segoe UI',11),bg=FIELD,fg=ui.TEXT,insertbackground=ui.TEXT,
                   relief='flat',highlightthickness=1,highlightcolor='#c1c8db',highlightbackground=FIELD)
    query.pack(fill='x',padx=20,pady=(14,8),ipady=8)
    window._filter=query
    notice=label(ui,panel,'Filter features, or use Up / Down and Enter.',wraplength=370)
    notice.configure(fg=MUTED,font=('Segoe UI',9))
    footer=tk.Frame(panel,bg=SURFACE)
    footer.pack(side='bottom',fill='x',padx=20,pady=(8,0))
    body=tk.Frame(panel,bg=SURFACE)
    body.pack(fill='both',expand=True,padx=20,pady=10)
    scroll=ttk.Scrollbar(body,style='VoiceOS.Vertical.TScrollbar')
    scroll.pack(side='right',fill='y')
    choices=tk.Listbox(body,bg=SURFACE,fg=ui.TEXT,selectbackground='#2a2c33',selectforeground=ui.TEXT,
                        font=('Segoe UI',10),relief='flat',bd=0,highlightthickness=1,
                        highlightbackground=SURFACE,highlightcolor='#c1c8db',exportselection=False,
                        activestyle='none',yscrollcommand=scroll.set)
    choices.pack(fill='both',expand=True)
    scroll.configure(command=choices.yview)
    shown=[]
    def activate(_event=None):
        if ui.ui_state not in {'idle','complete','error'}: return 'break'
        selected=choices.curselection()
        if selected:
            method=shown[selected[0]][3]
            window.destroy()
            getattr(ui,method)()
        return 'break'
    launch=button(ui,footer,'Open feature',activate,True)
    launch.pack(side='right')
    label(ui,footer,'Alt+V speaks · F1 opens Commands',wraplength=220).configure(font=('Segoe UI',8),fg=MUTED)
    def filter_choices(_event=None):
        term=query.get().strip().casefold()
        shown[:]=matching_commands(term)
        choices.delete(0,'end')
        for name,description,shortcut,_ in shown:
            choices.insert('end',name+'    '+shortcut)
        launch.configure(state='normal' if shown else 'disabled')
        notice.configure(text='No matching feature. Try “files”, “email” or “reminders”.' if not shown else 'Filter features, or use Up / Down and Enter.')
        if shown: choices.selection_set(0)
    def move(delta):
        if shown:
            index=choices.curselection()
            index=max(0,min(len(shown)-1,(index[0] if index else 0)+delta))
            choices.selection_clear(0,'end'); choices.selection_set(index); choices.see(index)
        return 'break'
    filter_text.trace_add('write',lambda *_:filter_choices())
    query.bind('<Down>',lambda event:move(1))
    query.bind('<Up>',lambda event:move(-1))
    query.bind('<Return>',activate)
    choices.bind('<Return>',activate)
    choices.bind('<Double-Button-1>',activate)
    filter_choices()
    query.focus_set()
    return window

def response_details(ui):
    previous=getattr(ui,'_response_window',None)
    if previous is not None and previous.winfo_exists(): previous.destroy()
    window,panel=workspace_window(ui,'VoiceOS · Last response','420x350')
    ui._response_window=window
    result=getattr(ui,'_last_result',None)
    label(ui,panel,'Last response').configure(font=('Segoe UI',12,'bold'))
    label(ui,panel,'No response yet. Press Alt+V to speak, or use Commands.' if not result else
          'Needs attention' if result['kind']=='error' else 'Response details',wraplength=370).configure(fg=MUTED)
    footer=tk.Frame(panel,bg=SURFACE)
    footer.pack(side='bottom',fill='x',padx=20,pady=(8,0))
    def commands(): window.destroy(); ui._show_commands()
    button(ui,footer,'Commands',commands).pack(side='left')
    button(ui,footer,'Done',window.destroy,True).pack(side='right')
    frame=tk.Frame(panel,bg=SURFACE)
    frame.pack(fill='both',expand=True,padx=20,pady=12)
    scroll=ttk.Scrollbar(frame,style='VoiceOS.Vertical.TScrollbar');scroll.pack(side='right',fill='y')
    content=tk.Text(frame,bg=FIELD,fg=ui.TEXT,font=('Segoe UI',10),wrap='word',relief='flat',padx=12,pady=12,
                    yscrollcommand=scroll.set)
    content.pack(fill='both',expand=True);scroll.configure(command=content.yview)
    content.insert('1.0',result['message'] if result else 'Your most recent response will appear here. Nothing is retried or executed from this view.')
    content.configure(state='disabled')
    return window
