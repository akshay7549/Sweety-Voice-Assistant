import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from max_assistant.core import parse_command
from max_assistant.music_listening import PlaybackDucker,quiet_playback
from max_assistant.music_controls import skip_ad


class MusicControls(unittest.TestCase):
    def test_listening_default_never_touches_windows_mixer(self):
        with patch('max_assistant.music_listening.PlaybackDucker') as ducker:
            with quiet_playback():pass
        ducker.assert_not_called()

    def test_opt_in_excludes_helpers_system_sounds_and_inactive_sessions(self):
        helper=NS(ProcessId=9,State=1,Process=NS(name=lambda:'powershell.exe',parents=lambda:[NS(pid=2)]),SimpleAudioVolume=Mock())
        system=NS(ProcessId=0,State=1,SimpleAudioVolume=Mock())
        inactive=NS(ProcessId=8,State=0,SimpleAudioVolume=Mock())
        ducker=PlaybackDucker([helper,system,inactive],own_pid=2);ducker.start();ducker.close()
        for session in (helper,system,inactive):session.SimpleAudioVolume.SetMasterVolume.assert_not_called()

    def test_music_commands_do_not_close_an_application(self):
        for command in ('gana band karo', 'gaana band kar do', 'music pause karo',
                        'Hey Sweety, gana band kar do', 'गाना बंद कर दो', 'stop music'):
            action = parse_command(command)
            self.assertEqual((action.kind, action.args), ('music_playback', {'action': 'pause'}), command)
        for command in ('ad skip kar do', 'skip ad', 'एड स्किप कर दो'):
            self.assertEqual(parse_command(command).kind, 'browser_skip_ad')

    def test_duck_and_restore_except_own_voice_and_manual_changes(self):
        def session(pid, level):
            volume = Mock()
            volume.GetMasterVolume.return_value = level
            volume.SetMasterVolume.side_effect = lambda value, _:setattr(volume.GetMasterVolume, 'return_value', value)
            return NS(ProcessId=pid, SimpleAudioVolume=volume)
        music, own, manual = session(1, .7), session(2, 1.), session(3, .6)
        ducker = PlaybackDucker([music, own, manual], own_pid=2)
        ducker.start()
        self.assertEqual(music.SimpleAudioVolume.GetMasterVolume(), .08)
        own.SimpleAudioVolume.SetMasterVolume.assert_not_called()
        manual.SimpleAudioVolume.GetMasterVolume.return_value = .3
        ducker.close()
        self.assertEqual(music.SimpleAudioVolume.GetMasterVolume(), .7)
        self.assertEqual(manual.SimpleAudioVolume.GetMasterVolume(), .3)
        ducker.close()
        self.assertEqual(music.SimpleAudioVolume.SetMasterVolume.call_count, 2)

    def test_skip_ad_clicks_once_and_never_next_track(self):
        page = Mock()
        button = Mock()
        page.get_by_role.return_value.count.return_value = 1
        page.get_by_role.return_value.nth.return_value = button
        result = skip_ad(page)
        self.assertTrue(result['verified'])
        button.click.assert_called_once()
        page.locator.assert_not_called()

    def test_unskippable_or_ambiguous_ad_does_not_click(self):
        for count in (0, 2):
            page = Mock()
            page.get_by_role.return_value.count.return_value = count
            page.locator.return_value.count.return_value = 0
            with self.assertRaises(ValueError):
                skip_ad(page)
            page.get_by_role.return_value.nth.return_value.click.assert_not_called()


if __name__ == '__main__':
    unittest.main()
