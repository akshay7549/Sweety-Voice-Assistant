"""Playback reference filter for the Live microphone."""
import numpy as np


class PlaybackEcho:
    def __init__(self):
        self.reset()

    def reset(self):
        self.reference = np.empty(0, dtype=np.float32)
        self.pending = b''
        self.passing = False

    def add(self, pcm):
        # Resample the 24 kHz playback reference to the 16 kHz mic rate.
        samples = np.frombuffer(pcm, dtype='<i2').astype(np.float32)
        groups = samples[:len(samples) // 3 * 3].reshape(-1, 3)
        resampled = np.empty(len(groups) * 2, dtype=np.float32)
        resampled[::2] = groups[:, 0]
        resampled[1::2] = (groups[:, 1] + groups[:, 2]) * .5
        self.reference = np.concatenate((self.reference, resampled))[-9600:]

    def filter(self, pcm):
        clean = self._subtract(np.frombuffer(pcm, dtype='<i2').astype(np.float32))
        if clean is None:
            self.pending = b''
            self.passing = False
            return bytes(len(pcm))
        if self.passing:
            return clean
        if not self.pending:
            self.pending = clean
            return bytes(len(pcm))
        # Include the onset once after a second frame confirms it.
        result = self.pending + clean
        self.pending = b''
        self.passing = True
        return result

    def _subtract(self, mic):
        count = len(mic)
        if not count or len(self.reference) < count or np.max(np.abs(mic)) >= 32000:
            return None
        mic -= mic.mean()
        power = float(mic @ mic)
        if power < count * 350 ** 2:
            return None
        reference = self.reference
        prefix = np.r_[0., np.cumsum(reference * reference, dtype=np.float64)]
        energy = prefix[count:] - prefix[:-count]
        correlation = np.correlate(reference, mic, mode='valid')
        score = np.abs(correlation) / np.sqrt(np.maximum(energy, 1) * power)
        start = int(np.argmax(score))
        if score[start] < .35:
            return None
        offsets = (0, -1, 1, -3, 3, -8, 8, -16, -32, -64, -128, -256)
        columns = [
            reference[start + shift:start + shift + count]
            for shift in offsets
            if 0 <= start + shift <= len(reference) - count
        ]
        path = np.column_stack(columns)
        path -= path.mean(axis=0)
        weights, *_ = np.linalg.lstsq(path, mic, rcond=.01)
        residual = mic - path @ weights
        if residual @ residual < max(count * 350 ** 2, power * .25):
            return None
        return np.clip(residual, -32768, 32767).astype('<i2').tobytes()
