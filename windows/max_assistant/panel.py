"""Small non-activating microphone surface; full controls remain in Settings/tray."""
import ctypes
from ctypes import wintypes as w
import tkinter as tk


class AssistantPanel:
    WIDTH, HEIGHT = 200, 96

    def __init__(self, root, talk, open_app, pause, *, history=None):
        self.root = root
        self.window = tk.Toplevel(root)
        self.window.withdraw()
        self.window.title('Sweety microphone')
        self.window.overrideredirect(True)
        self.window.configure(bg='#282825')
        self.window.resizable(False, False)
        self.window.attributes('-topmost', True)
        self.status = tk.StringVar(value='Hey Sweety')
        self.mood = tk.StringVar()
        self.request = tk.StringVar()
        self.last_response = ''
        self.progress = tk.StringVar()
        self.canvas = tk.Canvas(self.window, width=self.WIDTH, height=self.HEIGHT, bg='#282825', highlightthickness=0)
        self.canvas.pack()
        self.background = self.canvas.create_rectangle(0, 0, 199, 95, outline='#454540')
        self.canvas.create_oval(13, 12, 18, 17, fill='#78d8e8', outline='')
        self.caption = self.canvas.create_text(25, 15, text='Sweety', anchor='w', fill='#c6c6c2', font=('Segoe UI', 9))
        self.canvas.create_oval(75, 40, 125, 90, fill='#3b3b38', outline='', tags='mic')
        self.ring = self.canvas.create_oval(76, 41, 124, 89, outline='#3b3b38', width=2, tags='mic')
        self.canvas.create_line(100, 53, 100, 65, fill='#7ee1f2', width=7, capstyle='round', tags='mic')
        self.canvas.create_arc(90, 52, 110, 74, start=180, extent=180, style='arc', outline='#7ee1f2', width=2, tags='mic')
        self.canvas.create_line(100, 74, 100, 79, fill='#7ee1f2', width=2, tags='mic')
        self.canvas.create_line(95, 79, 105, 79, fill='#7ee1f2', width=2, tags='mic')
        self.canvas.create_rectangle(14, 47, 54, 87, fill='#282825', outline='', tags='settings')
        self.canvas.create_text(34, 66, text='\u2699', fill='#ededeb', font=('Segoe UI Symbol', 18), tags='settings')
        self.canvas.create_rectangle(146, 47, 186, 87, fill='#282825', outline='', tags='help')
        self.canvas.create_oval(158, 58, 174, 74, outline='#ededeb', tags='help')
        self.canvas.create_text(166, 66, text='?', fill='#ededeb', font=('Segoe UI', 10), tags='help')
        self.canvas.create_rectangle(174, 2, 198, 28, fill='#282825', outline='', tags='close')
        self.canvas.create_line(182, 11, 189, 18, fill='#ededeb', tags='close')
        self.canvas.create_line(189, 11, 182, 18, fill='#ededeb', tags='close')
        self.progress_text = self.canvas.create_text(12, 104, anchor='nw', width=176, text='', fill='#dfdfdb', font=('Segoe UI',8), tags='progress')
        self.canvas.create_rectangle(12,123,188,125,fill='#464642',outline='',tags='progress')
        self.progress_bar = self.canvas.create_rectangle(12,123,12,125,fill='#70d4e5',outline='',tags='progress')
        self.canvas.itemconfigure('progress',state='hidden')
        for tag, callback in (('settings', open_app), ('mic', pause), ('close', pause), ('help', self.show_help)):
            self.canvas.tag_bind(tag, '<Button-1>', lambda event, command=callback: self.activate(command))
            self.canvas.tag_bind(tag, '<Enter>', lambda event: self.canvas.configure(cursor='hand2'))
            self.canvas.tag_bind(tag, '<Leave>', lambda event: self.canvas.configure(cursor=''))
        self.avatar = self  # Same lightweight audio-level interface as the former avatar.
        self.menu = tk.Menu(self.window, tearoff=False)
        self.menu.add_command(label='Speak', command=talk)
        self.menu.add_command(label='Open Sweety settings', command=open_app)
        if history: self.menu.add_command(label='Recent activity / resume task', command=history)
        self.menu.add_command(label='Pause - Hey Sweety to resume', command=pause)
        self.menu.add_command(label='Hide microphone', command=self.hide)
        self.canvas.bind('<Button-3>', lambda event: self.menu.tk_popup(event.x_root, event.y_root))
        self.window.bind('<Escape>', lambda _: self.hide())
        self.status.trace_add('write', lambda *_: self.audio(0))
        self.progress.trace_add('write', lambda *_: self.refresh_progress())

    @property
    def visible(self):
        return self.window.state() != 'withdrawn'

    def show(self, text=None):
        if text:
            self.request.set(text)
        user = ctypes.WinDLL('user32', use_last_error=True)
        area = w.RECT()
        user.SystemParametersInfoW.argtypes = [w.UINT, w.UINT, ctypes.c_void_p, w.UINT]
        if not user.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0):
            area.right, area.bottom = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        height=132 if self.progress.get() else self.HEIGHT
        self.canvas.configure(height=height)
        self.canvas.coords(self.background,0,0,self.WIDTH-1,height-1)
        x = max(area.left, area.left + (area.right - area.left - self.WIDTH) // 2)
        y = max(area.top, area.bottom - height - 20)
        self.window.geometry(f'{self.WIDTH}x{height}+{x}+{y}')
        self.window.update_idletasks()
        user.GetAncestor.argtypes = [w.HWND, w.UINT]; user.GetAncestor.restype = w.HWND
        hwnd = user.GetAncestor(self.window.winfo_id(), 2)
        get_style = user.GetWindowLongPtrW
        set_style = user.SetWindowLongPtrW
        get_style.argtypes = [w.HWND, ctypes.c_int]; get_style.restype = ctypes.c_ssize_t
        set_style.argtypes = [w.HWND, ctypes.c_int, ctypes.c_ssize_t]; set_style.restype = ctypes.c_ssize_t
        set_style(hwnd, -20, get_style(hwnd, -20) | 0x08000000 | 0x80)  # NOACTIVATE, TOOLWINDOW
        self.window.deiconify()
        user.SetWindowPos.argtypes = [w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.UINT]
        user.SetWindowPos(hwnd, w.HWND(-1), x, y, self.WIDTH, height, 0x10 | 0x40)  # NOACTIVATE, SHOWWINDOW
        gdi = ctypes.WinDLL('gdi32', use_last_error=True)
        gdi.CreateRoundRectRgn.argtypes = [ctypes.c_int] * 6
        gdi.CreateRoundRectRgn.restype = w.HANDLE
        gdi.DeleteObject.argtypes = [w.HANDLE]
        user.SetWindowRgn.argtypes = [w.HWND, w.HANDLE, w.BOOL]
        region = gdi.CreateRoundRectRgn(0, 0, self.WIDTH + 1, height + 1, 14, 14)
        if region and not user.SetWindowRgn(hwnd, region, True):
            gdi.DeleteObject(region)

    def set_progress(self,message):
        self.progress.set(str(message)[:90])

    def refresh_progress(self):
        import re
        import tkinter.font as fonts
        text=self.progress.get()
        self.canvas.itemconfigure('progress',state='normal' if text else 'hidden')
        font=fonts.Font(root=self.window,font=('Segoe UI',8))
        shown=text
        while shown and font.measure(shown)>176:shown=shown[:-1]
        if shown!=text:shown=shown[:-1]+'…'
        self.canvas.itemconfigure(self.progress_text,text=shown,fill='#efa3a3' if text.startswith('Task ruka:') else '#dfdfdb')
        match=re.match(r'(\d+)/(\d+)',text)
        fraction=0
        if match and int(match[2]):
            fraction=max(0,int(match[1])-(0 if text.lower().endswith('ready') else 1))/int(match[2])
        self.canvas.coords(self.progress_bar,12,123,12+176*min(1,fraction),125)
        if self.visible:self.show()

    def activate(self, command):
        self.canvas.configure(cursor='')
        command()

    def show_help(self):
        from tkinter import messagebox
        messagebox.showinfo('Sweety voice help',
            'Hey Sweety bolkar shuru karein.\n\n'
            'Beech ka mic ya X: pause. Hey Sweety se resume.\n'
            'Gear: Sweety settings.\n\n'
            'Jaise: Downloads kholo, C drive kholo, ya screen dekho.\n'
            'Activity dikhao / file ka kaam jaari rakho.', parent=self.window)

    def audio(self, level):
        status = self.status.get().casefold()
        speaking = 'bol rahi' in status
        caption = ('Sweety bol rahi hai' if speaking else 'Playback detected' if 'playback' in status
                   else 'Sweety sun rahi hai' if 'sun rahi' in status or 'listening' in status
                   else 'Connecting...' if 'connect' in status else 'Sweety')
        self.canvas.itemconfigure(self.caption, text=caption)
        self.canvas.itemconfigure(self.ring, outline='#b5a1f5' if speaking else '#6bc9db',
                                  width=1 + min(3, max(0, float(level)) * 3))

    def response(self, text):
        self.last_response = str(text)[:3000]

    def hide(self):
        self.window.withdraw()
