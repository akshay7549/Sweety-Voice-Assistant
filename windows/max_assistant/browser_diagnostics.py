"""Packaged browser integration check against a generated, local-only form."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import json,tempfile,threading,urllib.parse
from .browser_workspace import BrowserWorkspace

def check(destination):
    posts=[]
    form=b'''<!doctype html><title>Sweety fixture</title><a href="/form">Open test form</a><form action="/submitted" method="post">
    <label>Full name <input name="name"></label><label>City <input name="city"></label>
    <input name="reference">
    <label>Password <input name="secret" type="password"></label><button>Create draft</button></form>
    <button>Duplicate</button><button>Duplicate</button>'''
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            self.send_response(200);self.send_header('Content-Type','text/html');self.end_headers();self.wfile.write(form)
        def do_POST(self):
            posts.append(urllib.parse.parse_qs(self.rfile.read(int(self.headers['Content-Length'])).decode(),keep_blank_values=True))
            self.send_response(200);self.end_headers();self.wfile.write(b'<h1>Fixture draft created successfully</h1>')
    result={'passed':False,'owner_accounts_used':False,'screenshots_captured':False}
    server=None
    try:
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        url='http://127.0.0.1:'+str(server.server_address[1])+'/'
        with tempfile.TemporaryDirectory(prefix='sweety-browser-check-') as temp:
            browser=BrowserWorkspace(Path(temp)/'profile',threading.Event(),headless=True)
            try:
                state=browser.call('browser_open',{'url':url})
                if state['title']!='Sweety fixture':raise RuntimeError('Fixture not loaded')
                state=browser.call('browser_click',{'url':state['url'],'label':'Open test form'})
                url=state['url']
                if not url.endswith('/form'):raise RuntimeError('Click did not open the form')
                cases=[{'url':url+'wrong','fields_json':'{"Full name":"Fixture"}','submit_button':''},
                       {'url':url,'fields_json':'{"Full name":"Fixture","Missing":"no"}','submit_button':''},
                       {'url':url,'fields_json':'{"Password":"fixture"}','submit_button':''}]
                for args in cases:
                    try:browser.call('browser_fill_form',args)
                    except (ValueError,RuntimeError):pass
                    else:raise RuntimeError('Invalid form accepted')
                state=browser.call('browser_state',{})
                if any(f['has_value'] for f in state['fields']):raise RuntimeError('Failed preflight changed a field')
                try:browser.call('browser_click',{'url':url,'label':'Duplicate'})
                except ValueError:pass
                else:raise RuntimeError('Ambiguous button clicked')
                submitted=browser.call('browser_fill_form',{'url':url,'fields_json':json.dumps({'Full name':'Fixture User','City':'Test City','reference':'QA-42'}),'submit_button':'Create draft'})
                if len(posts)!=1 or posts[0]!={'name':['Fixture User'],'city':['Test City'],'reference':['QA-42'],'secret':['']}:raise RuntimeError('Local server submission mismatch')
                rendered=browser.call('browser_read',{'url':submitted['url']})
                if 'Fixture draft created successfully' not in rendered['text']:raise RuntimeError('Server confirmation absent')
                browser.stop_event.set()
                try:browser.call('browser_click',{'url':url+'submitted','label':'anything'})
                except RuntimeError:pass
                else:raise RuntimeError('Stop ignored')
                result.update(passed=True,real_chrome_engine=True,local_form_submissions=1,preflight_and_stop_passed=True)
            finally:browser.close()
    except Exception as error:result['error']=type(error).__name__+': '+str(error)[:500]
    finally:
        if server:server.shutdown();server.server_close()
    path=Path(destination);path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(result,indent=2),encoding='utf-8')
    return result['passed']
