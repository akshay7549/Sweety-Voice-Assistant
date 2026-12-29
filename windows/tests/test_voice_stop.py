import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from max_assistant.core import is_stop_phrase, parse_command
from max_assistant.voice_stop import StopVoice
from max_assistant.app import App


class VoiceStop(unittest.TestCase):
    def test_whole_stop_phrases_and_spelling_variants(self):
        for text in ('ruk jao', 'ruk jaoo', 'ruk jaao', 'Sweety stop',
                     'Hey Sweety, stop!', 'स्वीटी रुक जाओ', 'स्वीटी स्टॉप', 'रुको'):
            self.assertTrue(is_stop_phrase(text), text)
            self.assertEqual(parse_command(text).kind, 'stop', text)
        for text in ('stop music', 'gana band karo', 'Sweety stop music',
                     'please do not stop', 'ruk jao mat kehna', 'Hey Sweety'):
            self.assertFalse(is_stop_phrase(text), text)

    def test_stop_grammar_is_separate_from_wake_and_local(self):
        voice = StopVoice(Path('scripts'))
        voice._run = Mock(return_value='READY\nWAKE\n')
        ready = Mock()
        self.assertTrue(voice.wait_for_wake('en-US', ready, 'test.wav'))
        voice._run.assert_called_once_with('wake.ps1', {'language':'en-US','stop_only':True,'audio_file':'test.wav'}, None, mode='wake', on_ready=ready)

    def test_native_stop_ignores_stale_callback_and_releases_waiter(self):
        for current in (False, True):
            app = NS(closed=False, voice_stop=Mock(), stop=Mock())
            app.voice_stop.is_current.return_value = current
            done = threading.Event()
            App.voice_stop_event(app, 'wake', 7, done)
            self.assertTrue(done.is_set())
            self.assertEqual(app.stop.call_count, int(current))

    def test_wake_after_pause_resumes_before_starting_live(self):
        stop = threading.Event(); stop.set()
        order = []
        app = NS(closed=False, actions=NS(stop_event=stop), wake=Mock(),
                 store=NS(data={'live_on_wake':True}), show_panel=Mock())
        app.wake.is_current.return_value = True
        app.resume = lambda **_: (order.append('resume'), stop.clear())
        app.start_live = lambda **_:order.append('live')
        done = threading.Event()
        App.wake_event(app, 'wake', 1, done)
        self.assertEqual(order, ['resume','live'])
        self.assertFalse(stop.is_set())
        self.assertTrue(done.is_set())
