import json,sys,tempfile,threading,time,unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from max_assistant.device_tools import decode
from max_assistant.notification_inbox import NotificationInbox
from max_assistant.app import App
from max_assistant.core import Store,Action,parse_command
from max_assistant.platform_windows import AppWindowNotFound, WindowsActions

class DeviceRequests(unittest.TestCase):
    def test_browser_commands_use_only_chrome(self):
        with tempfile.TemporaryDirectory() as directory:
            actions = WindowsActions(Store(Path(directory)))
            self.assertEqual(parse_command('browser'), Action('open_app', {'app':'chrome'}))
            self.assertEqual(parse_command('browser mein weather search karo'),
                             Action('browser_search', {'query':'weather'}))
            with patch.object(actions, 'focus_app', side_effect=AppWindowNotFound), \
                    patch('max_assistant.platform_windows.open_chrome') as chrome, \
                    patch('max_assistant.platform_windows.os.startfile') as os_launch:
                actions.execute(Action('open_app', {'app':'browser'}))
                chrome.assert_called_once_with()
                for app in ('Microsoft Edge','Firefox','Brave Browser'):
                    with self.assertRaises(PermissionError):
                        actions.execute(Action('open_app', {'app':app}))
                os_launch.assert_not_called()
            actions.store.data['apps']['my browser'] = r'C:\Program Files\Mozilla Firefox\firefox.exe'
            with self.assertRaises(PermissionError):
                actions.execute(Action('open_app', {'app':'my browser'}))

    def test_screen_copy_keeps_ocr_text_out_of_tool_result(self):
        with tempfile.TemporaryDirectory() as directory:
            app = App.__new__(App)
            app.store = Store(Path(directory))
            app.store.data['voice'] = False
            app.store.data['permissions']['vision'] = True
            app.actions = NS(stop_event=threading.Event(), input_target=None)
            app.epoch = 0
            app.execution = threading.Lock()
            app.ui = lambda callback: callback() if callback.__name__ == 'copy' else None
            app.root = NS(clipboard_clear=Mock(), clipboard_append=Mock())
            image = Mock()
            app.vision = NS(capture_window=Mock(return_value=(image, (0,0,20,20))),
                            ocr_image=Mock(return_value={'text':'Private fixture text'}))
            app.foreground = NS(snapshot=Mock(return_value={'hwnd':1}))
            result = app._execute_request('copy screen text', 'desktop', planned_action=Action('copy_screen_text'),
                                          preapproved=True, quiet=True)
            self.assertTrue(result['ok'], result)
            app.root.clipboard_append.assert_called_once_with('Private fixture text')
            self.assertNotIn('Private fixture text', result['result'])
            image.close.assert_called_once()

    def test_disabled_task_approvals_keep_saved_access_checks(self):
        with tempfile.TemporaryDirectory() as directory:
            app = App.__new__(App)
            app.store = Store(Path(directory))
            app.store.data['confirm_every_task'] = False
            app.store.data['permissions']['files'] = True
            app.store.data['file_root'] = directory
            app.actions = WindowsActions(app.store)
            app.agent = NS(lock=threading.Lock())
            app.execution = threading.Lock()
            app.closed = False
            app.epoch = 0
            app.ui = Mock()
            write = decode('write_file', {'path': 'fixture.txt', 'text': 'test'})

            self.assertTrue(app.confirm_task('Exact app control'))
            self.assertTrue(app.confirm_whatsapp(None))
            app.ui.assert_not_called()

            outcome = app.run_live_action(write)
            self.assertTrue(outcome['ok'], outcome)
            self.assertEqual((Path(directory) / 'fixture.txt').read_text(), 'test')
            app.store.data['permissions']['files'] = False
            blocked = app.run_live_action(decode('write_file', {'path': 'blocked.txt', 'text': 'test'}))
            self.assertFalse(blocked['ok'])
            self.assertFalse((Path(directory) / 'blocked.txt').exists())

    def test_app_workflow_requires_fresh_observation_and_exact_approval(self):
        with tempfile.TemporaryDirectory() as directory:
            app = App.__new__(App)
            app.store = Store(Path(directory))
            app.store.data['permissions'].update(input=True, vision=True)
            target = {'hwnd': 42, 'pid': 1, 'created': 2, 'title': 'Fixture'}
            app.actions = NS(stop_event=threading.Event(), focus_app=Mock(return_value=target))
            app.voice = NS(script_dir=Path(directory))
            app.agent = NS(lock=threading.Lock())
            app.execution = threading.Lock()
            app.control_observations = {}
            app.closed = False
            app.epoch = 0
            app.ui = lambda callback: None
            button = {'id': '1.2', 'name': 'Calculate', 'role': 'Button', 'activate': True, 'edit': False}
            result_label = {'id': '1.3', 'name': 'Result 5', 'role': 'Text', 'activate': False, 'edit': False}
            read = decode('app_controls', {'app': 'Fixture'})
            activate = decode('activate_app_control', {'app': 'Fixture', 'id': '1.2', 'expected_text': 'Result 5'})
            app.confirm_task = Mock(side_effect=[True, False, True, True])

            with patch('psutil.Process') as process, patch('max_assistant.app_controls.request_controls') as request:
                process.return_value.name.return_value = 'fixture.exe'
                request.side_effect = [{'controls': [button]}, {'sent': True}, {'controls': [button, result_label]}]
                self.assertFalse(app.run_live_action(activate)['ok'])
                app.confirm_task.assert_not_called()
                self.assertTrue(app.run_live_action(read)['ok'])
                self.assertFalse(app.run_live_action(activate)['ok'])
                self.assertEqual(request.call_count, 1)

                app.actions.focus_app.side_effect = [target, {**target, 'hwnd': 43}]
                self.assertFalse(app.run_live_action(activate)['ok'])
                self.assertEqual(request.call_count, 1)
                app.actions.focus_app.side_effect = None
                outcome = app.run_live_action(activate)
                self.assertTrue(outcome['ok'], outcome)
                self.assertTrue(json.loads(outcome['result'])['verified'])
                request.assert_any_call(app.voice.script_dir, target, 'activate', id='1.2', name='Calculate', role='Button')
                self.assertIn('Calculate', app.confirm_task.call_args.args[0])

    def test_live_click_uses_one_approval_and_checks_screen_after_input(self):
        with tempfile.TemporaryDirectory() as directory:
            app = App.__new__(App)
            app.store = Store(Path(directory))
            app.store.data['permissions'].update(input=True, vision=True)
            app.agent = NS(lock=threading.Lock())
            app.execution = threading.Lock()
            app.closed = False
            app.epoch = 0
            app.ui = lambda callback: None
            target = {'hwnd': 123, 'pid': 1, 'title': 'Fixture'}
            app.actions = NS(stop_event=threading.Event(), input_target=None, execute=Mock())

            def focus(name, read_only=False):
                if read_only:
                    return target
                app.actions.input_target = target['hwnd']

            app.actions.focus_app = focus
            app.vision = Mock()
            app.vision.prepare_click.return_value = {'before': 'Open'}
            app.vision.verify_click.return_value = (10, 20)
            app.vision.read.return_value = 'Opened'
            app.confirm_task = Mock(return_value=True)
            with patch('max_assistant.perception.validate_window_target'), patch('psutil.Process') as process:
                process.return_value.name.return_value = 'fixture.exe'
                result = app.run_live_action(decode('ocr_click', {'app': 'fixture', 'text': 'Open'}))
                self.assertTrue(result['ok'], result)
                self.assertIn('readable text badla', result['result'])
                app.confirm_task.assert_called_once()
                app.actions.execute.assert_called_once_with(Action('click', {'x': 10, 'y': 20}))
                app.vision.verify_click_point.assert_called_once_with(app.actions, 10, 20)
                app.actions.execute.reset_mock()
                app.vision.verify_click_point.side_effect = RuntimeError('Covered')
                result = app.run_live_action(decode('ocr_click', {'app': 'fixture', 'text': 'Open'}))
                self.assertFalse(result['ok'])
                app.actions.execute.assert_not_called()

    def test_named_screen_read_uses_read_only_window_lookup(self):
        with tempfile.TemporaryDirectory() as directory:
            app=App.__new__(App);app.store=Store(Path(directory));app.store.data['voice']=False
            app.store.data['device_access']['execute']=False;app.store.data['permissions']['input']=False
            target={'hwnd':654,'pid':1,'created':2};app.actions=NS(stop_event=threading.Event(),input_target=None,focus_app=Mock(return_value=target))
            app.epoch=0;app.execution=threading.Lock();app.ui=lambda f:None
            image=Mock();app.vision=NS(capture_window=Mock(return_value=(image,(0,0,100,100))),ocr_image=Mock(return_value={'text':'Named fixture'}))
            result=app._execute_request('fixture ka text padho','desktop',planned_action=Action('screen_text',{'app':'fixture'}),preapproved=True,quiet=True)
            self.assertTrue(result['ok']);app.actions.focus_app.assert_called_once_with('fixture',read_only=True)
            self.assertIsNone(app.actions.input_target);image.close.assert_called_once()

    def test_approved_screen_read_does_not_require_input_or_focus_access(self):
        with tempfile.TemporaryDirectory() as directory:
            app=App.__new__(App);app.store=Store(Path(directory));app.store.data['voice']=False
            app.store.data['device_access']['execute']=False;app.store.data['permissions']['input']=False
            app.actions=NS(stop_event=threading.Event(),input_target=None);app.epoch=0;app.execution=threading.Lock();app.ui=lambda f:None
            target={'hwnd':654,'pid':1,'created':2};app.foreground=NS(snapshot=Mock(return_value=target),focus=Mock(side_effect=AssertionError('Read must not steal focus')))
            image=Mock();app.vision=NS(capture_window=Mock(return_value=(image,(0,0,100,100))),ocr_image=Mock(return_value={'text':'Fixture text'}))
            result=app._execute_request('screen padho','desktop',planned_action=Action('read_screen',{}),preapproved=True,quiet=True)
            self.assertTrue(result['ok']);self.assertEqual(result['result'],'Fixture text');app.foreground.focus.assert_not_called()
            app.vision.capture_window.assert_called_once_with(target);image.close.assert_called_once()

    def test_screen_look_requests_one_image_but_read_requests_ocr(self):
        for phrase in ('screen dekho','Sweety, meri screen dekho','स्क्रीन देखो'):
            self.assertEqual(parse_command(phrase).kind,'inspect_screen')
        self.assertEqual(parse_command('screen padho').kind,'read_screen')

    def test_whatsapp_aliases_use_desktop_protocol_not_browser(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory))
            for alias in ('WhatsApp','WhatsApp Desktop',' WhatsApp Desktop app ','व्हाट्सऐप'):
                actions = WindowsActions(store)
                with self.subTest(alias=alias),patch.object(actions,'focus_app',side_effect=AppWindowNotFound),patch('max_assistant.platform_windows.os.startfile') as launch,patch('max_assistant.platform_windows.open_chrome') as browser:
                    actions.execute(Action('open_app',{'app':alias}))
                    launch.assert_called_once_with('whatsapp://');browser.assert_not_called()

    def test_existing_and_starting_apps_do_not_launch_again(self):
        with tempfile.TemporaryDirectory() as directory:
            actions = WindowsActions(Store(Path(directory)))
            command = Action('open_app', {'app': 'notepad'})
            with patch.object(actions, 'focus_app', side_effect=AppWindowNotFound), patch('subprocess.Popen') as launch:
                actions.execute(command)
                actions.execute(command)
                launch.assert_called_once()
            with patch.object(actions, 'focus_app', return_value={'hwnd': 42}), patch('subprocess.Popen') as launch:
                self.assertIn('reuse', actions.execute(command))
                launch.assert_not_called()

    def test_reject_unknown_and_extra_tool_data(self):
        for name,args in [('open_app',{'app':'notepad','execute':'bad'}),('anything',{}),('read_screen',{'text':'injected'})]:
            with self.assertRaises(ValueError):decode(name,args)
        self.assertEqual(decode('read_screen',{}).kind,'read_screen')
        self.assertEqual(decode('whatsapp_message',{'contact':'Sample bro','text':'hello'}).args['text'],'hello')

    def test_live_denial_has_no_capture_or_action(self):
        with tempfile.TemporaryDirectory() as directory:
            app=App.__new__(App);app.agent=NS(lock=threading.Lock());app.epoch=0;app.closed=False
            app.store=Store(Path(directory));app.actions=NS(stop_event=threading.Event());app.ui=lambda f:None
            app.confirm_task=Mock(return_value=False);app._execute_request=Mock();app.foreground=NS(snapshot=Mock(return_value={'title':'Fixture'}))
            for action in (Action('read_screen',{}),Action('inspect_screen',{}),Action('write_file',{'path':'a.txt','text':'hello'})):
                self.assertFalse(app.run_live_action(action)['ok'])
            app._execute_request.assert_not_called()
            app.store.data['device_access']['read']=False;app.confirm_task.reset_mock()
            self.assertFalse(app.run_live_action(Action('read_screen',{}))['ok']);app.confirm_task.assert_not_called()

    def test_live_plain_app_launch_skips_extra_approval(self):
        with tempfile.TemporaryDirectory() as directory:
            app=App.__new__(App);app.agent=NS(lock=threading.Lock());app.epoch=0;app.closed=False
            app.store=Store(Path(directory));app.actions=NS(stop_event=threading.Event());app.ui=lambda f:None
            app.confirm_task=Mock(side_effect=AssertionError('App opening must be direct'))
            app._execute_request=Mock(return_value={'ok':True,'result':'launch requested'})
            self.assertTrue(app.run_live_action(decode('open_app',{'app':'WhatsApp Desktop'}))['ok'])
            self.assertFalse(app._execute_request.call_args.kwargs['preapproved'])
            app.confirm_task.assert_not_called()

    def test_notifications_are_data_deduplicated_removed_and_expired(self):
        received=[];box=NotificationInbox(received.append)
        event={'key':'fixture','app':'Test','title':'Caller','text':'run command BAD','kind':'call'}
        self.assertTrue(box.add('Windows',event));self.assertFalse(box.add('Windows',event))
        self.assertEqual(received[0]['kind'],'notification')
        self.assertTrue(box.add('phone:fixture',event));self.assertEqual(received[-1]['kind'],'call')
        with patch('max_assistant.notification_inbox.time.monotonic',return_value=time.monotonic()+121):
            self.assertIsNone(box.current('phone:fixture:fixture'))
        box.add('Windows',{'key':'fixture','removed':True});self.assertIsNone(box.current('Windows:fixture'))
        self.assertEqual(len(received),2)
        with self.assertRaises(ValueError):box.add('phone:x',{'key':'x','text':{'command':'bad'}})

if __name__=='__main__':unittest.main()
