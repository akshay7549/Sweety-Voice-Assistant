"""Check real Windows stop/wake recognition with generated WAVs, no user recording."""
from pathlib import Path
import json
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'windows'))
from max_assistant.platform_windows import Voice, powershell
from max_assistant.voice_stop import StopVoice

SYNTHESIZE = '''$p=[Console]::In.ReadToEnd()|ConvertFrom-Json
Add-Type -AssemblyName System.Speech
$speaker=New-Object System.Speech.Synthesis.SpeechSynthesizer
try { $speaker.SetOutputToWaveFile([string]$p.path);$speaker.Speak([string]$p.text) }
finally { $speaker.Dispose() }'''

report = []
with tempfile.TemporaryDirectory(prefix='sweety-stop-test-') as directory:
    for voice_type, phrase, expected in (
            (StopVoice, 'Sweetie stop', True),
            (StopVoice, 'Ruk jao', True),
            (StopVoice, 'Hey Sweety', False),
            (StopVoice, 'Please tell me the weather today', False),
            (Voice, 'Open calculator', False),
            (Voice, 'Bolo Sweetie', False),
            (Voice, 'Hey Max', False),
            (Voice, 'Sweetie', False),
            (Voice, 'Hey Sweety', True)):
        path = Path(directory) / 'generated.wav'
        powershell(SYNTHESIZE, input_text=json.dumps({'path':str(path),'text':phrase}))
        voice = voice_type(ROOT / 'windows/scripts')
        voice.enable_wake(True)
        try:
            ready = []
            actual = voice.wait_for_wake('en-US', lambda:ready.append(True), audio_file=path)
            if actual != expected or ready != [True]:
                raise AssertionError(f'{voice_type.__name__}: {phrase!r}: {actual}, expected {expected}')
            report.append({'listener':voice_type.__name__, 'text':phrase, 'matched':actual, 'passed':True})
            print(json.dumps(report[-1]), flush=True)
        finally:
            voice.enable_wake(False)
(ROOT / 'build/voice-stop-native-report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
