import json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch,Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from max_assistant.first_run import initialize


class FirstRun(unittest.TestCase):
    def test_fresh_profile_uses_current_user_paths_and_no_personal_data(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);profile=root/'profile';docs=root/'Documents'
            with patch('max_assistant.folder_navigation.known_folders',return_value={'Documents':docs}):
                result=initialize(profile,enable_wake=True)
            data=json.loads((profile/'settings.json').read_text(encoding='utf-8'))
            self.assertTrue(result['created']);self.assertTrue(data['wake_word'])
            self.assertFalse(data['live_on_wake'])
            self.assertEqual(data['file_root'],str(docs/'SweetyWorkspace'))
            for key in ('apps','contacts','tokens'):self.assertEqual(data[key],{})
            self.assertEqual(data['work_routine'],[])
            self.assertFalse((profile/'gemini.dpapi').exists())

    def test_existing_profile_is_byte_for_byte_preserved(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);file=root/'settings.json';original=b'{"owner_name":"Test","wake_word":false}'
            file.write_bytes(original)
            with patch('max_assistant.folder_navigation.known_folders') as known:
                result=initialize(root,enable_wake=True)
            self.assertFalse(result['created']);self.assertEqual(file.read_bytes(),original);known.assert_not_called()

    def test_no_wake_task_leaves_microphone_disabled(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            with patch('max_assistant.folder_navigation.known_folders',return_value={'Documents':root/'Docs'}):
                initialize(root/'profile')
            self.assertFalse(json.loads((root/'profile/settings.json').read_text())['wake_word'])

    def test_installer_cli_initializes_isolated_profile_without_ui_or_instance_guard(self):
        from max_assistant.app import main
        with tempfile.TemporaryDirectory() as temp:
            profile=Path(temp)/'profile'
            with patch('sys.argv',['Sweety','--initialize-profile','--profile-dir',str(profile)]), \
                 patch('max_assistant.app.tk.Tk') as gui,patch('max_assistant.app.InstanceGuard') as guard:
                main()
            gui.assert_not_called();guard.assert_not_called()
            data=json.loads((profile/'settings.json').read_text())
            self.assertEqual(data['file_root'],str(profile/'Workspace'))
            self.assertFalse(data['wake_word'])

    def test_cli_health_check_passes_isolated_profile(self):
        from max_assistant.app import main
        with tempfile.TemporaryDirectory() as temp:
            profile=Path(temp)
            with patch('sys.argv',['Sweety','--self-check','--profile-dir',str(profile),'--diagnostics-file',str(profile/'health.json')]), \
                 patch('max_assistant.diagnostics.check',return_value=True) as check:
                with self.assertRaises(SystemExit) as exited:main()
            self.assertEqual(exited.exception.code,0)
            check.assert_called_once_with(str(profile/'health.json'),profile=profile)


if __name__=='__main__':unittest.main()
