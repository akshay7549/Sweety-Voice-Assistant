"""Run bounded Windows acceptance checks using disposable app data.

WhatsApp lookup never sends a message or starts a call.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import uuid

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'windows'))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--whatsapp-contact',default='')
    args=parser.parse_args()
    report={'cloud_used':False,'messages_sent':0,'calls_started':0,'checks':{}}
    for name in ('test_app_workflow_windows.py','test_app_dialog_workflow_windows.py','test_speech_gate_windows.py'):
        print('Checking '+name,flush=True)
        result=subprocess.run([sys.executable,str(ROOT/'tools'/name)],cwd=ROOT,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=180)
        report['checks'][name]={'passed':result.returncode==0,'details':result.stdout[-3500:],'error':result.stderr[-1800:]}
        print(json.dumps(report['checks'][name]),flush=True)
    from max_assistant.core import Store,Action
    from max_assistant.platform_windows import WindowsActions
    from max_assistant.task_executor import TaskExecutor
    with tempfile.TemporaryDirectory(prefix='sweety-acceptance-profile-') as directory:
        store=Store(Path(directory))
        folder=ROOT/'build/acceptance-notes';folder.mkdir(parents=True,exist_ok=True)
        store.data['file_root']=str(folder)
        store.data['permissions'].update(apps=True,files=True,input=True,vision=True)
        executable=Path(os.environ['ProgramFiles'])/'Notepad++/notepad++.exe'
        store.data['apps']['notepad++']=str(executable)
        actions=WindowsActions(store)
        try:
            name='Sweety acceptance '+uuid.uuid4().hex[:8]+'.txt'
            executor=TaskExecutor(store,threading.Event())
            content='Sweety Windows acceptance: saved and reopened once.'
            outcome=json.loads(executor.execute(Action('save_notepadpp_note',{'path':name,'text':content})))
            if (folder/name).read_text(encoding='utf-8')!=content:raise RuntimeError('Saved note content mismatch')
            report['checks']['notepadpp']={'passed':bool(outcome.get('notepad_open_verified')),'saved_contents_verified':True,'file':str(folder/name),'typed_through_editor':False}
        except Exception as error:report['checks']['notepadpp']={'passed':False,'error':str(error)}
        if args.whatsapp_contact:
            print('Checking WhatsApp chat lookup only',flush=True)
            try:
                from max_assistant.whatsapp_search import open_saved_chat
                from max_assistant.vision import WindowsVision
                target=open_saved_chat(actions,WindowsVision(ROOT/'windows/scripts'),args.whatsapp_contact,return_target=True)
                report['checks']['whatsapp_lookup']={'passed':True,'chat_header_verified':True,'target_pid':target['pid'],'draft_created':False}
            except Exception as error:report['checks']['whatsapp_lookup']={'passed':False,'error':str(error),'draft_created':False}
    alarm=subprocess.run(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',str(ROOT/'tools/setup_wake_alarm.ps1'),'-Mode','Status'],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=20)
    report['checks']['alarm_configuration']={'passed':alarm.returncode==0,'details':alarm.stdout,'error':alarm.stderr,'automatic_wake_proven':False}
    (ROOT/'build/acceptance-windows-report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2),flush=True)
    return 0 if all(value.get('passed') for value in report['checks'].values()) else 1


if __name__=='__main__':sys.exit(main())
