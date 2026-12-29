"""Validate keyword evidence and short audio locally; never retain raw wake audio."""
from pathlib import Path
import wave


def windows_wake_confirmed(output):
    import json
    import math
    entries = [line[14:] for line in output.splitlines() if line.startswith('WAKE_EVIDENCE ')]
    if len(entries) != 1 or len(entries[0]) > 1024:
        return False
    try:
        value = json.loads(entries[0])
        if not isinstance(value, dict) or set(value) != {'phrase', 'confidence', 'word_confidences', 'duration'}:
            return False
        phrase, score, words, duration = (value[k] for k in ('phrase', 'confidence', 'word_confidences', 'duration'))
        numbers = [score, duration, *words] if isinstance(words, list) else []
        return bool(isinstance(phrase, str) and phrase.casefold().strip() in ('hey sweetie', 'hey sweety')
                    and isinstance(words, list) and len(words) == 2
                    and all(type(n) in (int, float) and math.isfinite(n) for n in numbers)
                    and .85 <= score <= 1 and all(.7 <= n <= 1 for n in words)
                    and .25 <= duration <= 4)
    except (ValueError, TypeError, KeyError):
        return False


def prepare_candidate(source, output):
    """Convert Windows' recognized audio to Whisper's mono 16 kHz input."""
    import numpy as np
    with wave.open(str(source), 'rb') as wav:
        channels, width, rate, frames = wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getnframes()
        if width != 2 or channels not in (1, 2) or not 8000 <= rate <= 96000 or not .25 <= frames / rate <= 4:
            raise ValueError('Invalid wake candidate audio')
        raw = wav.readframes(frames)
    if len(raw) != frames * channels * width:
        raise ValueError('Incomplete wake candidate audio')
    pcm = np.frombuffer(raw, dtype='<i2').astype(np.float64)
    if channels == 2:
        pcm = pcm.reshape(-1, 2).mean(axis=1)
    if np.sqrt(np.mean(pcm * pcm)) < 25:
        raise ValueError('Wake candidate is silent')
    if rate != 16000:
        count = round(len(pcm) * 16000 / rate)
        pcm = np.interp(np.arange(count) * rate / 16000, np.arange(len(pcm)), pcm)
    with wave.open(str(output), 'wb') as wav:
        wav.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        wav.writeframes(np.clip(pcm, -32768, 32767).astype('<i2').tobytes())
    return Path(output)
