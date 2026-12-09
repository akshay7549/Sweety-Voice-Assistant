"""Remember only target window metadata; capture pixels only for an approved request."""
import ctypes,io,os,threading,time
from ctypes import wintypes as w
import psutil
from .browser_policy import require_chrome_browser

def window_identity(hwnd):
    user = ctypes.WinDLL('user32', use_last_error=True)
    user.IsWindow.argtypes = [w.HWND]
    user.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
    if not hwnd or not user.IsWindow(hwnd):
        raise RuntimeError('Target window band ho gayi.')
    pid = w.DWORD()
    user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return {'hwnd': int(hwnd), 'pid': pid.value, 'created': psutil.Process(pid.value).create_time()}


def restore_input_focus(identity, stopped):
    """Recover only the pinned task window. Never follow the mouse or choose another app."""
    if stopped.is_set():
        raise RuntimeError('Task paused; focus recovery cancelled.')
    hwnd = validate_window_target(identity)
    user = ctypes.WinDLL('user32', use_last_error=True)
    user.SetForegroundWindow.argtypes = [w.HWND]
    user.GetForegroundWindow.restype = w.HWND
    activate_window(hwnd)
    deadline = time.monotonic() + .5
    while user.GetForegroundWindow() != hwnd and time.monotonic() < deadline:
        if stopped.wait(.025):
            raise RuntimeError('Task paused; focus recovery cancelled.')
    if stopped.is_set() or window_identity(hwnd) != identity or user.GetForegroundWindow() != hwnd:
        raise RuntimeError('Windows ne target focus allow nahi kiya; koi input nahi bheja.')


def restore_workflow_window(target,stopped):
    """Restore only the original workflow window, including after minimization."""
    identity={key:target[key] for key in ('hwnd','pid','created')}
    if stopped.is_set() or window_identity(identity['hwnd'])!=identity:
        raise RuntimeError('Workflow ki original app window badal gayi; input nahi bheja.')
    user=ctypes.WinDLL('user32',use_last_error=True)
    user.IsIconic.argtypes=[w.HWND];user.ShowWindowAsync.argtypes=[w.HWND,ctypes.c_int]
    if user.IsIconic(identity['hwnd']):user.ShowWindowAsync(identity['hwnd'],9)
    # Semantic UIA operations address the exact control; keyboard focus is not
    # required. Attaching input threads to a modal owner can deadlock the task.


def activate_window(hwnd):
    """Foreground a selected desktop window with balanced input-thread attachment."""
    user = ctypes.WinDLL('user32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    user.GetForegroundWindow.restype = w.HWND
    user.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
    user.GetWindowThreadProcessId.restype = w.DWORD
    user.AttachThreadInput.argtypes = [w.DWORD, w.DWORD, w.BOOL]
    user.AttachThreadInput.restype = w.BOOL
    user.SetForegroundWindow.argtypes = [w.HWND]
    user.BringWindowToTop.argtypes = [w.HWND]
    user.SetForegroundWindow(hwnd)
    if user.GetForegroundWindow() == hwnd:
        return
    caller = kernel.GetCurrentThreadId()
    threads = {user.GetWindowThreadProcessId(user.GetForegroundWindow(), None),
               user.GetWindowThreadProcessId(hwnd, None)}
    attached = []
    try:
        for thread in sorted(threads - {0, caller}):
            if user.AttachThreadInput(caller, thread, True):
                attached.append(thread)
        user.BringWindowToTop(hwnd)
        user.SetForegroundWindow(hwnd)
    finally:
        for thread in reversed(attached):
            user.AttachThreadInput(caller, thread, False)

def validate_window_target(target):
    """Validate the exact approved window without changing foreground/input focus."""
    user=ctypes.WinDLL('user32',use_last_error=True)
    user.IsWindow.argtypes=[w.HWND];user.IsWindowVisible.argtypes=[w.HWND];user.IsIconic.argtypes=[w.HWND]
    user.GetWindowThreadProcessId.argtypes=[w.HWND,ctypes.POINTER(w.DWORD)]
    hwnd=target['hwnd'];pid=w.DWORD()
    if not hwnd or not user.IsWindow(hwnd):raise RuntimeError('Selected window band ho gayi; app dobara select karke bolo.')
    user.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
    if pid.value!=target['pid'] or psutil.Process(pid.value).create_time()!=target['created']:raise RuntimeError('Selected window badal gayi; nayi request chahiye.')
    require_chrome_browser(psutil.Process(pid.value).name())
    if not user.IsWindowVisible(hwnd) or user.IsIconic(hwnd):raise RuntimeError('Selected window minimized/hidden hai; use kholkar screen padhne ko bolo.')
    user.OpenInputDesktop.argtypes=[w.DWORD,w.BOOL,w.DWORD];user.OpenInputDesktop.restype=w.HANDLE
    user.GetUserObjectInformationW.argtypes=[w.HANDLE,ctypes.c_int,ctypes.c_void_p,w.DWORD,ctypes.POINTER(w.DWORD)]
    user.CloseDesktop.argtypes=[w.HANDLE]
    desktop=user.OpenInputDesktop(0,False,1)
    if not desktop:raise PermissionError('Windows lock/UAC screen active hai; normal desktop par wapas aao.')
    try:
        name=ctypes.create_unicode_buffer(128);needed=w.DWORD()
        if not user.GetUserObjectInformationW(desktop,2,name,ctypes.sizeof(name),ctypes.byref(needed)) or name.value.casefold()!='default':raise PermissionError('Windows secure desktop active hai; normal desktop par wapas aao.')
    finally:user.CloseDesktop(desktop)
    affinity=w.DWORD();user.GetWindowDisplayAffinity.argtypes=[w.HWND,ctypes.POINTER(w.DWORD)]
    if user.GetWindowDisplayAffinity(hwnd,ctypes.byref(affinity)) and affinity.value:raise PermissionError('Is app window ne screen capture protection lagayi hai; ye window capture nahi hogi.')
    return hwnd

class ForegroundContext:
    def __init__(self):
        self.closed=threading.Event();self.lock=threading.Lock();self.last=None
        self.user=ctypes.WinDLL('user32',use_last_error=True)
        self.user.GetForegroundWindow.restype=w.HWND
        self.user.IsIconic.argtypes=[w.HWND]
        self.user.GetWindowThreadProcessId.argtypes=[w.HWND,ctypes.POINTER(w.DWORD)]
        self.user.GetWindowTextW.argtypes=[w.HWND,w.LPWSTR,ctypes.c_int]
        self.user.SetForegroundWindow.argtypes=[w.HWND];self.user.ShowWindow.argtypes=[w.HWND,ctypes.c_int]
        self.thread=threading.Thread(target=self.loop,daemon=True,name='sweety-target-context');self.thread.start()
    def loop(self):
        while not self.closed.is_set():
            try:
                hwnd=self.user.GetForegroundWindow();pid=w.DWORD();self.user.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
                if hwnd and pid.value not in (0,os.getpid()):
                    process=psutil.Process(pid.value);title=ctypes.create_unicode_buffer(1024);self.user.GetWindowTextW(hwnd,title,len(title))
                    if title.value and process.name().lower() not in ('lockapp.exe','consent.exe'):
                        with self.lock:self.last={'hwnd':int(hwnd),'pid':pid.value,'created':process.create_time(),'title':title.value,'seen':time.monotonic()}
            except (OSError,psutil.Error):pass
            self.closed.wait(.25)
    def snapshot(self):
        with self.lock:target=dict(self.last) if self.last else None
        if not target:raise ValueError('Target app ko ek baar foreground mein lao, phir screen padhne ko bolo.')
        return target
    def focus(self,target,actions):
        hwnd=target['hwnd'];pid=w.DWORD();self.user.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
        if pid.value!=target['pid'] or psutil.Process(pid.value).create_time()!=target['created']:raise RuntimeError('Target window changed; capture refused')
        if self.user.IsIconic(hwnd):self.user.ShowWindow(hwnd,9)
        if self.user.GetForegroundWindow()!=hwnd:self.user.SetForegroundWindow(hwnd)
        if self.user.GetForegroundWindow()!=hwnd:raise RuntimeError('Windows blocked target focus; click your target app and retry')
        actions.input_target=hwnd;actions.verify_input_target()
    def close(self):self.closed.set()

def jpeg_frame(image):
    copy=image.copy();copy.thumbnail((1600,1200));buffer=io.BytesIO()
    try:copy.convert('RGB').save(buffer,format='JPEG',quality=80);return buffer.getvalue()
    finally:copy.close()
