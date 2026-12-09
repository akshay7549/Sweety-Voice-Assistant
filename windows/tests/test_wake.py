import json
from pathlib import Path
import subprocess
import sys
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from max_assistant.platform_windows import Voice, WakePaused, NoSpeechDetected
from max_assistant.wake import WakeListener


class WakeControl(unittest.TestCase):
    def test_reconfiguration_resets_a_long_audio_retry_delay(self):
        failed = threading.Event()
        ready = threading.Event()
        release = threading.Event()
        class FakeVoice:
            calls = 0
            def enable_wake(self, enabled):
                if enabled:
                    release.clear()
                else:
                    release.set()
            def wait_for_wake(self, language, on_ready):
                self.calls += 1
                if self.calls == 1:
                    raise OSError('Resume endpoint unavailable')
                on_ready()
                ready.set()
                release.wait(2)
                return False
        def callback(event, *_):
            if event == 'retry':
                failed.set()
        listener = WakeListener(FakeVoice(), callback, retry_delay=30)
        try:
            listener.configure(True)
            self.assertTrue(failed.wait(2))
            listener.configure(True)
            self.assertTrue(ready.wait(2), 'Unlock must reset the old 30-second backoff')
        finally:
            listener.close()

    def test_temporary_startup_mic_failure_recovers_without_manual_toggle(self):
        ready=threading.Event();release=threading.Event()
        class FakeVoice:
            calls=0
            def enable_wake(self,enabled):
                if not enabled:release.set()
            def wait_for_wake(self,language,on_ready):
                self.calls+=1
                if self.calls==1:raise OSError('Temporary audio endpoint unavailable')
                on_ready();ready.set();release.wait(1);return False
        voice=FakeVoice();events=[];listener=WakeListener(voice,lambda *e:events.append(e),retry_delay=.02)
        try:
            listener.configure(True);release.clear()
            self.assertTrue(ready.wait(2));self.assertTrue(listener.enabled)
            self.assertTrue(any(e[0]=='retry' for e in events));self.assertGreaterEqual(voice.calls,2)
        finally:listener.close()

    def test_stop_during_retry_does_not_rearm_microphone(self):
        stopped=threading.Event()
        class FakeVoice:
            calls=0
            def enable_wake(self,enabled):pass
            def wait_for_wake(self,language,on_ready):self.calls+=1;raise OSError('Unavailable')
        voice=FakeVoice()
        def callback(event,ticket,data):
            if event=='retry':listener.configure(False);stopped.set()
        listener=WakeListener(voice,callback,retry_delay=.02)
        try:
            listener.configure(True);self.assertTrue(stopped.wait(2));self.assertFalse(listener.enabled)
        finally:listener.close()
        self.assertEqual(voice.calls,1)

    def test_empty_capture_is_an_expected_result_without_powershell_trace(self):
        voice = Voice(Path('.'))
        with patch.object(voice, '_run', return_value='{"status":"no_speech"}'):
            with self.assertRaises(NoSpeechDetected) as failure:
                voice.listen('en-US')
            self.assertNotIn('At C:', str(failure.exception))
        with patch.object(voice, '_run', return_value='{"status":"recognized","text":"Open Notepad"}'):
            self.assertEqual(voice.listen('en-US'), 'Open Notepad')
        for output in ('not JSON', '[]', '{"status":"recognized","text":""}'):
            with self.subTest(output=output), patch.object(voice, '_run', return_value=output):
                with self.assertRaises(RuntimeError):
                    voice.listen('en-US')

    def test_pause_prevents_new_wake_process_and_nests(self):
        voice = Voice(Path('.'))
        voice.enable_wake(True)
        with patch('subprocess.Popen') as launch:
            with voice.pause_wake():
                with voice.pause_wake(), self.assertRaises(WakePaused):
                    voice.wait_for_wake()
                self.assertEqual(voice.wake_suspensions, 1)
            self.assertEqual(voice.wake_suspensions, 0)
            launch.assert_not_called()

    def test_foreground_pause_terminates_only_the_wake_process(self):
        voice = Voice(Path('.'))
        fake = unittest.mock.Mock()
        fake.poll.return_value = None
        voice.process, voice.mode = fake, 'wake'
        with voice.pause_wake(): pass
        fake.terminate.assert_called_once()
        fake.reset_mock()
        voice.mode = 'foreground'
        voice.enable_wake(False)
        fake.terminate.assert_not_called()

    def test_worker_delivers_one_command_and_discards_disabled_callback(self):
        class FakeVoice:
            def __init__(self):
                self.entered = threading.Event()
                self.release = threading.Event()
                self.calls = 0
            def enable_wake(self, enabled): pass
            def wait_for_wake(self, language, on_ready):
                self.calls += 1
                self.entered.set()
                on_ready()
                self.release.wait(3)
                return True
        voice = FakeVoice()
        events, heard = [], threading.Event()
        def callback(event, ticket, data):
            events.append((event, ticket, data))
            if event == 'wake': heard.set()
        listener = WakeListener(voice, callback)
        try:
            listener.configure(True, 'en-US')
            self.assertTrue(voice.entered.wait(2))
            voice.release.set()
            self.assertTrue(heard.wait(2))
            # Worker is waiting for the action-completion event, not listening again.
            self.assertEqual(voice.calls, 1)
            ticket = events[-1][1]
            listener.configure(False)
            self.assertFalse(listener.is_current(ticket))
        finally:
            listener.close()

    def test_disabled_during_detection_cannot_launch_command(self):
        entered, release = threading.Event(), threading.Event()
        class FakeVoice:
            def enable_wake(self, enabled): pass
            def wait_for_wake(self, language, on_ready):
                entered.set(); release.wait(3); return True
        events = []
        listener = WakeListener(FakeVoice(), lambda *args: events.append(args))
        try:
            listener.configure(True)
            self.assertTrue(entered.wait(2))
            listener.configure(False)
            release.set()
        finally:
            listener.close()
        self.assertFalse(any(event[0] == 'wake' for event in events))


if __name__ == '__main__': unittest.main(verbosity=2)
