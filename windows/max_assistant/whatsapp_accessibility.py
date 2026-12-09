"""Restart only the installed WhatsApp host with an app-local WebView2 accessibility flag."""
import os,subprocess,time
from pathlib import Path
import psutil

ALLOWED_ENV={'SYSTEMROOT','WINDIR','COMSPEC','PATH','PATHEXT','TEMP','TMP','LOCALAPPDATA','APPDATA','USERPROFILE',
 'HOMEDRIVE','HOMEPATH','PROGRAMFILES','PROGRAMFILES(X86)','COMMONPROGRAMFILES','COMMONPROGRAMFILES(X86)',
 'PROGRAMDATA','PUBLIC','OS','NUMBER_OF_PROCESSORS','PROCESSOR_ARCHITECTURE','SESSIONNAME','USERNAME','USERDOMAIN','COMPUTERNAME'}

def launch_environment(environment):
    # Never pass Sweety's in-memory provider key or Codex credentials to another app.
    result={k:v for k,v in environment.items() if k.upper() in ALLOWED_ENV}
    result['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS']='--force-renderer-accessibility'
    return result

def repair(stop_event):
    if stop_event.is_set():raise RuntimeError('Repair stopped')
    candidates=[]
    for process in psutil.process_iter(['name']):
        if (process.info.get('name') or '').casefold()!='whatsapp.root.exe':continue
        try:
            path=Path(process.exe());owner=process.username();created=process.create_time()
            if owner!=psutil.Process().username():continue
            # Only the official installed Microsoft Store package; no guessed executable.
            install_root=Path(os.environ.get('ProgramFiles',r'C:\Program Files'))/'WindowsApps'
            if not path.is_file() or path.name.casefold()!='whatsapp.root.exe' or not path.parent.name.casefold().startswith('5319275a.whatsappdesktop_') or path.parent.parent.resolve()!=install_root.resolve():continue
            candidates.append((process,path,created))
        except (OSError,psutil.Error):continue
    if len(candidates)!=1:raise RuntimeError('Open exactly one installed WhatsApp Desktop instance before accessibility repair.')
    process,path,created=candidates[0]
    if stop_event.is_set() or process.create_time()!=created:raise RuntimeError('WhatsApp changed; restart cancelled')
    # Explicit repair action only. Do not invoke from lookup/send or kill other applications.
    process.terminate()
    try:process.wait(timeout=10)
    except psutil.TimeoutExpired:raise RuntimeError('WhatsApp did not close. No second termination or launch was attempted.') from None
    if stop_event.is_set():raise RuntimeError('Repair stopped after WhatsApp closed; reopen WhatsApp manually.')
    try:
        launched=subprocess.Popen([str(path)],cwd=str(path.parent),env=launch_environment(os.environ),creationflags=0x08000000)
    except OSError:raise RuntimeError('WhatsApp could not restart directly. Reopen it normally; no system setting was changed.') from None
    time.sleep(1)
    if launched.poll() not in (None,0):raise RuntimeError('WhatsApp rejected the app-local launch. Reopen normally; no Windows setting changed.')
    return 'WhatsApp restart requested with app-local WebView2 accessibility enabled. Test Open chat again. No message sent; no global environment/registry setting changed.'
