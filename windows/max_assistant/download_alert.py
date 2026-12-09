"""Recognize completed Chrome downloads by observing a file rename."""
import ctypes
from ctypes import wintypes as w
import os
from pathlib import Path
import time
import uuid


def windows_downloads_folder():
    folder_id = (ctypes.c_ubyte * 16).from_buffer_copy(
        uuid.UUID('374DE290-123F-4565-9164-39C4925E467B').bytes_le)
    shell = ctypes.WinDLL('shell32')
    get_folder = shell.SHGetKnownFolderPath
    get_folder.argtypes = [ctypes.c_void_p, w.DWORD, w.HANDLE, ctypes.POINTER(w.LPWSTR)]
    free = ctypes.WinDLL('ole32').CoTaskMemFree
    free.argtypes = [ctypes.c_void_p]
    free.restype = None
    value = w.LPWSTR()
    try:
        if get_folder(folder_id, 0, None, ctypes.byref(value)) != 0 or not value:
            raise OSError('Windows Downloads folder unavailable.')
        return Path(value.value)
    finally:
        if value:
            free(ctypes.cast(value, ctypes.c_void_p))


class DownloadAlert:
    def __init__(self):
        self.partial = {}
        self.previous = {}

    def scan(self, folder):
        current = {}
        with os.scandir(folder) as entries:
            for entry in entries:
                if not entry.is_file(follow_symlinks=False):
                    continue
                try:
                    # Windows DirEntry.stat can return zero for the file ID.
                    stat = os.stat(entry.path, follow_symlinks=False)
                except FileNotFoundError:
                    continue
                if stat.st_ino:
                    current[(stat.st_dev, stat.st_ino, stat.st_birthtime_ns)] = entry.name

        now = time.monotonic()
        completed = []
        for identity, name in current.items():
            if name.casefold().endswith('.crdownload'):
                self.partial[identity] = now
            elif identity in self.partial and self.previous.get(identity) == name:
                completed.append(name)
                del self.partial[identity]
        self.partial = {key: seen for key, seen in self.partial.items() if now - seen <= 180}
        self.previous = current
        return completed
