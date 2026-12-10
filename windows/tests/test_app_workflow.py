import json,os,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from max_assistant.app_workflow import run_workflow,WorkflowCheckpoint,WorkflowJournal,text_digest
from max_assistant.app_controls import ControlOperationError
from max_assistant.core import Action


class AppFixture:
    def __init__(self):
        self.value='';self.done=False;self.reads=0;self.writes=0;self.clicks=0;self.fail_reads=0
        self.uncertain_set=False;self.uncertain_click=False;self.stale=False
    def controls(self):
        self.reads+=1
        return [dict(id=str(self.reads),name='Body',role='Edit',edit=True,activate=False,value_digest=text_digest(self.value)),
                dict(id='b'+str(self.reads),name='Next',role='Button',edit=False,activate=True)]+([dict(id='d',name='Done',role='Text',edit=False,activate=False)] if self.done else [])
    def __call__(self,action):
        if action.kind=='app_controls':
            if self.fail_reads:self.fail_reads-=1;raise RuntimeError('temporary read failure')
            return json.dumps({'controls':self.controls()})
        if self.stale:self.stale=False;raise ControlOperationError('stale ID',attempted=False)
        if action.kind=='set_app_field':
            self.writes+=1;self.value=action.args['text']
            if self.uncertain_set:self.uncertain_set=False;raise OSError('response lost after set')
        else:
            self.clicks+=1;self.done=True
            if self.uncertain_click:self.uncertain_click=False;raise OSError('response lost after invoke')
        return json.dumps({'input_sent':True,'verified':True,'controls':self.controls()})


class AppWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.action=Action('app_workflow',{'app':'Fixture','steps_json':json.dumps([
            {'label':'Body','operation':'set','value':'Hello once'},
            {'label':'Next','operation':'activate','value':'Done'}])})
        self.app=AppFixture();self.cp=WorkflowCheckpoint()
    def run_task(self,**kwargs):return json.loads(run_workflow(self.action,self.app,lambda:False,lambda _:None,self.cp,**kwargs))
    def test_screen_read_and_outcome_verified_for_every_step(self):
        saved=[];result=self.run_task(on_change=lambda cp:saved.append((cp.completed,cp.input_uncertain)))
        self.assertTrue(result['verified']);self.assertEqual((self.app.writes,self.app.clicks),(1,1))
        self.assertIn((0,True),saved);self.assertIn((1,False),saved);self.assertEqual(saved[-1],(2,False))
    def test_auto_recover_stale_control_before_input_without_duplicate_text(self):
        self.app.stale=True
        self.assertTrue(self.run_task()['verified']);self.assertEqual(self.app.writes,1)
    def test_uncertain_text_is_read_back_and_not_repeated_on_resume(self):
        self.app.uncertain_set=True
        with self.assertRaisesRegex(RuntimeError,'Step 1'):self.run_task(recoveries=0)
        self.assertTrue(self.cp.input_uncertain)
        self.assertTrue(self.run_task()['verified']);self.assertEqual(self.app.writes,1)
    def test_uncertain_click_is_verified_without_second_click(self):
        self.app.uncertain_click=True
        with self.assertRaisesRegex(RuntimeError,'Step 2'):self.run_task(recoveries=0)
        self.assertTrue(self.run_task()['verified']);self.assertEqual(self.app.clicks,1)
    def test_resume_ignores_changed_ids_and_skips_completed_steps(self):
        base=self.app.__call__
        def fail_after_first(action):
            if action.kind=='app_controls' and self.cp.completed==1:raise RuntimeError('app busy')
            return base(action)
        with self.assertRaises(RuntimeError):run_workflow(self.action,fail_after_first,lambda:False,lambda _:None,self.cp)
        self.assertEqual(self.cp.completed,1)
        self.assertTrue(self.run_task()['verified']);self.assertEqual(self.app.writes,1)
    def test_changed_completed_text_is_not_silently_overwritten(self):
        self.cp.completed=1;self.cp.last_set_label='body';self.cp.last_set_digest=text_digest('Hello once')
        self.app.value='Owner changed this'
        with self.assertRaisesRegex(RuntimeError,'change hua'):self.run_task()
        self.assertEqual((self.app.writes,self.app.clicks),(0,0))
    def test_unknown_click_outcome_is_not_repeated(self):
        self.cp.input_uncertain=True;self.cp.expected_after_input=''
        self.action.args['steps_json']=json.dumps([{'label':'Next','operation':'activate','value':'Done'}])
        with self.assertRaisesRegex(RuntimeError,'unclear'):self.run_task()
        self.assertEqual(self.app.clicks,0)
    def test_lost_response_automatically_resumes_without_duplicate_input(self):
        self.app.uncertain_set=True;self.app.uncertain_click=True
        self.assertTrue(self.run_task()['verified'])
        self.assertEqual((self.app.writes,self.app.clicks),(1,1))
    def test_new_plan_cannot_use_previous_checkpoint(self):
        self.cp.plan_digest='different'
        with self.assertRaisesRegex(ValueError,'plan badal'):self.run_task()
        self.assertEqual(self.app.reads,0)
    def test_permission_denial_is_not_retried_or_hidden(self):
        def denied(_):raise PermissionError('access revoked')
        with self.assertRaises(PermissionError):run_workflow(self.action,denied,lambda:False,lambda _:None,self.cp)
    @unittest.skipUnless(os.name=='nt','Windows DPAPI checkpoint')
    def test_checkpoint_survives_runner_restart_and_rejects_tampering(self):
        with tempfile.TemporaryDirectory() as directory:
            self.cp.completed=1
            target={'hwnd':123,'pid':456,'created':789.}
            journal=WorkflowJournal(directory);journal.save(self.action,target,self.cp)
            self.assertNotIn(b'Hello once',journal.path.read_bytes())
            action,pinned,cp=WorkflowJournal(directory).load()
            self.assertEqual((action,pinned,cp.completed),(self.action,target,1))
            journal.path.write_bytes(b'not a valid checkpoint')
            with self.assertRaises(OSError):journal.load()


if __name__=='__main__':unittest.main()
