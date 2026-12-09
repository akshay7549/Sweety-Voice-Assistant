"""Local speech-gate check with synthesized speech and generated noise; no user recording."""
import json,sys,tempfile,wave
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'windows'))
from max_assistant.platform_windows import powershell
from max_assistant.mic_noise import MicNoiseFilter


def main():
    synth='''$p=[Console]::In.ReadToEnd()|ConvertFrom-Json
Add-Type -AssemblyName System.Speech
$s=New-Object System.Speech.Synthesis.SpeechSynthesizer
$f=New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000,[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,[System.Speech.AudioFormat.AudioChannel]::Mono)
try {$s.SetOutputToWaveFile([string]$p.path,$f);$s.Speak('Sweety please open calculator and tell me the result of two plus three.')}
finally {$s.Dispose()}'''
    with tempfile.TemporaryDirectory(prefix='sweety-speech-gate-') as temporary:
        path=Path(temporary)/'generated.wav'
        powershell(synth,input_text=json.dumps({'path':str(path)}))
        with wave.open(str(path),'rb') as source:data=np.frombuffer(source.readframes(source.getnframes()),dtype='<i2').astype(float)
        frames=[data[i:i+1600] for i in range(0,len(data)-1599,1600)]
        peak=max(np.sqrt(np.mean(frame*frame)) for frame in frames)
        report={'user_audio_recorded':False,'cloud_used':False,'speech_levels':[]}
        for target,background in ((60.,0.),(180.,0.),(900.,0.),(60.,15.),(180.,45.)):
            gate=MicNoiseFilter();active=passed=0;output_peak=0.
            room=np.random.default_rng(7)
            for frame in frames:
                speech=frame*target/peak;rms=float(np.sqrt(np.mean(speech**2)))
                mixed=(speech+room.normal(0,background,len(speech))).astype('<i2')
                result=np.frombuffer(gate.filter(mixed.tobytes()),dtype='<i2').astype(float)
                if rms>=12:active+=1;passed+=bool(np.any(result))
                output_peak=max(output_peak,float(np.sqrt(np.mean(result*result))))
            ratio=passed/max(active,1)
            report['speech_levels'].append({'input_peak_rms':target,'background_rms':background,'active_blocks':active,'passed_ratio':round(ratio,3),'output_peak_rms':round(output_peak,1)})
            if active<5 or ratio<.5:raise RuntimeError('Generated speech was over-filtered: '+str(report))
        t=np.arange(1600)/16000;rng=np.random.default_rng(3)
        for name in ('hum','fan','silence'):
            gate=MicNoiseFilter();late=[]
            for index in range(40):
                signal=800*np.sin(2*np.pi*120*t) if name=='hum' else rng.normal(0,45,1600) if name=='fan' else np.zeros(1600)
                result=gate.filter(signal.astype('<i2').tobytes())
                if index>=30:late.append(any(result))
            report[name+'_settled_filtered']=not any(late)
            if any(late):raise RuntimeError('Steady background not filtered: '+name)
        report['passed']=True
        (ROOT/'build/speech-gate-windows-report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
        print(json.dumps(report,indent=2))


if __name__=='__main__':main()
