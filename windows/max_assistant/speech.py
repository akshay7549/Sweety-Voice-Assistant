"""Local multilingual command capture. Audio/transcripts exist only in a temporary job."""
from array import array
from collections import deque
from collections import Counter
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import wave


class NoSpeechDetected(RuntimeError):
    """No usable utterance; never send silence/noise to command planning."""


def runtime_path():
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).parent / 'speech'
    return Path(__file__).resolve().parents[2] / 'runtime/speech'


def rms(pcm):
    samples = array('h', pcm)
    return math.sqrt(sum(x * x for x in samples) / max(1, len(samples)))


def transcript_text(result):
    segments = result.get('transcription', [])
    text = ' '.join(s.get('text', '').strip() for s in segments).strip()
    text = re.sub(r'\[.*?\]|\(.*?\)|<\|.*?\|>', '', text).strip()
    words = [w.casefold().strip('.,!?।:;') for w in text.split()]
    word_counts = Counter(words)
    repeated = len(words) >= 12 and max(word_counts.values(), default=0) > len(words) * 0.5
    prompt_echo = len(words) >= 3 and all(w in {'notepad', 'whatsapp', 'chrome', 'youtube'} for w in words)
    if (not text or not any(c.isalnum() for c in text) or len(text) > 1500
            or text.count('?') >= 8 or '\ufffd' in text or repeated or prompt_echo):
        raise NoSpeechDetected('Awaaz clear nahi thi. Ek chhoti command dobara bolo.')
    tokens = [t for s in segments for t in s.get('tokens', [])
              if t.get('text', '').strip() and not t.get('text', '').startswith('<|')]
    if tokens and sum(t.get('p', 0) for t in tokens) / len(tokens) < 0.35:
        raise NoSpeechDetected('Recognition uncertain hai. Command dobara clear bolo.')
    return text


class Utterance:
    """Speech gate with pre-roll; loud background noise is not an utterance."""
    def __init__(self, speech_filter=None):
        if speech_filter is None:
            from .mic_noise import MicNoiseFilter
            speech_filter = MicNoiseFilter().filter
        self.speech_filter = speech_filter
        self.pre = deque(maxlen=5)
        self.frames = []
        self.active = False
        self.voiced = 0
        self.quiet = 0
        self.peak = 0

    def feed(self, block):
        level = rms(block)
        self.peak = max(self.peak, level)
        cleaned = self.speech_filter(block)
        speech = any(cleaned)
        # Keep the original samples for Whisper; filtering decides when to listen,
        # without replacing quiet consonants or distorting the recorded words.
        if not self.active:
            self.pre.append(block)
            self.voiced = self.voiced + 1 if speech else 0
            if self.voiced >= 3:
                self.active = True
                self.frames = list(self.pre)
            return False
        self.frames.append(block)
        self.quiet = 0 if speech else self.quiet + 1
        return self.quiet >= 14 or len(self.frames) >= 150


class OfflineSpeech:
    def __init__(self, directory=None):
        self.capture_allowed=lambda:True
        self.directory = Path(directory or runtime_path())
        self.model = self.directory / 'ggml-base.bin'
        self.executable = self.directory / 'Release/whisper-cli.exe'
        if not self.executable.exists():
            self.executable = self.directory / 'whisper-cli.exe'

    @property
    def available(self):
        return self.executable.is_file() and self.model.is_file()

    def record(self, output, cancelled, progress):
        if not self.capture_allowed():raise PermissionError('Microphone permission off hai. Features tab se allow karein.')
        import sounddevice as sd
        import winsound
        gate = Utterance()
        with sd.RawInputStream(samplerate=16000, channels=1, dtype='int16', blocksize=1600) as stream:
            # Signal readiness only after the device really opened. Discard queued
            # cue audio before listening so the beep cannot start an utterance.
            winsound.Beep(900, 120)
            queued = stream.read_available
            if queued:
                stream.read(queued)
            progress('Listening… ab Hindi ya English mein command bolo')
            deadline = time.monotonic() + 20
            overflows = 0
            while time.monotonic() < deadline:
                if cancelled():
                    raise RuntimeError('Voice cancelled')
                data, overflow = stream.read(1600)
                if overflow:
                    overflows += 1
                    if gate.active or overflows > 2:
                        raise RuntimeError('Microphone audio drop hui. Command dobara bolo; adhuri command nahi chalayi.')
                    gate = Utterance()
                    continue
                if gate.feed(bytes(data)):
                    break
        if not gate.active:
            raise NoSpeechDetected('Mic par bolne ki awaaz nahi mili. Mic ke paas aakar dobara bolo.')
        with wave.open(str(output), 'wb') as wav:
            wav.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
            wav.writeframes(b''.join(gate.frames))

    def transcribe(self, source, job, cancelled, register, language='auto', *, prompt=None):
        # Validate silence even for a supplied test WAV; never hallucinate commands from it.
        with wave.open(str(source), 'rb') as wav:
            if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, 16000):
                raise RuntimeError('Speech audio must be mono 16-bit 16 kHz PCM WAV.')
            pcm = wav.readframes(wav.getnframes())
        if not pcm or rms(pcm) < 25:
            raise NoSpeechDetected('Audio mein bolne ki awaaz nahi mili.')
        if cancelled():
            raise RuntimeError('Voice cancelled')
        if language not in ('auto', 'hi', 'en'):
            raise ValueError('Speech language must be auto, hi or en')
        prefix = Path(job) / 'transcript'
        args = [str(self.executable), '-m', str(self.model), '-f', str(source),
                '-l', language, '-ojf', '-of', str(prefix), '-np', '-ng', '-t', str(min(4, os.cpu_count() or 2)),
                '-bs', '1', '-bo', '1', '-nf', '-sns',
                ]
        if prompt is None:
            prompt = 'Notepad, WhatsApp, Chrome, YouTube. Spoken Hindi and English.'
        if prompt:
            args += ['--prompt', prompt]
        proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        try:
            register(proc)
            deadline = time.monotonic() + 90
            while True:
                if cancelled():
                    raise RuntimeError('Voice cancelled')
                if time.monotonic() >= deadline:
                    raise RuntimeError('Local speech model timeout. Short command bolkar retry karo.')
                try:
                    _, error = proc.communicate(timeout=0.2)
                    break
                except subprocess.TimeoutExpired:
                    pass
            if cancelled():
                raise RuntimeError('Voice cancelled')
            if proc.returncode:
                raise RuntimeError('Offline speech engine failed. Speech runtime reinstall karo. Code: ' + str(proc.returncode))
            result = json.loads(prefix.with_suffix('.json').read_text(encoding='utf-8'))
            return transcript_text(result)
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.communicate()
            register(None)

    def listen(self, cancelled, register, progress, *, audio_file=None, language='auto'):
        if not self.available:
            raise RuntimeError('Offline speech model missing. tools/setup_offline_speech.py chalao.')
        with tempfile.TemporaryDirectory(prefix='max-speech-') as job:
            source = Path(audio_file) if audio_file else Path(job) / 'command.wav'
            if not audio_file:
                self.record(source, cancelled, progress)
            progress('Understanding speech locally…')
            return self.transcribe(source, job, cancelled, register, language)
