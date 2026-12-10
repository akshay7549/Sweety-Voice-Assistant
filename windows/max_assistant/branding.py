"""Shared desktop branding, separate from profile and instance identities."""
import ctypes
import os

VERSION = '1.0.2'
WINDOWS_APP_ID = 'Sweety.Assistant.Desktop'


def set_windows_app_id():
    if os.name != 'nt':
        return False
    shell = ctypes.WinDLL('shell32', use_last_error=True)
    shell.SetCurrentProcessExplicitAppUserModelID.argtypes = [ctypes.c_wchar_p]
    shell.SetCurrentProcessExplicitAppUserModelID.restype = ctypes.c_long
    return shell.SetCurrentProcessExplicitAppUserModelID(WINDOWS_APP_ID) == 0
