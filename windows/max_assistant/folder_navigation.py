"""Display local folders in Explorer; path data is never executable shell text."""
import ctypes
import json
import re
import sys
import uuid
from pathlib import Path

THIS_PC = '::{20D04FE0-3AEA-1069-A2D8-08002B30309D}'
ALIASES = {
    'desktop': 'Desktop', 'डेस्कटॉप': 'Desktop',
    'downloads': 'Downloads', 'download': 'Downloads', 'डाउनलोड': 'Downloads', 'डाउनलोड्स': 'Downloads',
    'documents': 'Documents', 'document': 'Documents', 'डॉक्यूमेंट्स': 'Documents', 'दस्तावेज': 'Documents',
    'pictures': 'Pictures', 'photos': 'Pictures', 'पिक्चर्स': 'Pictures', 'फोटो': 'Pictures',
    'music': 'Music', 'संगीत': 'Music', 'videos': 'Videos', 'वीडियो': 'Videos',
    'this pc': 'This PC', 'my computer': 'This PC', 'this computer': 'This PC',
    'file explorer': 'This PC', 'explorer': 'This PC', 'फाइल एक्सप्लोरर': 'This PC',
    'दिस पीसी': 'This PC', 'दिस पी सी': 'This PC', 'माय कंप्यूटर': 'This PC',
    'drive': 'This PC', 'drives': 'This PC', 'ड्राइव': 'This PC',
}
LETTERS = {'सी': 'C', 'डी': 'D', 'ई': 'E', 'एफ': 'F', 'जी': 'G',
           'c': 'C', 'see': 'C', 'd': 'D', 'dee': 'D', 'e': 'E', 'f': 'F', 'g': 'G'}
FOLDER_IDS = {
    'Desktop': 'B4BFCC3A-DB2C-424C-B029-7FE99A87C641',
    'Downloads': '374DE290-123F-4565-9164-39C4925E467B',
    'Documents': 'FDD39AD0-238F-46AF-ADB4-6C85480369C7',
    'Pictures': '33E28130-4E1E-4676-835A-98395C3BC3BB',
    'Music': '4BD8D571-6D19-48D3-BE97-422220080E43',
    'Videos': '18989B1D-99B5-455B-841C-AB7C74E4DDFC',
}


def clean_target(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 1000 or any(ord(c) < 32 for c in value):
        raise ValueError('Folder ka naam ya exact local path bolo.')
    value = value.strip()
    if len(value) > 1 and value[0] == value[-1] and value[0] in ('"', "'"):
        value = value[1:-1].strip()
    return value


def canonical_target(value):
    value = clean_target(value)
    low = value.casefold()
    if low==THIS_PC.casefold():return 'This PC'
    if low in ALIASES:
        return ALIASES[low]
    drive = re.fullmatch(r'([a-z]|see|dee|सी|डी|ई|एफ|जी)\s*(?::|drive|ड्राइव)', low)
    if not drive:
        drive = re.fullmatch(r'(?:drive|ड्राइव)\s+([a-z]|see|dee|सी|डी|ई|एफ|जी)', low)
    if drive:
        return LETTERS.get(drive[1], drive[1].upper()) + ':\\'
    return value


def parse_folder_request(text):
    text = re.sub(r'^(?:task\s*bar|taskbar|टास्कबार)\s+(?:se|mein|me|par|से|में|पर)\s+', '', text, flags=re.I)
    match = re.fullmatch(r'(?:open|show)\s+(?:the\s+)?(.+)|(.+?)\s+(?:kholo|khol\s+do|open\s+karo|open\s+kar\s+do|खोलो|खोल\s+दो|ओपन\s+करो)', text, re.I)
    if not match:
        return None
    target = (match[1] or match[2]).strip()
    if target.casefold() in ('folder', 'फोल्डर'):
        raise ValueError('Kaunsa folder kholna hai? Folder ka naam ya exact path bolo.')
    explicit = re.fullmatch(r'(?:folder|फोल्डर)\s+(.+)|(.+?)\s+(?:folder|फोल्डर)', target, re.I)
    if explicit:
        return canonical_target(explicit[1] or explicit[2])
    canonical = canonical_target(target)
    if target.casefold() in ALIASES or re.fullmatch(r'[A-Za-z]:[\\/].*', canonical):
        return canonical
    return None


def known_folders():
    shell = ctypes.WinDLL('shell32', use_last_error=True)
    ole = ctypes.WinDLL('ole32', use_last_error=True)
    shell.SHGetKnownFolderPath.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    shell.SHGetKnownFolderPath.restype = ctypes.c_long
    ole.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    result = {}
    for name, guid in FOLDER_IDS.items():
        identifier = ctypes.create_string_buffer(uuid.UUID(guid).bytes_le)
        pointer = ctypes.c_void_p()
        status = shell.SHGetKnownFolderPath(identifier, 0, None, ctypes.byref(pointer))
        try:
            if status == 0 and pointer.value:
                result[name] = Path(ctypes.wstring_at(pointer))
        finally:
            if pointer.value:
                ole.CoTaskMemFree(pointer)
    return result


def resolve_folder(value, workspace):
    value = canonical_target(value)
    if value == 'This PC':
        return THIS_PC
    if value.startswith(('\\\\', '//', '\\\\?\\', '\\\\.\\')) or '://' in value:
        raise ValueError('Is command ke liye local drive/folder ka path bolo.')
    known = known_folders()
    if value in FOLDER_IDS:
        candidates = [known[value]] if value in known else []
    elif re.match(r'^[A-Za-z]:[\\/]', value):
        candidates = [Path(value)]
    else:
        # Exact relative child only; do not guess arbitrary filesystem matches.
        parts = re.split(r'[\\/]', value)
        head = ALIASES.get(parts[0].casefold())
        if head in known and len(parts) > 1:
            candidates = [known[head].joinpath(*parts[1:])]
        else:
            if any(p in ('', '.', '..') for p in parts) or ':' in value:
                raise ValueError('Exact absolute local folder path bolo.')
            candidates = [Path(workspace).joinpath(*parts)]
            candidates.extend(root.joinpath(*parts) for root in known.values())
    found = []
    for candidate in candidates:
        if candidate.is_dir():
            resolved = candidate.resolve()
            if str(resolved).startswith(('\\\\', '//')):
                raise ValueError('Local folder path chahiye.')
            if resolved not in found:
                found.append(resolved)
    if len(found) != 1:
        raise ValueError('Folder nahi mila. Exact path bolo, jaise D:\\Projects.' if not found
                         else 'Is naam ke kai folders hain. Exact full path bolo.')
    return str(found[0])


def open_folder(value, workspace, cancelled=lambda: False):
    from .platform_windows import powershell
    if cancelled():
        raise RuntimeError('Folder opening stopped.')
    target = resolve_folder(value, workspace)
    if cancelled():
        raise RuntimeError('Folder opening stopped.')
    scripts = Path(__file__).parent / 'scripts' if getattr(sys, 'frozen', False) else Path(__file__).parents[1] / 'scripts'
    result = json.loads(powershell((scripts / 'open-folder.ps1').read_text(encoding='utf-8-sig'),
                                  input_text=json.dumps({'path': target}), timeout=22))
    if not result.get('verified') or result.get('path', '').casefold().rstrip('\\') != target.casefold().rstrip('\\'):
        raise RuntimeError('Explorer ka displayed folder verify nahi hua; success confirm nahi kar sakti.')
    if cancelled():
        raise RuntimeError('Task stopped. Folder navigation pehle ho sakti hai; koi naya action nahi chala.')
    import psutil
    from ctypes import wintypes as w
    from .perception import activate_window, window_identity
    hwnd = int(result['hwnd'])
    identity = window_identity(hwnd)
    if psutil.Process(identity['pid']).name().casefold() != 'explorer.exe':
        raise RuntimeError('Verified Explorer window changed.')
    user = ctypes.WinDLL('user32', use_last_error=True)
    user.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
    user.GetForegroundWindow.restype = w.HWND
    user.ShowWindow(hwnd, 9)
    activate_window(hwnd)
    result['focused'] = user.GetForegroundWindow() == hwnd
    result['message'] = 'Folder Explorer mein khula aur location verify hui.' if result['focused'] else 'Folder location verify hui; Windows ne foreground focus nahi diya.'
    return json.dumps(result, ensure_ascii=False)
