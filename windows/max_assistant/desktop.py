"""Per-user Windows background lifecycle, tray controls and single-instance guard."""
import ctypes
from ctypes import wintypes as w
from pathlib import Path
import threading
import time

CLASS_NAME = 'MaxELAssistant.Background.v1'
MUTEX_NAME = 'Local\\MaxELAssistant.Instance.v1'
SHOW_MESSAGE = 0x8002
SESSION_RETRY_TIMER = 0x51


class InstanceGuard:
    def __init__(self, name=MUTEX_NAME):
        self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        self.kernel.CreateMutexW.argtypes = [ctypes.c_void_p, w.BOOL, w.LPCWSTR]
        self.kernel.CreateMutexW.restype = w.HANDLE
        self.kernel.CloseHandle.argtypes = [w.HANDLE]
        ctypes.set_last_error(0)
        self.handle = self.kernel.CreateMutexW(None, False, name)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        self.already_running = ctypes.get_last_error() == 183

    def signal_show(self, class_name=CLASS_NAME, timeout=3, assistant=False):
        user = ctypes.WinDLL('user32', use_last_error=True)
        user.FindWindowW.argtypes = [w.LPCWSTR, w.LPCWSTR]
        user.FindWindowW.restype = w.HWND
        user.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            window = user.FindWindowW(class_name, None)
            if window:
                return bool(user.PostMessageW(window, SHOW_MESSAGE, int(assistant), 0))
            time.sleep(0.05)
        return False

    def close(self):
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None


class NativeTray:
    def __init__(self, callback, icon_path=None, *, class_name=CLASS_NAME, add_icon=True):
        self.callback, self.icon_path = callback, icon_path
        self.class_name, self.add_icon = class_name, add_icon
        self.ready = threading.Event()
        self.lock = threading.Lock()
        self.tip = 'Sweety — Starting personal assistant'
        self.available = False
        self.error = None
        self.hwnd = None
        self.session_notifications = False
        self.thread = threading.Thread(target=self._run, name='max-system-tray', daemon=True)
        self.thread.start()
        self.ready.wait(4)

    def set_tip(self, text):
        with self.lock:
            self.tip = str(text)[:127]
        if self.hwnd:
            self.user.PostMessageW(self.hwnd, 0x8003, 0, 0)

    def close(self):
        if self.hwnd:
            self.user.PostMessageW(self.hwnd, 0x0010, 0, 0)
        self.thread.join(timeout=3)

    def _run(self):
        try:
            self._windows_loop()
        except Exception as exc:
            self.error = str(exc)
            self.ready.set()

    def _windows_loop(self):
        user = self.user = ctypes.WinDLL('user32', use_last_error=True)
        shell = ctypes.WinDLL('shell32', use_last_error=True)
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        sessions = ctypes.WinDLL('wtsapi32', use_last_error=True)
        sessions.WTSRegisterSessionNotification.argtypes = [w.HWND, w.DWORD]
        sessions.WTSRegisterSessionNotification.restype = w.BOOL
        sessions.WTSUnRegisterSessionNotification.argtypes = [w.HWND]
        sessions.WTSUnRegisterSessionNotification.restype = w.BOOL
        LRESULT = ctypes.c_ssize_t
        WNDPROC = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)

        class WNDCLASS(ctypes.Structure):
            _fields_ = [('style', w.UINT), ('proc', WNDPROC), ('cls_extra', ctypes.c_int), ('wnd_extra', ctypes.c_int),
                        ('instance', w.HINSTANCE), ('icon', w.HICON), ('cursor', w.HANDLE), ('brush', w.HBRUSH),
                        ('menu', w.LPCWSTR), ('class_name', w.LPCWSTR)]
        class GUID(ctypes.Structure):
            _fields_ = [('a', w.DWORD), ('b', w.WORD), ('c', w.WORD), ('d', ctypes.c_ubyte * 8)]
        class NOTIFYICONDATA(ctypes.Structure):
            _fields_ = [('size', w.DWORD), ('hwnd', w.HWND), ('id', w.UINT), ('flags', w.UINT),
                        ('callback', w.UINT), ('icon', w.HICON), ('tip', w.WCHAR * 128),
                        ('state', w.DWORD), ('state_mask', w.DWORD), ('info', w.WCHAR * 256),
                        ('version', w.UINT), ('title', w.WCHAR * 64), ('info_flags', w.DWORD),
                        ('guid', GUID), ('balloon_icon', w.HICON)]

        kernel.GetModuleHandleW.argtypes = [w.LPCWSTR]
        kernel.GetModuleHandleW.restype = w.HMODULE
        user.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASS)]
        user.RegisterClassW.restype = w.ATOM
        user.UnregisterClassW.argtypes = [w.LPCWSTR, w.HINSTANCE]
        user.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int,
                                         ctypes.c_int, ctypes.c_int, w.HWND, w.HMENU, w.HINSTANCE, ctypes.c_void_p]
        user.CreateWindowExW.restype = w.HWND
        user.DefWindowProcW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
        user.DefWindowProcW.restype = LRESULT
        user.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
        user.DestroyWindow.argtypes = [w.HWND]
        user.SetTimer.argtypes = [w.HWND, ctypes.c_size_t, w.UINT, ctypes.c_void_p]
        user.SetTimer.restype = ctypes.c_size_t
        user.KillTimer.argtypes = [w.HWND, ctypes.c_size_t]
        user.KillTimer.restype = w.BOOL
        user.IsWindow.argtypes = [w.HWND]
        user.GetMessageW.argtypes = [ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT]
        user.TranslateMessage.argtypes = [ctypes.POINTER(w.MSG)]
        user.DispatchMessageW.argtypes = [ctypes.POINTER(w.MSG)]
        user.DispatchMessageW.restype = LRESULT
        user.RegisterWindowMessageW.argtypes = [w.LPCWSTR]
        user.RegisterWindowMessageW.restype = w.UINT
        user.LoadImageW.argtypes = [w.HINSTANCE, w.LPCWSTR, w.UINT, ctypes.c_int, ctypes.c_int, w.UINT]
        user.LoadImageW.restype = w.HANDLE
        user.LoadIconW.argtypes = [w.HINSTANCE, ctypes.c_void_p]
        user.LoadIconW.restype = w.HICON
        user.DestroyIcon.argtypes = [w.HICON]
        user.CreatePopupMenu.restype = w.HMENU
        user.AppendMenuW.argtypes = [w.HMENU, w.UINT, ctypes.c_size_t, w.LPCWSTR]
        user.TrackPopupMenu.argtypes = [w.HMENU, w.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.HWND, ctypes.c_void_p]
        user.TrackPopupMenu.restype = w.UINT
        user.DestroyMenu.argtypes = [w.HMENU]
        user.GetCursorPos.argtypes = [ctypes.POINTER(w.POINT)]
        user.SetForegroundWindow.argtypes = [w.HWND]
        shell.Shell_NotifyIconW.argtypes = [w.DWORD, ctypes.POINTER(NOTIFYICONDATA)]
        shell.Shell_NotifyIconW.restype = w.BOOL
        taskbar_created = user.RegisterWindowMessageW('TaskbarCreated')
        instance = kernel.GetModuleHandleW(None)
        icon = None
        icon_owned = False
        registered = False
        data = NOTIFYICONDATA()
        data.size = ctypes.sizeof(data)
        data.id, data.flags, data.callback = 1, 1 | 2 | 4, 0x8001

        def add():
            if not self.add_icon:
                self.available = True
                return
            data.version = 0
            self.available = bool(shell.Shell_NotifyIconW(0, ctypes.byref(data)))
            if self.available:
                data.version = 4
                shell.Shell_NotifyIconW(4, ctypes.byref(data))

        def register_session(hwnd):
            if self.session_notifications:
                return
            self.session_notifications = bool(sessions.WTSRegisterSessionNotification(hwnd, 0))
            if self.session_notifications:
                user.KillTimer(hwnd, SESSION_RETRY_TIMER)

        def unregister_session(hwnd):
            user.KillTimer(hwnd, SESSION_RETRY_TIMER)
            if self.session_notifications:
                sessions.WTSUnRegisterSessionNotification(hwnd)
                self.session_notifications = False

        def menu(hwnd):
            popup = user.CreatePopupMenu()
            try:
                for number, text in ((1005, 'Show assistant'), (1001, 'Open app / settings'), (1002, 'Pause assistant / microphone'), (1003, 'Resume assistant')):
                    user.AppendMenuW(popup, 0, number, text)
                user.AppendMenuW(popup, 0x800, 0, None)
                user.AppendMenuW(popup, 0, 1004, 'Quit Sweety completely')
                point = w.POINT()
                user.GetCursorPos(ctypes.byref(point))
                user.SetForegroundWindow(hwnd)
                selected = user.TrackPopupMenu(popup, 0x100 | 2, point.x, point.y, 0, hwnd, None)
                event = {1001: 'show', 1002: 'pause', 1003: 'resume', 1004: 'quit', 1005: 'assistant'}.get(selected)
                if event:
                    self.callback(event)
                user.PostMessageW(hwnd, 0, 0, 0)
            finally:
                user.DestroyMenu(popup)

        @WNDPROC
        def handler(hwnd, message, wp, lp):
            try:
                if message == SHOW_MESSAGE:
                    self.callback('assistant' if wp else 'show'); return 0
                if message == 0x0113 and wp == SESSION_RETRY_TIMER:
                    register_session(hwnd); return 0
                if message == 0x02B1 and wp == 0x8:  # WM_WTSSESSION_CHANGE / WTS_SESSION_UNLOCK
                    self.callback('unlock'); return 0
                if message == 0x0218 and wp in (0x7, 0x12):  # WM_POWERBROADCAST / resume
                    self.callback('audio_resume'); return 1
                if message == 0x8003:
                    with self.lock:
                        data.tip = self.tip
                    if self.available and self.add_icon:
                        shell.Shell_NotifyIconW(1, ctypes.byref(data))
                    return 0
                if message == 0x8001:
                    event = lp & 0xFFFF
                    if event in (0x0202, 0x0203, 0x0400):
                        self.callback('assistant')
                    elif event in (0x0205, 0x007B):
                        menu(hwnd)
                    return 0
                if taskbar_created and message == taskbar_created:
                    add(); return 0
                if message == 0x0010:
                    unregister_session(hwnd)
                    user.DestroyWindow(hwnd); return 0
                if message == 0x0002:
                    unregister_session(hwnd)
                    if self.add_icon:
                        shell.Shell_NotifyIconW(2, ctypes.byref(data))
                    self.available = False
                    user.PostQuitMessage(0)
                    return 0
            except Exception as exc:
                self.error = str(exc)
            return user.DefWindowProcW(hwnd, message, wp, lp)

        self._handler = handler
        try:
            if self.icon_path and Path(self.icon_path).exists():
                icon = user.LoadImageW(None, str(self.icon_path), 1, 32, 32, 0x10)
                icon_owned = bool(icon)
            if not icon:
                icon = user.LoadIconW(None, ctypes.c_void_p(32516))
            window_class = WNDCLASS()
            window_class.proc, window_class.instance, window_class.class_name = handler, instance, self.class_name
            if not user.RegisterClassW(ctypes.byref(window_class)):
                raise ctypes.WinError(ctypes.get_last_error())
            registered = True
            self.hwnd = user.CreateWindowExW(0, self.class_name, 'Sweety Assistant background', 0, 0, 0, 0, 0, None, None, instance, None)
            if not self.hwnd:
                raise ctypes.WinError(ctypes.get_last_error())
            register_session(self.hwnd)
            if not self.session_notifications:
                # Session services can still be starting when the sign-in shortcut launches us.
                user.SetTimer(self.hwnd, SESSION_RETRY_TIMER, 2000, None)
            data.hwnd, data.icon, data.tip = self.hwnd, icon, self.tip
            add()
            self.ready.set()
            message = w.MSG()
            while user.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                user.TranslateMessage(ctypes.byref(message))
                user.DispatchMessageW(ctypes.byref(message))
        except Exception as exc:
            self.error = str(exc)
            self.ready.set()
        finally:
            if self.hwnd and user.IsWindow(self.hwnd):
                unregister_session(self.hwnd)
                user.DestroyWindow(self.hwnd)
            self.hwnd = None
            if icon_owned and icon:
                user.DestroyIcon(icon)
            if registered:
                user.UnregisterClassW(self.class_name, instance)


def startup_shortcut():
    import os
    return Path(os.environ['APPDATA']) / 'Microsoft/Windows/Start Menu/Programs/Startup/Sweety Assistant.lnk'


def set_startup(enabled, executable, arguments=''):
    """Only call for an explicit owner setting/installation action."""
    from .startup import manage_startup
    return manage_startup('enable' if enabled else 'disable',executable,arguments)
