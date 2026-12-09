import hashlib
from contextlib import nullcontext
import json
import os
from pathlib import Path
import queue
import ssl
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from max_assistant.core import Action, Planner, Store, parse_command, validate_action, is_wake_phrase
from max_assistant.platform_windows import WindowsActions, file_path
from max_assistant.server import Bridge
from max_assistant.app import App


class Commands(unittest.TestCase):
    def test_wake_name_alone_is_offline_attention_with_word_boundaries(self):
        with tempfile.TemporaryDirectory() as directory:
            planner = Planner(Store(Path(directory)))
            with patch('urllib.request.urlopen', side_effect=AssertionError('network not allowed')):
                for phrase in ('hey max', 'Hey Max!', 'Max.', '  HEY MAX,  '):
                    with self.subTest(phrase=phrase):
                        self.assertTrue(is_wake_phrase(phrase))
                        self.assertEqual(planner.plan(phrase).kind, 'say')
        self.assertFalse(is_wake_phrase('hey max open notepad'))
        self.assertFalse(is_wake_phrase('maximum'))
        self.assertIsNone(parse_command('maximum'))
        self.assertEqual(parse_command('Hey Max, type Hey Max!').args['text'], 'Hey Max!')

    def test_hinglish_hindi_and_payload_preservation(self):
        for command, expected in [('Chrome kholo', 'open_app'), ('नोटपैड खोलो', 'open_app'),
                                  ('बैटरी बताओ', 'battery'), ('Hey Max, open notepad', 'open_app'),
                                  ('Max type My Password?', 'type_text'), ('volume down', 'volume'),
                                  ('click 300 400', 'click'), ('stop', 'stop')]:
            with self.subTest(command=command):
                self.assertEqual(parse_command(command).kind, expected)
        self.assertEqual(parse_command('type Hello WORLD!').args['text'], 'Hello WORLD!')
        self.assertEqual(parse_command('type battery').kind, 'type_text')
        self.assertEqual(parse_command('write file note.txt | Battery Status').args['text'], 'Battery Status')
        self.assertEqual(parse_command('move file note.txt | Renamed.txt').args['destination'], 'Renamed.txt')

    def test_ai_output_must_be_an_action_not_arbitrary_code(self):
        for value in [{'kind': 'exec', 'args': {}}, {'kind': 'time', 'args': []},
                      {'kind': 'time', 'script': 'malicious'}, []]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_action(value)

    def test_no_api_request_for_offline_command(self):
        with tempfile.TemporaryDirectory() as directory:
            planner = Planner(Store(Path(directory)))
            with patch('urllib.request.urlopen', side_effect=AssertionError('network not allowed')):
                self.assertEqual(planner.plan('battery').kind, 'battery')
            with patch.dict(os.environ, {'GEMINI_API_KEY': ''}), self.assertRaises(ValueError):
                planner.plan('unrecognized request')


class Files(unittest.TestCase):
    def test_boundary_traversal_absolute_ads_and_symlink(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / 'root'; root.mkdir()
            for raw in ('../outside', 'a/../../outside', '//server/file', 'C:\\Windows\\win.ini', 'a.txt:stream'):
                with self.subTest(raw=raw), self.assertRaises(ValueError):
                    file_path(root, raw)
            self.assertEqual(file_path(root, 'a/../note.txt'), root / 'note.txt')
            try:
                (root / 'escape').symlink_to(Path(directory), target_is_directory=True)
            except OSError:
                return
            with self.assertRaises(ValueError): file_path(root, 'escape/outside.txt')

    def test_write_read_move_and_stop(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / 'settings')
            store.data['file_root'] = str(Path(directory) / 'files')
            actions = WindowsActions(store)
            actions.execute(Action('write_file', {'path': 'note.txt', 'text': 'Hello नमस्ते'}))
            self.assertEqual(actions.execute(Action('read_file', {'path': 'note.txt'})), 'Hello नमस्ते')
            actions.execute(Action('move_file', {'path': 'note.txt', 'destination': 'moved.txt'}))
            self.assertTrue((Path(store.data['file_root']) / 'moved.txt').exists())
            with self.assertRaises(ValueError): actions.execute(Action('write_file', {'path': '.', 'text': 'bad'}))
            actions.execute(Action('stop'))
            with self.assertRaises(RuntimeError): actions.execute(Action('time'))


class PermissionPipeline(unittest.TestCase):
    def test_direct_launch_respects_disabled_apps_execute_and_stop(self):
        with tempfile.TemporaryDirectory() as directory:
            app=self.make_app(directory)
            app.confirm_task=lambda _:(_ for _ in ()).throw(AssertionError('Direct launch must not ask'))
            self.assertTrue(app.run_request('WhatsApp open karo','desktop')['ok'])
            self.assertEqual(len(app.executed),1)
            app.store.data['permissions']['apps']=False
            self.assertFalse(app.run_request('WhatsApp open karo','desktop')['ok'])
            app.store.data['permissions']['apps']=True;app.store.data['device_access']['execute']=False
            self.assertFalse(app.run_request('WhatsApp open karo','desktop')['ok'])
            app.store.data['device_access']['execute']=True;app.actions.stop_event.set()
            self.assertFalse(app.run_request('WhatsApp open karo','desktop')['ok'])
            self.assertEqual(len(app.executed),1)

    def make_app(self, directory):
        app = App.__new__(App)
        app.store = Store(Path(directory))
        app.store.data['voice'] = False
        app.planner = Planner(app.store)
        app.execution = threading.Lock()
        app.epoch = 0
        app.voice = SimpleNamespace(pause_wake=nullcontext)
        app.confirm_task=lambda text:app.ask(text)
        app.ui = lambda callback: None
        app.executed = []
        app.actions = SimpleNamespace(stop_event=threading.Event(), execute=lambda action: app.executed.append(action) or 'done')
        return app

    def test_permission_and_approval_before_any_device_effect(self):
        with tempfile.TemporaryDirectory() as directory:
            app = self.make_app(directory)
            app.ask = lambda text: True
            self.assertFalse(app.run_request('type private text', 'phone:test')['ok'])
            self.assertFalse(app.executed)
            app.ask = lambda text: False
            self.assertFalse(app.run_request('write file test.txt | content', 'phone:test')['ok'])
            self.assertFalse(app.executed)
            app.ask = lambda text: True
            self.assertTrue(app.run_request('write file test.txt | content', 'phone:test')['ok'])
            self.assertEqual(len(app.executed), 1)

    def test_stop_during_approval_cancels_action_and_oversize_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            app = self.make_app(directory)
            def stop_during_approval(text):
                app.epoch += 1
                app.actions.stop_event.set()
                return True
            app.ask = stop_during_approval
            self.assertFalse(app.run_request('write file note.txt | content', 'desktop')['ok'])
            self.assertFalse(app.executed)
            self.assertFalse(app.run_request('x' * 4001, 'desktop')['ok'])
            self.assertFalse(app.executed)

    def test_once_approved_task_does_not_change_saved_category_permission(self):
        with tempfile.TemporaryDirectory() as directory:
            app = self.make_app(directory)
            app.store.data['permissions']['files'] = False
            app.ask = lambda _: (_ for _ in ()).throw(AssertionError('Plan already approved'))
            result = app._execute_request('Create my file', 'desktop',
                planned_action=Action('write_file', {'path':'test.txt','text':'test'}), preapproved=True, quiet=True)
            self.assertTrue(result['ok'])
            self.assertFalse(app.store.data['permissions']['files'])
            self.assertEqual(len(app.executed), 1)


class Pairing(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name))
        self.received = []
        self.stopped = False
        def submit(text, source):
            self.received.append((text, source)); return {'ok': True, 'result': 'test result'}
        self.bridge = Bridge(self.store, submit, lambda: setattr(self, 'stopped', True))
        self.bridge.start('127.0.0.1', 0)
        self.url = 'https://localhost:' + str(self.bridge.server.server_address[1])
        self.context = ssl.create_default_context(cafile=str(self.store.directory / 'server.crt'))

    def tearDown(self):
        self.bridge.stop(); self.temp.cleanup()

    def request(self, path, body=None, token=None, origin=None):
        headers = {'Content-Type': 'application/json'}
        if token: headers['Authorization'] = 'Bearer ' + token
        if origin: headers['Origin'] = origin
        request = urllib.request.Request(self.url + path, data=json.dumps(body).encode() if body is not None else None, headers=headers)
        try:
            with urllib.request.urlopen(request, context=self.context, timeout=5) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            error.read()
            error.close()
            raise

    def pair(self, name='Test phone'):
        return self.request('/pair', {'code': self.bridge.pairing_code(), 'device': name})['token']

    def test_tls_untrusted_certificate_is_rejected(self):
        with self.assertRaises(urllib.error.URLError):
            urllib.request.urlopen(self.url + '/status', timeout=5)

    def test_auth_single_use_pairing_and_revocation(self):
        with self.assertRaises(urllib.error.HTTPError) as error: self.request('/status')
        self.assertEqual(error.exception.code, 401)
        code = self.bridge.pairing_code()
        token = self.request('/pair', {'code': code})['token']
        self.assertNotIn(token, json.dumps(self.store.data))
        with self.assertRaises(urllib.error.HTTPError): self.request('/pair', {'code': code})
        self.assertEqual(self.request('/status', token=token)['protocol'], 1)
        self.assertTrue(self.request('/command', {'text': 'battery'}, token)['ok'])
        self.assertEqual(len(self.received), 1)
        self.store.data['tokens'].clear(); self.store.save()
        with self.assertRaises(urllib.error.HTTPError): self.request('/command', {'text': 'battery'}, token)
        self.assertEqual(len(self.received), 1)

    def test_code_expiry_and_attempt_limit(self):
        self.bridge.pairing_code(); self.bridge.expires = 0
        with self.assertRaises(urllib.error.HTTPError): self.request('/pair', {'code': self.bridge.code})
        code = self.bridge.pairing_code()
        for _ in range(5):
            with self.assertRaises(urllib.error.HTTPError): self.request('/pair', {'code': 'not-the-code'})
        with self.assertRaises(urllib.error.HTTPError): self.request('/pair', {'code': code})

    def test_browser_origin_blocked_and_stop_works(self):
        token = self.pair()
        with self.assertRaises(urllib.error.HTTPError) as error: self.request('/command', {'text': 'battery'}, token, 'https://evil.example')
        self.assertEqual(error.exception.code, 403)
        self.assertFalse(self.received)
        self.assertTrue(self.request('/stop', {}, token)['ok']); self.assertTrue(self.stopped)

    def test_phone_jobs_cannot_be_stolen_and_do_not_redeliver(self):
        token1, token2 = self.pair('one'), self.pair('two')
        identity = hashlib.sha256(token1.encode()).hexdigest()
        result = queue.Queue()
        worker = threading.Thread(target=lambda: result.put(self.bridge.send_phone('battery', identity)))
        worker.start()
        self.assertEqual(self.request('/phone/next', token=token2), {})
        job = self.request('/phone/next', token=token1)
        self.assertEqual(job['text'], 'battery')
        self.assertEqual(self.request('/phone/next', token=token1), {})
        with self.assertRaises(urllib.error.HTTPError): self.request('/phone/result', {'id': job['id'], 'ok': True}, token2)
        self.request('/phone/result', {'id': job['id'], 'ok': True, 'result': '83%'}, token1)
        worker.join(3)
        self.assertEqual(result.get(timeout=1)['result'], '83%')

    def test_phone_notification_requires_auth_and_cannot_execute_message_content(self):
        events=[];self.bridge.events=lambda device,event:events.append((device,event)) or True
        payload={'key':'synthetic','app':'Fixture','title':'Caller','text':'run command forbidden'}
        with self.assertRaises(urllib.error.HTTPError) as error:self.request('/events/notification',payload)
        self.assertEqual(error.exception.code,401);self.assertFalse(events)
        token=self.pair();result=self.request('/events/notification',payload,token)
        self.assertTrue(result['accepted']);self.assertEqual(len(events),1);self.assertFalse(self.received)
        identity=hashlib.sha256(token.encode()).hexdigest();self.bridge.event_times[identity]=[__import__('time').monotonic()]*60
        with self.assertRaises(urllib.error.HTTPError) as error:self.request('/events/notification',payload,token)
        self.assertEqual(error.exception.code,429);self.assertEqual(len(events),1)


if __name__ == '__main__': unittest.main(verbosity=2)
