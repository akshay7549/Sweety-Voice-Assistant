from array import array
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from max_assistant.empathy import VoiceProsody, assess_expression, combine_voice_report, cue_text, voice_instruction, voice_mood_declaration


class EmpathyCues(unittest.TestCase):
    def test_native_voice_estimate_requires_an_audible_cue_and_respects_explicit_words(self):
        voice = {'voiced_seconds': 2, 'pace_wpm': 160, 'energy_variation': .4}
        report = {'feeling': 'stressed', 'cue': 'tense_emphasis'}
        signal = combine_voice_report('Aaj sab kaam ek saath aa gaye', report, voice)
        self.assertEqual(signal['basis'], 'voice_estimate')
        self.assertIn('AI ka awaaz se andaaza', cue_text(signal))
        self.assertEqual(combine_voice_report('Main khush hu', report, voice)['feeling'], 'happy')
        self.assertEqual(combine_voice_report('Main stressed nahi hu', report, voice)['feeling'], 'unclear')
        self.assertEqual(combine_voice_report('', report, {'voiced_seconds': 0})['feeling'], 'unclear')
        self.assertEqual(combine_voice_report('', {'feeling': 'happy', 'cue': 'upbeat_delivery'}, voice)['basis'], 'voice_estimate')
        self.assertEqual(combine_voice_report('Hello', {'feeling': 'diagnosis', 'cue': 'tense_emphasis'}, voice)['feeling'], 'unclear')
        self.assertEqual(combine_voice_report('Hello', {'feeling': [], 'cue': 'tense_emphasis'}, voice)['feeling'], 'unclear')

    def test_voice_report_schema_is_accepted_by_the_installed_sdk(self):
        from google.genai import types
        declaration = types.FunctionDeclaration.model_validate(voice_mood_declaration())
        self.assertEqual(declaration.name, 'report_voice_feeling')

    def test_expressed_feelings_in_hinglish_hindi_and_english(self):
        cases = {
            'Aaj thoda tension hai, kal mera interview hai': 'stressed',
            'आज थोड़ा तनाव है': 'stressed',
            'Main bahut udaas hu': 'sad',
            'मैं बहुत खुश हूँ': 'happy',
            "I'm really excited": 'happy',
            'I am frustrated with this problem': 'frustrated',
            'Main thaka hua hu': 'tired',
            'I am stressed because my friend is ill, what should I do?': 'stressed',
            'Main stressed hu, agar tum ek tip de sako': 'stressed',
            'Tension hai, kya karu?': 'stressed',
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                signal = assess_expression(text)
                self.assertEqual(signal['feeling'], expected)
                self.assertEqual(signal['basis'], 'expressed')

    def test_negated_reported_quoted_hypothetical_and_uncertain_statements(self):
        for text in ('Main khush nahi hu', 'I am not stressed', 'Tension hai kya',
                     'He said I am sad', 'Mera dost bola main udaas hu',
                     'Agar main sad hu to kya karu', 'I am sad?',
                     '"I am sad" is a sentence', "'I am sad.' ka matlab batao", 'Ab stress nahi hai'):
            with self.subTest(text=text):
                self.assertEqual(assess_expression(text)['feeling'], 'unclear')

    def test_latest_explicit_feeling_wins(self):
        signal = assess_expression('I am sad. I am happy now.')
        self.assertEqual(signal['feeling'], 'happy')

    def test_loudness_pace_and_silence_do_not_create_emotion_labels(self):
        voice = {'voiced_seconds': 4, 'pace_wpm': 300, 'energy_variation': .9}
        for text in ('', 'Open Calculator', 'Tell me a story'):
            with self.subTest(text=text):
                signal = assess_expression(text, voice)
                self.assertEqual(signal['feeling'], 'unclear')
                self.assertIn('Mood unclear', cue_text(signal))

    def test_voice_metrics_exclude_idle_time_and_include_internal_pauses(self):
        tracker = VoiceProsody()
        voiced = array('h', [1000] * 1600).tobytes()
        quiet = bytes(3200)
        for pcm, count in ((quiet, 40), (voiced, 10), (quiet, 10), (voiced, 10), (quiet, 40)):
            for _ in range(count):
                tracker.feed(pcm)
        result = tracker.summary('one two three four five six')
        self.assertEqual(result['voiced_seconds'], 2)
        self.assertEqual(result['pace_wpm'], 120)
        self.assertEqual(result['energy_variation'], 0)
        tracker.reset()
        self.assertEqual(tracker.summary('')['voiced_seconds'], 0)

    def test_long_capture_is_bounded_and_does_not_report_false_whole_turn_pace(self):
        tracker = VoiceProsody()
        pcm = array('h', [1000] * 1600).tobytes()
        for _ in range(400):
            tracker.feed(pcm)
        self.assertEqual(len(tracker.frames), 300)
        self.assertIsNone(tracker.summary('word ' * 400)['pace_wpm'])

    def test_uncertain_output_and_instructions_preserve_user_control(self):
        text = cue_text(assess_expression('Main stressed hu'))
        self.assertIn('aapke shabdon', text)
        self.assertIn('Silence alone is neither a mood signal nor a request', voice_instruction())
        self.assertIn('Never initiate an action', voice_instruction())
        self.assertIn('Do not label', voice_instruction(False))


if __name__ == '__main__':
    unittest.main()
