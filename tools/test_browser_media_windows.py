"""Real Chrome, generated video, bounded recovery, forms and a stable one-minute run."""
import base64,json,sys,tempfile,threading,time,urllib.parse
from collections import Counter
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'windows'));sys.path.insert(0,str(ROOT/'vendor'))
from playwright.sync_api import sync_playwright
from max_assistant.browser_workspace import BrowserWorkspace
import psutil


def generated_video():
    with sync_playwright() as driver:
        browser=driver.chromium.launch(channel='chrome',headless=True,chromium_sandbox=True)
        try:
            page=browser.new_page();page.set_content('<canvas id="canvas" width="160" height="90"></canvas>')
            value=page.evaluate('''async()=>{
              const c=document.querySelector('canvas'),ctx=c.getContext('2d');let i=0;
              const paint=()=>{ctx.fillStyle=`hsl(${i++*9%360} 60% 40%)`;ctx.fillRect(0,0,160,90);ctx.fillStyle='white';ctx.fillText('Sweety playback test',15,45);};
              paint();const timer=setInterval(paint,50),stream=c.captureStream(20),parts=[];
              const recorder=new MediaRecorder(stream,{mimeType:'video/webm;codecs=vp8'});
              const data=await new Promise(resolve=>{recorder.ondataavailable=e=>parts.push(e.data);recorder.onstop=()=>resolve(new Blob(parts));recorder.start();setTimeout(()=>recorder.stop(),2500)});
              clearInterval(timer);stream.getTracks().forEach(t=>t.stop());
              const bytes=new Uint8Array(await data.arrayBuffer());let text='';for(const byte of bytes)text+=String.fromCharCode(byte);return btoa(text);
            }''')
            return base64.b64decode(value)
        finally:browser.close()


def main():
    video=generated_video();counts=Counter();posts=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            if self.path.startswith('/clip.webm'):
                self.send_response(200);self.send_header('Content-Type','video/webm');self.send_header('Content-Length',str(len(video)));self.end_headers();self.wfile.write(video);return
            case=urllib.parse.urlsplit(self.path).path.strip('/') or 'stable';counts[case]+=1
            error=case in ('transient','dirty','persistent','posted') and (counts[case]==1 or case!='transient')
            immediate=case=='persistent' and counts[case]>1
            html=f'''<!doctype html><title>Sweety {case} fixture</title>
<video id="clip" controls muted loop {'autoplay' if not immediate else ''} src="/clip.webm"></video>
<button onclick="clip.play()">Play test video</button>
<div class="player-error" style="display:{'block' if immediate else 'none'}">Something went wrong. Refresh or try again later.</div>
<label>Draft<input name="draft"></label>
<script>const clip=document.getElementById('clip');{'setTimeout(()=>{clip.pause();document.querySelector(".player-error").style.display="block"},3500);' if error and not immediate else ''}
document.body.dataset.codec=String(!!clip.canPlayType('video/mp4; codecs="avc1.42E01E"'));</script>'''
            self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.end_headers();self.wfile.write(html.encode())
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    base=f'http://127.0.0.1:{server.server_address[1]}'
    report={'real_chrome':True,'external_sites_or_accounts_used':False}
    try:
        with tempfile.TemporaryDirectory(prefix='sweety-media-fixture-') as directory:
            profile=Path(directory)/'profile'
            browser=BrowserWorkspace(profile,threading.Event())
            try:
                def open_case(case):
                    result=browser.call('browser_open',{'url':base+'/'+case})
                    browser.call('browser_click',{'url':result['url'],'label':'Play test video'})
                    return result
                def wait_for(check,seconds=15):
                    end=time.monotonic()+seconds
                    while time.monotonic()<end:
                        state=browser.call('browser_media_status',{})
                        if check(state):return state
                        time.sleep(.4)
                    raise RuntimeError('Playback fixture did not reach expected state: '+str(state))
                open_case('transient')
                state=wait_for(lambda s:bool(s['last_recovery']) and s['last_recovery']['verified'])
                report['transient_error_recovered']=True;report['single_reload']=counts['transient']==2
                commands=[p.cmdline() for p in psutil.Process().children(recursive=True) if p.name().lower()=='chrome.exe']
                owned=[args for args in commands if any(str(profile).lower() in arg.lower() for arg in args)]
                if not owned:raise RuntimeError('Owned Chrome process not found')
                report['chrome_sandbox_enabled']=all('--no-sandbox' not in args for args in owned)
                report['component_updates_enabled']=all('--disable-component-update' not in args for args in owned)
                opened=open_case('dirty')
                browser.call('browser_fill_form',{'url':opened['url'],'fields_json':'{"Draft":"Unsaved fixture text"}','submit_button':''})
                state=wait_for(lambda s:s['error_detected'])
                time.sleep(3)
                report['edited_form_not_reloaded']=counts['dirty']==1 and not state['safe_to_reload']
                state=browser.call('browser_state',{})
                report['draft_preserved']=next(field['has_value'] for field in state['fields'] if field['label']=='Draft')
                open_case('persistent')
                state=wait_for(lambda s:bool(s['last_recovery']) and not s['last_recovery']['verified'],20)
                time.sleep(3)
                report['persistent_error_no_reload_loop']=counts['persistent']==2
                retry=browser.call('browser_repair_playback',{})
                report['failed_recovery_not_claimed_success']=not retry['verified'] and not retry['attempted']
                open_case('stable');start=time.monotonic()
                while time.monotonic()-start<65:
                    state=browser.call('browser_media_status',{})
                    if state['error_detected']:raise RuntimeError('Stable generated video failed')
                    time.sleep(1)
                report['stable_video_seconds']=round(time.monotonic()-start)
                report['stable_video_not_reloaded']=counts['stable']==1 and state['playing']
            finally:browser.close()
    finally:server.shutdown();server.server_close()
    if not all(value for key,value in report.items() if key!='external_sites_or_accounts_used'):
        raise RuntimeError(str(report))
    (ROOT/'build/browser-media-windows-report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
