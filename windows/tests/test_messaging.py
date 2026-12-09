from contextlib import nullcontext
from dataclasses import FrozenInstanceError
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from max_assistant.core import Action, Planner, Store, is_whatsapp_send_phrase, parse_command
from max_assistant.messaging import WhatsAppContactLookupUnavailable, WhatsAppDesktop, confirmation_decision, phone_number, resolve_message, validate_contact
from max_assistant.app import App
from max_assistant.whatsapp_search import PendingDraft, chat_header_matches, open_saved_chat, read_saved_chat, saved_chat_rows, search_field_query, send_saved_draft

CONTACTS = {'akshay': {'name': 'Akshay', 'phone': '15550100123', 'aliases': ['अक्षय'], 'whatsapp_label': 'Akshay'}}


class MessageCommands(unittest.TestCase):
    def test_reusing_a_chat_requires_the_whole_header_name(self):
        result = {'lines': [
            {'words': [{'text': 'Chats', 'x': 40, 'y': 40, 'width': 50, 'height': 15}]},
            {'words': [{'text': word, 'x': 400 + index * 70, 'y': 40, 'width': 60, 'height': 15}
                       for index, word in enumerate(('Other', 'Sample', 'Bro', 'Friend'))]}]}
        self.assertFalse(chat_header_matches(result, 'Sample bro', (0, 0, 1200, 800)))
        self.assertTrue(chat_header_matches(result, 'Other Sample Bro Friend', (0, 0, 1200, 800)))

    def test_natural_draft_command_preserves_contact_and_text_without_sending(self):
        for command in ('Demo Test TEAM ko hello likho',
                        'WhatsApp par Demo Test TEAM ko hello likh do',
                        'WhatsApp kholo aur Demo Test TEAM ko hello type karo',
                        'Demo Test TEAM को hello लिखो'):
            with self.subTest(command=command):
                self.assertEqual(parse_command(command), Action('whatsapp_prepare_draft',
                                 {'contact': 'Demo Test TEAM', 'text': 'hello'}))
        self.assertEqual(parse_command('Demo Test TEAM ko Hello WORLD! likho').args['text'], 'Hello WORLD!')
        for command in ('Demo Test TEAM ko hello mat likho', 'Demo Test TEAM को hello मत लिखो'):
            with self.subTest(command=command):
                action = parse_command(command)
                self.assertTrue(action is None or action.kind not in ('whatsapp_prepare_draft', 'whatsapp_message'))

    def test_occupied_search_is_cleared_before_typing_the_next_contact(self):
        def line(y, *texts):
            x = 40
            words = []
            for text in texts:
                words.append({'text': text, 'x': x, 'y': y, 'width': len(text) * 6, 'height': 12})
                x += len(text) * 6 + 6
            return {'words': words}
        base = [line(40, 'Chats'), line(150, 'All')]
        before = {'lines': [*base, line(100, 'Old', 'contact')]}
        empty = {'lines': [*base, line(100, 'Search', 'or', 'start', 'a', 'new', 'chat')]}
        recent = {'lines': [*empty['lines'], line(200, 'Recent', 'searches')]}
        opened = {'lines': base, 'opened': True}
        target = {'hwnd': 42, 'pid': 1, 'created': 1}
        actions = Mock(input_target=42, whatsapp_verified_chat=None)
        actions.stop_event.is_set.return_value = False
        actions.stop_event.wait.return_value = False
        actions.focus_app.return_value = target
        frame = Mock()
        frame.crop.return_value.tobytes.return_value = b'row'
        vision = Mock()
        vision.capture_target.return_value = (frame, (0, 0, 1200, 800))
        vision.ocr_image.side_effect = [before, before, empty, recent, {}, {}, opened]
        with patch('max_assistant.whatsapp_search.psutil.Process') as process, \
                patch('max_assistant.whatsapp_search.validate_window_target'), \
                patch('max_assistant.whatsapp_search.physical_screen_coordinates', return_value=nullcontext()), \
                patch('max_assistant.whatsapp_search.click_text') as click, \
                patch('max_assistant.whatsapp_search.saved_chat_rows', return_value=[(60, 350, 160, 365), (80, 250, 180, 265)]), \
                patch('max_assistant.whatsapp_search.chat_header_matches', side_effect=lambda screen, *_: screen.get('opened', False)):
            process.return_value.exe.return_value = 'C:/WindowsApps/5319275A.WhatsAppDesktop_test/WhatsApp.exe'
            result = open_saved_chat(actions, vision, 'Sample bro')
        inputs = [call.args[0] for call in actions.execute.call_args_list]
        self.assertEqual(inputs[:3], [Action('press_key', {'key': 'ctrl+a'}),
                                     Action('press_key', {'key': 'backspace'}),
                                     Action('type_text', {'text': 'Sample bro'})])
        self.assertEqual(click.call_args_list[0].args[2], 'Chats')
        self.assertEqual(click.call_args_list[1].args[2], 'Old contact')
        self.assertEqual(inputs[-1], Action('click', {'x': 130, 'y': 257}))
        self.assertEqual(result, 'WhatsApp mein Sample bro ki chat khul gayi.')

    def test_visible_recent_chat_opens_without_typing_a_new_search(self):
        def line(y, *words):
            return {'words': [{'text': text, 'x': x, 'y': y, 'width': width, 'height': 12}
                              for text, x, width in words]}
        before = {'lines': [line(40, ('Chats', 40, 50)),
            line(100, ('Search', 130, 40), ('or', 175, 15), ('start', 195, 30),
                 ('a', 230, 8), ('new', 243, 20), ('chat', 268, 30)),
            line(250, ('Demo', 150, 45), ('Test', 200, 40), ('TEAM', 245, 25))]}
        opened = {'opened': True, 'lines': []}
        target = {'hwnd': 42, 'pid': 1, 'created': 1}
        actions = Mock(input_target=42, whatsapp_verified_chat=None)
        actions.stop_event.is_set.return_value = False
        actions.stop_event.wait.return_value = False
        actions.focus_app.return_value = target
        frame = Mock()
        frame.crop.return_value.tobytes.return_value = b'row'
        vision = Mock()
        vision.capture_target.return_value = (frame, (0, 0, 1200, 800))
        vision.ocr_image.side_effect = [before, before, opened]
        with patch('max_assistant.whatsapp_search.psutil.Process') as process, \
                patch('max_assistant.whatsapp_search.validate_window_target'), \
                patch('max_assistant.whatsapp_search.physical_screen_coordinates', return_value=nullcontext()), \
                patch('max_assistant.whatsapp_search.chat_header_matches', side_effect=lambda screen, *_: screen.get('opened', False)):
            process.return_value.exe.return_value = 'C:/WindowsApps/5319275A.WhatsAppDesktop_test/WhatsApp.exe'
            result = open_saved_chat(actions, vision, 'Demo Test TEAM')
        self.assertIn('chat khul gayi', result)
        actions.execute.assert_called_once_with(Action('click', {'x': 210, 'y': 256}))

    def test_recent_rows_allow_an_existing_conversation_without_search_headings(self):
        def line(y, *words):
            return {'words': [{'text': text, 'x': x, 'y': y, 'width': width, 'height': 12}
                              for text, x, width in words]}
        result = {'lines': [line(40, ('Chats', 40, 50)),
            line(250, ('Demo', 150, 45), ('Test', 200, 40), ('TEAM', 245, 25)),
            line(350, ('Demo', 150, 45), ('Test', 200, 40), ('TEAM', 245, 25))]}
        anchor = (130, 100, 400, 112)
        self.assertEqual(saved_chat_rows(result, 'Demo Test TEAM', anchor), [])
        self.assertEqual(saved_chat_rows(result, 'Demo Test TEAM', anchor, recent=True),
                         [(150, 250, 270, 262), (150, 350, 270, 362)])

    def test_search_clear_rejects_sidebar_messages_and_ambiguous_fields(self):
        def line(text, x, y):
            return {'words': [{'text': text, 'x': x, 'y': y, 'width': 60, 'height': 12}]}
        base = [line('Chats', 40, 40), line('All', 40, 150), line('Other message', 40, 250),
                line('Draft text', 400, 720)]
        with self.assertRaises(RuntimeError):
            search_field_query({'lines': base}, (0, 0, 1200, 800))
        valid = {'lines': [*base, line('Old contact', 40, 100), line('x', 255, 100)]}
        valid['lines'][-1]['words'][0]['width'] = 13
        self.assertEqual(search_field_query(valid, (0, 0, 1200, 800))[0], 'Old contact')
        valid['lines'].append(line('Another control', 40, 120))
        with self.assertRaises(RuntimeError):
            search_field_query(valid, (0, 0, 1200, 800))

    def test_named_chat_voice_commands(self):
        from max_assistant.device_tools import decode, permission_group
        for phrase, kind in (
            ('WhatsApp par Sample bro ki chat kholo', 'whatsapp_open_chat'),
            ('WhatsApp par Sample bro ki chat padho', 'whatsapp_read_chat'),
            ('WhatsApp read chat Sample bro', 'whatsapp_read_chat'),
        ):
            with self.subTest(phrase=phrase):
                self.assertEqual(parse_command(phrase), Action(kind, {'contact': 'Sample bro'}))
        self.assertEqual(decode('whatsapp_read_chat', {'contact': 'Sample bro'}),
                         Action('whatsapp_read_chat', {'contact': 'Sample bro'}))
        self.assertEqual(permission_group('whatsapp_read_chat'), 'read')

    def test_read_chat_excludes_sidebar_and_composer_and_rejects_changed_header(self):
        target = {'hwnd': 42, 'pid': 1, 'created': 1}
        actions = Mock(input_target=42, stop_event=threading.Event())
        frame = Mock(size=(1000, 800))
        vision = Mock()
        vision.capture_target.return_value = (frame, (0, 0, 1000, 800))
        def line(y, text, x):
            return {'words': [{'text': text, 'x': x, 'y': y, 'width': 60, 'height': 15}]}
        vision.ocr_image.return_value = {'lines': [line(40, 'Chats', 30),
            line(40, 'Sample bro', 400), line(160, 'Sidebar secret', 60),
            line(160, 'Hello', 400), line(730, 'Unsent draft', 400)]}
        with patch('max_assistant.whatsapp_search.open_saved_chat', return_value=target), \
                patch('max_assistant.whatsapp_search.validate_window_target'), \
                patch('max_assistant.whatsapp_search.chat_header_matches', return_value=True), \
                patch('max_assistant.whatsapp_search.exact_matches', side_effect=lambda _, label:
                      [(30, 40, 90, 55)] if label == 'Chats' else [(400, 40, 500, 55)]):
            result = read_saved_chat(actions, vision, 'Sample bro')
            self.assertEqual(result['text'], 'Hello')
            actions.execute.assert_not_called()
        frame.close.assert_called_once()
        with patch('max_assistant.whatsapp_search.open_saved_chat', return_value=target), \
                patch('max_assistant.whatsapp_search.validate_window_target'), \
                patch('max_assistant.whatsapp_search.chat_header_matches', return_value=False):
            with self.assertRaisesRegex(RuntimeError, 'chat badal gayi'):
                read_saved_chat(actions, vision, 'Sample bro')

    def test_staged_send_requires_an_explicit_phrase(self):
        for text in ('bhej do', 'Send kar do.', 'भेज दो।'):
            self.assertEqual(parse_command(text), Action('whatsapp_send_draft', {}))
        for text in ('mat bhej do', 'can you send it?', 'draft bhej do kya'):
            self.assertFalse(is_whatsapp_send_phrase(text))

    def test_screen_send_never_presses_enter_for_a_changed_draft(self):
        target = {'hwnd': 42, 'pid': 1, 'created': 1, 'title': 'WhatsApp'}
        rect = (0, 0, 800, 600)
        pending = PendingDraft('Sample bro', 'hello', target, rect, (420, 540, 450, 555), b'proof')
        actions = Mock(input_target=42, stop_event=threading.Event())
        actions.focus_app.return_value = target
        vision = Mock()
        vision.capture_target.return_value = (Mock(), rect)
        with patch('max_assistant.whatsapp_search.validate_window_target'), \
                patch('max_assistant.whatsapp_search.chat_header_matches', return_value=True), \
                patch('max_assistant.whatsapp_search.composer_proof', return_value=b'changed'):
            with self.assertRaisesRegex(RuntimeError, 'draft badal gaya'):
                send_saved_draft(actions, vision, pending)
        actions.execute.assert_not_called()

    def test_screen_send_presses_enter_once_after_draft_verification(self):
        target = {'hwnd': 42, 'pid': 1, 'created': 1, 'title': 'WhatsApp'}
        rect = (0, 0, 800, 600)
        pending = PendingDraft('Sample bro', 'hello', target, rect, (420, 540, 450, 555), b'proof')
        actions = Mock(input_target=42, stop_event=Mock())
        actions.stop_event.is_set.return_value = False
        actions.stop_event.wait.return_value = False
        actions.focus_app.return_value = target
        vision = Mock()
        vision.capture_target.return_value = (Mock(), rect)
        with patch('max_assistant.whatsapp_search.validate_window_target'), \
                patch('max_assistant.whatsapp_search.chat_header_matches', return_value=True), \
                patch('max_assistant.whatsapp_search.composer_proof', return_value=b'proof'), \
                patch('max_assistant.whatsapp_search.click_text'), \
                patch('max_assistant.whatsapp_search.exact_matches', return_value=[(420, 540, 490, 555)]):
            self.assertIn('accept kiya', send_saved_draft(actions, vision, pending))
        actions.execute.assert_called_once_with(Action('press_key', {'key': 'enter'}))

    def test_screen_lookup_ignores_partial_names_and_group_previews(self):
        def line(y, *words):
            return {'words': [{'text': text, 'x': x, 'y': y, 'width': width, 'height': 12}
                              for text, x, width in words]}

        result = {'lines': [
            line(100, ('Sample', 130, 45), ('Bro', 180, 20)),
            line(200, ('Chats', 85, 35)),
            line(250, ('Sample', 150, 45), ('Bro', 200, 20), ('4:00', 300, 25), ('pm', 330, 16)),
            line(350, ('Contacts', 85, 55)),
            line(400, ('Other', 150, 60), ('Sample', 215, 45), ('Bro', 265, 20)),
            line(450, ('Groups', 85, 45), ('in', 135, 10), ('common', 150, 55)),
            line(500, ('Sample', 150, 45), ('Bro', 200, 20)),
        ]}
        self.assertEqual(saved_chat_rows(result, 'Sample bro', (130, 100, 280, 115)), [(150, 250, 220, 262)])
        without_heading = {'lines': [line(100, ('Sample', 150, 45), ('Brd', 200, 20)), *result['lines'][2:]]}
        self.assertEqual(saved_chat_rows(without_heading, 'Sample bro', (130, 100, 280, 115), search_typed=True),
                         [(150, 250, 220, 262)])
        self.assertEqual(parse_command('WhatsApp draft Sample bro | hello').kind, 'whatsapp_prepare_draft')

    def test_search_result_dates_are_metadata_but_name_suffixes_are_not(self):
        def line(y, *words):
            return {'words': [{'text': text, 'x': x, 'y': y, 'width': width, 'height': 12}
                              for text, x, width in words]}
        anchor = (130, 100, 400, 115)
        for date in ('Tuesday', 'Yesterday', 'Today', 'Mon', '16/09/2026', '18.11.26', '4:00 pm'):
            with self.subTest(date=date):
                result = {'lines': [line(200, ('Chats', 85, 35)),
                    line(250, ('Demo', 150, 45), ('Test', 200, 40), ('TEAM', 245, 25), (date, 350, 50))]}
                self.assertEqual(saved_chat_rows(result, 'Demo Test TEAM', anchor, search_typed=True),
                                 [(150, 250, 270, 262)])
        for suffix, position in (('Friend', 275), ('Tuesday', 275), ('Friend', 350)):
            with self.subTest(suffix=suffix, position=position):
                result = {'lines': [line(200, ('Chats', 85, 35)),
                    line(250, ('Demo', 150, 45), ('Test', 200, 40), ('TEAM', 245, 25), (suffix, position, 50))]}
                self.assertEqual(saved_chat_rows(result, 'Demo Test TEAM', anchor, search_typed=True), [])

    def test_missing_chats_heading_still_excludes_group_and_message_results(self):
        def line(y, *words):
            return {'words': [{'text': text, 'x': x, 'y': y, 'width': width, 'height': 12}
                              for text, x, width in words]}
        result = {'lines': [
            line(250, ('Demo', 150, 45), ('Test', 200, 40), ('TEAM', 245, 25)),
            line(350, ('Groups', 85, 45), ('in', 135, 10), ('common', 150, 55)),
            line(400, ('Demo', 150, 45), ('Test', 200, 40), ('TEAM', 245, 25)),
            line(450, ('Messages', 85, 65)),
            line(500, ('Demo', 150, 45), ('Test', 200, 40), ('TEAM', 245, 25)),
        ]}
        self.assertEqual(saved_chat_rows(result, 'Demo Test TEAM', (130, 100, 400, 115), search_typed=True),
                         [(150, 250, 270, 262)])

    def test_existing_whatsapp_contact_needs_no_duplicate_local_save(self):
        lookup=Mock(return_value={'state':'resolved','source':'whatsapp','name':'Sample bro','label':'Sample bro','phone':'+1 555 010 0123','handle':42})
        draft=resolve_message({'contact':'Sample bro','text':'hello'}, {}, lookup=lookup)
        self.assertEqual(draft.phone,'15550100123');self.assertEqual(draft.source,'whatsapp')
        self.assertEqual(draft.text,'hello');lookup.assert_called_once_with('Sample bro')
        for bad in ({'state':'resolved','source':'ai','name':'Sample bro','phone':'15550100123'},
                    {'state':'resolved','source':'whatsapp','name':'Other Person','phone':'15550100123'},
                    {'state':'resolved','source':'whatsapp','name':'Sample bro','phone':'bad'}):
            with self.subTest(bad=bad),self.assertRaises(ValueError):resolve_message({'contact':'Sample bro','text':'hello'},{},lookup=lambda _:bad)

    def test_lookup_failure_does_not_turn_into_a_guessed_phone(self):
        lookup=Mock(side_effect=RuntimeError('Ambiguous WhatsApp contact'))
        with self.assertRaises(RuntimeError):resolve_message({'contact':'Sample bro','text':'hello'},{},lookup=lookup)

    def test_natural_commands_preserve_exact_message(self):
        for text in ['Akshay ko Hello WORLD bhej do', 'WhatsApp par Akshay ko Hello WORLD bhejo',
                     'send Hello WORLD to Akshay on WhatsApp', 'WhatsApp Akshay | Hello WORLD',
                     'Hey Max, Akshay ko Hello WORLD send karo', 'Akshay को Hello WORLD भेज दो',
                     'WhatsApp kholo aur Akshay ko Hello WORLD bhejdo']:
            with self.subTest(text=text):
                action = parse_command(text)
                self.assertEqual(action.kind, 'whatsapp_message')
                self.assertEqual(action.args, {'contact': 'Akshay', 'text': 'Hello WORLD'})

    def test_app_open_variants(self):
        for text in ('WhatsApp kholo', 'WhatsApp open karo', 'open whatApp opn karo', 'व्हाट्सऐप खोलो', 'open whats app'):
            with self.subTest(text=text):
                self.assertEqual(parse_command(text).args, {'app': 'whatsapp'})

    def test_confirmation_cannot_infer_approval_from_negation_or_extra_speech(self):
        self.assertIs(confirmation_decision('Send message.'), True)
        self.assertIs(confirmation_decision('Cancel'), False)
        for text in ('haan','हाँ','हां','Haan!'):
            self.assertIs(confirmation_decision(text),True)
        for text in ('nahi','नहीं'):
            self.assertIs(confirmation_decision(text),False)
        for text in ('do not send message','haan mat bhejo','haan later','send message later','yes','maybe send it',''):
            self.assertIsNone(confirmation_decision(text))

    def test_no_guessed_phone_or_ambiguous_name(self):
        for args, contacts in [({'contact': 'Unknown', 'text': 'hello'}, CONTACTS),
                               ({'contact': 'Akshay', 'phone': '15550100999', 'text': 'hello'}, CONTACTS),
                               ({'contact': 'Akshay', 'text': ''}, CONTACTS),
                               ({'contact': 'Akshay', 'text': 'hello'}, {**CONTACTS, 'two': CONTACTS['akshay']})]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                resolve_message(args, contacts)
        draft = resolve_message({'contact': 'अक्षय', 'text': 'Hi & phone=other'}, CONTACTS)
        self.assertEqual(draft.phone, '15550100123')
        with self.assertRaises(FrozenInstanceError): draft.phone = 'other'

    def test_international_numbers_and_aliases(self):
        self.assertEqual(phone_number('+1 (555) 010-0123'), '15550100123')
        for phone in ('0123456789', '123', '+15550100123&text=bad', '15550100123;evil'):
            with self.subTest(phone=phone), self.assertRaises(ValueError): phone_number(phone)
        self.assertEqual(validate_contact('Akshay', '+15550100123', 'अक्षय, Akshay Work')['aliases'], ['अक्षय', 'Akshay Work'])

    def test_old_permission_settings_preserve_choices_and_add_messaging(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / 'settings.json').write_text(json.dumps({'permissions': {'input': False, 'apps': False}}))
            store = Store(path)
            self.assertFalse(store.data['permissions']['apps'])
            self.assertFalse(store.data['permissions']['input'])
            self.assertTrue(store.data['permissions']['messaging'])


class MessageExecution(unittest.TestCase):
    def make_app(self, directory):
        app = App.__new__(App)
        app.store = Store(Path(directory))
        app.store.data.update(voice=False, contacts=json.loads(json.dumps(CONTACTS)))
        app.voice = SimpleNamespace(pause_wake=nullcontext)
        app.planner = Planner(app.store)
        app.execution = threading.Lock()
        app.epoch = 0
        app.ui = lambda callback: None
        app.actions = SimpleNamespace(stop_event=threading.Event(), execute=Mock())
        app.whatsapp = Mock()
        app.whatsapp.prepare.return_value = {'handle': 1}
        app.whatsapp.send.return_value = 'submitted'
        return app

    def test_no_send_without_approval_or_permission(self):
        with tempfile.TemporaryDirectory() as directory:
            app = self.make_app(directory)
            app.confirm_whatsapp = lambda draft: False
            self.assertFalse(app.run_request('Akshay ko hello bhejo', 'desktop')['ok'])
            app.whatsapp.send.assert_not_called()
            app.store.data['permissions']['messaging'] = False
            app.whatsapp.reset_mock()
            self.assertFalse(app.run_request('Akshay ko hello bhejo', 'phone:test')['ok'])
            app.whatsapp.prepare.assert_not_called()

    def test_whatsapp_lookup_resolves_before_one_exact_send_approval(self):
        with tempfile.TemporaryDirectory() as directory:
            app=self.make_app(directory);app.store.data['contacts']={}
            app.whatsapp.lookup.return_value={'state':'resolved','source':'whatsapp','name':'Sample bro','phone':'15550100123','label':'Sample bro'}
            app.confirm_whatsapp=Mock(return_value=False)
            result=app.run_request('Sample bro ko hello bhejo','desktop')
            self.assertFalse(result['ok']);app.whatsapp.lookup.assert_called_once_with('Sample bro')
            app.confirm_whatsapp.assert_called_once();app.whatsapp.prepare.assert_not_called();app.whatsapp.send.assert_not_called()
            self.assertEqual(app.store.data['contacts'],{})

    def test_approved_identity_is_frozen_and_stop_cancels_send(self):
        with tempfile.TemporaryDirectory() as directory:
            app = self.make_app(directory)
            def approve_and_change_mapping(draft):
                app.store.data['contacts']['akshay']['phone'] = '15550100999'
                return True
            app.confirm_whatsapp = approve_and_change_mapping
            self.assertTrue(app.run_request('Akshay ko hello bhejo', 'desktop')['ok'])
            self.assertEqual(app.whatsapp.send.call_args.args[0].phone, '15550100123')
            app.whatsapp.reset_mock()
            def approve_then_stop(draft):
                app.epoch += 1; app.actions.stop_event.set(); return True
            app.confirm_whatsapp = approve_then_stop
            self.assertFalse(app.run_request('Akshay ko hello bhejo', 'desktop')['ok'])
            app.whatsapp.send.assert_not_called()

    def test_unknown_contact_has_no_external_effect(self):
        with tempfile.TemporaryDirectory() as directory:
            app = self.make_app(directory)
            self.assertFalse(app.run_request('Unknown ko hello bhejo', 'desktop')['ok'])
            app.whatsapp.prepare.assert_not_called()
            app.whatsapp.send.assert_not_called()

    def test_hidden_new_chat_control_stages_verified_draft_instead_of_sending(self):
        with tempfile.TemporaryDirectory() as directory:
            app = self.make_app(directory)
            app.store.data.update(contacts={}, confirm_every_task=False)
            app.store.data['permissions'].update(vision=True, input=True)
            app.vision = Mock()
            app.whatsapp.lookup.side_effect = WhatsAppContactLookupUnavailable('Layout unsupported')
            draft = PendingDraft('Sample bro', 'hello', {}, (), (), b'proof')
            with patch('max_assistant.whatsapp_search.open_saved_chat', return_value=draft) as stage:
                result = app.run_request('Sample bro ko hello bhejo', 'desktop')
            self.assertTrue(result['ok'], result)
            stage.assert_called_once_with(app.actions, app.vision, 'Sample bro', draft='hello')
            self.assertIs(app.whatsapp_pending, draft)
            app.whatsapp.prepare.assert_not_called()
            app.whatsapp.send.assert_not_called()

    def test_native_lookup_classifies_hidden_new_chat_control(self):
        adapter = WhatsAppDesktop(Path('.'), threading.Event())
        process = Mock(returncode=0)
        process.communicate.return_value = (json.dumps({
            'ok': False,
            'error': 'Exception calling "Run": "WhatsApp New chat control is not accessible on this layout."',
        }), '')
        with patch('os.startfile', create=True), patch('subprocess.Popen', return_value=process):
            with self.assertRaises(WhatsAppContactLookupUnavailable):
                adapter.lookup('Sample bro')

    def test_task_plan_approval_does_not_replace_exact_message_confirmation(self):
        with tempfile.TemporaryDirectory() as directory:
            app = self.make_app(directory)
            app.confirm_whatsapp = lambda draft: False
            action = app.planner.plan('Akshay ko hello bhejo')
            result = app._execute_request('Message task', 'desktop', planned_action=action, preapproved=True, quiet=True)
            self.assertFalse(result['ok'])
            app.whatsapp.send.assert_not_called()

    def test_transport_draft_encoding_and_revalidation(self):
        draft = resolve_message({'contact': 'Akshay', 'text': 'Hello & phone=other? नमस्ते'}, CONTACTS)
        adapter = WhatsAppDesktop(Path('.'), threading.Event())
        verified = {'ok': True, 'handle': 123, 'phone': draft.phone, 'draft': draft.text}
        with patch('os.startfile', create=True) as launch, patch.object(adapter, '_native', return_value=verified):
            self.assertEqual(adapter.prepare(draft), verified)
            uri = launch.call_args.args[0]
            self.assertIn('phone=15550100123', uri)
            self.assertIn('%26%20phone%3Dother', uri)
            self.assertNotIn('phone=other', uri)
        with patch.object(adapter, '_native') as native, self.assertRaises(RuntimeError):
            adapter.send(draft, {**verified, 'phone': '15550100999'})
        native.assert_not_called()
        with patch.object(adapter, '_native', return_value={'ok': True, 'state': 'unknown'}), self.assertRaises(RuntimeError):
            adapter.send(draft, verified)


if __name__ == '__main__': unittest.main(verbosity=2)
