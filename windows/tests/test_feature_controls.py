import json,sys,tempfile,threading,unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from max_assistant.core import Action,Store,KINDS
from max_assistant.feature_controls import require_action,enabled,group_for
from max_assistant.task_executor import TaskExecutor
from max_assistant.platform_windows import WindowsActions
from max_assistant.app import App
from max_assistant.studio import Studio


class FeatureControls(unittest.TestCase):
    def test_old_profiles_keep_current_permissions_and_default_features(self):
        with tempfile.TemporaryDirectory() as folder:
            store=Store(Path(folder));store.data['permissions']['messaging']=False;store.save()
            loaded=Store(Path(folder))
            self.assertTrue(enabled(loaded.data,'group:whatsapp'))
            self.assertFalse(loaded.data['permissions']['messaging'])

    def test_save_and_reload_blocks_send_but_keeps_chat_available(self):
        with tempfile.TemporaryDirectory() as folder:
            store=Store(Path(folder));store.data['feature_switches']={'action:whatsapp_send_draft':False};store.save()
            loaded=Store(Path(folder))
            require_action(loaded.data,Action('whatsapp_open_chat',{'contact':'Fixture'}))
            with self.assertRaises(PermissionError):require_action(loaded.data,Action('whatsapp_send_draft'))

    def test_group_block_cannot_be_overridden_by_individual_allow(self):
        for kind in ('whatsapp_open_chat','whatsapp_send_draft','whatsapp_call'):
            settings={'feature_switches':{'group:whatsapp':False,'action:'+kind:True}}
            with self.subTest(kind=kind),self.assertRaises(PermissionError):require_action(settings,Action(kind))

    def test_generic_named_app_cannot_bypass_whatsapp_block(self):
        for kind in ('open_app','app_controls','app_workflow','set_app_field','close_app'):
            with self.subTest(kind=kind),self.assertRaises(PermissionError):
                require_action({'feature_switches':{'group:whatsapp':False}},Action(kind,{'app':'WhatsApp'}))

    def test_stop_help_always_available_and_false_flags_not_truthy_strings(self):
        settings={'feature_switches':{'action:stop':False,'action:help':False,'group:info':False}}
        require_action(settings,Action('stop'));require_action(settings,Action('help'))
        self.assertFalse(enabled({'feature_switches':{'x':'false'}},'x'))
        with self.assertRaises(PermissionError):require_action(settings,Action('time'))

    def test_executor_blocks_before_file_creation(self):
        with tempfile.TemporaryDirectory() as folder:
            store=Store(Path(folder));store.data['file_root']=folder
            store.data['feature_switches']={'action:save_notepad_note':False}
            executor=TaskExecutor(store,threading.Event())
            with self.assertRaises(PermissionError):executor.execute(Action('save_notepad_note',{'path':'blocked.txt','text':'Fixture'}))
            self.assertFalse((Path(folder)/'blocked.txt').exists())

    def test_system_executor_cannot_run_blocked_action(self):
        actions=WindowsActions(NS(data={'feature_switches':{'group:power':False}}))
        with patch('max_assistant.platform_windows.subprocess.Popen') as launch:
            with self.assertRaises(PermissionError):actions.execute(Action('shutdown'))
        launch.assert_not_called()

    def test_live_preapproval_does_not_override_block(self):
        app=App.__new__(App);app.store=NS(data={'feature_switches':{'action:whatsapp_send_draft':False}})
        result=app.run_live_action(Action('whatsapp_send_draft'))
        self.assertFalse(result['ok']);self.assertIn('blocked',result['error'])

    def test_scheduled_reminder_is_suppressed_when_group_blocked(self):
        studio=Studio.__new__(Studio);studio.app=NS(store=NS(data={'feature_switches':{'group:reminders':False}}),ui=Mock())
        self.assertIn('Skipped',studio.scheduled('reminder',{'text':'Fixture'},'Fixture'))
        studio.app.ui.assert_not_called()

    def test_desktop_tool_cannot_bypass_disabled_vault(self):
        with self.assertRaises(PermissionError):require_action({'feature_switches':{'group:vault':False}},Action('desktop_tool',{'tool':'vault'}))

    def test_all_registered_actions_have_an_editable_feature_key(self):
        from max_assistant.feature_controls import GROUPS
        for kind in KINDS:
            with self.subTest(kind=kind):self.assertIn(group_for(kind),GROUPS)


if __name__=='__main__':unittest.main()
