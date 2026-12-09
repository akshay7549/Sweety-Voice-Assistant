import json,sys,tempfile,threading,unittest
from pathlib import Path
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from max_assistant.core import Action,Store,parse_command
from max_assistant.task_executor import TaskExecutor
from max_assistant.device_tools import decode,permission_group
from max_assistant.app import App
from max_assistant.scheduler import Scheduler
from max_assistant.studio import Studio
from types import SimpleNamespace as NS

class ExecutableTasks(unittest.TestCase):
    def test_local_image_dispatch_saves_verified_png_and_respects_stop(self):
        import base64
        import io
        from PIL import Image

        png = io.BytesIO()
        Image.new('RGB', (256, 256), 'blue').save(png, format='PNG')
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = json.dumps({'images': [base64.b64encode(png.getvalue()).decode()]}).encode()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            store = Store(root / 'profile')
            store.data['file_root'] = temp
            stop = threading.Event()
            executor = TaskExecutor(store, stop)
            action = decode('generate_image', {'prompt': 'Blue square fixture', 'width': '256',
                                               'height': '256', 'folder': '.'})
            with patch('max_assistant.integrations.urllib.request.build_opener') as opener:
                opener.return_value.open.return_value = response
                output = Path(json.loads(executor.execute(action))['png'])
                with Image.open(output) as image:
                    self.assertEqual(image.size, (256, 256))
                request = opener.return_value.open.call_args.args[0]
                self.assertEqual(request.full_url, 'http://127.0.0.1:7860/sdapi/v1/txt2img')
                self.assertEqual(json.loads(request.data)['prompt'], 'Blue square fixture')
                response.read.side_effect = lambda _: (stop.set(), response.read.return_value)[1]
                with self.assertRaisesRegex(RuntimeError, 'stopped'):
                    executor.execute(action)
            self.assertEqual(list(root.glob('*.png')), [output])

    def test_gemini_image_requires_specific_approval_before_dispatch(self):
        with tempfile.TemporaryDirectory() as temp:
            app = App.__new__(App)
            app.store = Store(Path(temp))
            app.agent = NS(lock=threading.Lock())
            app.execution = threading.Lock()
            app.actions = NS(stop_event=threading.Event())
            app.epoch = 0
            app.closed = False
            app.ui = lambda callback: None
            app.task_executor = Mock()
            app.confirm_task = Mock(return_value=False)
            action = decode('generate_gemini_image', {'prompt': 'Blue square fixture',
                                                      'aspect_ratio': '1:1', 'folder': '.'})
            self.assertFalse(app.run_live_action(action)['ok'])
            self.assertIn('API charge', app.confirm_task.call_args.args[0])
            app.task_executor.execute.assert_not_called()

    def test_gemini_image_output_is_saved_from_image_part(self):
        import io
        from PIL import Image
        from max_assistant.integrations import gemini_image

        png = io.BytesIO()
        Image.new('RGB', (512, 512), 'green').save(png, format='PNG')
        part = NS(inline_data=NS(data=png.getvalue(), mime_type='image/png'))
        with tempfile.TemporaryDirectory() as temp, patch('google.genai.Client') as client:
            generate = client.return_value.__enter__.return_value.models.generate_content
            generate.return_value = NS(candidates=[NS(content=NS(parts=[part]))])
            output = gemini_image('test-key', 'Green square fixture', '1:1', Path(temp))
            self.assertEqual(generate.call_args.kwargs['model'], 'gemini-3.1-flash-image')
            self.assertEqual(generate.call_args.kwargs['config'].image_config.image_size, '512')
            with Image.open(output) as image:
                self.assertEqual(image.getpixel((0, 0)), (0, 128, 0))

    def test_live_vault_backup_and_restore_use_local_password_and_keep_source(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / 'Notes'
            source.mkdir()
            (source / 'note.txt').write_text('Vault fixture', encoding='utf-8')
            app = App.__new__(App)
            app.store = Store(root / 'profile')
            app.store.data['file_root'] = temp
            app.agent = NS(lock=threading.Lock())
            app.actions = NS(stop_event=threading.Event(), input_target=None)
            app.execution = threading.Lock()
            app.epoch = 0
            app.closed = False
            app.ui = lambda callback: None
            app.confirm_task = Mock(side_effect=AssertionError('The password dialog is the approval.'))
            app.ask_vault_password = Mock(return_value=None)
            backup = parse_command('vault backup Notes | Notes.maxvault')
            self.assertFalse(app.run_live_action(backup)['ok'])
            archive = root / 'Notes.maxvault'
            self.assertFalse(archive.exists())
            password = 'fixture password only'
            app.ask_vault_password.return_value = password
            result = app.run_live_action(backup)
            self.assertTrue(result['ok'], result)
            self.assertNotIn(password, str(result))
            self.assertNotIn(b'Vault fixture', archive.read_bytes())
            restore = parse_command('vault restore Notes.maxvault | Recovered')
            app.ask_vault_password.return_value = 'incorrect fixture password'
            self.assertFalse(app.run_live_action(restore)['ok'])
            self.assertFalse((root / 'Recovered').exists())
            app.ask_vault_password.return_value = password
            self.assertTrue(app.run_live_action(restore)['ok'])
            self.assertEqual((root / 'Recovered' / 'note.txt').read_text(encoding='utf-8'),
                             (source / 'note.txt').read_text(encoding='utf-8'))

    def test_office_export_keeps_existing_pdf_and_cancels_before_publishing(self):
        from pypdf import PdfWriter

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            store = Store(root)
            store.data['file_root'] = temp
            source = root / 'fixture.docx'
            source.write_bytes(b'synthetic source')
            output = root / 'fixture.pdf'
            output.write_bytes(b'pre-existing PDF')
            executor = TaskExecutor(store, threading.Event())
            action = parse_command('office to pdf fixture.docx | fixture.pdf')
            with patch('max_assistant.office_export.system_tools.ps') as office:
                with self.assertRaises(ValueError):
                    executor.execute(action)
                office.assert_not_called()
            self.assertEqual(output.read_bytes(), b'pre-existing PDF')
            output.unlink()
            stopped = threading.Event()

            def simulate_export(script, payload, timeout):
                writer = PdfWriter()
                writer.add_blank_page(width=100, height=100)
                with Path(payload['dest']).open('wb') as stream:
                    writer.write(stream)
                stopped.set()

            with patch('max_assistant.office_export.system_tools.ps', side_effect=simulate_export):
                with self.assertRaisesRegex(RuntimeError, 'stopped'):
                    executor.execute(action, cancelled=stopped.is_set)
            self.assertFalse(output.exists())
            self.assertEqual(source.read_bytes(), b'synthetic source')

    def test_file_moves_use_exact_preview_and_reject_changes_after_approval(self):
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp)
            source = workspace / 'note.txt'
            source.write_text('original', encoding='utf-8')
            app = App.__new__(App)
            app.store = Store(workspace / 'profile')
            app.store.data['file_root'] = str(workspace)
            app.agent = NS(lock=threading.Lock())
            app.actions = NS(stop_event=threading.Event(), input_target=None)
            app.execution = threading.Lock()
            app.epoch = 0
            app.closed = False
            app.ui = lambda callback: None
            organize = decode('organize_files', {'folder': '.'})

            app.confirm_task = Mock(return_value=False)
            self.assertFalse(app.run_live_action(organize)['ok'])
            app.confirm_task.assert_called_once()
            self.assertIn('note.txt  →  Documents', app.confirm_task.call_args.args[0])
            self.assertFalse((workspace / 'Documents').exists())

            def edit_then_approve(_):
                source.write_text('changed after preview', encoding='utf-8')
                return True

            app.confirm_task = Mock(side_effect=edit_then_approve)
            self.assertFalse(app.run_live_action(organize)['ok'])
            self.assertTrue(source.exists())
            self.assertFalse((workspace / 'Documents').exists())

            app.confirm_task = Mock(return_value=True)
            result = app.run_live_action(organize)
            self.assertTrue(result['ok'], result)
            app.confirm_task.assert_called_once()
            app.confirm_task.reset_mock()
            rename = parse_command('rename files Documents | Notes')
            result = app.run_live_action(rename)
            self.assertTrue(result['ok'], result)
            app.confirm_task.assert_called_once()
            self.assertEqual((workspace / 'Documents' / 'Notes-001.txt').read_text(encoding='utf-8'),
                             'changed after preview')

    def test_scheduling_lists_cancels_and_rechecks_permission_at_run_time(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            store = Store(root)
            stop = threading.Event()
            completed = threading.Event()
            studio = Studio.__new__(Studio)
            studio.closed = False
            studio.app = NS(actions=NS(stop_event=stop), store=store, execution=threading.Lock())

            def run(kind, args, title):
                result = studio.scheduled(kind, args, title)
                completed.set()
                return result

            scheduler = Scheduler(root / 'jobs.db', run)
            try:
                executor = TaskExecutor(store, stop, scheduler=lambda: scheduler)
                action = parse_command('0.01 minute baad volume 40 percent karo')
                with patch('max_assistant.studio.system_tools.volume') as volume:
                    first = json.loads(executor.execute(action))['id']
                    listed = json.loads(executor.execute(Action('list_scheduled_tasks')))
                    self.assertEqual([row['id'] for row in listed], [first])
                    executor.execute(Action('cancel_scheduled_task', {'id': first}))
                    executor.execute(action)
                    self.assertTrue(completed.wait(4))
                    volume.assert_called_once_with(40)
                    self.assertEqual(json.loads(executor.execute(Action('list_scheduled_tasks'))), [])
                    completed.clear()
                    executor.execute(action)
                    store.data['device_access']['execute'] = False
                    self.assertTrue(completed.wait(4))
                    volume.assert_called_once_with(40)
            finally:
                scheduler.close()

    def test_zip_roundtrip_and_workspace_boundary_are_real(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);(root/'source').mkdir();(root/'source/note.txt').write_text('fixture',encoding='utf-8')
            store=Store(root/'profile');store.data['file_root']=str(root);executor=TaskExecutor(store,threading.Event())
            result=executor.execute(Action('zip_create',{'folder':'source','output':'fixture.zip'}));self.assertTrue(Path(result).is_file())
            executor.execute(Action('zip_extract',{'source':'fixture.zip','output':'extracted'}))
            self.assertEqual((root/'extracted/note.txt').read_text(),'fixture')
            with self.assertRaises(ValueError):executor.execute(Action('zip_create',{'folder':'source','output':'../escape.zip'}))
            executor.stop_event.set()
            with self.assertRaises(RuntimeError):executor.execute(Action('zip_create',{'folder':'source','output':'stopped.zip'}))
            self.assertFalse((root/'stopped.zip').exists())

    def test_numeric_controls_and_tool_fields_do_not_accept_shell_code(self):
        self.assertEqual(parse_command('volume 40 percent karo'),Action('set_volume',{'percent':'40'}))
        self.assertEqual(permission_group('document_read'),'read');self.assertEqual(permission_group('zip_create'),'write')
        with self.assertRaises(ValueError):decode('set_volume',{'percent':'30','command':'bad'})
        with tempfile.TemporaryDirectory() as temp:
            executor=TaskExecutor(Store(Path(temp)),threading.Event())
            with patch('max_assistant.task_executor.system_tools.volume') as volume:
                with self.assertRaises(ValueError):executor.execute(Action('set_volume',{'percent':'101'}))
                with self.assertRaises(ValueError):executor.execute(Action('set_volume',{'percent':'30; bad'}))
                volume.assert_not_called()

    def test_approved_task_executes_the_backend_instead_of_opening_panel(self):
        with tempfile.TemporaryDirectory() as temp:
            app=App.__new__(App);app.store=Store(Path(temp));app.store.data['voice']=False
            app.actions=NS(stop_event=threading.Event());app.epoch=0;app.execution=threading.Lock();app.ui=lambda f:None
            app.task_executor=Mock();app.task_executor.execute.return_value='actual result'
            result=app._execute_request('volume 40','desktop',planned_action=Action('set_volume',{'percent':'40'}),preapproved=True,quiet=True)
            self.assertTrue(result['ok']);self.assertEqual(result['result'],'actual result')
            app.task_executor.execute.assert_called_once()

    def test_report_routes_to_generation_and_export_not_a_gui(self):
        with tempfile.TemporaryDirectory() as temp:
            store=Store(Path(temp)/'profile');store.data['file_root']=temp;executor=TaskExecutor(store,threading.Event())
            report={'title':'Fixture'}
            with patch('max_assistant.task_executor.research.generate',return_value=report) as generate,patch('max_assistant.task_executor.research.export',return_value={'docx':'fixture.docx','pptx':'fixture.pptx'}) as export:
                result=executor.execute(Action('research_report',{'topic':'Fixture','kind':'Presentation','source_urls_json':'[]','output_folder':'.'}))
                self.assertIn('fixture.pptx',result);generate.assert_called_once();export.assert_called_once_with(report,Path(temp))

if __name__=='__main__':unittest.main()
