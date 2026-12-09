"""Explicit per-user startup configuration; independent of Explorer startup delay."""
import json
from pathlib import Path
import subprocess
import sys


def manage_startup(mode,executable,arguments=''):
    from .desktop import startup_shortcut
    scripts=Path(__file__).parent/'scripts' if getattr(sys,'frozen',False) else Path(__file__).parents[1]/'scripts'
    result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',str(scripts/'startup.ps1')],
        input=json.dumps({'mode':mode,'executable':str(executable),'arguments':arguments,'link':str(startup_shortcut())}),
        text=True,encoding='utf-8',errors='replace',capture_output=True,timeout=4 if mode=='status' else 20,creationflags=0x08000000)
    if result.returncode:raise RuntimeError('Windows startup task configure nahi hua. Task Scheduler service/permissions check karein.')
    return json.loads(result.stdout.lstrip('\ufeff'))


def startup_enabled():
    try:return bool(manage_startup('status',sys.executable).get('enabled'))
    except (OSError,RuntimeError,ValueError,subprocess.SubprocessError):
        from .desktop import startup_shortcut
        return startup_shortcut().exists()
