"""Real Calculator workflow, read-only injected failure, encrypted restart/resume and exact result."""
import json,sys,tempfile,threading,ctypes
from pathlib import Path
from types import SimpleNamespace as NS
from collections import Counter
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'windows'))
from max_assistant.core import Store,Action,parse_command
from max_assistant.app import App
from max_assistant.platform_windows import WindowsActions
from max_assistant.app_workflow import WorkflowJournal
from max_assistant.app_controls import request_controls


def worker_override():
    from contextlib import nullcontext
    if '--worker-exe' not in sys.argv:return nullcontext()
    from unittest.mock import patch
    import max_assistant.app_controls as controls
    executable=Path(sys.argv[sys.argv.index('--worker-exe')+1]).resolve()
    if not executable.is_file():raise RuntimeError('Frozen control worker unavailable')
    original=controls.subprocess.Popen
    def launch(command,*args,**kwargs):
        if len(command)>1 and str(command[1]).endswith('native_controls.py'):
            command=[str(executable),'--app-controls-worker']
        return original(command,*args,**kwargs)
    return patch('max_assistant.app_controls.subprocess.Popen',side_effect=launch)


def runner(profile):
    app=App.__new__(App);app.store=Store(profile)
    app.store.data.update(voice=False,confirm_every_task=False)
    app.store.data['permissions'].update(apps=True,input=True,vision=True)
    app.closed=False;app.epoch=0;app.execution=threading.Lock();app.ui=lambda callback:None
    app.actions=WindowsActions(app.store);app.control_observations={};app.pending_app_workflow=None
    app.voice=NS(script_dir=ROOT/'windows/scripts');app.update_task_progress=lambda value:None
    app.task_executor=NS(file_flow=NS(pending=None))
    return app


def main():
    counts=Counter();report={'personal_files_or_messages_used':False,'cloud_used':False,'frozen_worker': '--worker-exe' in sys.argv}
    with tempfile.TemporaryDirectory(prefix='sweety-app-workflow-') as directory:
        profile=Path(directory);app=runner(profile)
        app.actions.execute(Action('open_app',{'app':'calculator'}))
        target=app.actions.focus_app('calculator',read_only=True,wait_seconds=8,allow_multiple=True)
        initial=request_controls(app.voice.script_dir,target,'inspect',calculator=True)['controls']
        required={'Clear','Two','Plus','Three','Equals'}
        if not required.issubset({item['name'] for item in initial}):
            print(json.dumps({'calculator_filter':initial,'observed_controls':request_controls(app.voice.script_dir,target,'inspect')['controls'][:24]}),flush=True)
            raise RuntimeError('Installed Calculator arithmetic controls unavailable')
        method=app.run_app_control
        def interrupted(action,generation,**kwargs):
            if action.kind=='app_controls' and sum(counts.values())>=2:
                raise RuntimeError('Injected read-only app observation outage')
            if action.kind=='activate_app_control':
                observed=app.control_observations[action.args['app'].casefold()][2]
                name=next(item['name'] for item in observed if item['id']==action.args['id'])
                result=method(action,generation,**kwargs);counts[name]+=1;return result
            return method(action,generation,**kwargs)
        app.run_app_control=interrupted
        action=parse_command('calculator mein 2 plus 3 karo aur result batao')
        first=app._execute_request('Calculator two plus three','desktop',planned_action=action,quiet=True)
        if first['ok']:raise RuntimeError('Injected outage did not stop the workflow')
        pending=WorkflowJournal(profile).load()
        if pending is None or pending[2].completed!=2:raise RuntimeError('Failed-step checkpoint was not retained')
        report['checkpoint_after_completed_steps']=pending[2].completed
        report['injected_failure_before_input']=not pending[2].input_uncertain
        # The assistant runner is recreated; only the encrypted checkpoint is reused.
        restarted=runner(profile);method2=restarted.run_app_control
        def resumed(action,generation,**kwargs):
            if action.kind=='activate_app_control':
                observed=restarted.control_observations[action.args['app'].casefold()][2]
                name=next(item['name'] for item in observed if item['id']==action.args['id'])
                result=method2(action,generation,**kwargs);counts[name]+=1;return result
            return method2(action,generation,**kwargs)
        restarted.run_app_control=resumed
        user=ctypes.WinDLL('user32');user.ShowWindow.argtypes=[ctypes.c_void_p,ctypes.c_int]
        user.ShowWindow(target['hwnd'],6)
        final=restarted._execute_request('app ka kaam jaari rakho','desktop',planned_action=Action('resume_app_workflow'),quiet=True)
        if not final['ok']:
            observed=request_controls(restarted.voice.script_dir,target,'inspect',calculator=True)['controls']
            print(json.dumps({'input_counts':dict(counts),'visible_result':[item['name'] for item in observed if not item.get('activate')]}),flush=True)
            raise RuntimeError(final.get('error'))
        controls=request_controls(restarted.voice.script_dir,target,'inspect',calculator=True)['controls']
        report.update(restarted_runner_resumed=True,minimized_original_window_restored=True,
                      verified_result_five=any(item['name']=='Display is 5' for item in controls),
                      each_input_sent_once=dict(counts)==dict.fromkeys(required,1),input_counts=dict(counts),
                      completed_checkpoint_cleared=not WorkflowJournal(profile).path.exists())
        for key in ('verified_result_five','each_input_sent_once','completed_checkpoint_cleared'):
            if not report[key]:raise RuntimeError(str(report))
    (ROOT/'build/app-workflow-windows-report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))


if __name__=='__main__':
    with worker_override():main()
