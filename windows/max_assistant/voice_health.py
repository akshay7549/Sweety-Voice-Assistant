"""Small local health snapshot; no speech text, audio, keys or conversation bodies."""
import datetime as dt
import json
import threading


class VoiceHealth:
    def __init__(self,directory):
        self.path=directory/'voice-health.json'
        self.lock=threading.Lock()
        self.data={}

    def record(self,**values):
        allowed={'phase','raw_rms','sent_rms','frames','transcript_received'}
        with self.lock:
            if values.get('phase') in ('starting','connecting'):self.data={}
            self.data.update({key:value for key,value in values.items() if key in allowed})
            for key in ('raw_rms','sent_rms'):
                if key in values:self.data[key.replace('_rms','_peak_rms')]=max(self.data.get(key.replace('_rms','_peak_rms'),0),values[key])
            self.data['updated_utc']=dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')
            try:
                temporary=self.path.with_suffix('.json.tmp')
                temporary.write_text(json.dumps(self.data,ensure_ascii=True),encoding='utf-8')
                temporary.replace(self.path)
            except OSError:pass
