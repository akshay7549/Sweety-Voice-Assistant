from pathlib import Path
import sys,tempfile,unittest
from unittest.mock import Mock,patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from max_assistant.core import parse_command
from max_assistant.activity import Activity,scrub
from max_assistant.file_workflow import FileWorkflow,find_unique
from max_assistant.file_preview import prepare


class Improvements(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.file=self.root/'report.txt';self.file.write_text('Verified preview fixture',encoding='utf-8')
        self.nav=Mock(return_value={'verified':True,'path':str(self.root)})
        self.preview=Mock(side_effect=lambda path,digest,cancelled:{'visible':True,'sha256':digest})
        self.flow=FileWorkflow(lambda:self.root,self.preview,navigator=self.nav)

    def run_flow(self,**kwargs):
        return self.flow.run(str(self.root),'report.txt',**kwargs)

    def test_navigation_correction_replaces_old_destination(self):
        for text,kind,args in [('Downloads nahi Documents kholo','open_folder',{'path':'Documents'}),
                               ('Chrome nahi Notepad kholo','open_app',{'app':'notepad'}),
                               ('Desktop नहीं C drive खोलो','open_folder',{'path':'C:\\'})]:
            result=parse_command(text)
            self.assertEqual((result.kind,result.args),(kind,args))

    def test_correction_does_not_rewrite_message_payload(self):
        result=parse_command('WhatsApp khol ke Akshay ko Downloads nahi Documents kholo bhej do')
        self.assertEqual(result.kind,'whatsapp_message')
        self.assertEqual(result.args['text'],'Downloads nahi Documents kholo')

    def test_one_command_parses_whole_file_workflow(self):
        result=parse_command('Downloads kholo aur report.txt file dhundho aur dikhao')
        self.assertEqual(result.kind,'find_and_show_file')
        self.assertEqual(result.args,{'folder':'Downloads','query':'report.txt'})
        self.assertEqual(parse_command('file ka kaam jaari rakho').kind,'resume_file_task')
        self.assertEqual(parse_command('activity dikhao').kind,'recent_activity')

    def test_whole_workflow_reports_only_verified_preview(self):
        result=self.run_flow()
        self.assertTrue(result['preview_verified'])
        self.assertEqual(result['steps_completed'],3)
        self.nav.assert_called_once();self.preview.assert_called_once()
        self.assertIsNone(self.flow.pending)

    def test_transient_navigation_error_retries_only_safe_step(self):
        self.nav.side_effect=[OSError('temporary'),{'verified':True,'path':str(self.root)}]
        self.assertTrue(self.run_flow()['preview_verified'])
        self.assertEqual(self.nav.call_count,2)
        self.preview.assert_called_once()

    def test_resume_after_preview_failure_skips_navigation_and_search(self):
        self.preview.side_effect=RuntimeError('temporary UI error')
        with self.assertRaises(RuntimeError): self.run_flow()
        self.assertEqual(self.flow.pending['step'],2)
        self.assertEqual(self.preview.call_count,2)
        self.preview.side_effect=lambda path,digest,cancelled:{'visible':True,'sha256':digest}
        with patch('max_assistant.file_workflow.find_unique',side_effect=AssertionError('search repeated')):
            result=self.flow.run(resume=True)
        self.assertTrue(result['preview_verified']);self.nav.assert_called_once()

    def test_missing_file_resume_searches_again_without_reopening_folder(self):
        self.file.unlink()
        with self.assertRaises(ValueError): self.run_flow()
        self.assertEqual(self.flow.pending['step'],1)
        self.file.write_text('arrived later')
        self.assertTrue(self.flow.run(resume=True)['preview_verified'])
        self.nav.assert_called_once()

    def test_changed_file_on_resume_requires_new_request(self):
        self.preview.side_effect=RuntimeError('temporary UI error')
        with self.assertRaises(RuntimeError): self.run_flow()
        self.file.write_text('changed')
        with self.assertRaises(ValueError): self.flow.run(resume=True)
        self.assertIsNone(self.flow.pending)

    def test_unverified_navigation_and_preview_do_not_claim_success(self):
        self.nav.return_value={'verified':False,'path':str(self.root)}
        with self.assertRaises(RuntimeError): self.run_flow()
        self.preview.assert_not_called()
        self.nav.return_value={'verified':True,'path':str(self.root)}
        self.preview.side_effect=None;self.preview.return_value={'visible':False,'sha256':'wrong'}
        with self.assertRaises(RuntimeError): self.run_flow()

    def test_cancelled_task_never_opens_or_previews(self):
        with self.assertRaises(RuntimeError): self.run_flow(cancelled=lambda:True)
        self.nav.assert_not_called();self.preview.assert_not_called()
        self.assertIsNone(self.flow.pending)

    def test_ambiguous_files_ask_for_exact_name(self):
        other=self.root/'report-copy.txt';other.write_text('other')
        with self.assertRaises(ValueError): find_unique(self.root,'report*',lambda:False)
        self.assertEqual(find_unique(self.root,'report.txt',lambda:False),self.file)

    def test_preview_is_read_only_and_refuses_execution(self):
        from max_assistant.file_workflow import fingerprint
        digest=fingerprint(self.file)
        payload=prepare(self.file,digest)
        self.assertEqual(payload['text'],'Verified preview fixture')
        self.assertEqual(self.file.read_text(),'Verified preview fixture')
        executable=self.root/'bad.exe';executable.write_bytes(b'not executable')
        with self.assertRaises(ValueError):prepare(executable,fingerprint(executable))

    def test_activity_is_local_bounded_persistent_and_clearable(self):
        activity=Activity(self.root)
        for i in range(105): activity.add('command '+str(i),'open_folder',i%2==0,'failure detail')
        records=Activity(self.root).recent(100)
        self.assertEqual(len(records),100)
        self.assertEqual(records[0]['heard'],'command 104')
        self.assertEqual(records[1]['detail'],'failure detail')
        activity.clear();self.assertEqual(activity.recent(),[])

    def test_activity_redacts_keys_and_passwords(self):
        for value in ['password is hunter2','api key=private','token abcdef', 'AQ.'+'a'*40]:
            redacted=scrub(value)
            self.assertNotIn('hunter2',redacted);self.assertNotIn('private',redacted)
            self.assertNotIn('abcdef',redacted);self.assertNotIn('a'*40,redacted)


if __name__=='__main__':unittest.main()
