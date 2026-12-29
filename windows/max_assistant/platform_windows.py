from __future__ import annotations

import ctypes
from contextlib import contextmanager, nullcontext
from ctypes import wintypes
import datetime as dt
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import threading
import tempfile
import time
import urllib.parse

from .core import Action
from .browser_policy import CHROME_NAMES, other_browser, require_chrome_browser
from .speech import OfflineSpeech, NoSpeechDetected


class AppWindowNotFound(ValueError):
    pass


def registered_executable(store, name):
    configured = store.data.get('apps', {}).get(name.strip().casefold())
    return Path(configured).resolve() if configured else None


def open_chrome(url=None):
    import winreg

    candidates = []
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, r'Software\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe') as key:
                candidates.append(Path(os.path.expandvars(winreg.QueryValue(key, None).strip('"'))))
        except OSError:
            pass
    for variable in ('ProgramFiles', 'ProgramFiles(x86)', 'LOCALAPPDATA'):
        if os.environ.get(variable):
            candidates.append(Path(os.environ[variable]) / 'Google' / 'Chrome' / 'Application' / 'chrome.exe')
    executable = next((path for path in candidates if path.is_absolute() and path.is_file()), None)
    if executable is None:
        raise RuntimeError('Google Chrome installation not found.')
    subprocess.Popen([str(executable), *([url] if url else [])])

CREATE_NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
HELP = '''Try these commands (Hindi/Hinglish variants also work):
time / battery / status
open notepad / chrome kholo / open youtube.com
WhatsApp kholo / Akshay ko hello bhej do / send hello to Akshay on WhatsApp
search weather Delhi
volume up / volume down / volume mute
list files / create folder notes / read file notes.txt
write file note.txt | Hello / move file note.txt | renamed.txt
type Hello world / press ctrl+s / click 500 400 / scroll down
lock computer / shutdown computer
run command Get-Process
stop

Normal conversation: tum kaise ho? / mera naam kya hai?
Memory: yaad rakho mujhe Hindi pasand hai
Task: Open Notepad and type Hello Sweety

Files stay inside your selected file root. Input and shell permissions are off initially.
Typing, clicks, file writes/deletion, shell, lock and shutdown need local approval.
Local AI conversation and task plans work without a Gemini key when the local brain is installed.
Task approval prompts can be turned on or off in Device access & alerts.
Phone: back / home / recents / notifications / settings / click text <label>.
Phone control requires the Android app open and the relevant Android permissions.'''


def powershell(script, *, input_text=None, timeout=20):
    result = subprocess.run(
        ['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', script],
        input=input_text, capture_output=True, text=True, encoding='utf-8', errors='replace',
        timeout=timeout, creationflags=CREATE_NO_WINDOW)
    if result.returncode:
        raise RuntimeError(result.stderr.strip()[-800:] or 'Windows action failed')
    return result.stdout.strip('\ufeff\r\n ')


class WakePaused(Exception):
    """Expected cancellation when foreground audio takes priority."""


class Voice:
    def __init__(self, script_dir: Path):
        self.script_dir = script_dir
        self.lock = threading.RLock()
        self.operation = threading.Lock()
        self.process = None
        self.mode = None
        self.wake_enabled = False
        self.wake_suspensions = 0
        self.cancel_generation = 0
        self.offline = OfflineSpeech()
        self.capture_allowed = lambda:True
        self.backend = 'windows'
        self.speech_language = 'auto'
        self.prefer_female = True
        self.lower_media_while_listening = False
        self.wake_diagnostics = {}

    def cancel(self):
        with self.lock:
            self.cancel_generation += 1
            if self.process and self.process.poll() is None:
                self.process.terminate()

    def enable_wake(self, enabled):
        with self.lock:
            self.wake_enabled = bool(enabled)
            if not enabled and self.mode in ('wake', 'wake-verify') and self.process and self.process.poll() is None:
                self.process.terminate()

    @contextmanager
    def pause_wake(self):
        # Registration and process creation share one lock. A wake process cannot
        # start between this pause and foreground microphone/speaker acquisition.
        with self.lock:
            self.wake_suspensions += 1
            if self.mode in ('wake', 'wake-verify') and self.process and self.process.poll() is None:
                self.process.terminate()
        try:
            yield
        finally:
            with self.lock:
                self.wake_suspensions -= 1

    def wake_active(self):
        with self.lock:
            return self.mode == 'wake' and self.process is not None and self.process.poll() is None

    def _run(self, script, payload, timeout, *, mode='foreground', on_ready=None):
        if script in ('listen.ps1','wake.ps1') and not payload.get('audio_file') and not self.capture_allowed():
            raise PermissionError('Microphone permission off hai. Features tab se allow karein.')
        with self.lock:
            generation = self.cancel_generation
        scope = self.pause_wake() if mode == 'foreground' else nullcontext()
        with scope, self.operation:
            with self.lock:
                if mode == 'foreground' and generation != self.cancel_generation:
                    raise RuntimeError('Voice cancelled')
                if mode == 'wake' and (not self.wake_enabled or self.wake_suspensions):
                    raise WakePaused()
                if mode == 'wake':
                    self.wake_diagnostics = {}
                proc = subprocess.Popen(
                    ['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', str(self.script_dir / script)],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    text=True, encoding='utf-8', errors='replace', creationflags=CREATE_NO_WINDOW)
                self.process, self.mode = proc, mode
            try:
                if mode == 'wake':
                    proc.stdin.write(json.dumps(payload, ensure_ascii=True))
                    proc.stdin.close()
                    lines = []
                    for line in proc.stdout:
                        line = line.strip('\ufeff\r\n ')
                        lines.append(line)
                        if line == 'READY' and on_ready:
                            on_ready()
                        elif line.startswith('WAKE_CHECK ') and len(line) < 1024:
                            try:
                                check = json.loads(line[11:])
                                if isinstance(check, dict) and (check.get('expected') is True or not self.wake_diagnostics.get('expected')):
                                    self.wake_diagnostics = check
                            except (ValueError, TypeError):
                                pass
                    stderr = proc.stderr.read()
                    proc.wait(timeout=3)
                    stdout = '\n'.join(lines)
                else:
                    stdout, stderr = proc.communicate(json.dumps(payload, ensure_ascii=True), timeout=timeout)
                if proc.returncode:
                    with self.lock:
                        if mode == 'wake' and (not self.wake_enabled or self.wake_suspensions):
                            raise WakePaused()
                    raise RuntimeError(stderr.strip()[-600:] or 'Voice cancelled or unavailable')
                return stdout.strip('\ufeff\r\n ')
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()
                raise RuntimeError('Voice timeout. Microphone aur installed speech language check karo.') from None
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=3)
                for stream in (proc.stdin, proc.stdout, proc.stderr):
                    if stream and not stream.closed:
                        stream.close()
                with self.lock:
                    if self.process is proc:
                        self.process, self.mode = None, None

    def speak(self, text):
        return self._run('speak.ps1', {'text': text[:1500],'prefer_female':self.prefer_female}, 90)

    def listen_confirmation(self, language=''):
        if not self.capture_allowed():raise PermissionError('Microphone permission off hai; approval button use karein.')
        # English-only Windows dictation often misses Hindi haan/nahi.
        # Use the installed multilingual model for this short local response.
        if self.offline.available:
            return self._listen_offline(None, lambda _: None)
        return self.listen(language)

    def listen(self, language='', *, audio_file=None, progress=None):
        if not audio_file and not self.capture_allowed():raise PermissionError('Microphone permission off hai. Features tab se allow karein.')
        from .music_listening import quiet_playback
        with quiet_playback(enabled=self.lower_media_while_listening):
            return self._listen_command(language, audio_file=audio_file, progress=progress)

    def _listen_command(self, language='', *, audio_file=None, progress=None):
        if self.backend == 'whisper':
            return self._listen_offline(audio_file, progress or (lambda _: None))
        payload = {'language': language, 'beep': True}
        if audio_file:
            payload['audio_file'] = str(audio_file)
        output = self._run('listen.ps1', payload, 40)
        try:
            result = json.loads(output)
        except (ValueError, TypeError):
            raise RuntimeError('Speech service ka response nahi mila. Sweety restart karke retry karo.') from None
        if not isinstance(result, dict):
            raise RuntimeError('Speech service ne valid command nahi di. Koi action nahi hua.')
        if result.get('status') == 'no_speech':
            raise NoSpeechDetected('Awaaz samajh nahi aayi. Mic mute/input check karo; beep ke baad “open notepad” English mein bolo.')
        if result.get('status') != 'recognized' or not isinstance(result.get('text'), str) or not result['text'].strip():
            raise RuntimeError('Speech service ne valid command nahi di. Koi action nahi hua.')
        return result['text']

    def _listen_offline(self, audio_file, progress):
        with self.lock:
            generation = self.cancel_generation
        def cancelled():
            return generation != self.cancel_generation
        def register(proc):
            with self.lock:
                self.process = proc
                if proc and cancelled():
                    proc.terminate()
        with self.pause_wake(), self.operation:
            if cancelled():
                raise RuntimeError('Voice cancelled')
            with self.lock:
                self.mode = 'capture'
            try:
                return self.offline.listen(cancelled, register, progress, audio_file=audio_file,
                                           language=self.speech_language)
            finally:
                with self.lock:
                    self.process, self.mode = None, None

    def wait_for_wake(self, language='', on_ready=None, audio_file=None):
        from .wake_confirmation import windows_wake_confirmed, prepare_candidate
        with self.lock:
            generation = self.cancel_generation
        with tempfile.TemporaryDirectory(prefix='sweety-wake-') as job:
            candidate = Path(job) / 'candidate.wav'
            payload = {'language': language, 'candidate_file': str(candidate)}
            if audio_file:
                payload['audio_file'] = str(audio_file)
            result = self._run('wake.ps1', payload, None, mode='wake', on_ready=on_ready)
            if 'WAKE' not in result.splitlines() or not candidate.is_file():
                return False
            if not windows_wake_confirmed(result):
                return False
            def cancelled():
                with self.lock:
                    return (generation != self.cancel_generation or not self.wake_enabled
                            or self.wake_suspensions > 0 or not self.capture_allowed())
            with self.operation:
                if cancelled():
                    raise WakePaused()
                with self.lock:
                    self.mode = 'wake-verify'
                try:
                    try:
                        source = prepare_candidate(candidate, Path(job) / 'verify.wav')
                    except (ValueError, EOFError):
                        return False
                    return not cancelled()
                except RuntimeError:
                    if cancelled():
                        raise WakePaused() from None
                    raise
                finally:
                    with self.lock:
                        self.process, self.mode = None, None


def file_path(root: Path, raw) -> Path:
    if not isinstance(raw, str) or not raw or '\x00' in raw:
        raise ValueError('Valid file path required')
    if raw.startswith(('\\\\', '//')) or ':' in raw:
        raise ValueError('Use a relative path inside file root')
    root = root.resolve()
    candidate = (root / raw).resolve()
    if not candidate.is_relative_to(root):
        raise ValueError('Path file root ke bahar hai')
    # Junctions/symlinks resolved above. Forbid alternate data streams on Windows.
    return candidate


def press_key(combo):
    keys = {'ctrl': 0x11, 'control': 0x11, 'alt': 0x12, 'shift': 0x10, 'win': 0x5B,
            'enter': 0x0D, 'tab': 9, 'escape': 0x1B, 'esc': 0x1B, 'space': 0x20,
            'backspace': 8, 'delete': 0x2E, 'up': 0x26, 'down': 0x28,
            'left': 0x25, 'right': 0x27, 'home': 0x24, 'end': 0x23,
            'pageup': 0x21, 'pagedown': 0x22}
    keys.update({f'f{i}': 0x6F + i for i in range(1, 13)})
    values = []
    for part in str(combo).casefold().split('+'):
        part = part.strip()
        if part in keys:
            values.append(keys[part])
        elif len(part) == 1 and part.isascii() and part.isalnum():
            values.append(ord(part.upper()))
        else:
            raise ValueError('Unsupported key: ' + part)
    if not 1 <= len(values) <= 5:
        raise ValueError('Invalid key combination')
    for key in values:
        ctypes.windll.user32.keybd_event(key, 0, 0, 0)
    for key in reversed(values):
        ctypes.windll.user32.keybd_event(key, 0, 2, 0)


def type_unicode(text):
    # SendInput's union must include MOUSEINPUT so size/alignment matches Win32.
    ulong_ptr = ctypes.c_size_t
    class Mouse(ctypes.Structure):
        _fields_ = [('dx', wintypes.LONG), ('dy', wintypes.LONG), ('data', wintypes.DWORD),
                    ('flags', wintypes.DWORD), ('time', wintypes.DWORD), ('extra', ulong_ptr)]
    class Keyboard(ctypes.Structure):
        _fields_ = [('vk', wintypes.WORD), ('scan', wintypes.WORD), ('flags', wintypes.DWORD),
                    ('time', wintypes.DWORD), ('extra', ulong_ptr)]
    class Union(ctypes.Union):
        _fields_ = [('mi', Mouse), ('ki', Keyboard)]
    class Input(ctypes.Structure):
        _fields_ = [('type', wintypes.DWORD), ('union', Union)]
    encoded = text.encode('utf-16-le')
    for i in range(0, len(encoded), 2):
        unit = int.from_bytes(encoded[i:i + 2], 'little')
        for flags in (4, 6):
            item = Input(type=1, union=Union(ki=Keyboard(0, unit, flags, 0, 0)))
            if ctypes.windll.user32.SendInput(1, ctypes.byref(item), ctypes.sizeof(Input)) != 1:
                raise RuntimeError('Windows blocked input. Target may require elevated privileges.')


class WindowsActions:
    def __init__(self, store):
        self.store = store
        self.stop_event = threading.Event()
        self.process = None
        self.input_target = None
        self.input_identity = None
        self.launch_requests = {}

    def focus_app(self, requested, *, read_only=False, title_matches=None, wait_seconds=4, allow_multiple=False):
        requested = str(requested).strip().casefold()
        require_chrome_browser(requested)
        chrome_only = requested in CHROME_NAMES
        if chrome_only:
            requested = 'chrome'
        registered = registered_executable(self.store, requested)
        if registered is not None:
            require_chrome_browser(registered)
        requested = requested.removesuffix('.exe')
        if not requested: raise ValueError('Target app name chahiye.')
        user = ctypes.WinDLL('user32', use_last_error=True)
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
        user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user.IsWindowVisible.argtypes = [wintypes.HWND]
        user.IsIconic.argtypes = [wintypes.HWND]
        user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        user.SetForegroundWindow.argtypes = [wintypes.HWND]
        user.GetForegroundWindow.restype = wintypes.HWND
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        matches = []
        @callback_type
        def visit(hwnd, _):
            if not user.IsWindowVisible(hwnd): return True
            title = ctypes.create_unicode_buffer(1024)
            user.GetWindowTextW(hwnd, title, len(title))
            if not title.value: return True
            if title_matches is not None and not title_matches(title.value): return True
            pid = wintypes.DWORD(); user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            handle = kernel.OpenProcess(0x1000, False, pid.value)
            executable = None
            if handle:
                try:
                    path = ctypes.create_unicode_buffer(32768); size = wintypes.DWORD(len(path))
                    if kernel.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)):
                        executable = Path(path.value)
                finally: kernel.CloseHandle(handle)
            if executable is not None and other_browser(executable):
                return True
            if chrome_only and (executable is None or executable.name.casefold() != 'chrome.exe'):
                return True
            if registered is not None:
                matched = executable == registered
            else:
                matched = (executable is not None and executable.stem.casefold() == requested) or title.value.casefold() == requested
            if matched:
                matches.append((hwnd, title.value))
            return True
        deadline = time.monotonic() + wait_seconds
        while not self.stop_event.is_set():
            matches.clear(); user.EnumWindows(visit, 0)
            if matches or time.monotonic() >= deadline: break
            self.stop_event.wait(0.1)
        if not read_only:self.input_target = None
        if not matches:
            raise AppWindowNotFound('Target app ki khuli window nahi mili.')
        if len(matches) != 1 and not allow_multiple:
            raise ValueError('Ek se zyada matching windows hain. Exact window title bolo.')
        foreground=user.GetForegroundWindow()
        hwnd,title=next((item for item in matches if item[0]==foreground),matches[0])
        if read_only:
            import psutil
            pid=wintypes.DWORD();user.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
            return {'hwnd':int(hwnd),'title':title,'pid':pid.value,'created':psutil.Process(pid.value).create_time()}
        if user.IsIconic(hwnd):
            user.ShowWindow(hwnd, 9)
        if user.GetForegroundWindow() != hwnd:
            from .perception import activate_window
            activate_window(hwnd)
            focus_deadline = time.monotonic() + 1
            while user.GetForegroundWindow() != hwnd and time.monotonic() < focus_deadline:
                if self.stop_event.wait(.05):
                    raise RuntimeError('Focus cancelled.')
        if user.GetForegroundWindow() != hwnd: raise RuntimeError('Windows ne app focus allow nahi kiya; koi text type nahi hua.')
        self.input_target = hwnd
        from .perception import window_identity
        self.input_identity = window_identity(hwnd)
        return 'Target app focus verified: ' + title

    def verify_input_target(self):
        if self.stop_event.is_set():
            raise RuntimeError('Task paused; input roka gaya.')
        user = ctypes.WinDLL('user32', use_last_error=True)
        user.GetForegroundWindow.restype = wintypes.HWND
        user.IsWindow.argtypes = [wintypes.HWND]
        if not self.input_target or not user.IsWindow(self.input_target):
            raise RuntimeError('Target app focus verify nahi hua. Typing/input roka gaya; focus_app step chahiye.')
        from .perception import window_identity, restore_input_focus
        identity = window_identity(self.input_target)
        if self.input_identity and self.input_identity['hwnd'] == self.input_target and self.input_identity != identity:
            raise RuntimeError('Target app process badal gaya; naya focus_app step chahiye.')
        if user.GetForegroundWindow() != self.input_target:
            if not self.store.data.get('app_focus_mode', True) or self.input_identity != identity:
                raise RuntimeError('Target app focus verify nahi hua. Typing/input roka gaya; focus_app step chahiye.')
            restore_input_focus(identity, self.stop_event)
        self.input_identity = identity

    def cancel(self):
        self.stop_event.set()
        self.cancel_process(self.process)

    def cancel_process(self, proc):
        if proc and proc.poll() is None:
            subprocess.run(['taskkill.exe', '/PID', str(proc.pid), '/T', '/F'], capture_output=True, creationflags=CREATE_NO_WINDOW)

    def execute(self, action: Action):
        from .feature_controls import require_action
        require_action(self.store.data,action)
        if self.stop_event.is_set() and action.kind != 'stop':
            raise RuntimeError('Assistant stopped. Resume from desktop first.')
        kind, args = action.kind, action.args
        if kind in ('type_text', 'press_key', 'click', 'move_mouse', 'scroll'):
            import psutil

            user = ctypes.WinDLL('user32')
            user.GetForegroundWindow.restype = wintypes.HWND
            user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
            foreground_pid = wintypes.DWORD()
            user.GetWindowThreadProcessId(user.GetForegroundWindow(), ctypes.byref(foreground_pid))
            if foreground_pid.value:
                require_chrome_browser(psutil.Process(foreground_pid.value).name())
        if kind == 'focus_app': return self.focus_app(args.get('app', ''))
        if kind == 'help':
            return HELP
        if kind == 'say':
            return str(args.get('text', ''))[:4000]
        if kind == 'time':
            return dt.datetime.now().strftime('Abhi %I:%M %p, %d %B %Y hai.')
        if kind == 'status':
            return f'{platform.system()} {platform.release()} | {platform.machine()} | Sweety ready'
        if kind == 'battery':
            class Power(ctypes.Structure):
                _fields_ = [('ac', ctypes.c_ubyte), ('flag', ctypes.c_ubyte), ('percent', ctypes.c_ubyte),
                            ('reserved', ctypes.c_ubyte), ('life', wintypes.DWORD), ('full', wintypes.DWORD)]
            p = Power()
            if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(p)):
                raise RuntimeError('Battery status unavailable')
            if p.flag == 128 or p.percent == 255:
                return 'Battery information available nahi hai (desktop PC ho sakta hai).'
            return f'Battery {p.percent} percent. ' + ('Charger connected.' if p.ac == 1 else 'Battery par chal raha hai.')
        if kind == 'settings':
            os.startfile('ms-settings:')
            return 'Settings kholne ka request bheja.'
        if kind == 'open_app':
            app = str(args.get('app', '')).strip().casefold()
            require_chrome_browser(app)
            if app in CHROME_NAMES:
                app = 'chrome'
            configured = registered_executable(self.store, app)
            if configured is not None:
                require_chrome_browser(configured)
            if re.sub(r"[\s'’._-]",'',app) in ('whatsapp','whatsappdesktop','whatsappdesktopapp','whatsappapp','whatsappforwindows','whatapp','व्हाट्सऐप','व्हाट्सएप','व्हाट्सअप'):
                app='whatsapp'
            app = {'नोटपैड': 'notepad', 'कैलकुलेटर': 'calculator', 'क्रोम': 'chrome',
                   'ब्राउज़र': 'browser', 'पेंट': 'paint', 'सेटिंग्स': 'settings'}.get(app, app)
            aliases = {'google chrome': 'chrome', 'browser': 'chrome', 'calc': 'calculator',
                       'explorer': 'file explorer', 'notepad plus plus': 'notepad++'}
            app = aliases.get(app, app)
            try:
                self.focus_app(app, read_only=True, wait_seconds=0)
            except AppWindowNotFound:
                pass
            except ValueError:
                return f'{app} ki windows pehle se khuli hain. Exact window title bolo.'
            else:
                try:
                    self.focus_app(app, wait_seconds=0)
                except (ValueError, RuntimeError):
                    return f'{app} pehle se khuli hai. Windows ne focus switch nahi kiya.'
                return f'{app} ki khuli window reuse ki.'
            if self.stop_event.is_set():
                raise RuntimeError('App launch stopped.')
            if time.monotonic() - self.launch_requests.get(app, float('-inf')) < 8:
                return f'{app} khul rahi hai. Thoda wait karo.'

            def launched(message):
                self.launch_requests[app] = time.monotonic()
                return message

            if app == 'whatsapp':
                try:
                    os.startfile('whatsapp://')
                except OSError:
                    raise ValueError('WhatsApp Desktop install/login karo; whatsapp: protocol handler available nahi hai.') from None
                return launched('WhatsApp Desktop kholne ka request bheja.')
            defaults = {'notepad': 'notepad.exe', 'calculator': 'calc.exe', 'calc': 'calc.exe',
                        'explorer': 'explorer.exe', 'file explorer': 'explorer.exe',
                        'paint': 'mspaint.exe', 'task manager': 'taskmgr.exe'}
            if app in ('chrome', 'google chrome', 'browser'):
                open_chrome()
                return launched('Google Chrome kholne ka request bheja.')
            if app in ('settings', 'सेटिंग'):
                os.startfile('ms-settings:')
                return launched('Settings kholne ka request bheja.')
            target = self.store.data.get('apps', {}).get(app) or defaults.get(app)
            if not target:
                launch = powershell(r'''
$requested = [Console]::In.ReadToEnd().Trim()
$maxLaunchCandidates = @(Get-StartApps | Where-Object { $_.Name -eq $requested })
if ($maxLaunchCandidates.Count -ne 1) { throw 'No unique installed app with that exact name. Register its EXE in Sweety Settings.' }
$entry = $maxLaunchCandidates[0]
$launcher = New-Object -ComObject Shell.Application
$launcher.ShellExecute(('shell:AppsFolder\' + $entry.AppID))
[Console]::Write('Installed app launch requested.')
''', input_text=app)
                return launched(launch)
            subprocess.Popen([target], creationflags=CREATE_NO_WINDOW)
            return launched(app + ' launch kiya.')
        if kind in ('open_url', 'search_web'):
            url = args.get('url', '') if kind == 'open_url' else 'https://www.google.com/search?q=' + urllib.parse.quote(str(args.get('query', '')))
            parsed = urllib.parse.urlsplit(str(url))
            if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
                raise ValueError('Only valid HTTP/HTTPS URLs allowed')
            open_chrome(url)
            return 'Google Chrome ko URL kholne ka request bheja.'
        if kind in ('list_files', 'read_file', 'write_file', 'mkdir', 'move_file', 'delete_file'):
            root = Path(self.store.data['file_root'])
            root.mkdir(parents=True, exist_ok=True)
            path = file_path(root, args.get('path', '.'))
            if kind == 'list_files':
                return '\n'.join(('📁 ' if p.is_dir() else '📄 ') + p.name for p in sorted(path.iterdir())[:100]) or 'Folder khaali hai.'
            if kind == 'read_file':
                if path.stat().st_size > 100_000:
                    raise ValueError('File bahut badi hai (100 KB limit).')
                return path.read_text(encoding='utf-8')[:12000]
            if path == root:
                raise ValueError('File root ko modify nahi kar sakte')
            if kind == 'mkdir':
                path.mkdir(parents=True, exist_ok=False)
                return 'Folder ban gaya.'
            if kind == 'write_file':
                content = str(args.get('text', ''))
                if len(content.encode('utf-8')) > 100_000:
                    raise ValueError('100 KB maximum')
                path.write_text(content, encoding='utf-8')
                return 'File save ho gayi.'
            if kind == 'move_file':
                destination = file_path(root, args.get('destination', ''))
                if destination.exists():
                    raise ValueError('Destination pehle se hai; overwrite nahi hua.')
                path.rename(destination)
                return 'File move ho gayi.'
            if path.is_dir():
                raise ValueError('Directory delete supported nahi hai; Explorer use karo.')
            # Recycle rather than permanently remove. Path is data on stdin, not shell text.
            powershell("Add-Type -AssemblyName Microsoft.VisualBasic; $p=[Console]::In.ReadToEnd(); [Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile($p,'OnlyErrorDialogs','SendToRecycleBin')", input_text=str(path))
            return 'File Recycle Bin mein bhej di.'
        if kind == 'type_text':
            type_unicode(str(args.get('text', ''))[:8000])
            return 'Text input bheja.'
        if kind == 'press_key':
            press_key(args.get('key', ''))
            return 'Key input bheja.'
        if kind in ('click', 'move_mouse'):
            x, y = int(args['x']), int(args['y'])
            user = ctypes.windll.user32
            left, top = user.GetSystemMetrics(76), user.GetSystemMetrics(77)
            width, height = user.GetSystemMetrics(78), user.GetSystemMetrics(79)
            if not (left <= x < left + width and top <= y < top + height):
                raise ValueError('Click point desktop screens ke bahar hai.')
            if not user.SetCursorPos(x, y):
                raise RuntimeError('Windows ne pointer move allow nahi kiya.')
            if kind == 'click':
                user.mouse_event(2, 0, 0, 0, 0)
                user.mouse_event(4, 0, 0, 0, 0)
            return 'Mouse input bheja.'
        if kind == 'scroll':
            direction = args.get('direction')
            if direction not in ('up', 'down'):
                raise ValueError('Direction up/down honi chahiye')
            ctypes.windll.user32.mouse_event(0x800, 0, 0, 360 if direction == 'up' else -360, 0)
            return 'Scroll input bheja.'
        if kind == 'volume':
            direction = args.get('direction')
            keys = {'up': 0xAF, 'down': 0xAE, 'mute': 0xAD}
            if direction not in keys:
                raise ValueError('Use volume up/down/mute')
            key = keys[direction]
            ctypes.windll.user32.keybd_event(key, 0, 0, 0)
            ctypes.windll.user32.keybd_event(key, 0, 2, 0)
            return 'Volume input bheja.'
        if kind == 'lock':
            if not ctypes.windll.user32.LockWorkStation():
                raise RuntimeError('Windows lock request failed')
            return 'Windows lock request bheja.'
        if kind == 'shutdown':
            subprocess.run(['shutdown.exe', '/s', '/t', '30'], check=True, creationflags=CREATE_NO_WINDOW)
            return 'Shutdown 30 seconds mein. Cancel karne ke liye desktop par Cancel shutdown dabao.'
        if kind == 'run_command':
            command = args.get('command', '')
            if not isinstance(command, str) or not command.strip() or len(command) > 4000:
                raise ValueError('Invalid command')
            proc = subprocess.Popen(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', command],
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                    encoding='utf-8', errors='replace', creationflags=CREATE_NO_WINDOW)
            self.process = proc
            try:
                deadline = time.monotonic() + 20
                while True:
                    try:
                        out, err = proc.communicate(timeout=0.2)
                        break
                    except subprocess.TimeoutExpired:
                        if self.stop_event.is_set():
                            self.cancel()
                            proc.communicate()
                            raise RuntimeError('Command cancelled') from None
                        if time.monotonic() >= deadline:
                            raise
            except subprocess.TimeoutExpired:
                subprocess.run(['taskkill.exe', '/PID', str(proc.pid), '/T', '/F'], capture_output=True, creationflags=CREATE_NO_WINDOW)
                raise RuntimeError('Command timeout. Process tree ko stop karne ka request bheja.') from None
            finally:
                self.process = None
            return f'Exit {proc.returncode}\n{out[-10000:]}\n{err[-2000:]}'
        if kind == 'stop':
            self.stop_event.set()
            return 'Assistant stopped. Resume desktop se karo.'
        raise ValueError('Yeh action Windows par supported nahi hai.')
