"""Check local mic levels and mixer stability; never save or upload microphone audio."""
import json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'windows'))
import comtypes
import numpy as np
import sounddevice as sd
from pycaw.pycaw import AudioUtilities
from max_assistant.music_listening import quiet_playback
from max_assistant.mic_noise import MicNoiseFilter


def snapshot():
    return {s.InstanceIdentifier:round(s.SimpleAudioVolume.GetMasterVolume(),5)
            for s in AudioUtilities.GetAllSessions()}


def main():
    comtypes.CoInitialize()
    try:
        before=snapshot();raw_peak=sent_peak=0.;noise=MicNoiseFilter()
        for _ in range(3):
            with quiet_playback():
                with sd.RawInputStream(samplerate=16000,channels=1,dtype='int16',blocksize=1600) as stream:
                    for _ in range(10):
                        pcm,overflow=stream.read(1600)
                        if overflow:continue
                        data=bytes(pcm)
                        raw=np.frombuffer(data,dtype='<i2').astype(float)
                        sent=np.frombuffer(noise.filter(data),dtype='<i2').astype(float)
                        raw_peak=max(raw_peak,float(np.sqrt(np.mean(raw*raw))))
                        sent_peak=max(sent_peak,float(np.sqrt(np.mean(sent*sent))))
        after=snapshot()
        changed=sum(abs(value-after[key])>.001 for key,value in before.items() if key in after)
        report={'default_microphone':sd.query_devices(kind='input')['name'],
                'repeated_mic_opens':3,'existing_sessions_compared':len(before.keys()&after.keys()),
                'mixer_levels_changed':changed,'raw_peak_rms':round(raw_peak,1),'filtered_peak_rms':round(sent_peak,1),
                'microphone_audio_saved':False,'audio_uploaded':False,'speech_command_verified':False}
        (ROOT/'build/volume-stability-windows-report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
        print(json.dumps(report,indent=2))
        if changed:raise RuntimeError('An existing mixer level changed during the test')
    finally:comtypes.CoUninitialize()


if __name__=='__main__':main()
