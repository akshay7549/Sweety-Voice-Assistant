"""Explicit owner-triggered Windows operations; no startup scans or power changes."""
import ctypes,json,os,subprocess,time
from ctypes import wintypes as w
from pathlib import Path
import psutil
from .browser_policy import CHROME_NAMES, other_browser, require_chrome_browser

NO_WINDOW=0x08000000
def run(args,timeout=30):
    r=subprocess.run(args,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=timeout,creationflags=NO_WINDOW)
    if r.returncode:raise RuntimeError((r.stderr or r.stdout or 'Windows command failed')[-1500:])
    return r.stdout.strip()
def ps(script,payload=None,timeout=30):
    return run_ps(script,payload,timeout)
def run_ps(script,payload=None,timeout=30):
    code="$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.Encoding]::UTF8; $p=[Console]::In.ReadToEnd()|ConvertFrom-Json; "+script
    r=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',code],input=json.dumps(payload or {}),capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=timeout,creationflags=NO_WINDOW)
    if r.returncode:raise RuntimeError((r.stderr or 'Windows feature unavailable')[-1200:])
    return r.stdout.strip()

def snapshot():
    memory=psutil.virtual_memory();disk=psutil.disk_usage(Path.home().anchor)
    rows=[]
    for p in psutil.process_iter(['pid','name','username','memory_info','create_time']):
        try:
            item=p.info;rows.append({'pid':item['pid'],'name':item['name'],'ram_mb':round(item['memory_info'].rss/1024**2,1),'created':item['create_time'],'owner':item['username']})
        except (psutil.Error,TypeError):pass
    return {'cpu_percent':psutil.cpu_percent(interval=.2),'ram_percent':memory.percent,'disk_free_gb':round(disk.free/1024**3,1),'processes':sorted(rows,key=lambda x:x['ram_mb'],reverse=True)[:100]}

def terminate_process(pid,created):
    pid=int(pid)
    protected={0,4,os.getpid(),os.getppid()}
    if pid in protected:raise ValueError('Protected process')
    p=psutil.Process(pid)
    if p.create_time()!=float(created) or p.username()!=psutil.Process().username():raise ValueError('Process identity/owner changed; refused')
    require_chrome_browser(p.name())
    if p.name().lower() in ('explorer.exe','winlogon.exe','csrss.exe','lsass.exe','services.exe','svchost.exe','max-el-assistant.exe'):raise ValueError('Protected desktop/system process')
    p.terminate();return 'Termination requested. Unsaved work may be lost.'

CURRENT_WINDOW_NAMES = frozenset({'this', 'this app', 'this window', 'current app', 'current window',
                                  'foreground app', 'active app', 'it', 'ye', 'ye app', 'is app', 'isko', 'ise',
                                  'ye window', 'is window', 'इसे', 'इस ऐप', 'ये ऐप', 'इस विंडो'})


def close_app(name, *, preferred=None, registered=None, cancelled=lambda: False):
    """Request a normal close on one visible window owned by the current user."""
    name = name.strip().casefold()
    if not name or len(name) > 200:
        raise ValueError('Give the exact app name or window title.')
    user = ctypes.WinDLL('user32', use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    user.EnumWindows.argtypes = [callback_type, w.LPARAM]
    user.GetForegroundWindow.restype = w.HWND
    user.IsWindow.argtypes = [w.HWND]
    user.IsWindowVisible.argtypes = [w.HWND]
    user.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
    user.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
    user.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
    owner = psutil.Process().username()
    matched = []
    aliases = {'google chrome': 'chrome', 'chrome browser': 'chrome', 'browser': 'chrome',
               'windows settings': 'systemsettings', 'settings': 'systemsettings',
               'calculator': 'calculatorapp', 'whatsapp desktop': 'whatsapp',
               'कैलकुलेटर': 'calculatorapp', 'नोटपैड': 'notepad', 'क्रोम': 'chrome',
               'chat gpt': 'chatgpt', 'चैट जीपीटी': 'chatgpt',
               'व्हाट्सऐप': 'whatsapp', 'व्हाट्सएप': 'whatsapp'}
    name = name.removeprefix('the ').strip()
    current = name in CURRENT_WINDOW_NAMES
    short_name = name.removesuffix(' app').removesuffix(' application').removesuffix(' window')
    require_chrome_browser(short_name)
    if registered is not None:
        require_chrome_browser(registered)
    chrome_only = short_name in CHROME_NAMES
    requested = 'chrome' if chrome_only else aliases.get(name, aliases.get(short_name, short_name)).removesuffix('.exe')
    titles = {name, short_name, requested}
    if requested == 'calculatorapp':
        titles.add('calculator')
    if requested == 'systemsettings':
        titles.add('settings')

    def is_preferred(window):
        return bool(preferred and window[:3] == (preferred['hwnd'], preferred['pid'], preferred['created']))

    @callback_type
    def visit(hwnd, _):
        title = ctypes.create_unicode_buffer(512)
        if not user.IsWindowVisible(hwnd) or not user.GetWindowTextW(hwnd, title, len(title)):
            return True
        pid = w.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        try:
            process = psutil.Process(pid.value)
            exe = process.name().casefold()
            if (other_browser(exe) or (chrome_only and exe != 'chrome.exe') or pid.value in (os.getpid(), os.getppid()) or
                    exe in ('explorer.exe', 'sweety-assistant.exe', 'max-el-assistant.exe', 'lockapp.exe', 'consent.exe') or
                    process.username() != owner):
                return True
            window = (hwnd, pid.value, process.create_time(), title.value)
            if current:
                if is_preferred(window):
                    if exe.startswith(('chatgpt.', 'codex.')) or title.value.casefold().startswith(('chatgpt', 'codex')):
                        return True
                    matched.append(window)
            elif registered is not None:
                if Path(process.exe()) == registered:
                    matched.append(window)
            elif (title.value.casefold() in titles or requested == exe.removesuffix('.exe') or
                  (requested == 'whatsapp' and exe == 'whatsapp.root.exe')):
                matched.append(window)
        except (psutil.Error, OSError):
            pass
        return True

    user.EnumWindows(visit, 0)
    if len(matched) > 1:
        foreground = user.GetForegroundWindow()
        active = [window for window in matched if window[0] == foreground]
        matched = active or [window for window in matched if is_preferred(window)] or matched
    if not matched:
        if current:
            raise ValueError('Pichhli active window is command ke liye available nahi hai. App ka exact naam bolkar close karo.')
        raise ValueError(f'“{name}” naam ki khuli window nahi mili. App ka naam ya title bar ka text bolo.')
    if len(matched) > 1:
        raise ValueError('Is naam ki ek se zyada windows khuli hain. Jis window ko band karna hai uska exact title bolo.')
    hwnd, expected_pid, created, title = matched[0]
    pid = w.DWORD()
    user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if pid.value != expected_pid or psutil.Process(pid.value).create_time() != created:
        raise RuntimeError('Target window changed.')
    if cancelled():
        raise RuntimeError('Close stopped.')
    if not user.PostMessageW(hwnd, 0x0010, 0, 0):
        raise ctypes.WinError(ctypes.get_last_error())
    for _ in range(20):
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not user.IsWindow(hwnd) or not user.IsWindowVisible(hwnd) or pid.value != expected_pid:
            return f'{title} ki window band ho gayi.'
        if cancelled():
            break
        time.sleep(.05)
    return f'{title} ko close request bheji. Window abhi khuli hai. Agar save ka prompt hai to use check karo.'

def brightness(value):
    value=int(value)
    if not 0<=value<=100:raise ValueError('Brightness must be 0–100')
    return ps('$m=Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods; if(-not $m){throw "This display does not expose Windows brightness control"}; $m | Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{Timeout=1;Brightness=[byte]$p.value} | Out-Null; "Brightness updated"',{'value':value})

def volume(value):
    value=int(value)
    if not 0<=value<=100:raise ValueError('Volume must be 0–100')
    import comtypes
    from pycaw.pycaw import AudioUtilities
    comtypes.CoInitialize()
    try:
        endpoint=AudioUtilities.GetSpeakers().EndpointVolume
        endpoint.SetMasterVolumeLevelScalar(value/100,None)
        return 'System volume set to '+str(value)+'%'
    finally:comtypes.CoUninitialize()

def power(mode):
    if mode=='shutdown':return run(['shutdown.exe','/s','/t','20']) or 'Shutdown scheduled in 20 seconds'
    if mode=='restart':return run(['shutdown.exe','/r','/t','20']) or 'Restart scheduled in 20 seconds'
    if mode=='cancel':return run(['shutdown.exe','/a']) or 'Scheduled shutdown/restart cancelled'
    if mode=='sign out':return run(['shutdown.exe','/l']) or 'Sign out requested'
    if mode=='lock':
        if not ctypes.windll.user32.LockWorkStation():raise ctypes.WinError()
        return 'Lock requested'
    if mode in ('sleep','hibernate'):
        fn=ctypes.WinDLL('PowrProf').SetSuspendState;fn.argtypes=[ctypes.c_ubyte,ctypes.c_ubyte,ctypes.c_ubyte]
        if not fn(mode=='hibernate',False,False):raise ctypes.WinError()
        return mode+' requested'
    raise ValueError('Unknown power action')

def wifi(action,profile=''):
    if action=='scan':return run(['netsh.exe','wlan','show','networks','mode=bssid'])
    if action=='profiles':return run(['netsh.exe','wlan','show','profiles'])
    if action=='disconnect':return run(['netsh.exe','wlan','disconnect'])
    if action=='connect':
        if not profile.strip() or len(profile)>100 or any(c in profile for c in '\r\n\0'):raise ValueError('Enter an existing saved Wi-Fi profile name')
        return run(['netsh.exe','wlan','connect','name='+profile.strip()])
    raise ValueError('Unknown Wi-Fi action')

def defender(path=''):
    if path:
        path=str(Path(path).resolve())
        if not Path(path).exists():raise ValueError('Scan target missing')
        return ps('Start-MpScan -ScanType CustomScan -ScanPath $p.path; "Defender scan completed; review Windows Security for detections/actions."',{'path':path},600)
    return ps('Start-MpScan -ScanType QuickScan; "Defender quick scan completed; review Windows Security for results."',timeout=600)

def hardware():
    try:temperatures=psutil.sensors_temperatures()
    except AttributeError:temperatures={}
    disk=ps('Get-CimInstance Win32_DiskDrive | Select-Object Model,Status,Size | ConvertTo-Json -Compress')
    return {'temperatures':str(temperatures) if temperatures else 'Not exposed by this Windows hardware/driver','disk_driver_status':disk,'note':'Driver status is not a full SMART/health diagnosis.'}

def wallpaper(path):
    path=Path(path).resolve()
    if not path.is_file() or path.suffix.lower() not in ('.jpg','.jpeg','.png','.bmp'):raise ValueError('Choose a local wallpaper image')
    fn=ctypes.windll.user32.SystemParametersInfoW;fn.argtypes=[w.UINT,w.UINT,w.LPWSTR,w.UINT]
    if not fn(20,0,str(path),3):raise ctypes.WinError()
    return 'Wallpaper updated'

def media(action):
    key={'play/pause':0xb3,'next':0xb0,'previous':0xb1,'mute':0xad,'volume up':0xaf,'volume down':0xae}.get(action)
    if key is None:raise ValueError('Unknown media key')
    ctypes.windll.user32.keybd_event(key,0,0,0);ctypes.windll.user32.keybd_event(key,0,2,0)
    return 'Media key sent'


def music_playback(action):
    if action not in ('pause', 'play'):
        raise ValueError('Choose pause or play')
    import sys
    from .platform_windows import powershell
    scripts = Path(__file__).parent / 'scripts' if getattr(sys, 'frozen', False) else Path(__file__).parents[1] / 'scripts'
    return powershell((scripts / 'music-playback.ps1').read_text(encoding='utf-8-sig'),
                      input_text=json.dumps({'action': action}), timeout=20)


def skip_music_ad():
    import sys
    from .platform_windows import powershell
    scripts = Path(__file__).parent / 'scripts' if getattr(sys, 'frozen', False) else Path(__file__).parents[1] / 'scripts'
    return powershell((scripts / 'skip-music-ad.ps1').read_text(encoding='utf-8-sig'), timeout=20)

def windows_user_folder(folder_id):
    shell = ctypes.WinDLL('shell32')
    shell.SHGetFolderPathW.argtypes = [w.HWND, ctypes.c_int, w.HANDLE, w.DWORD, w.LPWSTR]
    path = ctypes.create_unicode_buffer(32768)
    if shell.SHGetFolderPathW(None, folder_id, None, 0, path) != 0 or not path.value:
        raise OSError('Requested Windows user folder is unavailable.')
    return Path(path.value)


def pictures_screenshot_folder():
    return windows_user_folder(0x27) / 'Screenshots'


def screenshot(destination,all_screens=False):
    from PIL import ImageGrab
    destination=Path(destination)
    with ImageGrab.grab(all_screens=all_screens) as image:
        with destination.open('xb') as stream:
            image.save(stream, format='PNG')
    return str(destination)

def clean_browser_cache(browser, stopped=lambda: False):
    require_chrome_browser(browser)
    local=Path.home() / 'AppData' / 'Local'
    config={'Edge':('msedge.exe',local/'Microsoft/Edge/User Data/Default/Cache/Cache_Data'),
            'Chrome':('chrome.exe',local/'Google/Chrome/User Data/Default/Cache/Cache_Data')}
    if browser not in config:raise ValueError('Choose Edge or Chrome')
    process,root=config[browser]
    if any((p.info.get('name') or '').lower()==process for p in psutil.process_iter(['name'])):raise ValueError('Close all '+browser+' windows/background processes first')
    if not root.exists():return 'No default-profile '+browser+' cache found'
    for p in (root,*root.parents):
        if p.is_symlink() or p.is_junction():raise ValueError('Cache path is redirected; cleanup refused')
        if p==local:break
    count=0;skipped=0
    for base,dirs,files in os.walk(root,topdown=True,followlinks=False):
        dirs[:]=[d for d in dirs if not (Path(base)/d).is_symlink() and not (Path(base)/d).is_junction()]
        for name in files:
            if stopped():return f'Cleanup stopped. Cache files removed: {count}; skipped: {skipped}.'
            p=Path(base)/name
            if p.is_symlink() or not p.resolve().is_relative_to(root.resolve()):skipped+=1;continue
            try:p.unlink();count+=1
            except OSError:skipped+=1
        for name in dirs:
            p=Path(base)/name
            if p.is_symlink() or p.is_junction():continue
            try:p.rmdir()
            except OSError:pass
    return f'Cache files removed: {count}; skipped: {skipped}. History, cookies and passwords were not selected.'


def clean_user_temp(stopped):
    root = Path.home() / 'AppData' / 'Local' / 'Temp'
    if any(path.is_symlink() or path.is_junction() for path in (root, root.parent, root.parent.parent, Path.home())):
        raise ValueError('Temp path is redirected.')
    cutoff = time.time() - 7 * 86400
    removed = skipped = 0
    for path in root.iterdir():
        if stopped():
            break
        if path.is_symlink() or path.is_junction() or not path.is_file() or path.suffix.casefold() != '.tmp':
            continue
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
                removed += 1
        except OSError:
            skipped += 1
    return {'removed': removed, 'skipped': skipped, 'stopped': stopped()}
