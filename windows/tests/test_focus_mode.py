import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch, call

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from max_assistant.core import Store
from max_assistant.platform_windows import WindowsActions


class FocusMode(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.actions = WindowsActions(Store(Path(self.directory.name)))
        self.identity = {'hwnd': 42, 'pid': 900, 'created': 1.5}
        self.actions.input_target = 42
        self.actions.input_identity = self.identity.copy()
        self.user = Mock()
        self.user.IsWindow.return_value = True
        self.user.GetForegroundWindow.return_value = 99

    def test_focus_recovery_targets_only_verified_original_window(self):
        with patch('ctypes.WinDLL', return_value=self.user), \
             patch('max_assistant.perception.window_identity', return_value=self.identity), \
             patch('max_assistant.perception.restore_input_focus') as restore:
            self.actions.verify_input_target()
        restore.assert_called_once_with(self.identity, self.actions.stop_event)

    def test_stopped_changed_unknown_or_disabled_target_never_refocuses(self):
        for case in ('paused', 'reused_handle', 'unknown', 'disabled'):
            self.actions.stop_event.clear()
            self.actions.input_identity = self.identity.copy()
            self.actions.store.data['app_focus_mode'] = case != 'disabled'
            current = dict(self.identity)
            if case == 'paused': self.actions.stop_event.set()
            if case == 'reused_handle': current['created'] = 2.5
            if case == 'unknown': self.actions.input_identity = None
            with self.subTest(case=case), patch('ctypes.WinDLL', return_value=self.user), \
                 patch('max_assistant.perception.window_identity', return_value=current), \
                 patch('max_assistant.perception.restore_input_focus') as restore:
                with self.assertRaises(RuntimeError): self.actions.verify_input_target()
                restore.assert_not_called()

    def test_already_focused_window_ignores_cursor_position(self):
        self.user.GetForegroundWindow.return_value = 42
        with patch('ctypes.WinDLL', return_value=self.user), \
             patch('max_assistant.perception.window_identity', return_value=self.identity), \
             patch('max_assistant.perception.restore_input_focus') as restore:
            self.actions.verify_input_target()
        restore.assert_not_called()

    def test_input_thread_attachment_is_always_detached_even_on_error(self):
        from max_assistant.perception import activate_window
        kernel = Mock()
        kernel.GetCurrentThreadId.return_value = 1
        self.user.GetWindowThreadProcessId.side_effect = [2, 3]
        self.user.AttachThreadInput.return_value = True
        self.user.SetForegroundWindow.side_effect = [False, OSError('test failed')]
        with patch('ctypes.WinDLL', side_effect=[self.user, kernel]):
            with self.assertRaises(OSError): activate_window(42)
        self.assertEqual(self.user.AttachThreadInput.call_args_list, [
            call(1, 2, True), call(1, 3, True), call(1, 3, False), call(1, 2, False)])

    def test_no_thread_attachment_when_simple_activation_succeeds(self):
        from max_assistant.perception import activate_window
        self.user.GetForegroundWindow.return_value = 42
        with patch('ctypes.WinDLL', return_value=self.user):
            activate_window(42)
        self.user.AttachThreadInput.assert_not_called()


if __name__ == '__main__': unittest.main()
