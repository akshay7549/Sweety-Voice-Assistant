import sys,unittest
from pathlib import Path
import numpy as np
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from max_assistant.mic_noise import MicNoiseFilter


class MicNoise(unittest.TestCase):
    def test_quiet_first_syllable_is_not_learned_as_background(self):
        t=np.arange(1600)/16000
        pcm=(40*np.sin(2*np.pi*440*t)+35*np.sin(2*np.pi*660*t)+30*np.sin(2*np.pi*1000*t)).astype('<i2').tobytes()
        detector=Mock();detector.is_speech.return_value=True
        noise=MicNoiseFilter(vad=detector)
        for _ in range(5):
            out=np.frombuffer(noise.filter(pcm),dtype='<i2').astype(float)
            self.assertGreater(np.sqrt(np.mean(out*out)),100)
        self.assertEqual(detector.is_speech.call_count,25)

    def test_loud_non_speech_is_not_uploaded(self):
        detector=Mock();detector.is_speech.return_value=False
        noise=MicNoiseFilter(vad=detector)
        pcm=np.random.default_rng(4).integers(-5000,5000,1600,dtype=np.int16).tobytes()
        for _ in range(5):self.assertEqual(noise.filter(pcm),bytes(len(pcm)))

    def test_idle_hum_and_silence_remain_filtered(self):
        noise=MicNoiseFilter()
        hum=(40*np.sin(2*np.pi*120*np.arange(1600)/16000)).astype('<i2').tobytes()
        for _ in range(10):self.assertEqual(noise.filter(hum),bytes(len(hum)))
        self.assertEqual(noise.filter(bytes(3200)),bytes(3200))

    def test_stricter_gate_rejects_low_room_sound(self):
        noise=MicNoiseFilter()
        room=(140*np.sin(2*np.pi*440*np.arange(1600)/16000)).astype('<i2').tobytes()
        for _ in range(10):self.assertEqual(noise.filter(room),bytes(len(room)))


if __name__=='__main__':unittest.main()
