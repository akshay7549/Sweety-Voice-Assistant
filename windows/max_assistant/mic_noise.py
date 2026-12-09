"""Suppress low-level and steady background noise before Live audio upload."""
import numpy as np
import webrtcvad


class MicNoiseFilter:
    def __init__(self, vad=None):
        self.noise = None
        self.hangover = 0
        self.vad = vad if vad is not None else webrtcvad.Vad(3)

    def filter(self, pcm):
        samples = np.frombuffer(pcm, dtype='<i2').astype(float)
        if not samples.size:
            return pcm
        samples -= samples.mean()
        spectrum = np.fft.rfft(samples)
        frequencies = np.fft.rfftfreq(samples.size, 1 / 16000)
        spectrum[(frequencies < 100) | (frequencies > 7000)] = 0
        power = abs(spectrum) ** 2
        rms = np.sqrt(np.mean(np.fft.irfft(spectrum, n=samples.size) ** 2))
        # Pure electrical hum/tones are not speech, even if amplified for VAD.
        tone = bool(power.sum() and power.max()/power.sum() > .85)
        if self.noise is None:self.noise=np.zeros_like(power)
        band=np.fft.irfft(spectrum,n=samples.size)
        if rms < 6:
            self.hangover=max(0,self.hangover-1)
            return bytes(len(pcm))
        # Normalize for classification so a quiet laptop mic is not rejected by
        # an absolute loudness cutoff. WebRTC takes 20 ms mono PCM frames.
        probe=np.clip(band*min(24,max(1,900/rms)),-32768,32767).astype('<i2').tobytes()
        votes=[self.vad.is_speech(probe[start:start+640],16000)
               for start in range(0,len(probe)-639,640)]
        speech=(sum(votes)>=min(2,len(votes)) if votes else False) and not tone

        gain = np.clip(1 - 2 * self.noise / (power + 1), .08, 1)
        cleaned = np.fft.irfft(spectrum * gain, n=samples.size)
        level = np.sqrt(np.mean(cleaned ** 2))
        if speech:
            self.hangover = 2
        elif not self.hangover:
            self.noise = .85 * self.noise + .15 * power
            return bytes(len(pcm))
        else:
            self.hangover -= 1
        # Boost only gated speech, not idle room noise, for cloud recognition.
        return np.clip(cleaned*min(24,max(1,900/max(level,1))), -32768,32767).astype('<i2').tobytes()
