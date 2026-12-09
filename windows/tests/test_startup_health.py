import json,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from max_assistant.startup import manage_startup,startup_enabled
from max_assistant.voice_health import VoiceHealth
from max_assistant.desktop import set_startup


class StartupHealth(unittest.TestCase):
    def test_startup_uses_json_arguments_and_logon_task_helper(self):
        completed=Mock(returncode=0,stdout='{"enabled":true,"engine":"logon task"}')
        with patch('max_assistant.startup.subprocess.run',return_value=completed) as run:
            result=set_startup(True,Path('C:/Apps/Sweety/Sweety-Assistant.exe'),'--background')
        self.assertTrue(result['enabled'])
        args,kwargs=run.call_args
        self.assertEqual(args[0][-2],'-File')
        self.assertTrue(args[0][-1].endswith('startup.ps1'))
        payload=json.loads(kwargs['input'])
        self.assertEqual(payload['mode'],'enable');self.assertEqual(payload['arguments'],'--background')
        self.assertEqual(kwargs['creationflags'],0x08000000)

    def test_startup_check_is_bounded_and_does_not_modify_configuration(self):
        with patch('max_assistant.startup.subprocess.run',return_value=Mock(returncode=0,stdout='{"enabled":true}')) as run:
            self.assertTrue(startup_enabled())
        self.assertEqual(run.call_args.kwargs['timeout'],4)
        self.assertEqual(json.loads(run.call_args.kwargs['input'])['mode'],'status')

    def test_unavailable_task_service_does_not_crash_background_boot(self):
        with patch('max_assistant.startup.manage_startup',side_effect=subprocess.TimeoutExpired('test',4)),patch('max_assistant.desktop.startup_shortcut',return_value=Mock(exists=lambda:True)):
            self.assertTrue(startup_enabled())

    def test_voice_health_does_not_store_speech_or_secrets(self):
        with tempfile.TemporaryDirectory() as folder:
            health=VoiceHealth(Path(folder))
            health.record(phase='ready',raw_rms=34,sent_rms=25,text='private speech',api_key='private credential')
            result=json.loads(health.path.read_text())
            self.assertEqual(result['phase'],'ready')
            self.assertNotIn('text',result);self.assertNotIn('api_key',result)
            self.assertNotIn('private',health.path.read_text())
