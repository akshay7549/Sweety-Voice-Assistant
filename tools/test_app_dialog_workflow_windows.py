"""Disposable native editor/dialog test: verify lost-set response without duplicate input."""
import json,sys,tempfile,subprocess,time,uuid
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'windows'));sys.path.insert(0,str(ROOT/'tools'))
from test_app_workflow_windows import runner,worker_override
from max_assistant.core import Action
from max_assistant.app_workflow import WorkflowJournal
from max_assistant.app_controls import request_controls


def main():
    with tempfile.TemporaryDirectory(prefix='sweety-dialog-workflow-') as directory:
        folder=Path(directory);title='Sweety workflow fixture '+uuid.uuid4().hex
        script=folder/'fixture.ps1';output=folder/'verified.txt'
        script.write_text('''$p=[Console]::In.ReadToEnd()|ConvertFrom-Json
Add-Type -ReferencedAssemblies System.Windows.Forms,System.Drawing -TypeDefinition @'
using System;
using System.Windows.Forms;
using System.IO;
public static class WorkflowEditorFixture {
 public static void Run(string title,string output) {
  var form=new Form{Text=title,Width=500,Height=240};
  var body=new TextBox{AccessibleName="Body",Multiline=true};body.SetBounds(20,20,430,60);
  var status=new Label{Text="Ready"};status.SetBounds(20,100,430,30);
  var next=new Button{Text="Next"};next.SetBounds(20,140,120,35);
  next.Click+=delegate {
   form.BeginInvoke(new Action(delegate {
   var dialog=new Form{Text="Save details",Width=400,Height=170};
   var name=new TextBox{AccessibleName="File name",Text="draft.txt"};name.SetBounds(20,20,340,30);
   var save=new Button{Text="Save draft"};save.SetBounds(20,65,150,35);
   save.Click+=delegate {File.WriteAllText(output,body.Text);status.Text="Saved once";dialog.Close();};
   dialog.Controls.AddRange(new Control[]{name,save});dialog.ShowDialog(form);
   }));
  };
  form.Controls.AddRange(new Control[]{body,status,next});Application.Run(form);
 }
}
'@
[WorkflowEditorFixture]::Run([string]$p.title,[string]$p.output)
''',encoding='utf-8')
        process=subprocess.Popen(['powershell.exe','-NoProfile','-STA','-ExecutionPolicy','Bypass','-File',str(script)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=0x08000000)
        process.stdin.write(json.dumps({'title':title,'output':str(output)}).encode());process.stdin.close()
        try:
            app=runner(folder/'profile')
            target=app.actions.focus_app(title,read_only=True,wait_seconds=10)
            initial=request_controls(app.voice.script_dir,target,'inspect')['controls']
            if not any(item['name']=='Body' and item['edit'] for item in initial):raise RuntimeError('Native editor field unavailable')
            counts=Counter();method=app.run_app_control;lost_response=[False]
            def interrupted(action,generation,**kwargs):
                if action.kind=='app_controls' and lost_response[0]:raise RuntimeError('Injected observation outage until runner restart')
                if action.kind!='app_controls':
                    observed=app.control_observations[action.args['app'].casefold()][2]
                    name=next(item['name'] for item in observed if item['id']==action.args['id'])
                    result=method(action,generation,**kwargs);counts[name]+=1
                    if name=='File name':
                        lost_response[0]=True
                        raise OSError('Injected lost response after verified field write')
                    return result
                return method(action,generation,**kwargs)
            app.run_app_control=interrupted
            action=Action('app_workflow',{'app':title,'steps_json':json.dumps([
                {'label':'Body','operation':'set','value':'Hello once'},
                {'label':'Next','operation':'activate','value':'File name'},
                {'label':'File name','operation':'set','value':'verified.txt'},
                {'label':'Save draft','operation':'activate','value':'Saved once'}])})
            first=app._execute_request('Native editor save workflow','desktop',planned_action=action,quiet=True)
            if first['ok']:raise RuntimeError('Injected lost response did not interrupt')
            pending=WorkflowJournal(app.store.directory).load()
            if not pending or pending[2].completed!=2 or not pending[2].input_uncertain:raise RuntimeError(str(first))
            restarted=runner(app.store.directory);method2=restarted.run_app_control
            def resume_step(action,generation,**kwargs):
                if action.kind!='app_controls':
                    observed=restarted.control_observations[action.args['app'].casefold()][2]
                    name=next(item['name'] for item in observed if item['id']==action.args['id'])
                    result=method2(action,generation,**kwargs);counts[name]+=1;return result
                return method2(action,generation,**kwargs)
            restarted.run_app_control=resume_step
            final=restarted._execute_request('app ka kaam jaari rakho','desktop',planned_action=Action('resume_app_workflow'),quiet=True)
            if not final['ok']:raise RuntimeError(str(final))
            report={'native_disposable_app':True,'personal_files_or_messages_used':False,'cloud_used':False,'frozen_worker':'--worker-exe' in sys.argv,
                    'owned_modal_dialog_handled':True,'uncertain_set_verified_after_restart':True,
                    'each_input_sent_once':dict(counts)==dict.fromkeys(('Body','Next','File name','Save draft'),1),
                    'saved_text_verified':output.read_text(encoding='utf-8-sig')=='Hello once','input_counts':dict(counts)}
            if not report['each_input_sent_once'] or not report['saved_text_verified']:raise RuntimeError(str(report))
            (ROOT/'build/app-dialog-workflow-report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
            print(json.dumps(report,indent=2))
        finally:
            if process.poll() is None:process.terminate()
            process.wait(timeout=5)


if __name__=='__main__':
    with worker_override():main()
