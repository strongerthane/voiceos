"""Compact rounded workspace surfaces; native controls remain keyboard accessible."""
import time
import tkinter as tk
from tkinter import ttk
from PIL import Image, ImageDraw, ImageTk

from aperture_renderer import ApertureRenderer

SURFACE = '#101114'
FIELD = '#1b1c20'
MUTED = '#b3b5bf'


def workspace_window(ui, title, size):
    style=ttk.Style(ui.root)
    style.theme_use('clam')
    style.configure('VoiceOS.Vertical.TScrollbar',background='#45464f',troughcolor=SURFACE,
                    bordercolor=SURFACE,lightcolor='#45464f',darkcolor='#45464f',arrowsize=11,
                    arrowcolor=MUTED,gripcount=0,borderwidth=0)
    style.map('VoiceOS.Vertical.TScrollbar',background=[('active','#656772')])
    window = tk.Toplevel(ui.root)
    window.title(title)
    window.configure(bg=ui.KEY_COLOR)
    window.overrideredirect(True)
    window.attributes('-topmost', True)
    window.attributes('-transparentcolor', ui.KEY_COLOR)
    # Text behind the panel must not compete with the user's results.
    window.attributes('-alpha', .99)
    factor = max(1., float(ui.root.tk.call('tk', 'scaling'))/(96/72))
    width, height = (int(value) for value in size.split('x'))
    width = min(round(width*factor), window.winfo_screenwidth()-40)
    height = min(round(height*factor), window.winfo_screenheight()-70)
    window.geometry(f'{width}x{height}+{max(16,(window.winfo_screenwidth()-width)//2)}+0')
    canvas = tk.Canvas(window, bg=ui.KEY_COLOR, highlightthickness=0, bd=0)
    canvas.pack(fill='both', expand=True)
    scale = 3
    image = Image.new('RGB', (width*scale, height*scale), ui.KEY_COLOR)
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((1,1,width*scale-2,height*scale-2),radius=18*scale,fill=SURFACE,
                           outline='#34353b',width=2)
    # Like the reference notch: attached shoulders, rounded lower corners.
    draw.rectangle((1,0,width*scale-2,18*scale),fill=SURFACE)
    window._shell_photo = ImageTk.PhotoImage(image.resize((width,height),Image.Resampling.LANCZOS))
    canvas.create_image(0,0,image=window._shell_photo,anchor='nw')
    canvas.create_oval(16,18,20,22,fill='#b9c2d1',outline='')
    canvas.create_text(width-101,21,text='Alt + V',fill=MUTED,font=('Segoe UI',8))
    def dismiss():
        getattr(window,'_on_close',window.destroy)()
    close = tk.Button(canvas,text='Close',command=dismiss,bg=SURFACE,fg=MUTED,
                      activebackground=FIELD,activeforeground=ui.TEXT,relief='flat',bd=0,
                      font=('Segoe UI',8),takefocus=True)
    canvas.create_window(width-27,21,window=close,width=42,height=24)
    body = tk.Frame(canvas,bg=SURFACE)
    canvas.create_window(0,44,anchor='nw',window=body,width=width,height=height-58)
    renderer=ApertureRenderer()
    wave_item=canvas.create_image(width/2,21)
    started=time.perf_counter()
    def tick():
        if not window.winfo_exists():
            return
        # Reuse the live Siri field, not a raster imitation of the mockup.
        wave=renderer._light_field(round(144*factor),28,time.perf_counter()-started,0.,True)
        base=Image.new('RGB',wave.size,SURFACE)
        from PIL import ImageChops
        window._wave_photo=ImageTk.PhotoImage(ImageChops.add(base,wave))
        canvas.itemconfigure(wave_item,image=window._wave_photo)
        window.after(66,tick)
    tick()
    origin=[]
    def drag_start(event):
        origin[:]=[event.x_root-window.winfo_x(),event.y_root-window.winfo_y()]
    def drag(event):
        if origin:
            window.geometry(f'+{event.x_root-origin[0]}+{event.y_root-origin[1]}')
    canvas.bind('<ButtonPress-1>',drag_start)
    canvas.bind('<B1-Motion>',drag)
    window.bind('<Escape>',lambda event:dismiss())
    window.protocol('WM_DELETE_WINDOW',dismiss)
    window._content=body
    return window,body


def label(ui,parent,text,**kwargs):
    result=tk.Label(parent,text=text,bg=SURFACE,fg=ui.TEXT,font=('Segoe UI',10),
                    anchor='w',justify='left',**kwargs)
    result.pack(fill='x',padx=18,pady=(8,0))
    return result


def button(ui,parent,text,command,primary=False):
    return tk.Button(parent,text=text,command=command,font=('Segoe UI',9),
                     bg='#e5ebfa' if primary else FIELD,fg='#121621' if primary else ui.TEXT,
                     activebackground='#ffffff' if primary else '#2b2c32',
                     activeforeground='#121621' if primary else ui.TEXT,
                     disabledforeground='#8991a2',relief='flat',bd=0,padx=12,pady=7,
                     highlightthickness=1,highlightbackground=SURFACE,highlightcolor='#c1c8db',
                     cursor='hand2',takefocus=True)
