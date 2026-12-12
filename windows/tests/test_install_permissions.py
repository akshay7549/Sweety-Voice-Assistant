import json,sys,tempfile,threading,unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from max_assistant.core import Action,Store
from max_assistant.first_run import initialize,read_install_permissions,INSTALL_CHOICES
from max_assistant.feature_controls import require_action
from max_assistant.app import App
from max_assistant.wake import WakeListener


def consent(choices=(),replace=False):return {'version':1,'choices':list(choices),'replace_existing':replace}


class InstallPermissions(unittest.TestCase):
    def test_unselected_fresh_install_grants_no_optional_capture_or_tools(self):
        with tempfile.TemporaryDirectory() as folder:
            profile=Path(folder)/'Profile'
            initialize(profile,workspace=Path(folder)/'Workspace',consent=consent())
            store=Store(profile)
            self.assertFalse(store.data['wake_word']);self.assertFalse(store.data['memory_enabled'])
            self.assertFalse(store.data['check_updates_on_startup'])
            for key,value in store.data['permissions'].items():
                if key!='info':self.assertFalse(value,key)
            for kind in ('whatsapp_call','browser_open','read_screen','camera_scene','open_app','run_command'):
                with self.subTest(kind=kind),self.assertRaises(PermissionError):require_action(store.data,Action(kind))

    def test_only_selected_choices_are_saved(self):
        with tempfile.TemporaryDirectory() as folder:
            profile=Path(folder)/'Profile'
            initialize(profile,workspace=Path(folder)/'Workspace',enable_wake=True,consent=consent(['microphone','apps','whatsapp']))
            data=Store(profile).data
            self.assertTrue(data['wake_word']);self.assertTrue(data['permissions']['messaging'])
            self.assertTrue(data['feature_switches']['group:whatsapp'])
            self.assertFalse(data['feature_switches']['group:email'])
            self.assertFalse(data['feature_switches']['group:camera'])
            self.assertEqual(data['permission_setup']['choices'],['apps','microphone','whatsapp'])

    def test_upgrade_keep_mode_preserves_existing_profile_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            profile=Path(folder);store=Store(profile);store.data['owner_name']='Fixture';store.save()
            original=store.path.read_bytes()
            initialize(profile,consent=consent())
            self.assertEqual(store.path.read_bytes(),original)

    def test_explicit_permission_review_preserves_contacts_preferences_and_files(self):
        with tempfile.TemporaryDirectory() as folder:
            profile=Path(folder);store=Store(profile)
            store.data.update(owner_name='Fixture',contacts={'fixture':{'name':'Fixture'}},confirm_every_task=False)
            store.save();key=profile/'credential.dpapi';key.write_bytes(b'fixture encrypted data')
            initialize(profile,consent=consent(['files'],True))
            data=Store(profile).data
            self.assertEqual(data['owner_name'],'Fixture');self.assertIn('fixture',data['contacts'])
            self.assertFalse(data['confirm_every_task']);self.assertTrue(data['permissions']['files'])
            self.assertFalse(data['permissions']['messaging']);self.assertEqual(key.read_bytes(),b'fixture encrypted data')

    def test_invalid_selection_or_dependencies_do_not_overwrite_profile(self):
        with tempfile.TemporaryDirectory() as folder:
            profile=Path(folder);store=Store(profile);store.save();original=store.path.read_bytes()
            for choices in (['camera'],['whatsapp'],['unknown']):
                with self.subTest(choices=choices),self.assertRaises(ValueError):initialize(profile,consent=consent(choices,True))
                self.assertEqual(store.path.read_bytes(),original)
            with self.assertRaises(ValueError):initialize(profile,enable_wake=True,consent=consent([],True))
            self.assertEqual(store.path.read_bytes(),original)

    def test_consent_file_is_strict_and_has_no_arbitrary_settings(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'consent.json';path.write_text(json.dumps(consent(['files'])))
            self.assertEqual(read_install_permissions(path),consent(['files']))
            for value in (dict(consent(),tokens={'fake':'fake'}),consent(['files','files']),dict(consent(),version=True),dict(consent(),replace_existing='yes')):
                path.write_text(json.dumps(value))
                with self.assertRaises(ValueError):read_install_permissions(path)

    def test_denied_microphone_blocks_manual_and_live_before_opening_devices(self):
        app=App.__new__(App);app.store=NS(data={'feature_switches':{'group:microphone':False}})
        app.append=Mock();app.voice=Mock();app.refresh_credential=Mock();done=Mock()
        app.listen(on_done=done);app.start_live()
        done.assert_called_once();app.voice.listen.assert_not_called();app.refresh_credential.assert_not_called()

    def test_denied_microphone_does_not_start_wake_or_stop_capture(self):
        voice=Mock();listener=WakeListener(voice,Mock(),allowed=lambda:False)
        try:
            listener.configure(True)
            self.assertFalse(listener.enabled)
            self.assertFalse(listener.is_current(listener.generation))
            voice.wait_for_wake.assert_not_called()
        finally:listener.close()

    def test_denied_microphone_blocks_approval_and_direct_windows_capture(self):
        from max_assistant.platform_windows import Voice
        voice=Voice(Path('.'));voice.capture_allowed=lambda:False
        with patch('max_assistant.platform_windows.subprocess.Popen') as process:
            for run in (lambda:voice.listen_confirmation(),lambda:voice.listen(),lambda:voice._run('wake.ps1',{},None,mode='wake')):
                with self.assertRaises(PermissionError):run()
            process.assert_not_called()

    def test_denied_microphone_blocks_enrollment_recorder_before_device_open(self):
        from max_assistant.speech import OfflineSpeech
        speech=OfflineSpeech();speech.capture_allowed=lambda:False
        with self.assertRaises(PermissionError):speech.record('unused.wav',lambda:False,lambda _:None)


if __name__=='__main__':unittest.main()
