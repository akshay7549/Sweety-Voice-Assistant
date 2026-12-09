"""Read and operate on specific controls in one observed Windows app."""
import json
import subprocess
import sys
import threading
from pathlib import Path

from .perception import validate_window_target


class ControlOperationError(RuntimeError):
    def __init__(self,message,*,attempted=True):
        super().__init__(message);self.attempted=attempted


def request_controls(scripts, target, mode, **fields):
    validate_window_target(target)
    payload = {'hwnd': target['hwnd'], 'pid': target['pid'], 'mode': mode, **fields}
    command=([sys.executable,'--app-controls-worker'] if getattr(sys,'frozen',False)
             else [sys.executable,str(Path(__file__).with_name('native_controls.py'))])
    process = subprocess.Popen(
        command,
        stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding='utf-8',
        errors='replace',creationflags=0x08000000,
    )
    try:
        process.stdin.write(json.dumps(payload));process.stdin.close()
        response=[]
        reader=threading.Thread(target=lambda:response.append(process.stdout.readline()),daemon=True)
        reader.start();reader.join(15)
        if reader.is_alive():
            process.kill();process.wait(timeout=5)
            raise ControlOperationError('Windows control response timeout; result unclear.',attempted=mode!='inspect')
        raw=response[0] if response else ''
    finally:
        # Some providers keep Invoke blocked while an owned dialog is open.
        # Keep that exact helper alive while the caller inspects/uses the dialog.
        def reap():
            try:process.wait(timeout=65)
            except subprocess.TimeoutExpired:process.kill();process.wait(timeout=5)
            finally:process.stdout.close()
        threading.Thread(target=reap,daemon=True).start()
    try:outcome=json.loads(raw.lstrip('\ufeff'))
    except ValueError:
        raise ControlOperationError('Windows control result unavailable; re-read before continuing.',attempted=mode!='inspect') from None
    if outcome.get('failed'):
        raise ControlOperationError(outcome.get('error','Windows control operation failed.'),attempted=bool(outcome.get('input_attempted',mode!='inspect')))
    return outcome
