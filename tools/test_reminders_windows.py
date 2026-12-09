"""Real reminder form, persisted repeat, notification and cancellation with isolated data."""
import ctypes,json,sys,tempfile,threading,tkinter as tk
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'windows'))
from max_assistant import studio as studio_module,reminder_popup
from max_assistant.scheduler import Scheduler
from max_assistant.vision import physical_screen_coordinates
from ctypes import wintypes as w
from PIL import ImageGrab


def main():
    root=tk.Tk();root.withdraw()
    forms=[];popups=[];errors=[];report={};paused=threading.Event()
    app=NS(root=root,closed=False,epoch=0,store=NS(data={'reminder_timezone':'Asia/Kolkata'}),
           actions=NS(stop_event=paused),ui=lambda fn:root.after(0,fn))
    studio=studio_module.Studio.__new__(studio_module.Studio);studio.app=app;studio.closed=False
    original_form=studio_module.ToolWindow;original_show=reminder_popup.show_reminder
    user=ctypes.WinDLL('user32');user.GetForegroundWindow.restype=ctypes.c_void_p
    user.GetAncestor.argtypes=[w.HWND,w.UINT];user.GetAncestor.restype=w.HWND
    user.GetWindowRect.argtypes=[w.HWND,ctypes.POINTER(w.RECT)]
    def capture_window(window,path):
        with physical_screen_coordinates():
            bounds=w.RECT()
            hwnd=user.GetAncestor(window.winfo_id(),2)
            if not user.GetWindowRect(hwnd,ctypes.byref(bounds)):raise RuntimeError('Test window bounds unavailable')
            ImageGrab.grab(bbox=(bounds.left,bounds.top,bounds.right,bounds.bottom)).save(path)
    with tempfile.TemporaryDirectory(prefix='sweety-reminder-test-') as directory:
        studio.scheduler=Scheduler(Path(directory)/'jobs.db',studio.scheduled)
        def form(*args,**kwargs):
            result=original_form(*args,**kwargs);forms.append(result);return result
        def show(*args,**kwargs):
            before=user.GetForegroundWindow()
            popup=original_show(*args,**kwargs);root.update_idletasks()
            report['popup_does_not_take_focus']=report.get('popup_does_not_take_focus',True) and before==user.GetForegroundWindow()
            popups.append(popup)
            def capture():
                if not popup.winfo_exists():return
                if len(popups)==1:
                    capture_window(popup,ROOT/'build/reminder-alert-preview.png')
                popup.after(300,popup.destroy)
            popup.after(150,capture)
            return popup
        def start():
            studio.open_reminders();window=forms[0]
            window.fields['Reminder text'].set('Sweety reminder test')
            window.fields['Repeat'].set('Every N minutes')
            window.fields['Monthly day / minutes'].set('0.01')
            window.actions.winfo_children()[0].invoke()
            root.after(50,poll)
        def poll():
            rows=studio.scheduler.list()
            if rows and not report.get('form_saved'):
                report['form_saved']=True
                forms[0].window.withdraw()
                paused.set()
            if len(popups)>=2:
                report['repeat_alerts']=len(popups)
                report['cancelled']=studio.scheduler.cancel_pending(rows[0]['id'])
                report['assistant_remained_paused']=paused.is_set()
                root.after(500,root.quit)
            else:root.after(50,poll)
        def failure(*exc):
            errors.append(str(exc[1]));root.quit()
        root.report_callback_exception=failure
        root.after(12000,root.quit)
        try:
            with patch.object(studio_module,'ToolWindow',form),patch.object(reminder_popup,'show_reminder',show):
                root.after(0,start);root.mainloop()
            if errors or report.get('repeat_alerts',0)<2 or not report.get('popup_does_not_take_focus'):
                raise RuntimeError(str({'errors':errors,'report':report}))
        finally:
            studio.closed=True;studio.scheduler.close();root.destroy()
    (ROOT/'build/reminder-windows-report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
