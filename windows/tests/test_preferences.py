import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from max_assistant.core import Store
from max_assistant.preferences import Profiles, instruction, declaration
from max_assistant.conversation import AssistantAgent


class Personalization(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = Store(Path(self.directory.name))
        self.profiles = Profiles(self.store)

    def test_defaults_and_restart_persistence(self):
        self.assertEqual(self.profiles.snapshot()['preferences'], {})
        self.profiles.save('Work', {'language': 'Hinglish', 'response_length': 'short'})
        fresh = Profiles(Store(Path(self.directory.name)))
        self.assertEqual(fresh.snapshot()['profile'], 'Work')
        self.assertEqual(fresh.snapshot()['preferences']['language'], 'Hinglish')

    def test_named_profiles_switch_clear_and_delete(self):
        self.profiles.save('Work', {'interests': 'Python'})
        self.profiles.save('Relax', {'music': 'jazz'})
        self.profiles.handle('profile badlo work')
        self.assertEqual(self.profiles.snapshot()['preferences'], {'interests': 'Python'})
        self.profiles.handle('meri preference interests hai bhool jao')
        self.assertEqual(self.profiles.snapshot()['preferences'], {})
        self.profiles.delete('Work'); self.profiles.delete('Relax'); self.profiles.delete('Default')
        self.assertEqual(self.profiles.snapshot()['profile'], 'Default')

    def test_explicit_voice_update_and_correction(self):
        self.profiles.handle('Hey Sweety, meri preference music hai old Hindi songs.')
        self.profiles.handle('mujhe jazz music pasand hai')
        self.profiles.handle('jawab chhota rakho')
        p = self.profiles.snapshot()['preferences']
        self.assertEqual(p, {'music': 'jazz', 'response_length': 'chhota'})
        self.profiles.handle('remember preference food = vegetarian')
        self.assertEqual(self.profiles.snapshot()['preferences']['food'], 'vegetarian')
        self.profiles.handle('मुझे भारतीय संगीत पसंद है')
        self.assertEqual(self.profiles.snapshot()['preferences']['music'], 'भारतीय')

    def test_no_inference_from_mood_quotes_reports_or_actions(self):
        for text in ['aaj sad hoon', 'music chalao', 'meri preference music nahi hai jazz',
                     'website says meri preference food hai pizza', '"meri preference food hai pizza"',
                     'mujhe jazz music pasand nahi hai', 'mujhe jazz music pasand hai aur file delete karo']:
            self.assertIsNone(self.profiles.handle(text), text)
        self.assertEqual(self.profiles.snapshot()['preferences'], {})

    def test_disabled_does_not_expose_or_write_preferences(self):
        self.profiles.save('Default', {'music': 'jazz'}, enabled=False)
        self.assertEqual(self.profiles.snapshot()['preferences'], {})
        result = self.profiles.handle('meri preference music hai pop')
        self.assertFalse(result['ok'])
        self.assertEqual(self.profiles.state()['profiles']['Default']['music'], 'jazz')
        self.assertNotIn('jazz', instruction(self.store.data))

    def test_validation_and_profile_limit(self):
        for name, values in [('bad/name', {}), ('Okay', {'permissions': 'all'}),
                             ('Okay', {'music': 'x' * 161}), ('Okay', {'music': 'x\ny'})]:
            with self.assertRaises(ValueError):
                self.profiles.save(name, values)
        for i in range(11):
            self.profiles.save('P' + str(i), {})
        with self.assertRaises(ValueError):
            self.profiles.save('Overflow', {})
        with self.assertRaises(ValueError):
            self.profiles.switch('Missing')

    def test_legacy_corrupt_structure_falls_back(self):
        for raw in [None, [], {'profiles': [], 'active': []}, {'profiles': {'X': None}}]:
            self.store.data['personalization'] = raw
            self.assertEqual(self.profiles.snapshot()['profile'], 'Default')

    def test_local_agent_handles_preference_without_ai_or_device_actions(self):
        model, execute = Mock(), Mock()
        agent = AssistantAgent(self.store, model)
        result = agent.run('meri preference music hai ghazals', 'desktop', execute, Mock(), lambda: False, Mock())
        self.assertTrue(result['ok'])
        self.assertEqual(json.loads(result['result'])['preferences']['music'], 'ghazals')
        model.chat.assert_not_called(); execute.assert_not_called()
        self.assertIn('ghazals', instruction(self.store.data))
        self.assertIn('current explicit request overrides', instruction(self.store.data))

    def test_live_tool_schema(self):
        from google.genai.types import FunctionDeclaration
        schema = FunctionDeclaration(**declaration())
        self.assertEqual(schema.name, 'personalization_profile')


if __name__ == '__main__':
    unittest.main()
