"""Act on existing Chrome tabs only; never launch a browser or close an app as fallback."""
import ctypes,json,subprocess,sys
from ctypes import wintypes as w
from pathlib import Path
import psutil


class ChromeTabError(RuntimeError):
    def __init__(self,message,*,attempted=False,profile_matches=False):
        super().__init__(message);self.attempted=attempted;self.profile_matches=profile_matches


def windows():
    user=ctypes.WinDLL('user32',use_last_error=True)
    callback=ctypes.WINFUNCTYPE(w.BOOL,w.HWND,w.LPARAM)
    user.EnumWindows.argtypes=[callback,w.LPARAM]
    user.IsWindowVisible.argtypes=[w.HWND]
    user.GetWindowTextW.argtypes=[w.HWND,w.LPWSTR,ctypes.c_int]
    user.GetClassNameW.argtypes=[w.HWND,w.LPWSTR,ctypes.c_int]
    user.GetWindowThreadProcessId.argtypes=[w.HWND,ctypes.POINTER(w.DWORD)]
    user.GetForegroundWindow.restype=w.HWND
    foreground=user.GetForegroundWindow();result=[]
    @callback
    def visit(hwnd,_):
        name=ctypes.create_unicode_buffer(512);title=ctypes.create_unicode_buffer(1024)
        if not user.IsWindowVisible(hwnd) or not user.GetClassNameW(hwnd,name,len(name)) or name.value!='Chrome_WidgetWin_1':return True
        user.GetWindowTextW(hwnd,title,len(title))
        if not title.value:return True
        pid=w.DWORD();user.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
        try:
            process=psutil.Process(pid.value)
            if process.name().casefold()=='chrome.exe':
                result.append({'hwnd':int(hwnd),'pid':pid.value,'created':process.create_time(),'title':title.value,'foreground':hwnd==foreground,'arguments':process.cmdline()})
        except psutil.Error:pass
        return True
    user.EnumWindows(visit,0)
    return result


def choose_window(candidates,preferred=None):
    if preferred:
        exact=[item for item in candidates if all(item[key]==preferred.get(key) for key in ('hwnd','pid','created'))]
        if len(exact)==1:return exact[0]
        if any(item['hwnd']==preferred.get('hwnd') for item in candidates):raise ChromeTabError('Chrome window identity badal gayi. Dobara command boliye.')
    focused=[item for item in candidates if item['foreground']]
    if len(focused)==1:return focused[0]
    if len(candidates)==1:return candidates[0]
    raise ChromeTabError('Sahi Chrome window saamne rakhein. Koi naya browser ya doosri app close nahi ki gayi.')


def tab_action(operation,tab='',*,preferred=None,managed_profile=None):
    if operation not in ('list','select','close','read'):raise ValueError('Unsupported tab operation')
    if str(tab).strip().casefold() in ('all','all tabs','sab','saare','sare','सभी'):
        raise ChromeTabError('Ek command mein ek specific tab ka naam ya number boliye.')
    target=choose_window(windows(),preferred)
    profile_matches=bool(managed_profile and any(arg.startswith('--user-data-dir=') and Path(arg.split('=',1)[1]).resolve()==Path(managed_profile).resolve() for arg in target['arguments']))
    scripts=Path(__file__).parent/'scripts' if getattr(sys,'frozen',False) else Path(__file__).parents[1]/'scripts'
    payload={key:target[key] for key in ('hwnd','pid','created')}
    payload.update(operation=operation,tab=tab)
    try:
        process=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',str(scripts/'chrome-tabs.ps1')],
            input=json.dumps(payload),text=True,encoding='utf-8',errors='replace',capture_output=True,timeout=18,creationflags=0x08000000)
    except subprocess.TimeoutExpired:
        # A timed-out close may already have acted. Never retry with Ctrl+W/close_app.
        raise ChromeTabError('Chrome tab action timeout hua; result unclear hai. Dobara close bhejne se pehle tabs dekhein.',attempted=operation!='list',profile_matches=profile_matches) from None
    try:result=json.loads(process.stdout.lstrip('\ufeff'))
    except ValueError:raise ChromeTabError('Chrome tab control ka result nahi mila; koi blind fallback nahi kiya. '+process.stderr.strip()[-900:],attempted=operation!='list',profile_matches=profile_matches) from None
    if not result.get('ok'):raise ChromeTabError(result.get('error','Chrome tab action failed'),attempted=result.get('attempted',False),profile_matches=profile_matches)
    return {key:value for key,value in result.items() if key!='ok'}|{'profile_matches':profile_matches}
