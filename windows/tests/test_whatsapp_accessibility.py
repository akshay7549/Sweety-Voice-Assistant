import os,sys,threading,unittest
from pathlib import Path
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from max_assistant.whatsapp_accessibility import launch_environment,repair

class AccessibilityRepair(unittest.TestCase):
    def test_provider_credentials_are_not_inherited_by_whatsapp(self):
        env=launch_environment({'SystemRoot':'C:/Windows','LOCALAPPDATA':'fixture','PATH':'fixture','GEMINI_API_KEY':'fake','OPENAI_API_KEY':'fake','CODEX_TOKEN':'fake','WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS':'--unrelated'})
        self.assertEqual(env,{'SystemRoot':'C:/Windows','LOCALAPPDATA':'fixture','PATH':'fixture','WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS':'--force-renderer-accessibility'})
    def test_no_restart_without_exact_installed_owner_process(self):
        stop=threading.Event()
        with patch('max_assistant.whatsapp_accessibility.psutil.process_iter',return_value=[]),patch('max_assistant.whatsapp_accessibility.subprocess.Popen') as start:
            with self.assertRaises(RuntimeError):repair(stop)
            start.assert_not_called()
        stop.set()
        with patch('max_assistant.whatsapp_accessibility.psutil.process_iter') as processes:
            with self.assertRaises(RuntimeError):repair(stop)
            processes.assert_not_called()

    def test_lookalike_executable_outside_windowsapps_is_not_stopped(self):
        process=Mock();process.info={'name':'WhatsApp.Root.exe'}
        process.exe.return_value=str(Path.cwd()/'5319275A.WhatsAppDesktop_fixture'/'WhatsApp.Root.exe')
        process.username.return_value='fixture-owner';owner=Mock();owner.username.return_value='fixture-owner'
        with patch('max_assistant.whatsapp_accessibility.psutil.process_iter',return_value=[process]),patch('max_assistant.whatsapp_accessibility.psutil.Process',return_value=owner),patch.object(Path,'is_file',return_value=True),patch('max_assistant.whatsapp_accessibility.subprocess.Popen') as start:
            with self.assertRaises(RuntimeError):repair(threading.Event())
            process.terminate.assert_not_called();start.assert_not_called()

if __name__=='__main__':unittest.main()
