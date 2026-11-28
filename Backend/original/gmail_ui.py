"""Gmail connection and protected full-message review, using existing UI tokens."""
import queue
import threading
import tkinter as tk
from tkinter import filedialog

import gmail_client


def _window(ui, title, size):
    window = tk.Toplevel(ui.root)
    window.title(title)
    window.configure(bg=ui.PANEL)
    factor = max(1.0,float(ui.root.tk.call('tk','scaling'))/(96/72))
    width,height = (int(value) for value in size.split('x'))
    width=min(round(width*factor),window.winfo_screenwidth()-60)
    height=min(round(height*factor),window.winfo_screenheight()-80)
    window.geometry(f'{width}x{height}+{max(20,(window.winfo_screenwidth()-width)//2)}+40')
    window.minsize(min(width,round(420*factor)),min(height,round(320*factor)))
    window.attributes('-topmost', True)
    window.bind('<Escape>', lambda event: window.destroy())
    def resize(event):
        if event.widget is window:
            for child in window.winfo_children():
                if isinstance(child,tk.Label):
                    child.configure(wraplength=max(200,event.width-44))
    window.bind('<Configure>',resize)
    return window


def _label(ui, parent, text, **kwargs):
    label = tk.Label(parent,text=text,bg=ui.PANEL,fg=ui.TEXT,
                     font=('Segoe UI',11),anchor='w',justify='left',**kwargs)
    label.pack(fill='x',padx=22,pady=(12,0))
    return label


def _button(ui, parent, text, command, primary=False):
    return tk.Button(parent,text=text,command=command,font=('Segoe UI',10),
                     bg='#e5ebfa' if primary else ui.PANEL_LIGHT,
                     fg='#121621' if primary else ui.TEXT,
                     activebackground='#ffffff' if primary else ui.BORDER,
                     activeforeground='#121621' if primary else ui.TEXT,
                     relief='flat',padx=16,pady=10,takefocus=True)


def show_connection(ui):
    existing = getattr(ui, '_gmail_window', None)
    if existing is not None and existing.winfo_exists():
        existing.lift()
        return
    window = _window(ui,'VoiceOS · Gmail','540x590')
    ui._gmail_window = window
    _label(ui,window,'Connect Gmail')
    _label(ui,window,'Basic sign-in grants sending permission and your account email address. Optional search permissions below require additional Google consent.',wraplength=490)
    _label(ui,window,'Each email needs a full-message review and an explicit Send with Gmail click. Your Gmail password never enters VoiceOS.',wraplength=490)
    message = _label(ui,window,'Checking connection…',wraplength=490)
    events = queue.Queue()
    busy = [False]
    gmail_search=tk.BooleanVar(value=False)
    drive_search=tk.BooleanVar(value=False)
    permission_controls=[]
    for text,variable in [('Enable Gmail search — read mailbox access',gmail_search),('Enable Drive search — read file metadata',drive_search)]:
        control=tk.Checkbutton(window,text=text,variable=variable,bg=ui.PANEL,fg=ui.TEXT,selectcolor=ui.PANEL_LIGHT,
                       activebackground=ui.PANEL,activeforeground=ui.TEXT,font=('Segoe UI',10),anchor='w')
        control.pack(fill='x',padx=22,pady=(10,0))
        permission_controls.append(control)
    def refresh():
        try:
            account = gmail_client.status()
            message.configure(text=('Connected: '+account['email']) if account['connected'] else
                'Desktop client ready. Sign in with Google.' if account['configured'] else
                'Setup needed: choose a Google Desktop OAuth JSON file. See GMAIL_SETUP.md in the project folder.')
        except gmail_client.GmailError as error:
            message.configure(text=str(error))
    def background(function):
        if busy[0]:
            return
        busy[0] = True
        for button in buttons+permission_controls:
            button.configure(state='disabled')
        message.configure(text='Waiting for Google sign-in in your browser (up to two minutes). Nothing will send.')
        def worker():
            try:
                function()
                events.put(None)
            except gmail_client.GmailError as error:
                events.put(str(error))
            except Exception:
                events.put('Could not finish Gmail setup. Check your Desktop OAuth client and try again.')
        threading.Thread(target=worker,daemon=True).start()
    def choose():
        filename = filedialog.askopenfilename(parent=window,title='Choose Google Desktop OAuth JSON',filetypes=[('Google OAuth JSON','*.json')])
        if filename:
            try:
                gmail_client.import_client(filename)
                refresh()
            except Exception as error:
                message.configure(text=str(error) if isinstance(error,gmail_client.GmailError) else 'Could not import the OAuth file.')
    def forget():
        try:
            gmail_client.disconnect()
            refresh()
        except gmail_client.GmailError as error:
            message.configure(text=str(error))
    row = tk.Frame(window,bg=ui.PANEL)
    row.pack(fill='x',padx=22,pady=(20,0))
    def sign_in():
        mail,drive=gmail_search.get(),drive_search.get()
        background(lambda:gmail_client.connect(mail,drive))
    buttons = [_button(ui,row,'Choose OAuth file',choose),_button(ui,row,'Sign in with Google',sign_in,True)]
    for button in buttons:
        button.pack(side='left',padx=(0,10))
    forget_button = _button(ui,window,'Disconnect locally',forget)
    forget_button.pack(anchor='w',padx=22,pady=(12,0))
    buttons.append(forget_button)
    _label(ui,window,'Disconnect removes local tokens. You can also revoke VoiceOS access in your Google Account settings.',wraplength=490)
    def poll():
        if not window.winfo_exists():
            return
        try:
            error = events.get_nowait()
            busy[0] = False
            for button in buttons+permission_controls:
                button.configure(state='normal')
            refresh()
            if error:
                message.configure(text=error)
        except queue.Empty:
            pass
        window.after(100,poll)
    refresh()
    window.after(100,poll)
    buttons[0].focus_set()


def review_message(ui, preview, send, cancel):
    """Protected focus is required: the compact bar cannot display a full email."""
    window = _window(ui,'VoiceOS · Review email','580x560')
    _label(ui,window,'Review email before sending')
    _label(ui,window,'From: '+preview['sender'],wraplength=530)
    _label(ui,window,'To: '+preview['recipient'],wraplength=530)
    _label(ui,window,'Subject: '+preview['subject'],wraplength=530)
    body_frame = tk.Frame(window,bg=ui.PANEL)
    body_frame.pack(fill='both',expand=True,padx=22,pady=16)
    scrollbar = tk.Scrollbar(body_frame)
    scrollbar.pack(side='right',fill='y')
    body = tk.Text(body_frame,wrap='word',font=('Segoe UI',11),bg=ui.PANEL_LIGHT,fg=ui.TEXT,
                   relief='flat',padx=12,pady=12,yscrollcommand=scrollbar.set)
    body.insert('1.0',preview['body'])
    body.configure(state='disabled')
    body.pack(fill='both',expand=True)
    scrollbar.configure(command=body.yview)
    row = tk.Frame(window,bg=ui.PANEL)
    # Reserve action space before giving remaining height to the message body.
    row.pack(side='bottom',before=body_frame,fill='x',padx=22,pady=(0,18))
    def close():
        cancel()
        window.destroy()
    def approve():
        # Close/consume before dispatch: queued double-clicks cannot send twice.
        window.grab_release()
        window.destroy()
        send()
    cancel_button = _button(ui,row,'Cancel',close)
    cancel_button.pack(side='left')
    _button(ui,row,'Send with Gmail',approve,True).pack(side='right')
    window.protocol('WM_DELETE_WINDOW',close)
    window.bind('<Escape>',lambda event:close())
    window.grab_set()
    window.update_idletasks()
    window.lift()
    window.focus_force()
    cancel_button.focus_set()  # Enter must not default to an irreversible action.
    return window
