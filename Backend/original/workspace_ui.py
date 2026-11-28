"""Functional search/reminder panels within the existing VoiceOS visual system."""
from datetime import datetime
import queue
import threading
import time
import tkinter as tk
from tkinter import ttk

from gmail_ui import _window,_label,_button
from workspace_shell import workspace_window,label as glass_label,button as glass_button,SURFACE,FIELD,MUTED


def search_panel(ui,initial=None):
    _label,_button=glass_label,glass_button
    previous=getattr(ui,'_search_window',None)
    if previous is not None and previous.winfo_exists():
        previous.destroy()
    window,panel=workspace_window(ui,'VoiceOS · Find your work','420x400')
    ui._search_window=window
    _label(ui,panel,'Find your work').configure(font=('Segoe UI',12,'bold'))
    source=tk.StringVar(value=initial.get('source','Files') if initial else 'Files')
    tabs=tk.Frame(panel,bg=SURFACE)
    tabs.pack(fill='x',padx=20,pady=(12,0))
    providers=[]
    provider_ready=[False]
    def choose_provider(name):
        source.set(name)
        for tab in providers:
            tab.configure(bg='#303137' if tab.cget('text')==name else SURFACE,
                          fg=ui.TEXT if tab.cget('text')==name else MUTED)
        if provider_ready[0]:
            clear_results()
            notice.configure(text='Search '+name+'. '+('Filenames only.' if name=='Files' else 'A read connection is required.'))
            query.focus_set()
    for name in ['Files','Gmail','Drive','Notion']:
        tab=_button(ui,tabs,name,lambda value=name:choose_provider(value))
        tab.configure(pady=4)
        tab.pack(side='left',fill='x',expand=True,padx=(0,4))
        providers.append(tab)
    choose_provider(source.get())
    controls=tk.Frame(panel,bg=SURFACE)
    controls.pack(fill='x',padx=20,pady=(12,0))
    query=tk.Entry(controls,font=('Segoe UI',11),bg=FIELD,fg=ui.TEXT,insertbackground=ui.TEXT,
                   disabledbackground=FIELD,disabledforeground=MUTED,relief='flat')
    query.pack(side='left',fill='x',expand=True,ipady=7)
    query.insert(0,initial.get('query','') if initial else '')
    notice=_label(ui,panel,'Filenames only · Cloud search requires a connection.',wraplength=370)
    notice.configure(fg=MUTED,font=('Segoe UI',9))
    row=tk.Frame(panel,bg=SURFACE)
    row.pack(side='bottom',fill='x',padx=20,pady=(10,0))
    body=tk.Frame(panel,bg=SURFACE)
    body.pack(fill='both',expand=True,padx=20,pady=12)
    scroll=ttk.Scrollbar(body,style='VoiceOS.Vertical.TScrollbar')
    scroll.pack(side='right',fill='y')
    style=ttk.Style(window)
    factor=max(1.,float(ui.root.tk.call('tk','scaling'))/(96/72))
    style.configure('VoiceOS.Treeview',background=SURFACE,fieldbackground=SURFACE,foreground=ui.TEXT,
                    font=('Segoe UI',10),rowheight=round(46*factor),borderwidth=0,
                    lightcolor=SURFACE,darkcolor=SURFACE)
    style.layout('VoiceOS.Treeview',[('Treeview.treearea',{'sticky':'nswe'})])
    style.map('VoiceOS.Treeview',background=[('selected','#2a2c33')],foreground=[('selected',ui.TEXT)])
    results=ttk.Treeview(body,show='tree',selectmode='browse',style='VoiceOS.Treeview',
                         yscrollcommand=scroll.set,height=3)
    results.column('#0',width=round(340*factor),stretch=True)
    results.pack(fill='both',expand=True)
    scroll.configure(command=results.yview)
    detail_frame=tk.Frame(panel,bg=SURFACE)
    detail_frame.pack(side='bottom',fill='x',before=body,padx=20)
    detail_scroll=ttk.Scrollbar(detail_frame,style='VoiceOS.Vertical.TScrollbar')
    detail_scroll.pack(side='right',fill='y')
    detail=tk.Text(detail_frame,height=2,wrap='word',bg=SURFACE,fg=MUTED,
                   font=('Segoe UI',9),relief='flat',bd=0,yscrollcommand=detail_scroll.set)
    detail.pack(fill='x',expand=True)
    detail.configure(state='disabled')
    detail_scroll.configure(command=detail.yview)
    def show_detail(text):
        detail.configure(state='normal')
        detail.delete('1.0','end')
        detail.insert('1.0',text)
        detail.configure(state='disabled')
    entries=[]
    events=queue.Queue()
    busy=[False]
    def selected(_event=None):
        index=results.selection()
        if busy[0]:
            open_button.configure(state='disabled')
            return
        open_button.configure(state='normal' if index else 'disabled')
        show_detail((entries[int(index[0])].get('title','')+'\n'+entries[int(index[0])].get('detail','')) if index else '')
    def open_selected(_event=None):
        if busy[0]: return 'break'
        index=results.selection()
        if not index:
            return 'break'
        try:
            ui.assistant.open_workspace_result(entries[int(index[0])])
            notice.configure(text='Opened the selected result.')
        except Exception:
            notice.configure(text='Could not open that result. It may have moved or be inaccessible. Search again.')
        return 'break'
    open_button=_button(ui,row,'Open selected',open_selected,True)
    open_button.pack(side='right')
    open_button.configure(state='disabled')
    def connections():
        if source.get()=='Notion':
            notion_connection(ui)
        else:
            ui._show_gmail_connection()
    _button(ui,row,'Connections',connections).pack(side='left')
    def clear_results():
        results.delete(*results.get_children())
        entries.clear()
        show_detail('')
        open_button.configure(state='disabled')
    provider_ready[0]=True
    def display(found):
        if not isinstance(found,dict) or not isinstance(found.get('results',[]),list):
            found={'results':[],'notice':'Search returned an unreadable response. Try the search again.'}
        entries[:]=[item for item in found.get('results',[]) if isinstance(item,dict) and isinstance(item.get('title',''),str) and isinstance(item.get('detail',''),str)][:100]
        results.delete(*results.get_children())
        for index,item in enumerate(entries):
            title=item.get('title','Untitled')
            metadata=str(item.get('detail','')).replace('\n',' ')
            title=title if len(title)<=48 else title[:45]+'…'
            metadata=metadata if len(metadata)<=56 else metadata[:53]+'…'
            results.insert('','end',iid=str(index),text=title+'\n'+metadata)
        message=found.get('notice',found.get('detail',''))
        if not isinstance(message,str):
            message='Search returned unreadable status information. Try the search again.'
        notice.configure(text=message+(' No matches found.' if not entries else f' {len(entries)} result(s).'))
        show_detail('')
        open_button.configure(state='disabled')
    def search(_event=None):
        if busy[0]:
            return
        if not query.get().strip():
            notice.configure(text='Enter part of a filename or a search phrase first.')
            query.focus_set()
            return 'break'
        busy[0]=True
        clear_results()
        button.configure(state='disabled')
        for tab in providers:
            tab.configure(state='disabled')
        query.configure(state='disabled')
        notice.configure(text='Searching '+source.get()+'…')
        provider,term=source.get(),query.get().strip()
        def worker():
            try:
                events.put(ui.assistant.search_workspace(provider,term))
            except Exception:
                events.put({'results':[],'notice':'Search could not finish. Check the connection and try again.'})
        threading.Thread(target=worker,daemon=True).start()
    button=_button(ui,controls,'Search',search)
    button.pack(side='right',before=query,padx=(10,0))
    query.bind('<Return>',search)
    query.bind('<Control-Return>',open_selected)
    def focus_results(_event=None):
        children=results.get_children()
        if children:
            results.focus_set()
            results.selection_set(children[0])
            results.focus(children[0])
            results.see(children[0])
        return 'break'
    query.bind('<Down>',focus_results)
    window.bind('<Control-l>',lambda event:(query.focus_set(),query.selection_range(0,'end'),'break')[-1])
    window.bind('<Control-Return>',open_selected)
    results.bind('<<TreeviewSelect>>',selected)
    results.bind('<Return>',open_selected)
    results.bind('<Control-Return>',open_selected)
    def poll():
        if not window.winfo_exists():
            return
        try:
            found=events.get_nowait()
        except queue.Empty:
            pass
        else:
            try:
                display(found)
            except Exception:
                clear_results()
                notice.configure(text='Search results could not be displayed. Your query is preserved; try again.')
            finally:
                busy[0]=False
                button.configure(state='normal')
                for tab in providers:
                    tab.configure(state='normal')
                query.configure(state='normal')
        window.after(100,poll)
    window.after(100,poll)
    if initial:
        display(initial)
    query.focus_set()
    return window


def reminder_panel(ui):
    _label,_button=glass_label,glass_button
    previous=getattr(ui,'_reminder_window',None)
    if previous is not None and previous.winfo_exists():
        previous.destroy()
    window,panel=workspace_window(ui,'VoiceOS · Reminders','420x420')
    ui._reminder_window=window
    _label(ui,panel,'Reminders').configure(font=('Segoe UI',12,'bold'))
    _label(ui,panel,'While VoiceOS is open · Overdue items return on launch.',wraplength=390).configure(fg=MUTED,font=('Segoe UI',9))
    row=tk.Frame(panel,bg=SURFACE)
    row.pack(side='bottom',fill='x',padx=20,pady=(8,0))
    notice=_label(ui,panel,'Select a reminder. “Needs a time” is not scheduled.',wraplength=390)
    notice.configure(fg=MUTED,font=('Segoe UI',9))
    preview_frame=tk.Frame(panel,bg=SURFACE)
    preview_frame.pack(side='bottom',fill='x',padx=20,pady=(0,2))
    preview_scroll=ttk.Scrollbar(preview_frame,style='VoiceOS.Vertical.TScrollbar')
    preview_scroll.pack(side='right',fill='y')
    preview=tk.Text(preview_frame,height=3,wrap='word',font=('Segoe UI',11),bg=FIELD,fg=ui.TEXT,
                    relief='flat',padx=10,pady=8,yscrollcommand=preview_scroll.set)
    preview.pack(fill='both',expand=True)
    preview.configure(state='disabled')
    preview_scroll.configure(command=preview.yview)
    list_frame=tk.Frame(panel,bg=SURFACE)
    list_frame.pack(fill='both',expand=True,padx=20,pady=12)
    list_scroll=ttk.Scrollbar(list_frame,style='VoiceOS.Vertical.TScrollbar')
    list_scroll.pack(side='right',fill='y')
    listing=tk.Listbox(list_frame,font=('Segoe UI',10),bg=SURFACE,fg=ui.TEXT,selectbackground='#2a2c33',selectforeground=ui.TEXT,relief='flat',bd=0,highlightthickness=0,exportselection=False,height=5,yscrollcommand=list_scroll.set)
    listing.pack(fill='both',expand=True)
    list_scroll.configure(command=listing.yview)
    items=[]
    actions=[]
    def selected(_event=None):
        indexes=listing.curselection()
        preview.configure(state='normal')
        preview.delete('1.0','end')
        if indexes:
            preview.insert('1.0',items[indexes[0]]['text'])
        preview.configure(state='disabled')
        for action in actions:
            action.configure(state='normal' if indexes else 'disabled')
    listing.bind('<<ListboxSelect>>',selected)
    def refresh():
        items[:]=ui.assistant.reminders.list()
        listing.delete(0,'end')
        for item in items:
            when=datetime.fromtimestamp(item['due']).strftime('%d %b · %H:%M') if item['due'] else 'Needs a time'
            listing.insert('end',when+'  —  '+item['text'])
        if not items:
            notice.configure(text='No reminders. Try “remind me in ten minutes to take a break” using the number 10.')
        selected()
    def change(done=False,delay=600):
        selected=listing.curselection()
        if not selected:
            return
        identifier=items[selected[0]]['id']
        if done:
            ui.assistant.reminders.complete(identifier)
        else:
            ui.assistant.reminders.schedule(identifier,time.time()+delay)
        refresh()
    for title,command,side,primary in [('Done',lambda:change(True),'right',True),('In 10 minutes',lambda:change(),'left',False),('In 1 hour',lambda:change(delay=3600),'left',False)]:
        action=_button(ui,row,title,command,primary)
        action.pack(side=side,padx=(0,8))
        actions.append(action)
    refresh()
    return window


def reminder_notice(ui,item):
    """A bounded actionable reminder; never execute the reminder's text."""
    window,panel=workspace_window(ui,'VoiceOS · Reminder','420x220')
    ui._reminder_notice=window
    glass_label(ui,panel,'Reminder').configure(font=('Segoe UI',11))
    message=tk.Text(panel,height=3,wrap='word',font=('Segoe UI',11),bg=FIELD,fg=ui.TEXT,
                    relief='flat',padx=10,pady=8)
    message.pack(fill='both',expand=True,padx=20,pady=8)
    message.insert('1.0',item['text'])
    message.configure(state='disabled')
    # The text stays scrollable by wheel/keyboard even for a 500-character task.
    row=tk.Frame(panel,bg=SURFACE)
    row.pack(fill='x',padx=20,pady=(0,4))
    def change(done=False):
        if done:
            ui.assistant.reminders.complete(item['id'])
        else:
            ui.assistant.reminders.schedule(item['id'],time.time()+600)
        window.destroy()
    glass_button(ui,row,'Done',lambda:change(True),True).pack(side='right')
    glass_button(ui,row,'Snooze 10 min',change).pack(side='right',padx=8)
    glass_button(ui,row,'All reminders',lambda:(window.destroy(),reminder_panel(ui))).pack(side='left')
    return window


def notion_connection(ui):
    from cloud_search import save_notion_token,notion_status
    window=_window(ui,'VoiceOS · Notion search','540x340')
    _label(ui,window,'Notion title search')
    _label(ui,window,'Create a read-only Notion internal integration and share only the pages you want searchable with it. Paste its integration token here—not in chat. Tokens are encrypted for this Windows user.',wraplength=490)
    field=tk.Entry(window,show='•',bg=ui.PANEL_LIGHT,fg=ui.TEXT,insertbackground=ui.TEXT,font=('Segoe UI',11),relief='flat')
    field.pack(fill='x',padx=22,pady=14,ipady=10)
    status=_label(ui,window,'A token is saved; connection is verified when you search.' if notion_status() else 'Not configured.',wraplength=490)
    row=tk.Frame(window,bg=ui.PANEL)
    row.pack(side='bottom',fill='x',padx=22,pady=18)
    def save(disconnect=False):
        try:
            if not disconnect and not field.get().strip():
                status.configure(text='Enter an integration token first.')
                return
            save_notion_token('' if disconnect else field.get().strip())
            field.delete(0,'end')
            status.configure(text='Disconnected locally.' if disconnect else 'Token saved securely. Search to verify access to shared page titles.')
        except Exception:
            status.configure(text='Could not save that token. Check it and try again.')
    _button(ui,row,'Disconnect',lambda:save(True)).pack(side='left')
    _button(ui,row,'Save token',save,True).pack(side='right')
    return window
