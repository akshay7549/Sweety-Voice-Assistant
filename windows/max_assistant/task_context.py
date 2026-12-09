"""Session-only verified navigation context, independent of inferred chat memory."""
from pathlib import Path
import threading
from .folder_navigation import THIS_PC


class NavigationContext:
    def __init__(self):
        self.folders=[]; self.index=-1; self.lock=threading.RLock()

    def visit(self, value):
        folder=str(value)
        if folder != THIS_PC: folder=str(Path(folder).resolve())
        with self.lock:
            if self.index >= 0 and self.folders[self.index].casefold()==folder.casefold(): return
            self.folders=self.folders[:self.index+1]+[folder]
            self.folders=self.folders[-20:];self.index=len(self.folders)-1

    def previous(self):
        with self.lock:
            if self.index < 1: raise ValueError('Pichhla verified folder yaad nahi hai. Folder ka naam bolo.')
            return self.folders[self.index-1]

    def confirm_previous(self, folder):
        with self.lock:
            if self.index < 1 or self.folders[self.index-1].casefold()!=str(folder).casefold():
                raise RuntimeError('Folder context badal gaya. Nayi request bolo.')
            self.index-=1

    def current(self):
        with self.lock:
            if self.index < 0: raise ValueError('Koi verified folder context nahi hai. Folder ka naam bolo.')
            return self.folders[self.index]
