from array import array
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from max_assistant.speech import Utterance, OfflineSpeech, transcript_text, NoSpeechDetected
from max_assistant.platform_windows import Voice
from max_assistant.core import parse_command
from max_assistant.core import is_wake_phrase

def block(value):
    return array('h', [value, -value] * 800).tobytes()

class LocalSpeech(unittest.TestCase):
    def test_loud_audio_rejected_by_speech_classifier_does_not_start_command(self):
        gate=Utterance(speech_filter=lambda pcm:bytes(len(pcm)))
        for _ in range(40):self.assertFalse(gate.feed(block(5000)))
        self.assertFalse(gate.active)
    def test_quiet_detected_speech_is_not_rejected_by_old_loudness_threshold(self):
        gate=Utterance(speech_filter=lambda pcm:pcm)
        for _ in range(4):gate.feed(block(30))
        self.assertTrue(gate.active)
    def test_corrupted_noise_and_prompt_echo_never_become_commands(self):
        for text in ('WhatsApp, Chrome, YouTube, Chrome, YouTube. ' + '?'*500,
                     'Notepad, WhatsApp, Chrome, YouTube.', 'hello '*30, '[Music]'):
            with self.subTest(text=text[:45]), self.assertRaises(NoSpeechDetected):
                transcript_text({'transcription':[{'text':text}]})
        for text in ('Open WhatsApp.', 'अक्षय को hello भेज दो।', 'WhatsApp', 'type Hello WORLD!'):
            self.assertEqual(transcript_text({'transcription':[{'text':text}]}), text)

    def test_idle_silence_and_single_noise_pulse_do_not_start_a_command(self):
        gate = Utterance(speech_filter=lambda pcm: pcm)
        for sample in [block(0)] * 30 + [block(2000)] + [block(0)] * 30:
            self.assertFalse(gate.feed(sample))
        self.assertFalse(gate.active)

    def test_speech_keeps_preroll_then_finishes_after_silence(self):
        gate = Utterance(speech_filter=lambda pcm: pcm)
        for sample in [block(0)] * 8 + [block(700)] * 8:
            self.assertFalse(gate.feed(sample))
        self.assertTrue(gate.active)
        for _ in range(13):
            self.assertFalse(gate.feed(block(0)))
        self.assertTrue(gate.feed(block(0)))
        self.assertLessEqual(len(gate.frames), 150)

    def test_stop_cancels_offline_capture_and_releases_microphone_scope(self):
        voice = Voice(Path('.'))
        voice.backend = 'whisper'
        def listen(cancelled, register, progress, **kwargs):
            voice.cancel()
            self.assertTrue(cancelled())
            raise RuntimeError('Voice cancelled')
        with patch.object(voice.offline, 'listen', side_effect=listen):
            with self.assertRaisesRegex(RuntimeError, 'cancelled'):
                voice.listen()
        self.assertEqual(voice.wake_suspensions, 0)
        self.assertIsNone(voice.mode)

    def test_hindi_transcripts_and_dictation_punctuation_keep_payloads(self):
        for command, app in [('व्हाट्सएप खोल दो।', 'whatsapp'), ('ओपन नोटपैड।', 'notepad'),
                             ('Open WhatsApp.', 'whatsapp'), ('OpenNotepad.', 'notepad'),
                             ('WhatsApp open kar do!', 'whatsapp')]:
            with self.subTest(command=command):
                self.assertEqual(parse_command(command).args['app'], app)
        self.assertEqual(parse_command('time.').kind, 'time')
        self.assertEqual(parse_command('type Hello WORLD!').args['text'], 'Hello WORLD!')
        self.assertTrue(is_wake_phrase('हे मैक्स।'))
        self.assertEqual(parse_command('हे मैक्स, व्हाट्सएप खोलो।').args['app'], 'whatsapp')
        action = parse_command('अक्षय को हैलो भेज दो।')
        self.assertEqual(action.kind, 'whatsapp_message')
        self.assertEqual(action.args, {'contact': 'अक्षय', 'text': 'हैलो'})

if __name__ == '__main__': unittest.main()
