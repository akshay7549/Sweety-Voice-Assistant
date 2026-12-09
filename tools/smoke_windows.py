"""Exercise the real desktop widget/event pipeline with harmless commands only."""
import os
import ctypes
from ctypes import wintypes
from pathlib import Path
import sys
import tempfile
import time
import tkinter as tk
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'windows'))
from max_assistant.app import App
from max_assistant.platform_windows import NoSpeechDetected

with tempfile.TemporaryDirectory() as directory:
    root = tk.Tk()
    root.withdraw()
    app = App(root, directory, desktop_integration=True, background=True)
    app.show_panel('Ordinary startup status')
    root.update()
    assert not app.panel.visible, 'Status update opened microphone before a wake'
    app.show_panel('Personal assistant wake check', wake=True)
    root.update()
    assert app.panel.window.winfo_viewable(), 'Compact assistant panel is not visible'
    area = wintypes.RECT()
    assert ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0)
    mic = app.panel.window
    assert abs((mic.winfo_x() + mic.winfo_width() / 2) - (area.left + area.right) / 2) <= 1, 'Microphone is not horizontally centered'
    assert mic.winfo_y() + mic.winfo_height() == area.bottom - 20, 'Microphone is not above the taskbar'
    app.panel.hide()
    app.show_panel('Automatic follow-up')
    root.update()
    assert not app.panel.visible, 'Follow-up reopened a hidden mic'
    app.show_panel('Wake again', wake=True)
    app.show_window()
    root.update()
    assert not app.panel.visible and root.winfo_viewable(), 'Open app/settings did not restore the main window'
    app.store.data['voice'] = False
    app.send('time')
    deadline = time.monotonic() + 6
    while time.monotonic() < deadline:
        root.update()
        if 'Abhi ' in app.chat.get('1.0', 'end'):
            break
        time.sleep(0.05)
    assert 'Abhi ' in app.chat.get('1.0', 'end'), 'UI command did not complete'
    # An attention-only utterance must start capture; a repeated wake name must
    # prompt/retry instead of entering the planner or making a cloud request.
    with patch.object(app.voice, 'listen', side_effect=['Hey Sweety', 'time']) as hearing, \
         patch.object(app, 'run_request', wraps=app.run_request) as requests:
        app.send('Hey Sweety!')
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline and app.listening:
            root.update()
            time.sleep(0.03)
        assert not app.listening, 'Wake-only capture did not finish'
        assert hearing.call_count == 2, 'Repeated wake phrase was not retried'
        requests.assert_called_once_with('time', 'desktop')
    for responses, expected in (([NoSpeechDetected('No speech'), 'time'], True),
                                ([NoSpeechDetected('No speech'), NoSpeechDetected('No speech')], False)):
        with patch.object(app.voice, 'listen', side_effect=responses) as hearing, \
             patch.object(app, 'run_request', wraps=app.run_request) as requests:
            app.listen()
            deadline = time.monotonic() + 6
            while time.monotonic() < deadline and app.listening:
                root.update()
                time.sleep(0.03)
            assert not app.listening and hearing.call_count == 2, 'Empty capture retry did not complete'
            if expected:
                requests.assert_called_once_with('time', 'desktop')
            else:
                requests.assert_not_called()
    with patch.object(app,'confirm_task',return_value=False):
        assert app.run_request('type unsafe', 'test')['ok'] is False, 'Denied request must not type'
    app.stop()
    assert app.run_request('time', 'test')['ok'] is False
    app.resume()
    assert app.run_request('time', 'test')['ok'] is True
    app.close()
print('PASS: background lifecycle, compact panel/settings restore, command display, permission denial and Stop/Resume verified.')
