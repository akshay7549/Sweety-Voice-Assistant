"""Small reminder alert independent of the assistant microphone popup."""
import tkinter as tk
import ctypes
from ctypes import wintypes as w
from tkinter import ttk


def show_reminder(root,title,*,snooze=None):
    popup=tk.Toplevel(root)
    popup.withdraw()
    popup.title('Sweety reminder')
    popup.attributes('-topmost',True)
    popup.resizable(False,False)
    frame=ttk.Frame(popup,padding=18);frame.pack(fill='both',expand=True)
    ttk.Label(frame,text='Sweety • Yaad dilana tha',font=('Segoe UI',12,'bold')).pack(anchor='w')
    ttk.Label(frame,text=title,wraplength=340).pack(anchor='w',pady=12)
    row=ttk.Frame(frame);row.pack(fill='x')
    ttk.Button(row,text='Theek hai',command=popup.destroy).pack(side='right')
    if snooze:
        def later():
            snooze();popup.destroy()
        ttk.Button(row,text='5 minute baad',command=later).pack(side='left')
    popup.update_idletasks()
    width,height=380,max(150,popup.winfo_reqheight())
    popup.geometry(f'{width}x{height}+{max(0,root.winfo_screenwidth()-width-24)}+{max(0,root.winfo_screenheight()-height-72)}')
    popup.update_idletasks()
    user=ctypes.WinDLL('user32',use_last_error=True)
    user.GetAncestor.argtypes=[w.HWND,w.UINT];user.GetAncestor.restype=w.HWND
    hwnd=user.GetAncestor(popup.winfo_id(),2)
    user.GetWindowLongPtrW.argtypes=[w.HWND,ctypes.c_int];user.GetWindowLongPtrW.restype=ctypes.c_ssize_t
    user.SetWindowLongPtrW.argtypes=[w.HWND,ctypes.c_int,ctypes.c_ssize_t];user.SetWindowLongPtrW.restype=ctypes.c_ssize_t
    user.SetWindowLongPtrW(hwnd,-20,user.GetWindowLongPtrW(hwnd,-20)|0x08000000|0x80)
    popup.deiconify()
    root.bell()
    return popup
