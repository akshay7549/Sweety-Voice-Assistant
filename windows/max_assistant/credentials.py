"""Current-Windows-user DPAPI storage; keys never enter source/settings JSON."""
import ctypes
from ctypes import wintypes as w
import os
from pathlib import Path
import shutil
import tempfile

class Blob(ctypes.Structure):
    _fields_ = [('size', w.DWORD), ('data', ctypes.POINTER(ctypes.c_ubyte))]

def profile_directory():
    if os.name == 'nt':
        buffer = ctypes.create_unicode_buffer(32768)
        shell = ctypes.WinDLL('shell32')
        shell.SHGetFolderPathW.argtypes = [w.HWND,ctypes.c_int,w.HANDLE,w.DWORD,w.LPWSTR]
        # A packaged launcher can redirect LocalAppData. Use a shared per-user path.
        if shell.SHGetFolderPathW(None,0x28,None,0,buffer) == 0:
            profile = Path(buffer.value) / '.sweety'
            if not profile.exists() and shell.SHGetFolderPathW(None,0x1c,None,0,buffer) == 0:
                legacy = Path(buffer.value) / 'MaxELAssistant'
                if (legacy / 'settings.json').is_file():
                    with tempfile.TemporaryDirectory(dir=profile.parent) as temporary:
                        staging = Path(temporary) / 'profile'
                        shutil.copytree(legacy, staging, symlinks=True)
                        try:
                            staging.rename(profile)
                        except FileExistsError:
                            pass
            return profile
    return Path(os.environ.get('LOCALAPPDATA',Path.home()))/'MaxELAssistant'

def key_path():
    return profile_directory()/'gemini.key.dpapi'

def _crypt(data, protect):
    crypt = ctypes.WinDLL('crypt32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    buffer = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    source = Blob(len(data), buffer); output = Blob()
    if protect:
        fn = crypt.CryptProtectData
        fn.argtypes = [ctypes.POINTER(Blob), w.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, w.DWORD, ctypes.POINTER(Blob)]
        ok = fn(ctypes.byref(source), 'Sweety Gemini credential', None, None, None, 1, ctypes.byref(output))
    else:
        fn = crypt.CryptUnprotectData
        fn.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, w.DWORD, ctypes.POINTER(Blob)]
        ok = fn(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(output))
    if not ok: raise ctypes.WinError(ctypes.get_last_error())
    try: return ctypes.string_at(output.data, output.size)
    finally:
        kernel.LocalFree.argtypes = [ctypes.c_void_p]
        kernel.LocalFree(output.data)

def save_key(key):
    if not key or len(key)>4096 or '\n' in key: raise ValueError('Invalid credential')
    path = key_path(); path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_bytes(_crypt(key.encode(), True)); os.replace(temporary, path)

def load_key():
    path = key_path()
    return _crypt(path.read_bytes(), False).decode() if path.exists() else ''
