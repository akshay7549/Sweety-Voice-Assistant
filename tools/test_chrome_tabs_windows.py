"""Native Chrome tab integration on generated local tabs, never the owner's existing tabs."""
import json,sys,tempfile,time,threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'windows'));sys.path.insert(0,str(ROOT/'vendor'))
from playwright.sync_api import sync_playwright
from playwright._impl._errors import TargetClosedError
from max_assistant.chrome_tabs import windows,tab_action,ChromeTabError


def main():
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            title='Sweety Tab Duplicate' if self.path in ('/one','/two') else 'Sweety Tab Unique'
            html=f'<title>{title}</title><h1>{title}</h1><p>Temporary close-test fixture.</p>'
            self.send_response(200);self.send_header('Content-Type','text/html');self.end_headers();self.wfile.write(html.encode())
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);threading.Thread(target=server.serve_forever,daemon=True).start()
    report={'owner_tabs_touched':False}
    try:
        with tempfile.TemporaryDirectory(prefix='sweety-native-tabs-') as directory,sync_playwright() as driver:
            context=driver.chromium.launch_persistent_context(directory,channel='chrome',headless=False,chromium_sandbox=True)
            try:
                base=f'http://127.0.0.1:{server.server_address[1]}'
                first=context.pages[0];first.goto(base+'/one')
                second=context.new_page();second.goto(base+'/two')
                third=context.new_page();third.goto(base+'/three');second.bring_to_front()
                second.wait_for_timeout(400)
                candidates=[item for item in windows() if any(arg.startswith('--user-data-dir=') and Path(arg.split('=',1)[1]).resolve()==Path(directory).resolve() for arg in item['arguments'])]
                if len(candidates)!=1:raise RuntimeError('Controlled test Chrome window not unique')
                target=candidates[0]
                listed=tab_action('list',preferred=target)
                print(json.dumps({'fixture_tab_list':listed['tabs']}),flush=True)
                if len(listed['tabs'])!=3:raise RuntimeError('Native tab strip count mismatch')
                read=tab_action('read','Sweety Tab Unique',preferred=target)
                report['existing_tab_text_verified']=read['verified'] and 'Temporary close-test fixture.' in read['text']
                if not report['existing_tab_text_verified']:raise RuntimeError('Selected native Chrome page text mismatch')
                tab_action('select','2',preferred=target)
                try:tab_action('close','Sweety Tab Duplicate',preferred=target)
                except ChromeTabError as error:
                    if error.attempted:raise
                    report['ambiguous_title_did_not_close']=True
                else:raise RuntimeError('Duplicate title was not rejected')
                result=tab_action('close','',preferred=target)
                first.wait_for_timeout(250)
                report['selected_duplicate_tab_closed']=result['verified'] and second.is_closed() and not first.is_closed() and not third.is_closed()
                result=tab_action('close','2',preferred=target)
                first.wait_for_timeout(250)
                report['visual_number_closed_correct_tab']=result['verified'] and third.is_closed() and not first.is_closed()
                result=tab_action('close','Sweety Tab Duplicate',preferred=target)
                report['last_tab_closed_its_window']=result['verified'] and result['window_closed']
            finally:
                try:context.close()
                except TargetClosedError:pass
    finally:server.shutdown();server.server_close()
    if not all(value for key,value in report.items() if key!='owner_tabs_touched'):raise RuntimeError(str(report))
    (ROOT/'build/chrome-tab-windows-report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
