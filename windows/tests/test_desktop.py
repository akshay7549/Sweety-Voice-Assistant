import os
import ctypes
from ctypes import wintypes
from pathlib import Path
import sys
import threading
import unittest
import uuid
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from max_assistant.app import App
from max_assistant.desktop import InstanceGuard, NativeTray, SESSION_RETRY_TIMER


@unittest.skipUnless(os.name == 'nt', 'Windows lifecycle integration')
class NativeLifecycle(unittest.TestCase):
    def test_session_registration_retries_when_sign_in_services_are_not_ready(self):
        load_dll = ctypes.WinDLL
        sessions = Mock()
        sessions.WTSRegisterSessionNotification.side_effect = [False, True]
        sessions.WTSUnRegisterSessionNotification.return_value = True
        def library(name, *args, **kwargs):
            return sessions if name == 'wtsapi32' else load_dll(name, *args, **kwargs)
        with patch('max_assistant.desktop.ctypes.WinDLL', side_effect=library):
            tray = NativeTray(Mock(), class_name='Sweety.Registration.Test.' + uuid.uuid4().hex, add_icon=False)
            try:
                self.assertIsNone(tray.error)
                self.assertFalse(tray.session_notifications)
                user = load_dll('user32', use_last_error=True)
                user.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
                user.SendMessageW.restype = ctypes.c_ssize_t
                user.SendMessageW(tray.hwnd, 0x0113, SESSION_RETRY_TIMER, 0)
                self.assertTrue(tray.session_notifications)
                user.SendMessageW(tray.hwnd, 0x0113, SESSION_RETRY_TIMER, 0)
                self.assertEqual(sessions.WTSRegisterSessionNotification.call_count, 2)
            finally:
                tray.close()
        sessions.WTSUnRegisterSessionNotification.assert_called_once()

    def test_hidden_window_routes_unlock_and_resume_notifications(self):
        seen = threading.Event()
        events = []
        def received(event):
            events.append(event)
            seen.set()
        tray = NativeTray(received, class_name='Sweety.Resume.Test.' + uuid.uuid4().hex, add_icon=False)
        try:
            self.assertIsNone(tray.error)
            self.assertTrue(tray.session_notifications)
            user = ctypes.WinDLL('user32', use_last_error=True)
            user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            for message, value, expected in ((0x02B1, 8, 'unlock'), (0x0218, 18, 'audio_resume'), (0x0218, 7, 'audio_resume')):
                seen.clear()
                self.assertTrue(user.PostMessageW(tray.hwnd, message, value, 0))
                self.assertTrue(seen.wait(2))
                self.assertEqual(events[-1], expected)
        finally:
            tray.close()
        self.assertFalse(tray.session_notifications)

    def test_single_instance_mutex_releases_after_owner_exits(self):
        name = 'Local\\MaxAssistant.Test.' + uuid.uuid4().hex
        first = InstanceGuard(name)
        second = InstanceGuard(name)
        try:
            self.assertFalse(first.already_running)
            self.assertTrue(second.already_running)
        finally:
            second.close(); first.close()
        third = InstanceGuard(name)
        try:
            self.assertFalse(third.already_running)
        finally:
            third.close()

    def test_hidden_tray_window_routes_show_ipc_and_shuts_down(self):
        seen = threading.Event()
        class_name = 'MaxAssistant.Test.' + uuid.uuid4().hex
        tray = NativeTray(lambda event: seen.set() if event == 'show' else None,
                          class_name=class_name, add_icon=False)
        guard = InstanceGuard('Local\\MaxAssistant.Test.' + uuid.uuid4().hex)
        try:
            self.assertIsNone(tray.error)
            self.assertTrue(tray.available)
            self.assertTrue(guard.signal_show(class_name, timeout=1))
            self.assertTrue(seen.wait(2))
        finally:
            tray.close(); guard.close()
        self.assertFalse(tray.thread.is_alive())
        self.assertIsNone(tray.hwnd)


class CloseBehavior(unittest.TestCase):
    def make_app(self):
        app = App.__new__(App)
        app.desktop_integration = True
        app.background_var = Mock()
        app.background_var.get.return_value = True
        app.root = Mock()
        app.panel = Mock()
        app.tray = Mock(available=True)
        app.close = Mock()
        return app

    def audio_app(self):
        app = self.make_app()
        app.closed = False
        app.audio_resume_job = None
        app.actions = Mock(stop_event=threading.Event())
        app.voice = Mock()
        app.wake = Mock()
        app.wake_var = Mock()
        app.wake_var.get.return_value = True
        app.wake_status = Mock()
        app.status = Mock()
        app.live = None
        app.store = Mock(data={'recognition_language': 'en-US'})
        return app

    def test_unlock_and_power_notifications_coalesce_and_refresh_wake(self):
        app = self.audio_app()
        app.root.after.side_effect = ['first', 'second']
        app.tray_event('audio_resume')
        app.tray_event('unlock')
        app.root.after_cancel.assert_called_once_with('first')
        app.refresh_audio_after_unlock()
        app.voice.cancel.assert_called_once()
        app.wake.configure.assert_called_once_with(True, 'en-US')
        self.assertIsNone(app.audio_resume_job)

    def test_unlock_refreshes_wake_only_while_tasks_stay_paused(self):
        app = self.audio_app()
        app.actions.stop_event.set()
        app.refresh_audio_after_unlock()
        app.voice.cancel.assert_called_once()
        app.wake.configure.assert_called_once_with(True, 'en-US')
        self.assertTrue(app.actions.stop_event.is_set())

    def test_paused_wake_resumes_and_starts_live_without_rearming_the_ticket(self):
        app = self.audio_app()
        app.store.data['live_on_wake'] = True
        app.actions.stop_event.set()
        app.wake.is_current.return_value = True
        app.update_alert_listener = Mock()
        app.start_live = Mock()
        done = threading.Event()
        app.wake_event('wake', 7, done)
        self.assertFalse(app.actions.stop_event.is_set())
        self.assertTrue(done.is_set())
        app.start_live.assert_called_once()
        app.wake.configure.assert_not_called()

    def test_stale_wake_does_not_resume_paused_tasks(self):
        app = self.audio_app()
        app.actions.stop_event.set()
        app.wake.is_current.return_value = False
        app.start_live = Mock()
        done = threading.Event()
        app.wake_event('wake', 2, done)
        self.assertTrue(app.actions.stop_event.is_set())
        self.assertTrue(done.is_set())
        app.start_live.assert_not_called()

    def test_unlock_refreshes_active_live_audio_without_starting_a_second_listener(self):
        app = self.audio_app()
        app.live = Mock(running=True)
        app.refresh_audio_after_unlock()
        app.live.refresh_audio.assert_called_once()
        app.voice.cancel.assert_not_called()
        app.wake.configure.assert_not_called()

    def test_close_hides_without_stopping_background_worker(self):
        app = self.make_app()
        app.request_close()
        app.root.withdraw.assert_called_once()
        app.close.assert_not_called()

    def test_no_tray_keeps_a_recoverable_taskbar_window(self):
        app = self.make_app()
        app.tray.available = False
        app.request_close()
        app.root.iconify.assert_called_once()
        app.root.withdraw.assert_not_called()
        app.close.assert_not_called()

    def test_explicit_opt_out_exits_instead_of_hiding(self):
        app = self.make_app()
        app.background_var.get.return_value = False
        app.request_close()
        app.close.assert_called_once()
        app.root.withdraw.assert_not_called()


if __name__ == '__main__': unittest.main(verbosity=2)
