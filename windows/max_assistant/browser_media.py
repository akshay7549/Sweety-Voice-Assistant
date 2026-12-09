"""Bounded playback recovery; never reload a form, purchase, login or POST page."""
import re,time,urllib.parse

INIT=r'''(() => {
  window.__sweetyMediaDirty=false;
  for (const event of ['input','change']) document.addEventListener(event,e=>{
    if(e.target.closest?.('input,textarea,select,[contenteditable="true"]')) window.__sweetyMediaDirty=true;
  },true);
  document.addEventListener('click',e=>{
    const el=e.target.closest?.('button,input[type=submit]');
    if(el && /\b(send|submit|pay|buy|purchase|order|delete|save|confirm)\b/i.test(el.innerText||el.value||el.getAttribute('aria-label')||'')) window.__sweetyMediaDirty=true;
  },true);
})()'''

SNAPSHOT=r'''() => {
 const visible=e=>!!e.getClientRects().length;
 const media=[...document.querySelectorAll('video,audio')].filter(visible).slice(0,8);
 const errors=[...document.querySelectorAll('[role=alert],.player-error,.video-error,.ytp-error-content-wrap,[class*=player]')]
   .filter(visible).some(e=>/something went wrong|error.*try again|playback error|error loading|video.*not.*available|media could not be loaded/i.test(e.innerText||''));
 const dirty=!!window.__sweetyMediaDirty || [...document.querySelectorAll('input,textarea,select,[contenteditable=true]')]
   .some(e=>visible(e) && (e.type==='password'||e.type==='file'&&e.files?.length||e.isContentEditable||(e.tagName!=='SELECT' && 'defaultValue' in e && String(e.value||'')!==String(e.defaultValue||''))));
 const verification=/verify (?:that )?you are (?:a )?human|captcha|unusual traffic|sign in to continue|log in to continue|access denied/i.test((document.body?.innerText||'').slice(0,20000));
 return {dirty,verification,error_overlay:errors,media:media.map(e=>({time:Number.isFinite(e.currentTime)?e.currentTime:0,
   paused:e.paused,ready:e.readyState,network:e.networkState,error:e.error?.code||0,protected:!!e.mediaKeys,
   source_type:(e.currentSrc||'').split(':')[0],muted:e.muted,volume:e.volume}))};
}'''


class MediaRecovery:
    def __init__(self,clock=time.monotonic):
        self.clock=clock;self.attempts={};self.played=set();self.unsafe=set();self.reports={};self.samples={}

    def attach(self,context):
        context.add_init_script(INIT)
        def page_created(page):
            def request(req):
                # Never replay a document POST. Media/analytics XHR reads may
                # also use POST; edited-field and submit guards cover UI writes.
                if not req.is_navigation_request():return
                if req.method.upper() not in ('GET','HEAD','OPTIONS'):
                    self.unsafe.add(page)
                elif req.frame==page.main_frame:self.unsafe.discard(page)
            page.on('request',request)
            def closed():
                self.unsafe.discard(page)
                self.played={key for key in self.played if key[0] is not page}
                self.attempts={key:value for key,value in self.attempts.items() if key[0] is not page}
                self.reports={key:value for key,value in self.reports.items() if key[0] is not page}
                self.samples={key:value for key,value in self.samples.items() if key[0] is not page}
            page.on('close',closed)
        context.on('page',page_created)
        for page in context.pages:
            page_created(page)
            try:page.evaluate(INIT)
            except Exception:pass

    def status(self,page):
        snapshots=[]
        for frame in page.frames[:12]:
            try:snapshots.append(frame.evaluate(SNAPSHOT))
            except Exception:continue
        media=[item for frame in snapshots for item in frame['media']]
        active=[item for item in media if item['ready']>=2 and not item['paused'] and not item['error']]
        identity=(page,page.url);now=self.clock();previous=self.samples.get(identity)
        advancing=bool(active) and bool(previous) and bool(previous[2])
        if previous is None or now-previous[0]>=.2:
            advancing=bool(active) and bool(previous) and any(m['time']>old+.02 for m,old in zip(media,previous[1]))
            self.samples[identity]=(now,[m['time'] for m in media],advancing)
        if active and any(item['time']>.2 for item in active):self.played.add((page,page.url))
        error=any(item['error'] in (2,3,4) for item in media) or any(s['error_overlay'] for s in snapshots if s['media'])
        parsed=urllib.parse.urlsplit(page.url)
        sensitive=bool(re.search(r'(?:checkout|payment|purchase|sign.?in|log.?in|oauth|password|verify|verification|captcha)',parsed.path,re.I))
        reason=('verification/login needs manual attention' if any(s.get('verification',False) for s in snapshots) else
                'page contains edited fields' if any(s['dirty'] for s in snapshots) else
                'page sent a write request' if page in self.unsafe else
                'login/payment/verification page' if sensitive else
                'protected video needs the site/player' if any(m['protected'] for m in media) else
                'multiple media players' if len(media)!=1 else '')
        return {'error_detected':error,'media':media,'playing':bool(active),'time_advancing':advancing,'safe_to_reload':not reason,
                'blocked_reason':reason,'previously_playing':(page,page.url) in self.played,
                'last_recovery':self.reports.get((page,page.url))}

    def repair(self,page,cancelled=lambda:False,*,automatic=False):
        before=self.status(page)
        if not before['error_detected']:
            return {'attempted':False,'verified':before['time_advancing'],'reason':'No playback error detected','media':before['media']}
        if not before['safe_to_reload'] or automatic and not before['previously_playing']:
            return {'attempted':False,'verified':False,'reason':before['blocked_reason'] or 'Playback has not started; use the site Play button'}
        now=self.clock();identity=(page,page.url)
        if identity in self.attempts and now-self.attempts[identity]<300:
            return {'attempted':False,'verified':False,'reason':'One retry already used. No reload loop; site/network/login may need attention.'}
        if cancelled():raise RuntimeError('Playback repair stopped')
        self.attempts[identity]=now
        original=page.url
        record={'attempted':True,'verified':False,'reason':'Reload sent; playback not yet verified'}
        self.reports[identity]=record
        try:
            page.reload(wait_until='domcontentloaded',timeout=12000)
            self.samples.pop(identity,None)
            if cancelled() or page.url!=original:raise RuntimeError('Page changed or repair stopped')
            previous=before['media'][0]
            # Restore position without overriding a pause or browser autoplay policy.
            restore=r'''data=>{const restore=()=>{const el=document.querySelector('video,audio');if(!el)return;
              if(Number.isFinite(el.duration)&&data.time<el.duration){el.currentTime=data.time;}
              el.muted=data.muted;el.volume=data.volume;};
              const el=document.querySelector('video,audio');if(el){if(el.readyState)restore();else el.addEventListener('loadedmetadata',restore,{once:true});}}'''
            for frame in page.frames[:12]:
                if cancelled() or page.url!=original:raise RuntimeError('Page changed or repair stopped')
                try:frame.evaluate(restore,previous)
                except Exception:continue
            start=self.status(page)
            last_times=[m['time'] for m in start['media']];advances=0
            deadline=self.clock()+4
            while self.clock()<deadline and not cancelled():
                page.wait_for_timeout(250)
                if page.url!=original:break
                after=self.status(page)
                moved=not after['error_detected'] and after['playing'] and any(m['ready']>=2 and m['time']>old+.02 for m,old in zip(after['media'],last_times))
                advances=advances+1 if moved else 0
                last_times=[m['time'] for m in after['media']]
                if advances>=2:
                    record.update(verified=True,reason='Playback time is advancing after one safe retry')
                    break
            if not record['verified']:record['reason']='Retry done; playback not verified. Use Play, or check the site/network/login.'
        except Exception:
            record['reason']='Retry did not recover playback. No repeated refresh or form resubmission.'
        return dict(record)
