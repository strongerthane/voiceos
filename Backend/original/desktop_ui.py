"""Protected desktop-action review and local accessibility-control inspection."""
import time
import tkinter as tk
from tkinter import ttk
from workspace_shell import workspace_window,label as _label,button as _button,SURFACE,FIELD
from screen_pointer_overlay import ScreenPointerOverlay


def _text(ui,window,text):
    frame=tk.Frame(window,bg=SURFACE)
    frame.pack(fill='both',expand=True,padx=18,pady=12)
    scroll=ttk.Scrollbar(frame,style='VoiceOS.Vertical.TScrollbar')
    scroll.pack(side='right',fill='y')
    body=tk.Text(frame,wrap='word',font=('Segoe UI',10),bg=FIELD,fg=ui.TEXT,
                 relief='flat',padx=12,pady=12,yscrollcommand=scroll.set)
    body.insert('1.0',text)
    body.configure(state='disabled')
    body.pack(fill='both',expand=True)
    scroll.configure(command=body.yview)
    return frame


def review_action(ui,review,approve,cancel,overlay=None):
    if overlay is None and review.get('action')=='point' and review.get('screen_pointer') and review.get('screen_x') is not None:
        overlay=ScreenPointerOverlay(ui.root)
        overlay.show(review['screen_x'], review['screen_y'], text=f"{review['screen_x']}, {review['screen_y']}")
    elif overlay is not None and review.get('action')=='point' and review.get('screen_pointer') and review.get('screen_x') is not None:
        overlay.show(review['screen_x'], review['screen_y'], text=f"{review['screen_x']}, {review['screen_y']}")

    window,panel=workspace_window(ui,'VoiceOS · Review desktop action','460x420')
    _label(ui,panel,'Review desktop action').configure(font=('Segoe UI',12,'bold'))
    _label(ui,panel,'A click or key can send, delete or publish. Inspect the target app before approving. Nothing has executed yet.',wraplength=410)
    row=tk.Frame(panel,bg=SURFACE)
    row.pack(side='bottom',fill='x',padx=22,pady=18)
    status=_label(ui,panel,'',wraplength=410)
    details=f"Action: {review['action']}\nTarget: {review['target']}\n\nApp: {review['app']}\nWindow: {review['title']}\n\nSteps remaining after this: {review['remaining']}\n\nThis approval authorizes this step only. Later steps require fresh observations and approvals."
    _text(ui,panel,details)
    used=[False]
    def _hide_overlay():
        if overlay is not None:
            overlay.hide()
    def close():
        if used[0]: return
        used[0]=True
        _hide_overlay()
        window.grab_release()
        window.destroy()
        cancel()
    def confirm():
        if used[0]: return
        used[0]=True
        _hide_overlay()
        window.grab_release()
        window.destroy()
        approve()
    cancel_button=_button(ui,row,'Cancel task',close)
    cancel_button.pack(side='left')
    approve_button=_button(ui,row,'Approve this step',confirm,True)
    approve_button.pack(side='right')
    deadline=time.monotonic()+review.get('expires_in',40)
    def tick():
        if not window.winfo_exists(): return
        remaining=max(0,int(deadline-time.monotonic()))
        status.configure(text=f'Approval expires in {remaining}s.' if remaining else 'Expired. Cancel, then request the action again.')
        if not remaining: approve_button.configure(state='disabled')
        else: window.after(250,tick)
    tick()
    window.protocol('WM_DELETE_WINDOW',close)
    window._on_close=close
    window.bind('<Escape>',lambda event:close())
    window.grab_set()
    window.lift()
    window.focus_force()
    cancel_button.focus_set()
    return window


def controls_window(ui,observation):
    window,panel=workspace_window(ui,'VoiceOS · Visible controls','460x420')
    _label(ui,panel,'Visible controls').configure(font=('Segoe UI',12,'bold'))
    _label(ui,panel,'Activate the target app, then say “VoiceOS click control 3” using its number below. Numbers expire after 40 seconds.',wraplength=410)
    rows=[f"App: {observation['app']}\nWindow: {observation['title']}\n"]
    rows.extend(f"{item['id']} · {item['role']} · {item['name']}" for item in observation.get('controls',[]))
    if not observation.get('controls'): rows.append('No named controls were exposed. Use a reviewed window-relative coordinate, or operate this surface manually.')
    if observation.get('truncated'): rows.append('\nObservation was bounded; some controls were not inspected. Narrow the visible app content or use a coordinate.')
    _text(ui,panel,'\n\n'.join(rows))
    return window
