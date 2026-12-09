"""Owner-configured launch-only routines with explicit checkpoints."""
import threading
from pathlib import Path
from .browser_policy import require_chrome_browser


def validate_steps(steps):
    if not isinstance(steps,list) or not 1<=len(steps)<=8:
        raise ValueError('Routine mein 1–8 app/folder steps rakho.')
    clean=[];seen=set()
    for step in steps:
        if not isinstance(step,dict) or set(step)!={'kind','value'} or step['kind'] not in ('app','folder'):
            raise ValueError('Routine mein sirf app: naam ya folder: path allowed hai.')
        value=step['value']
        if not isinstance(value,str) or not value.strip() or len(value)>500 or any(ord(c)<32 for c in value):
            raise ValueError('Routine step ka ek line wala naam/path do.')
        value=value.strip()
        if step['kind']=='app':
            try:require_chrome_browser(value)
            except PermissionError as error:raise ValueError(str(error)) from None
            if any(c in value for c in '\\/:;|'):
                raise ValueError('App ka registered naam do; command ya executable path nahi.')
        key=(step['kind'],value.casefold())
        if key not in seen:clean.append({'kind':step['kind'],'value':value});seen.add(key)
    return clean


class WorkRoutine:
    def __init__(self,store,open_app,open_folder,progress=lambda _:None):
        self.store,self.open_app,self.open_folder,self.progress=store,open_app,open_folder,progress
        self.pending=None;self.lock=threading.Lock()

    def run(self,*,resume=False,cancelled=lambda:False):
        if not self.lock.acquire(False):raise RuntimeError('Routine pehle se chal rahi hai.')
        try:
            steps=validate_steps(self.store.data.get('work_routine',[]))
            if resume:
                if not self.pending:raise ValueError('Koi pending work routine nahi hai.')
                state=self.pending
                if state['steps']!=steps:
                    self.pending=None;raise ValueError('Routine settings badli hain. Kaam shuru karo dobara bolo.')
            else:
                state={'steps':steps,'index':0,'launch_requested':set()};self.pending=state
            while state['index']<len(steps):
                if cancelled():self.pending=None;raise RuntimeError('Routine stopped.')
                step=steps[state['index']];kind,value=step['kind'],step['value']
                access=self.store.data.get('device_access',{})
                group='apps' if kind=='app' else 'files';permission='execute' if kind=='app' else 'read'
                if not self.store.data['permissions'].get(group) or not access.get(permission,True):
                    raise PermissionError('Routine ke '+group+' access disabled hain.')
                label=value if kind=='app' else Path(value).name or value
                self.progress(f'{state["index"]+1}/{len(steps)} {label} khol rahi hoon…')
                if kind=='app':
                    allowed=state['index'] not in state['launch_requested']
                    state['launch_requested'].add(state['index'])
                    result=self.open_app(value,allowed,cancelled)
                else:result=self.open_folder(value,cancelled)
                if cancelled():self.pending=None;raise RuntimeError('Routine stopped.')
                if not isinstance(result,dict) or not result.get('verified'):
                    raise RuntimeError('Routine step ka result verify nahi hua.')
                state['index']+=1
            self.pending=None
            self.progress(f'{len(steps)}/{len(steps)} Routine ready')
            return {'verified':True,'steps_completed':len(steps),'message':'Work routine ke apps/folders khul gaye aur verify hue.'}
        except Exception as error:
            if cancelled():self.pending=None
            if isinstance(error,PermissionError):
                self.pending=None;raise
            if self.pending and isinstance(error,(RuntimeError,OSError)):
                raise RuntimeError(str(error)+' Bolo “routine jaari rakho”; completed steps repeat nahi honge.') from error
            raise
        finally:self.lock.release()
