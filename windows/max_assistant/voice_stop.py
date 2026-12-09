"""Independent local, constrained stop grammar, including during reply playback."""
from .platform_windows import Voice


class StopVoice(Voice):
    def wait_for_wake(self, language='', on_ready=None, audio_file=None):
        payload = {'language': language, 'stop_only': True}
        if audio_file:
            payload['audio_file'] = str(audio_file)
        result = self._run('wake.ps1', payload, None, mode='wake', on_ready=on_ready)
        return 'WAKE' in result.splitlines()
