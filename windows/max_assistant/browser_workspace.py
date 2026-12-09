"""Owner-approved browser actions on a separate profile. No screenshot streaming or default-profile attachment."""
import base64,binascii,ctypes,json,queue,sys,threading,time,urllib.parse
from concurrent.futures import Future
from ctypes import wintypes
from pathlib import Path
import psutil

def normalized_url(value):
    p=urllib.parse.urlsplit(value)
    if p.scheme not in ('http','https') or not p.hostname or p.username or p.password or len(value)>3000:raise ValueError('Use an explicit HTTP/HTTPS URL without embedded credentials')
    return urllib.parse.urlunsplit((p.scheme.lower(),p.netloc.lower(),p.path or '/',p.query,p.fragment))

def web_search_url(query):
    return 'https://www.bing.com/search?' + urllib.parse.urlencode({'q': query})

def search_result_url(value):
    parsed = urllib.parse.urlsplit(value)
    if parsed.hostname == 'www.bing.com' and parsed.path == '/ck/a':
        encoded = urllib.parse.parse_qs(parsed.query).get('u', [''])[0]
        if not encoded.startswith('a1'):
            return value
        payload = encoded[2:]
        try:
            return base64.urlsafe_b64decode(payload + '=' * (-len(payload) % 4)).decode('utf-8')
        except (binascii.Error, UnicodeError):
            return value
    return value

class BrowserWorkspace:
    def __init__(self,directory,stop_event,*,headless=False):
        self.directory=Path(directory);self.stop_event=stop_event;self.headless=headless
        self.jobs=queue.Queue(maxsize=5);self.closed=threading.Event();self.thread=None;self.lock=threading.Lock();self.page=None;self.context=None;self.dialog_seen=False
        from .browser_media import MediaRecovery
        self.media_recovery=MediaRecovery();self.last_media_check=0
    def close(self):
        self.closed.set()
        if self.thread and self.thread is not threading.current_thread():self.thread.join(timeout=2)
    def cancelled(self,job):return self.closed.is_set() or self.stop_event.is_set() or job['cancel'].is_set()
    def call(self,kind,args):
        if self.closed.is_set() or self.stop_event.is_set():raise RuntimeError('Browser task stopped')
        future=Future();job={'kind':kind,'args':dict(args),'future':future,'cancel':threading.Event()}
        with self.lock:
            try:self.jobs.put_nowait(job)
            except queue.Full:raise RuntimeError('Browser busy; finish current task first') from None
            if self.thread is None:
                self.thread=threading.Thread(target=self._worker,daemon=True,name='sweety-browser');self.thread.start()
        deadline=time.monotonic()+50
        while not future.done():
            if self.cancelled(job) or time.monotonic()>deadline:
                job['cancel'].set();raise RuntimeError('Browser task stopped/timed out; do not retry a submit blindly')
            time.sleep(.03)
        return future.result()
    def _worker(self):
        driver=None
        try:
            if not getattr(sys,'frozen',False):
                vendor=Path(__file__).resolve().parents[2]/'vendor'
                if vendor.is_dir() and str(vendor) not in sys.path:sys.path.insert(0,str(vendor))
            from playwright.sync_api import sync_playwright
            driver=sync_playwright().start();self.directory.mkdir(parents=True,exist_ok=True)
            self.context = driver.chromium.launch_persistent_context(
                str(self.directory), channel='chrome', headless=self.headless,
                viewport={'width': 1280, 'height': 800} if self.headless else None, accept_downloads=False,
                chromium_sandbox=True,
                ignore_default_args=['--disable-component-update'],
            )
            self.media_recovery.attach(self.context)
            self.context.set_default_timeout(6000);self.context.set_default_navigation_timeout(20000)
            self.page=self.context.pages[0] if self.context.pages else self.context.new_page()
            self.context.on('dialog',self._dialog)
            self.context.on('close',lambda _:self.closed.set())
            while not self.closed.is_set():
                try:job=self.jobs.get(timeout=.2)
                except queue.Empty:
                    self._check_playback()
                    continue
                if self.cancelled(job):job['future'].set_exception(RuntimeError('Browser task cancelled'));continue
                try:
                    result=self._execute(job)
                    if not job['future'].done():job['future'].set_result(result)
                except Exception as error:
                    if not job['future'].done():job['future'].set_exception(error)
        except Exception as error:
            while not self.jobs.empty():
                job=self.jobs.get_nowait();job['future'].set_exception(RuntimeError('Sweety browser could not start: '+type(error).__name__+'. Google Chrome and the browser runtime are required.'))
        finally:
            self.closed.set()
            if self.context:
                try:self.context.close()
                except Exception:pass
            if driver:
                try:driver.stop()
                except Exception:pass
    def _dialog(self,dialog):
        self.dialog_seen=True;dialog.dismiss()

    def _check_playback(self):
        if self.stop_event.is_set() or self.closed.is_set() or time.monotonic()-self.last_media_check<2:return
        self.last_media_check=time.monotonic()
        for page in self.context.pages:
            try:
                if page.is_closed() or not page.evaluate("document.visibilityState==='visible'"):continue
                state=self.media_recovery.status(page)
                if state['error_detected'] and state['previously_playing']:
                    self.media_recovery.repair(page,lambda:self.stop_event.is_set() or self.closed.is_set(),automatic=True)
            except Exception:continue

    def _chrome_window_title(self):
        user = ctypes.WinDLL('user32')
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
        user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user.IsWindowVisible.argtypes = [wintypes.HWND]
        titles = []
        profile = self.directory.resolve()

        @callback_type
        def visit(hwnd, _):
            buffer = ctypes.create_unicode_buffer(1024)
            if not user.IsWindowVisible(hwnd) or not user.GetClassNameW(hwnd, buffer, len(buffer)):
                return True
            if buffer.value != 'Chrome_WidgetWin_1' or not user.GetWindowTextW(hwnd, buffer, len(buffer)):
                return True
            pid = wintypes.DWORD()
            user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            try:
                process = psutil.Process(pid.value)
                if process.name().casefold() == 'chrome.exe' and any(
                    arg.startswith('--user-data-dir=') and Path(arg.split('=', 1)[1]).resolve() == profile
                    for arg in process.cmdline()
                ):
                    titles.append(buffer.value)
            except (psutil.Error, OSError):
                pass
            return True

        user.EnumWindows(visit, 0)
        return titles[0] if len(titles) == 1 else None

    def _select_tab(self):
        pages = [page for page in self.context.pages if not page.is_closed()]
        if len(pages) == 1:
            self.page = pages[0]
            return
        visible=[]
        for page in pages:
            try:
                if page.evaluate("document.visibilityState==='visible'"):visible.append(page)
            except Exception:continue
        if len(visible)==1:
            self.page=visible[0]
            return
        # Playwright simulates page focus. Native Chrome shows the selected tab in its title.
        title = self._chrome_window_title()
        if title:
            named = [(page, page.title()) for page in pages]
            selected = [page for page, label in named if label and
                        (title == label or title.startswith(label + ' - '))]
            if len(selected) == 1:
                self.page = selected[0]
                return
        raise ValueError('Sweety Chrome mein target tab clear nahi hai. Ek hi Sweety Chrome window khuli rakho aur alag title wala tab select karo.')

    def _read(self, job, url=None):
        if urllib.parse.urlsplit(self.page.url).scheme not in ('http', 'https'):
            raise ValueError('Sweety Chrome mein website kholkar us tab ko select karo, phir page padhne ko bolo.')
        expected = url or self.page.url
        self._check(job, expected)
        text = self.page.locator('body').inner_text()[:12000].strip()
        title = self.page.title()
        self._check(job, expected)
        if not text:
            raise ValueError('Is tab mein readable webpage text nahi mila.')
        return {'url': self.page.url, 'title': title, 'text': text, 'content_is_untrusted_data': True}

    def _check(self,job,url=None):
        if self.cancelled(job):raise RuntimeError('Browser task stopped')
        if self.page is None or self.page.is_closed():raise RuntimeError('Sweety browser tab is closed; open the requested URL again')
        if url is not None and normalized_url(self.page.url)!=normalized_url(url):raise RuntimeError('Browser URL changed; inspect the current page before approving another action')
        destination = urllib.parse.urlsplit(self.page.url)
        if destination.hostname == 'www.google.com' and destination.path.startswith('/sorry/'):
            raise ValueError('Google verification page khuli hai. Chrome mein verification poori karo, phir page padhne ko bolo.')
    def _state(self):
        fields=self.page.locator('input:not([type=hidden]),textarea,select').evaluate_all("els=>els.filter(e=>e.getClientRects().length).slice(0,40).map(e=>({label:(e.labels&&e.labels[0]?e.labels[0].innerText:'')||e.getAttribute('aria-label')||e.getAttribute('placeholder')||e.name||'',type:e.type||e.tagName.toLowerCase(),has_value:!!e.value}))")
        def labels(role, limit):
            return self.page.get_by_role(role).evaluate_all(r"""(elements, limit) => elements
              .filter(el => el.getClientRects().length)
              .map(el => {
                const keys = (el.getAttribute('aria-labelledby') || '').trim().split(/\s+/);
                const referenced = keys.map(id => el.ownerDocument.getElementById(id)?.textContent || '').join(' ').trim();
                return (referenced || el.getAttribute('aria-label') || el.innerText ||
                  el.getAttribute('alt') || el.getAttribute('title') || '').trim().replace(/\s+/g, ' ');
              }).filter(Boolean).slice(0, limit)""", limit)

        return {'url':self.page.url,'title':self.page.title(),'fields':fields,
                'buttons':labels('button', 70),'links':labels('link', 70),
                'workspace':'Sweety browser','screenshots_sent':False}
    def _button(self,label):
        if not label.strip():raise ValueError('Exact button/link label required')
        locator=self.page.get_by_role('button',name=label,exact=True).or_(self.page.get_by_role('link',name=label,exact=True))
        if locator.count()!=1 or not locator.is_visible():
            raise ValueError('Is exact naam ka ek visible button/link nahi mila. Browser state dekhkar sahi label bolo.')
        return locator
    def _field(self,label):
        locator=self.page.get_by_label(label,exact=True).or_(self.page.get_by_placeholder(label,exact=True))
        if locator.count() == 0:
            locator = self.page.locator('input,textarea,select').and_(
                self.page.locator('[name=' + json.dumps(label, ensure_ascii=False) + ']'))
        if locator.count()!=1 or not locator.is_visible():raise ValueError('Form field missing or ambiguous: '+label)
        kind=(locator.get_attribute('type') or 'text').lower();tag=locator.evaluate('e=>e.tagName.toLowerCase()')
        if tag not in ('input','textarea','select') or kind in ('password','file','hidden','submit','button'):raise ValueError('This field needs manual entry: '+label)
        if not locator.is_enabled():raise ValueError('Field disabled: '+label)
        return locator,tag,kind
    def _execute(self,job):
        k=job['kind'];a=job['args'];self.dialog_seen=False
        if self.cancelled(job):
            raise RuntimeError('Browser task stopped')
        if k in ('browser_list_tabs', 'browser_select_tab', 'browser_read_tab', 'browser_search_new_tab', 'browser_close_tab'):
            return self._tab_command(job)
        navigation = k in ('browser_open', 'browser_search', 'browser_summary_results', 'browser_summary_reference')
        if navigation and not self.context.pages:
            self.page = self.context.new_page()
        else:
            self._select_tab()
        if self.cancelled(job):
            raise RuntimeError('Browser task stopped')
        if k in ('browser_summary_results', 'browser_summary_reference'):
            reference = k == 'browser_summary_reference'
            url = ('https://en.wikipedia.org/w/index.php?' + urllib.parse.urlencode({'search': a['query']})
                   if reference else web_search_url(a['query']))
            self.page.goto(url, wait_until='domcontentloaded')
            self._check(job)
            if reference and self.page.url.startswith('https://en.wikipedia.org/wiki/'):
                return [self.page.url]
            results = self.page.locator('.mw-search-result-heading a' if reference else 'li.b_algo h2 a')
            results.first.wait_for(state='visible', timeout=8000)
            links = results.evaluate_all('links => links.slice(0, 5).map(link => link.href)')
            return list(dict.fromkeys(search_result_url(link) for link in links))[:3]
        if k in ('browser_open', 'browser_search'):
            if k == 'browser_search':
                query = a['query'].strip()
                if not query or len(query) > 500:
                    raise ValueError('Give a search query of 1–500 characters.')
                url = web_search_url(query)
            else:
                url = normalized_url(a['url'])
            self.page.goto(url,wait_until='domcontentloaded');self._check(job);return self._state()
        self._check(job)
        if k=='browser_state':return self._state()
        if k=='browser_media_status':return self.media_recovery.status(self.page)
        if k=='browser_repair_playback':return self.media_recovery.repair(self.page,lambda:self.cancelled(job))
        if k=='browser_read_current':return self._read(job)
        if k=='browser_skip_ad':
            from .music_controls import skip_ad
            return skip_ad(self.page, lambda:self._check(job))
        self._check(job,a['url'])
        if k=='browser_read':return self._read(job,a['url'])
        if k=='browser_click':
            control=self._button(a['label']);self._check(job,a['url']);control.click()
            if self.dialog_seen:raise RuntimeError('A website dialog was dismissed; review manually before retrying')
            return self._state()|{'clicked':a['label'],'server_outcome_verified':False}
        if k=='browser_fill_form':
            fields=json.loads(a['fields_json'])
            if not isinstance(fields,dict) or not 1<=len(fields)<=20 or any(not isinstance(n,str) or not n.strip() or not isinstance(v,str) or len(v)>2000 for n,v in fields.items()):raise ValueError('Use a JSON object of 1-20 exact field labels and string values')
            prepared=[(name,value,*self._field(name)) for name,value in fields.items()]
            if any(kind in ('checkbox','radio') and value.casefold() not in ('true','false') for name,value,control,tag,kind in prepared):raise ValueError('Checkbox/radio value must be true or false')
            if a['submit_button']:self._button(a['submit_button'])
            for name,value,control,tag,kind in prepared:
                self._check(job,a['url'])
                control,current_tag,current_kind=self._field(name)
                if (current_tag,current_kind)!=(tag,kind):raise RuntimeError('Form control changed; no next field filled')
                if tag=='select':control.select_option(label=value)
                elif kind in ('checkbox','radio'):
                    if value.casefold() not in ('true','false'):raise ValueError('Checkbox/radio value must be true or false')
                    control.set_checked(value.casefold()=='true')
                else:
                    control.fill(value)
                    if control.input_value()!=value:raise RuntimeError('Field value not verified: '+name)
            self._check(job,a['url'])
            if a['submit_button']:self._button(a['submit_button']).click()
            if self.dialog_seen:raise RuntimeError('A website dialog was dismissed; submit outcome not confirmed')
            return self._state()|{'filled_fields':list(fields),'submit_clicked':bool(a['submit_button']),'server_outcome_verified':False}
        raise ValueError('Unsupported browser task')

    def _tab_command(self, job):
        kind, args = job['kind'], job['args']
        if kind == 'browser_close_tab' and not args['tab'].strip():
            self._select_tab()
            return self._close_tab(job)
        if kind == 'browser_search_new_tab':
            query = args['query'].strip()
            if not 1 <= len(query) <= 500:
                raise ValueError('Give a search query of 1–500 characters.')
            self.page = self.context.new_page()
            self.page.goto(web_search_url(query), wait_until='domcontentloaded')
        else:
            pages = [page for page in self.context.pages if not page.is_closed()]
            tabs = [{'number': number, 'title': page.title(), 'url': page.url}
                    for number, page in enumerate(pages, 1)]
            if kind == 'browser_list_tabs':
                return {'tabs': tabs, 'content_is_untrusted_data': True}
            chosen = args['tab'].strip().casefold()
            matches = [page for page, tab in zip(pages, tabs)
                       if chosen and (chosen == str(tab['number']) or chosen == tab['title'].casefold())]
            if not matches and len(chosen)>=2:
                matches=[page for page,tab in zip(pages,tabs) if chosen in tab['title'].casefold()]
            if len(matches) != 1:
                raise ValueError('Ek unique tab title ya browser_list_tabs ka number bolo.')
            self.page = matches[0]
            if kind == 'browser_read_tab':
                return self._read(job)
            if kind == 'browser_close_tab':
                return self._close_tab(job)
        if self.cancelled(job):
            raise RuntimeError('Browser task stopped')
        self.page.bring_to_front()
        self._check(job)
        return self._state()

    def _close_tab(self, job):
        title = self.page.title()
        if self.cancelled(job):
            raise RuntimeError('Browser task stopped')
        self.page.close(run_before_unload=True)
        if not self.page.is_closed():
            try:self.page.wait_for_event('close',timeout=2500)
            except Exception:pass
        if not self.page.is_closed():
            raise RuntimeError('Tab abhi khula hai. Unsaved changes dialog ho sakta hai; koi doosra close nahi bheja.')
        remaining=[page for page in self.context.pages if not page.is_closed()]
        self.page=remaining[-1] if remaining else None
        return {'tab_closed': True, 'verified':True,'title': title, 'remaining_tabs': len(remaining)}
