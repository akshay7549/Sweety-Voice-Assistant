"""Check Windows playback levels without recording or changing device audio."""
import os
import time


class PlaybackGuard:
    def __init__(self, meters, clock=time.monotonic):
        self.meters = meters
        self.clock = clock
        self.block_until = 0

    def blocked(self):
        now = self.clock()
        if any(meter.GetPeakValue() >= .01 for meter in self.meters):
            self.block_until = now + .45
        return now < self.block_until


def windows_playback_guard():
    if os.name != 'nt':
        return PlaybackGuard([])
    import comtypes
    from pycaw.constants import DEVICE_STATE, EDataFlow
    from pycaw.pycaw import AudioUtilities, IAudioMeterInformation

    devices = AudioUtilities.GetAllDevices(EDataFlow.eRender.value, DEVICE_STATE.ACTIVE.value)
    meters = []
    for device in devices:
        try:
            interface = device._dev.Activate(IAudioMeterInformation._iid_, comtypes.CLSCTX_ALL, None)
            meters.append(interface.QueryInterface(IAudioMeterInformation))
        except comtypes.COMError:
            continue
    if not meters:
        raise RuntimeError('Windows playback meter unavailable')
    return PlaybackGuard(meters)
