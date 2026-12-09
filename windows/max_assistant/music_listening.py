"""Lower other applications while capturing a command; never mute the mic."""
import os
from contextlib import contextmanager


def assistant_session(session, own_pid):
    if session.ProcessId == own_pid:return True
    try:
        process=session.Process
        if process and process.name().casefold()=='sweety-assistant.exe':return True
        return bool(process and any(parent.pid==own_pid for parent in process.parents()))
    except Exception:return False


class PlaybackDucker:
    def __init__(self, sessions, own_pid=None):
        self.sessions = sessions
        self.own_pid = os.getpid() if own_pid is None else own_pid
        self.changed = []

    def start(self):
        for session in self.sessions:
            try:
                if not session.ProcessId or getattr(session,'State',1)!=1 or assistant_session(session,self.own_pid):
                    continue
                volume = session.SimpleAudioVolume
                before = volume.GetMasterVolume()
                lowered = min(before, .08)
                if before > lowered:
                    volume.SetMasterVolume(lowered, None)
                    self.changed.append((volume, before, lowered))
            except Exception:
                continue  # One closed/unavailable session must not block listening.

    def close(self):
        for volume, before, lowered in reversed(self.changed):
            try:
                # Preserve volume changes explicitly made during the command.
                if abs(volume.GetMasterVolume() - lowered) < .001:
                    volume.SetMasterVolume(before, None)
            except Exception:
                pass
        self.changed.clear()


@contextmanager
def quiet_playback(enabled=False):
    # Changing the Windows mixer is opt-in, never a side effect of every wake.
    if not enabled:
        yield
        return
    ducker = None
    initialized = False
    try:
        if os.name == 'nt':
            try:
                import comtypes
                from pycaw.pycaw import AudioUtilities
                comtypes.CoInitialize()
                initialized = True
                ducker = PlaybackDucker(AudioUtilities.GetAllSessions())
                ducker.start()
            except Exception:
                pass  # The mic remains usable even without Windows audio mixing.
        yield
    finally:
        if ducker is not None:
            ducker.close()
        if initialized:
            comtypes.CoUninitialize()
