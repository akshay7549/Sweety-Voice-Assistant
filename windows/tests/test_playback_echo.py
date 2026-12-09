import unittest

import numpy as np

from max_assistant.playback_echo import PlaybackEcho


class PlaybackEchoTests(unittest.TestCase):
    def test_echo_is_muted_but_two_frames_of_mixed_speech_pass(self):
        rng = np.random.default_rng(3)
        playback = rng.integers(-5000, 5000, size=12000, dtype=np.int16)
        echo = PlaybackEcho()
        echo.add(playback.tobytes())
        reference = echo.reference.copy()
        first = reference[800:2400] * .7
        second = reference[2400:4000] * .7
        self.assertEqual(echo.filter(first.astype('<i2').tobytes()), bytes(3200))
        voice = rng.integers(-2200, 2200, size=3200)
        self.assertEqual(echo.filter((first + voice[:1600]).astype('<i2').tobytes()), bytes(3200))
        output = echo.filter((second + voice[1600:]).astype('<i2').tobytes())
        residual = np.frombuffer(output, dtype='<i2')
        self.assertEqual(len(residual), 3200)
        self.assertGreater(np.corrcoef(residual, voice)[0, 1], .97)
        echo.reset()
        self.assertEqual(echo.filter(second.astype('<i2').tobytes()), bytes(3200))
