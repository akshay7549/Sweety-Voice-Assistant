"""Controlled real Chrome/Windows playback test, never use personal media."""
import json
import math
import struct
import sys
import tempfile
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'windows'))
sys.path.insert(0, str(ROOT / 'vendor'))
from max_assistant.platform_windows import powershell
from max_assistant.music_controls import skip_ad
from max_assistant.music_listening import quiet_playback
from playwright.sync_api import sync_playwright


def main():
    report = {}
    with tempfile.TemporaryDirectory(prefix='sweety-media-test-') as temporary:
        folder = Path(temporary)
        audio = folder / 'test.wav'
        with wave.open(str(audio), 'wb') as output:
            output.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
            output.writeframes(b''.join(struct.pack('<h', int(150 * math.sin(i * 2 * math.pi * 440 / 16000))) for i in range(16000 * 15)))
        page_file = folder / 'test.html'
        page_file.write_text('''<title>Sweety controlled media test</title>
<audio id="song" controls loop src="test.wav"></audio>
<button id="start" onclick="song.play();navigator.mediaSession.metadata=new MediaMetadata({title:'Sweety controlled test'});navigator.mediaSession.playbackState='playing'">Start test</button>
<button id="skip" onclick="this.remove()">Skip ad</button>
<script>navigator.mediaSession.setActionHandler('pause',()=>{song.pause();navigator.mediaSession.playbackState='paused'});
navigator.mediaSession.setActionHandler('play',()=>{song.play();navigator.mediaSession.playbackState='playing'});</script>''', encoding='utf-8')
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='chrome', headless=False)
            try:
                page = browser.new_page()
                page.goto(page_file.as_uri())
                page.get_by_role('button', name='Start test').click()
                page.wait_for_function('!song.paused')
                page.wait_for_timeout(6000)
                import comtypes
                from pycaw.pycaw import AudioUtilities
                comtypes.CoInitialize()
                try:
                    sessions = [(s.SimpleAudioVolume, s.SimpleAudioVolume.GetMasterVolume())
                                for s in AudioUtilities.GetAllSessions()
                                if s.Process and s.Process.name().lower() == 'chrome.exe']
                    if not sessions:
                        raise RuntimeError('Chrome audio session unavailable for ducking test')
                    with quiet_playback(enabled=True):
                        if not all(volume.GetMasterVolume() <= min(before, .08) + .001 for volume, before in sessions):
                            raise RuntimeError('Chrome audio was not lowered')
                        report['windows_audio_duck'] = True
                    report['windows_audio_restored'] = all(abs(volume.GetMasterVolume() - before) < .001 for volume, before in sessions)
                    if not report['windows_audio_restored']:
                        raise RuntimeError('Audio volume was not restored')
                finally:
                    comtypes.CoUninitialize()
                script = (ROOT / 'windows/scripts/music-playback.ps1').read_text(encoding='utf-8-sig')
                for action in ('pause', 'pause', 'play'):
                    result = json.loads(powershell(script, input_text=json.dumps({'action': action, 'expected_title': 'Sweety controlled test'})))
                    if not result['verified']:
                        raise RuntimeError('Windows did not verify playback: ' + str(result))
                    page.wait_for_function('song.paused' if action == 'pause' else '!song.paused')
                    report['media_' + action] = True
                report['pause_is_idempotent'] = True
                report['chrome_ad_skip'] = skip_ad(page)['verified']
                page.evaluate("document.body.insertAdjacentHTML('beforeend', '<button onclick=\"this.remove()\">Skip ad</button>')")
                native_script = (ROOT / 'windows/scripts/skip-music-ad.ps1').read_text(encoding='utf-8-sig')
                native = json.loads(powershell(native_script, timeout=20))
                report['native_chrome_ad_skip'] = native['verified']
                if not native['verified']:
                    raise RuntimeError('Native Chrome skip click not verified')
                try:
                    skip_ad(page)
                except ValueError:
                    report['no_skip_button_refused'] = True
            finally:
                browser.close()
    (ROOT / 'build/music-windows-report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
