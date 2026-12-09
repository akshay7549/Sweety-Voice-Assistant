"""Read-only folder → bounded filename search → idempotent local preview."""
import fnmatch
import hashlib
import json
import os
from pathlib import Path
import threading
import time
from .folder_navigation import THIS_PC, resolve_folder, open_folder


def fingerprint(path):
    if path.stat().st_size > 30 * 1024 ** 2:
        raise ValueError('File preview limit 30 MB hai.')
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        while block := stream.read(1024 * 1024): digest.update(block)
    return digest.hexdigest()


def find_unique(root, query, cancelled):
    if cancelled(): raise RuntimeError('File task stopped.')
    if not isinstance(query, str) or not query.strip() or len(query) > 240 or any(c in query for c in '\\/:'):
        raise ValueError('File ka naam ya pattern bolo, jaise report.pdf.')
    query = query.strip().casefold()
    # Exact direct-child filename takes precedence over recursive matches.
    direct = root / query
    if not any(c in query for c in '*?[') and not direct.is_symlink() and direct.is_file(): return direct
    matches = []; count = 0; directory_count = 0; deadline = time.monotonic() + 10
    for base, dirs, files in os.walk(root, followlinks=False):
        directory_count += 1
        if cancelled(): raise RuntimeError('File task stopped.')
        if directory_count > 5000 or time.monotonic() > deadline:
            raise ValueError('Search partial hai. Chhota exact folder ya file path bolo.')
        dirs[:] = [d for d in dirs if d not in ('.git', '.venv', 'node_modules')
                   and not (Path(base) / d).is_symlink() and not (Path(base) / d).is_junction()]
        for name in files:
            if cancelled(): raise RuntimeError('File task stopped.')
            count += 1
            if count > 50000 or time.monotonic() > deadline:
                raise ValueError('Search partial hai. Chhota exact folder ya file path bolo.')
            path = Path(base) / name
            if path.is_symlink(): continue
            if fnmatch.fnmatch(name.casefold(), query) or query in name.casefold(): matches.append(path)
            if len(matches) > 1:
                raise ValueError('Kai matching files hain: ' + ', '.join(p.name for p in matches[:3]) + '. Exact filename ya narrower folder bolo.')
    if not matches: raise ValueError('File nahi mili. Filename ya folder correct karo.')
    return matches[0]


class FileWorkflow:
    def __init__(self, workspace, preview, *, navigator=open_folder, progress=lambda _: None):
        self.workspace, self.preview, self.navigator, self.progress = workspace, preview, navigator, progress
        self.pending = None
        self.lock = threading.Lock()

    def run(self, folder='', query='', *, resume=False, cancelled=lambda: False):
        if not self.lock.acquire(False): raise RuntimeError('Pehla file task finish hone do.')
        try:
            if resume:
                if not self.pending: raise ValueError('Koi pending file task nahi hai.')
                state = self.pending
            else:
                self.pending = None
                root = resolve_folder(folder, self.workspace())
                if root == THIS_PC: raise ValueError('Search ke liye exact drive ya folder bolo.')
                state = {'folder': root, 'query': query, 'step': 0}
                self.pending = state
            root = Path(state['folder'])
            def check():
                if cancelled():
                    self.pending = None
                    raise RuntimeError('File task stopped; nayi request chahiye.')
                if not root.is_dir(): raise ValueError('Selected folder available nahi hai.')
            def retry_read(callback):
                for attempt in range(2):
                    check()
                    try: return callback()
                    except (RuntimeError, OSError):
                        check()
                        if attempt: raise
                        self.progress('Read/navigation step dobara verify kar rahi hoon…')
            check()
            if state['step'] == 0:
                self.progress('1/3 Folder khol rahi hoon…')
                def navigate():
                    outcome = self.navigator(state['folder'], self.workspace(), cancelled)
                    outcome = json.loads(outcome) if isinstance(outcome,str) else outcome
                    if not isinstance(outcome,dict) or not outcome.get('verified') or Path(outcome.get('path','')).resolve() != root.resolve():
                        raise RuntimeError('Folder location verify nahi hui.')
                    return outcome
                retry_read(navigate)
                check(); state['step'] = 1
            if state['step'] == 1:
                self.progress('2/3 File dhundh rahi hoon…')
                selected = retry_read(lambda: find_unique(root, state['query'], cancelled))
                state.update(file=str(selected), digest=fingerprint(selected), step=2)
            check()
            selected = Path(state['file'])
            if not selected.is_file() or not selected.resolve().is_relative_to(root.resolve()) or selected.is_symlink():
                raise ValueError('Selected file badal gayi. Nayi file request bolo.')
            if fingerprint(selected) != state['digest']:
                raise ValueError('Search ke baad file content badla. Nayi request chahiye.')
            self.progress('3/3 File display aur verify kar rahi hoon…')
            # Preview uses the same window per canonical file, including retries/resume.
            result = retry_read(lambda: self.preview(selected, state['digest'], cancelled))
            check()
            if not result.get('visible') or result.get('sha256') != state['digest']:
                raise RuntimeError('Preview verify nahi hui. Bolo file ka kaam jaari rakho.')
            self.pending = None
            self.progress('3/3 Preview ready')
            return {'file': str(selected), 'steps_completed': 3, 'preview_verified': True,
                    'message': 'Folder khola, file mili aur uska local preview display par verify hua.'}
        except Exception as error:
            if cancelled(): self.pending = None
            if isinstance(error, ValueError) and self.pending and self.pending['step'] >= 2:
                self.pending = None
            if self.pending is not None and isinstance(error, (RuntimeError, OSError)):
                raise RuntimeError(f'Step {self.pending["step"]+1}/3: '+str(error) + ' Bolo “file ka kaam jaari rakho”; completed steps repeat nahi honge.') from error
            raise
        finally:
            self.lock.release()
