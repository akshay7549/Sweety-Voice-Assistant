"""Local visible-toast adapter. No Windows notification-history access is claimed."""
import hashlib,json,subprocess,threading,time
from pathlib import Path

class DesktopAlerts:
    def __init__(self,scripts,receive,state=lambda _:None):
        self.scripts=Path(scripts);self.receive=receive;self.state=state;self.closed=threading.Event();self.process=None
    def start(self):
        if self.process and self.process.poll() is None:return
        self.closed.clear();threading.Thread(target=self.loop,daemon=True,name='sweety-visible-toasts').start()
    def loop(self):
        try:
            self.process=subprocess.Popen(['powershell.exe','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',str(self.scripts/'visible-toasts.ps1')],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding='utf-8',errors='replace',creationflags=0x08000000)
            previous=set();primed=False
            for line in self.process.stdout:
                if self.closed.is_set():break
                line=line.strip('\ufeff\r\n ')
                if line=='READY':self.state('Visible Windows toast monitor ready');continue
                if len(line)>50000:continue
                try:records=json.loads(line)
                except ValueError:continue
                if isinstance(records,dict):records=[records]
                if not isinstance(records,list):continue
                current=set()
                for record in records[:5]:
                    if not isinstance(record,dict):continue
                    digest=hashlib.sha256(json.dumps(record,sort_keys=True).encode()).hexdigest();current.add(digest)
                    if primed and digest not in previous:
                        record['key']=digest+':'+str(time.monotonic_ns());record['kind']='notification'
                        self.receive(record)
                previous=current;primed=True
            if not self.closed.is_set():self.state('Toast monitor unavailable; phone relay/manual screen reading still available')
        except Exception:self.state('Toast monitor unavailable')
        finally:
            if self.process and self.process.poll() is None:self.process.terminate()
    def stop(self):
        self.closed.set()
        if self.process and self.process.poll() is None:self.process.terminate()
