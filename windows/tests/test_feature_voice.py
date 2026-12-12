import sys,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from max_assistant.core import Action,Store,parse_command
from max_assistant.feature_voice import parse_feature_command,apply_feature_command
from max_assistant.feature_controls import require_action
from max_assistant.app import App


class FeatureVoice(unittest.TestCase):
    def test_hinglish_hindi_english_calling_commands(self):
        for text in ('WhatsApp calling band karo','WhatsApp ki calling ko block kar do',
                     'Hey Sweety, WhatsApp calling off karo','व्हाट्सएप कॉलिंग बंद करो','disable WhatsApp calling'):
            with self.subTest(text=text):self.assertEqual(parse_command(text),Action('set_feature',{'target':'action:whatsapp_call','state':'off'}))
        for text in ('WhatsApp calling chalu karo','WhatsApp calling on karo','WhatsApp कॉलिंग चालू करो','turn WhatsApp calling on'):
            with self.subTest(text=text):self.assertEqual(parse_command(text).args['state'],'on')

    def test_close_app_is_not_disable_feature(self):
        self.assertEqual(parse_command('WhatsApp band karo').kind,'close_app')
        self.assertEqual(parse_command('WhatsApp feature band karo').args['target'],'group:whatsapp')

    def test_quotes_negations_questions_and_other_tasks_do_not_configure(self):
        for text in ('WhatsApp calling band mat karo','WhatsApp calling on nahi karo',
                     'kya WhatsApp calling band karo','WhatsApp calling band karo?',
                     '"WhatsApp calling band karo"','bolo WhatsApp calling band karo',
                     'WhatsApp calling band karo aur message bhejo','Gaurav ko WhatsApp call band karo',
                     'disable unknown feature','WhatsApp calling band karo\nhello'):
            with self.subTest(text=text):self.assertIsNone(parse_feature_command(text))

    def app(self,folder):
        app=App.__new__(App);app.store=Store(Path(folder));app.store.data['voice']=False
        app.ui=Mock();app.agent=Mock();app.planner=Mock();app.actions=Mock()
        return app

    def test_actual_local_request_bypasses_cloud_saves_and_blocks_calls(self):
        with tempfile.TemporaryDirectory() as folder:
            app=self.app(folder)
            result=app.run_request('WhatsApp calling band karo','desktop')
            self.assertTrue(result['ok']);app.agent.run.assert_not_called();app.planner.plan.assert_not_called()
            app.actions.execute.assert_not_called()
            loaded=Store(Path(folder))
            with self.assertRaises(PermissionError):require_action(loaded.data,Action('whatsapp_call'))
            require_action(loaded.data,Action('whatsapp_open_chat',{'contact':'Fixture'}))
            self.assertTrue(app.run_request('WhatsApp calling chalu karo','desktop')['ok'])
            require_action(Store(Path(folder)).data,Action('whatsapp_call'))

    def test_recovery_works_with_groups_blocked_without_enabling_messages(self):
        with tempfile.TemporaryDirectory() as folder:
            app=self.app(folder);app.store.data['feature_switches']={'group:whatsapp':False,'group:ai':False,'group:info':False}
            self.assertTrue(app.run_request('WhatsApp calling chalu karo','desktop')['ok'])
            require_action(app.store.data,Action('whatsapp_call'))
            for kind in ('whatsapp_message','whatsapp_prepare_draft','whatsapp_send_draft'):
                with self.subTest(kind=kind),self.assertRaises(PermissionError):require_action(app.store.data,Action(kind))

    def test_message_sending_switch_covers_both_send_paths_not_chat(self):
        with tempfile.TemporaryDirectory() as folder:
            store=Store(Path(folder));apply_feature_command(store,parse_feature_command('WhatsApp messages band karo'))
            for kind in ('whatsapp_message','whatsapp_send_draft'):
                with self.assertRaises(PermissionError):require_action(store.data,Action(kind))
            require_action(store.data,Action('whatsapp_open_chat'))

    def test_remote_generated_or_failed_owner_requests_cannot_reconfigure(self):
        with tempfile.TemporaryDirectory() as folder:
            app=self.app(folder);action=parse_feature_command('WhatsApp calling chalu karo')
            self.assertFalse(app.set_feature_from_text('WhatsApp calling chalu karo','phone:fixture')['ok'])
            self.assertFalse(app.set_feature_from_text('time','desktop',expected=action)['ok'])
            self.assertFalse(app.run_live_action(action)['ok'])
            self.assertFalse(app.set_feature_from_text('WhatsApp calling chalu karo','desktop',owner_verified=False)['ok'])
            self.assertEqual(app.store.data['feature_switches'],{})

    def test_failed_save_restores_previous_choices(self):
        with tempfile.TemporaryDirectory() as folder:
            store=Store(Path(folder))
            with patch.object(store,'save',side_effect=OSError('fixture')):
                with self.assertRaises(OSError):apply_feature_command(store,parse_feature_command('WhatsApp calling band karo'))
            self.assertEqual(store.data['feature_switches'],{})

    def test_named_individual_action_and_hindi_articles(self):
        self.assertEqual(parse_feature_command('capture screenshot feature off karo').args,
                         {'target':'action:capture_screenshot','state':'off'})
        self.assertEqual(parse_feature_command('व्हाट्सएप की कॉलिंग बंद करो').args,
                         {'target':'action:whatsapp_call','state':'off'})


if __name__=='__main__':unittest.main()
