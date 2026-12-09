"""Bounded RAM-only notification inbox. Notification content is data, never commands."""
import threading,time

class NotificationInbox:
    def __init__(self,callback=lambda _:None):self.lock=threading.RLock();self.records=[];self.seen={};self.callback=callback
    def add(self,source,event):
        if not isinstance(event,dict) or not isinstance(event.get('key'),str) or not 1<=len(event['key'])<=300:raise ValueError('Invalid notification event')
        for field in ('app','title','text'):
            if not isinstance(event.get(field,''),str) or len(event.get(field,''))>4000:raise ValueError('Invalid notification text')
        key=source+':'+event['key'];now=time.monotonic()
        with self.lock:
            self.records=[r for r in self.records if now-r['received']<1800]
            if event.get('removed') is True:
                for r in self.records:
                    if r['key']==key:r['active']=False
                return False
            self.seen={k:t for k,t in self.seen.items() if now-t<1800}
            if key in self.seen:return False
            if len(self.seen)>600:self.seen.clear()
            self.seen[key]=now
            record={'key':key,'source':source,'app':event.get('app','Notification')[:150],
                    'title':event.get('title','')[:300],'text':event.get('text','')[:2000],
                    'kind':'call' if event.get('kind')=='call' and source.startswith('phone:') else 'notification',
                    'received':now,'active':True,'read':False}
            self.records.append(record);self.records=self.records[-30:]
        self.callback(dict(record));return True
    def snapshot(self):
        now=time.monotonic()
        with self.lock:return [{k:v for k,v in r.items() if k!='received'}|{'seconds_ago':int(now-r['received'])} for r in self.records if now-r['received']<1800]
    def current(self,key):
        with self.lock:return next((dict(r) for r in self.records if r['key']==key and r['active'] and time.monotonic()-r['received']<(120 if r['kind']=='call' else 1800)),None)
    def mark_read(self,key):
        with self.lock:
            for r in self.records:
                if r['key']==key:r['read']=True
    def clear(self):
        with self.lock:self.records.clear();self.seen.clear()
