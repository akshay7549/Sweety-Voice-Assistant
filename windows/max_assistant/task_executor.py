"""Direct execution of approved tasks; never substitute opening a settings panel."""
import datetime as dt
from zoneinfo import ZoneInfo
import json,os,subprocess,tempfile,threading,urllib.parse,uuid,zipfile
from pathlib import Path
from .action_catalog import ACTIONS
from . import file_tools,system_tools,research,integrations
from .vlc_playback import VlcPlayback

def json_value(text,kind,limit=20):
    value=json.loads(text)
    if not isinstance(value,kind) or len(value)>limit:raise ValueError('Invalid or oversized JSON arguments')
    return value

class TaskExecutor:
    def __init__(self,store,stop_event,*,scheduler=lambda:None,progress=lambda _:None,preview=None,selection=None,folder_context=None,actions=None):
        self.store=store;self.stop_event=stop_event;self.scheduler=scheduler;self.progress=progress;self.browser=None;self.lock=threading.Lock()
        self.vlc = VlcPlayback()
        from .file_workflow import FileWorkflow
        from .task_context import NavigationContext
        from .work_routine import WorkRoutine
        def no_preview(*args): raise RuntimeError('Desktop preview UI available nahi hai.')
        self.preview = preview or no_preview
        self.selection = selection or (lambda: None)
        self.folder_context = folder_context
        self.navigation = NavigationContext()
        self.actions = actions
        self.file_flow = FileWorkflow(lambda: Path(store.data['file_root']).resolve(), self.preview,
                                     navigator=self.navigate_folder,progress=progress)
        self.routine = WorkRoutine(store,self.routine_app,self.routine_folder,progress)

    def navigate_folder(self,value,workspace,cancelled=lambda:False,*,remember=True):
        from .folder_navigation import open_folder
        result=json.loads(open_folder(value,workspace,cancelled))
        if not result.get('verified'):raise RuntimeError('Folder verify nahi hua.')
        if remember:self.navigation.visit(result['path'])
        return result

    def routine_folder(self,value,cancelled):
        return self.navigate_folder(value,Path(self.store.data['file_root']).resolve(),cancelled)

    def routine_app(self,name,allow_launch,cancelled):
        from .core import Action
        from .platform_windows import WindowsActions,AppWindowNotFound
        actions=self.actions or WindowsActions(self.store)
        actions.stop_event=self.stop_event
        name={'browser':'chrome','google chrome':'chrome','notepad plus plus':'notepad++'}.get(name.casefold(),name)
        if name.casefold() in ('file explorer','explorer'):
            return self.routine_folder('This PC',cancelled)
        if name.casefold()=='calc':name='calculator'
        if cancelled():raise RuntimeError('Routine stopped.')
        try:target=actions.focus_app(name,read_only=True,wait_seconds=0,allow_multiple=True)
        except AppWindowNotFound:
            if not allow_launch:
                target=actions.focus_app(name,read_only=True,wait_seconds=6,allow_multiple=True)
            else:
                actions.execute(Action('open_app',{'app':name}))
                target=actions.focus_app(name,read_only=True,wait_seconds=6,allow_multiple=True)
        if cancelled():raise RuntimeError('Routine stopped.')
        actions.focus_app(name,wait_seconds=0,allow_multiple=True)
        return {'verified':True,'app':name,'hwnd':target['hwnd']}
    def close(self):
        if self.browser:self.browser.close()
        self.vlc.close()
    def execute(self,action,*,cancelled=lambda:False,window_target=None):
        from .feature_controls import require_action
        require_action(self.store.data,action)
        if action.kind not in ACTIONS:raise ValueError('Unsupported task')
        fields=ACTIONS[action.kind][1]
        if not isinstance(action.args,dict) or set(action.args)!=set(fields) or any(not isinstance(v,str) or len(v)>10000 for v in action.args.values()):raise ValueError('Invalid task fields')
        if self.stop_event.is_set():raise RuntimeError('Task stopped')
        root=Path(self.store.data['file_root']).resolve();a=action.args;k=action.kind
        def path(value,exists=True):return file_tools.inside(root,value,must_exist=exists)
        def output(value,folder=False):
            p=path(value,False)
            if not p.parent.is_dir():raise ValueError('Output parent folder missing')
            return p
        if k in ('run_work_routine','resume_work_routine'):
            result=self.routine.run(resume=k=='resume_work_routine',cancelled=lambda:self.stop_event.is_set() or cancelled())
        elif k == 'context_navigation':
            from .folder_navigation import THIS_PC
            from .file_workflow import fingerprint
            operation=a['operation']
            stopped=lambda:self.stop_event.is_set() or cancelled()
            self.progress('1/1 Context verify kar rahi hoon…')
            if operation in ('previous_folder','parent_folder') and self.folder_context:
                try:observed=self.folder_context()
                except ValueError:observed=None
                if isinstance(observed,dict) and observed.get('folder') and observed.get('path'):
                    self.navigation.visit(observed['path'])
            if operation=='previous_folder':
                target=self.navigation.previous()
                result=self.navigate_folder(target,root,stopped,remember=False)
                self.navigation.confirm_previous(result['path'])
            elif operation=='parent_folder':
                current=self.navigation.current()
                if current==THIS_PC:raise ValueError('This PC ka parent local folder nahi hai.')
                parent=Path(current).parent
                result=self.navigate_folder('This PC' if parent==Path(current) else str(parent),root,stopped)
            elif operation=='open_selection':
                selected=self.selection()
                if stopped():raise RuntimeError('Context task stopped.')
                if not isinstance(selected,dict) or not selected.get('path'):
                    raise ValueError('Ek file/folder Explorer mein select karo ya exact path bolo.')
                source=Path(selected['path'])
                if selected.get('folder'):
                    result=self.navigate_folder(str(source),root,stopped)
                else:
                    if source.is_symlink() or not source.is_file():raise ValueError('Selected file ab available nahi hai.')
                    digest=fingerprint(source)
                    result=self.preview(source,digest,stopped)
                    if not result.get('visible') or result.get('sha256')!=digest:raise RuntimeError('Selected file ka preview verify nahi hua.')
                    if stopped():raise RuntimeError('Context task stopped.')
                    self.navigation.visit(str(source.parent))
                    result={**result,'file':str(source),'verified':True}
            else:raise ValueError('Context operation invalid hai.')
            self.progress('1/1 Context task ready')
        elif k in ('find_and_show_file', 'resume_file_task'):
            result = self.file_flow.run(a.get('folder',''), a.get('query',''), resume=k=='resume_file_task',
                                        cancelled=lambda: self.stop_event.is_set() or cancelled())
        elif k == 'recent_activity':
            from .activity import Activity
            result = Activity(self.store.directory).recent(20)
        elif k == 'open_folder':
            self.progress('1/1 Folder khol rahi hoon…')
            result = self.navigate_folder(a['path'], root, lambda: self.stop_event.is_set() or cancelled())
            self.progress('1/1 Folder ready')
        elif k in ('browser_list_tabs','browser_select_tab','browser_close_tab','browser_read_tab'):
            from .chrome_tabs import tab_action,ChromeTabError
            existing=self.browser is not None and not self.browser.closed.is_set()
            operation='list' if k=='browser_list_tabs' else 'close' if k=='browser_close_tab' else 'read' if k=='browser_read_tab' else 'select'
            if existing and self.browser.headless:
                result=self.browser.call(k,a)
            else:
              try:
                result=tab_action(operation,a.get('tab',''),preferred=window_target,
                                  managed_profile=self.browser.directory if existing else None)
              except ChromeTabError as error:
                if existing and not error.attempted and error.profile_matches and not a.get('tab','').strip().isdigit():
                    result=self.browser.call(k,a)
                else:raise
              else:
                managed=result.pop('profile_matches',False)
                if k=='browser_read_tab':
                    if existing and managed:
                        result=self.browser.call('browser_read_current',{})
        elif k == 'browser_skip_ad':
            # Do not open a new blank browser when music is in an existing window.
            if self.browser is not None and not self.browser.closed.is_set():
                result = self.browser.call(k, a)
            else:
                result = system_tools.skip_music_ad()
        elif k.startswith('browser_'):
            with self.lock:
                if self.browser is None or self.browser.closed.is_set():
                    from .browser_workspace import BrowserWorkspace
                    self.browser=BrowserWorkspace(self.store.directory/'browser-workspace-chrome',self.stop_event)
            if k == 'browser_search_summary':
                if not self.store.data.get('device_access', {}).get('read', True):
                    raise PermissionError('Browser summary requires read access.')
                from .browser_summary import search_summary
                result = search_summary(self.browser, a['query'], os.environ.get('GEMINI_API_KEY', ''),
                                        self.store.data.get('model', 'gemini-3.5-flash-lite'),
                                        lambda: self.stop_event.is_set() or cancelled())
            else:
                result=self.browser.call(k,a)
        elif k in ('set_volume','set_brightness'):
            percent=int(a['percent'])
            if not 0<=percent<=100:raise ValueError('Percent must be 0-100')
            result=(system_tools.volume if k=='set_volume' else system_tools.brightness)(percent)
        elif k == 'open_settings_page':
            page = a['page'].strip().casefold()
            pages = {'display': 'ms-settings:display', 'sound': 'ms-settings:sound',
                     'wifi': 'ms-settings:network-wifi', 'bluetooth': 'ms-settings:bluetooth'}
            if page == 'chrome':
                from .platform_windows import open_chrome
                open_chrome('chrome://settings/')
            elif page in pages:
                os.startfile(pages[page])
            else:
                raise ValueError('Choose display, sound, wifi, bluetooth, or chrome.')
            result = f'{page.title()} settings kholne ka request bheja.'
        elif k=='music_playback':result=system_tools.music_playback(a['action'])
        elif k=='media_control':result=system_tools.media(a['key'])
        elif k == 'spotify_search':
            from .platform_windows import open_chrome

            query = a['query'].strip()
            if not 1 <= len(query) <= 300:
                raise ValueError('Spotify ke liye track, artist, ya playlist ka naam bolo.')
            open_chrome('https://open.spotify.com/search/' + urllib.parse.quote(query, safe=''))
            result = f'Spotify search results kholne ka request bheja: {query}'
        elif k=='power_action':result=system_tools.power(a['mode'])
        elif k=='computer_status':result=system_tools.snapshot()
        elif k=='hardware_health':result=system_tools.hardware()
        elif k in ('list_monitors', 'set_monitor_brightness'):
            from .displays import manage_brightness
            result = manage_brightness(a['monitor'], int(a['percent'])) if k == 'set_monitor_brightness' else manage_brightness()
        elif k == 'close_app':
            from .platform_windows import registered_executable

            result = system_tools.close_app(a['app'], preferred=window_target,
                                            registered=registered_executable(self.store, a['app']),
                                            cancelled=lambda: self.stop_event.is_set() or cancelled())
        elif k == 'list_added_apps':
            result = {'apps': sorted(self.store.data.get('apps', {}))}
        elif k == 'cleanup_system':
            target = a['target'].strip().casefold()
            stopped = lambda: self.stop_event.is_set() or cancelled()
            if target == 'temp':
                result = system_tools.clean_user_temp(stopped)
            elif target in ('edge', 'chrome'):
                result = system_tools.clean_browser_cache(target.title(), stopped)
            else:
                raise ValueError('Choose edge, chrome, or temp.')
        elif k == 'capture_screenshot':
            access = self.store.data.get('device_access', {})
            if not access.get('read', True) or not self.store.data['permissions'].get('files'):
                raise PermissionError('Screenshot requires screen read and file access.')
            if a['scope'] not in ('primary', 'all'):
                raise ValueError('Choose primary or all screens.')
            filename = f'Screenshot-{uuid.uuid4().hex[:12]}.png'
            if a['output']:
                destination = output(a['output'])
                if destination.suffix.casefold() != '.png':
                    raise ValueError('Screenshot output must end in .png.')
                result = system_tools.screenshot(destination, a['scope'] == 'all')
            else:
                folder = system_tools.pictures_screenshot_folder()
                try:
                    folder.mkdir(parents=True, exist_ok=True)
                    result = system_tools.screenshot(folder / filename, a['scope'] == 'all')
                except (FileNotFoundError, PermissionError) as error:
                    fallback = self.store.directory / 'Screenshots'
                    fallback.mkdir(exist_ok=True)
                    saved = system_tools.screenshot(fallback / filename, a['scope'] == 'all')
                    result = saved
        elif k in ('save_notepad_note', 'save_notepadpp_note'):
            from .platform_windows import WindowsActions, registered_executable

            plus = k == 'save_notepadpp_note'
            editor = 'Notepad++' if plus else 'Notepad'
            executable = registered_executable(self.store, 'notepad++') if plus else Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32' / 'notepad.exe'
            if plus and (executable is None or not executable.is_file() or executable.name.casefold() != 'notepad++.exe'):
                raise ValueError('Settings mein Notepad++ ki installed .exe add karo.')
            if not self.store.data.get('device_access', {}).get('read', True):
                raise PermissionError('Note verification requires file read access.')
            if not self.store.data['permissions'].get('apps', False) or not self.store.data.get('device_access', {}).get('execute', True):
                raise PermissionError(f'Opening {editor} requires app access.')
            destination = Path(a['path'])
            if plus and not destination.is_absolute() and destination.parts and destination.parts[0].casefold() == 'desktop':
                destination = system_tools.windows_user_folder(0x10).joinpath(*destination.parts[1:])
            note = output(destination)
            if note.suffix.casefold() != '.txt':
                raise ValueError('Choose a new .txt filename.')
            data = a['text'].encode('utf-8')
            with tempfile.TemporaryDirectory(prefix='.sweety-note-', dir=note.parent) as temp:
                staged = Path(temp) / 'note.txt'
                staged.write_bytes(data)
                if self.stop_event.is_set() or cancelled():
                    raise RuntimeError('Note stopped before saving.')
                os.rename(staged, note)
            if note.read_bytes() != data:
                raise RuntimeError('Saved note contents could not be verified.')
            if self.stop_event.is_set() or cancelled():
                raise RuntimeError(f'Note saved and verified at {note}. Opening stopped.')
            try:
                subprocess.Popen([str(executable), str(note)])
            except OSError:
                raise RuntimeError(f'Note saved and verified at {note}. {editor} did not open.') from None
            result = {'file': str(note), 'contents_verified': True, 'notepad_open_requested': True}
            if plus:
                def is_note(title):
                    active_file = Path(title.removesuffix(' - Notepad++'))
                    return active_file in (note, Path(note.name))

                try:
                    WindowsActions(self.store).focus_app('notepad++', read_only=True, title_matches=is_note)
                except ValueError:
                    raise RuntimeError(f'Note saved and verified at {note}. Notepad++ tab could not be verified.') from None
                result['notepad_open_verified'] = True
        elif k == 'vlc_playback':
            from .platform_windows import registered_executable

            executable = registered_executable(self.store, 'vlc')
            if executable is None or not executable.is_file() or executable.name.casefold() != 'vlc.exe':
                raise ValueError('Settings mein VLC ki installed .exe add karo.')
            media = path(a['path']) if a['path'] else None
            if media is not None and (not self.store.data['permissions'].get('files', False) or
                                      not self.store.data.get('device_access', {}).get('read', True)):
                raise PermissionError('Playing a local file requires file read access.')
            if media is not None and (not media.is_file() or media.suffix.casefold() not in {'.avi', '.mkv', '.mp4', '.mov', '.webm', '.wmv', '.m4v'}):
                raise ValueError('Existing local video file select karo.')
            result = self.vlc.change(executable, a['action'], media, lambda: self.stop_event.is_set() or cancelled())
        elif k == 'show_file':
            source = path(a['path'])
            if not source.is_file() or source.suffix.casefold() not in {
                '.png', '.jpg', '.jpeg', '.bmp', '.gif', '.webp', '.txt', '.pdf', '.docx', '.xlsx', '.pptx',
            }:
                raise ValueError('Choose a supported workspace document or image.')
            os.startfile(str(source))
            result = f'Windows viewer mein {source.name} kholne ka request bheja.'
        elif k == 'find_pc_files':
            result = file_tools.search_user_files(a['query'], lambda: self.stop_event.is_set() or cancelled())
        elif k=='defender_scan':
            if a['path'] and (not self.store.data['permissions'].get('files') or not self.store.data.get('device_access', {}).get('read', True)):
                raise PermissionError('Workspace scan requires file read access.')
            result=system_tools.defender(str(path(a['path'])) if a['path'] else '')
        elif k=='wifi_action':result=system_tools.wifi(a['action'],a['profile'])
        elif k=='set_wallpaper':result=system_tools.wallpaper(path(a['path']))
        elif k=='find_files':result=file_tools.search_files(root,a['query'])[:100]
        elif k=='find_duplicates':result=file_tools.duplicates(path(a['folder']),self.stop_event.is_set)
        elif k=='zip_create':result=file_tools.zip_folder(root,a['folder'],output(a['output']))
        elif k=='zip_extract':result=file_tools.extract_zip(root,a['source'],output(a['output']))
        elif k=='zip_inspect':
            with zipfile.ZipFile(path(a['source'])) as archive:
                entries = archive.infolist()
                result = {'entry_count': len(entries), 'truncated': len(entries) > 50,
                          'entries': [{'name': item.filename[:200], 'size_bytes': item.file_size,
                                       'directory': item.is_dir()} for item in entries[:50]]}
        elif k=='document_read':result=file_tools.document_text(path(a['path']))[:12000]
        elif k=='document_find':result=file_tools.document_search(path(a['path']),a['query'],self.store.directory/'document-search.db')
        elif k=='pdf_merge':
            files=json_value(a['files_json'],list)
            if not files or not all(isinstance(p,str) for p in files):raise ValueError('PDF paths required')
            result=file_tools.pdf_merge([path(p) for p in files],output(a['output']))
        elif k=='pdf_split':result=file_tools.pdf_split(path(a['source']),output(a['output']))
        elif k=='excel_edit':result=file_tools.excel_edit(path(a['source']),output(a['output']),a['operation'],a['data'])
        elif k=='convert_image':result=file_tools.image_convert(path(a['source']),output(a['output']))
        elif k == 'office_to_pdf':
            from .office_export import export_pdf

            if not self.store.data.get('device_access', {}).get('read', True):
                raise PermissionError('Office-to-PDF requires file read access.')
            result = export_pdf(root, a['source'], a['output'],
                                cancelled=lambda: self.stop_event.is_set() or cancelled())
        elif k in ('generate_image', 'generate_gemini_image'):
            folder = path(a['folder'])
            if not folder.is_dir():
                raise ValueError('Choose an existing workspace output folder.')

            def check_image_output():
                if self.stop_event.is_set() or cancelled():
                    raise RuntimeError('Image generation stopped before saving.')
                if Path(self.store.data['file_root']).resolve() != root:
                    raise RuntimeError('Workspace changed.')
                if not self.store.data['permissions'].get('files', False) or not self.store.data.get('device_access', {}).get('write', True):
                    raise PermissionError('File write access is off.')
                file_tools.inside(root, folder)

            check_image_output()
            if k == 'generate_image':
                filename = integrations.stable_diffusion(a['prompt'], a['width'], a['height'], folder, before_save=check_image_output)
            else:
                filename = integrations.gemini_image(os.environ.get('GEMINI_API_KEY', ''), a['prompt'], a['aspect_ratio'], folder, before_save=check_image_output)
            result = {'png': filename}
        elif k in ('research_report', 'research_pdf'):
            urls=json_value(a['source_urls_json'],list,6)
            if not all(isinstance(u,str) for u in urls):raise ValueError('Source URLs must be strings')
            destination=path(a['output_folder']);
            if not destination.is_dir():raise ValueError('Choose an existing output folder')
            stopped = lambda: self.stop_event.is_set() or cancelled()
            if k == 'research_pdf':
                access = self.store.data.get('device_access', {})
                if not access.get('read', True) or not access.get('execute', True):
                    raise PermissionError('Research PDF requires read and execute access.')
                if not os.environ.get('GEMINI_API_KEY'):
                    raise RuntimeError('Research ke liye Gemini key chahiye.')
            report=research.generate(a['topic'],a.get('kind','College report'),urls,os.environ.get('GEMINI_API_KEY',''),search='bing' if not urls else False,progress=self.progress,cancelled=stopped)
            if stopped():raise RuntimeError('Report stopped before export')
            result=research.export(report,destination)
            if k == 'research_pdf':
                from .office_export import export_pdf
                pdf = Path(result['folder']) / 'report.pdf'
                try:
                    result.update(export_pdf(root, result['docx'], pdf, cancelled=stopped))
                except Exception as error:
                    raise RuntimeError(f'Word report saved at {result["docx"]}. PDF export failed: {error}') from error
                if stopped():
                    raise RuntimeError(f'Verified PDF saved at {pdf}. Opening stopped.')
                try:
                    os.startfile(str(pdf))
                except OSError:
                    raise RuntimeError(f'Verified PDF saved at {pdf}. Viewer did not open.') from None
                result['viewer_open_requested'] = True
        elif k=='generate_project':
            destination=path(a['output_folder'])
            if not destination.is_dir():raise ValueError('Choose an existing output folder')
            value=integrations.ai_code(os.environ.get('GEMINI_API_KEY',''),a['brief'],'website' if a['language'].casefold() in ('html','website') else 'build',language=a['language'])
            if self.stop_event.is_set():raise RuntimeError('Project stopped before saving')
            result={'folder':integrations.save_project(value,destination),'executed':False,'explanation':value['explanation']}
        elif k == 'review_code_file':
            source = path(a['path'])
            operation = a['operation']
            languages = {'.py':'Python', '.js':'JavaScript', '.html':'HTML', '.css':'CSS', '.java':'Java'}
            language = languages.get(source.suffix.casefold())
            if operation not in ('explain', 'fix') or not language or not source.is_file() or source.stat().st_size > 35000:
                raise ValueError('Choose one supported code file up to 35 KB and explain or fix.')
            prompt = 'Reply in concise Hinglish. Put the proposed change or relevant code in the explanation. ' + a['brief']
            if self.stop_event.is_set() or cancelled():
                raise RuntimeError('Code review stopped.')
            text = source.read_text(encoding='utf-8-sig')
            try:
                answer = integrations.ai_code(os.environ.get('GEMINI_API_KEY',''), prompt, 'explain', text, language=language)
            except Exception as error:
                if getattr(error, 'code', None) in (429, 503):
                    raise RuntimeError('Gemini busy hai ya quota limit aa gayi. Thodi der baad dobara bolo.') from None
                raise RuntimeError('Code review nahi mili. Gemini setup check karo.') from None
            if self.stop_event.is_set() or cancelled():
                raise RuntimeError('Code review stopped.')
            result = integrations.code_review_text(answer)
        elif k=='set_reminder':
            from .reminders import create_reminder
            scheduler=self.scheduler()
            if scheduler is None:raise RuntimeError('Reminder service unavailable')
            result=create_reminder(scheduler,a['text'],a['when'],a['repeat'],a['timezone'] or self.store.data.get('reminder_timezone','Asia/Kolkata'))
        elif k=='cancel_reminder':
            scheduler=self.scheduler()
            if scheduler is None:raise RuntimeError('Reminder service unavailable')
            matches=[row for row in scheduler.list() if row['enabled'] and row['kind']=='reminder' and (row['id']==a['title'] or row['title'].casefold()==a['title'].strip().casefold())]
            if len(matches)!=1:raise ValueError('Ek exact reminder nahi mila. Reminders dikhao bolkar sahi title ya ID dein.')
            if not scheduler.cancel_pending(matches[0]['id']):raise ValueError('Reminder ab pending nahi hai.')
            result={'cancelled':matches[0]['id'],'text':matches[0]['title']}
        elif k=='remind_after':
            scheduler=self.scheduler()
            if scheduler is None:raise RuntimeError('Reminder service unavailable')
            result={'reminder_id':scheduler.add(a['text'],'reminder',{'text':a['text']},delay_minutes=float(a['minutes'])),'text':a['text']}
        elif k in ('schedule_task', 'list_scheduled_tasks', 'cancel_scheduled_task'):
            scheduler = self.scheduler()
            if scheduler is None:
                raise RuntimeError('Task scheduler unavailable.')
            if k == 'list_scheduled_tasks':
                result = [
                    {'id': row['id'], 'title': row['title'], 'kind': row['kind'],
                     'due_local': dt.datetime.fromtimestamp(row['next'],ZoneInfo(json.loads(row['args']).get('_timezone','Asia/Kolkata'))).isoformat(timespec='seconds'),
                     'repeat':json.loads(row['args']).get('_repeat',row['cron'] or 'once'),
                     'timezone':json.loads(row['args']).get('_timezone','Asia/Kolkata')}
                    for row in scheduler.list() if row['enabled']
                ][:50]
            elif k == 'cancel_scheduled_task':
                if not scheduler.cancel_pending(a['id']):
                    raise ValueError('Is ID ka pending task nahi mila. Task shayad chal chuka ho.')
                result = {'cancelled': a['id']}
            else:
                kind, value = a['kind'], a['value'].strip()
                category = 'apps' if kind == 'open_app' else 'system'
                if not self.store.data['permissions'].get(category, False) or not self.store.data.get('device_access', {}).get('execute', True):
                    raise PermissionError('Scheduled action ka execute access off hai.')
                if kind == 'open_app':
                    args, title = {'app': value}, f'Open {value}'
                elif kind == 'set_volume':
                    args, title = {'percent': int(value)}, f'Volume {int(value)}%'
                elif kind == 'lock' and not value:
                    args, title = {}, 'Lock screen'
                else:
                    raise ValueError('Choose open_app, set_volume, or lock.')
                minutes = float(a['minutes'])
                identity = scheduler.add(title, kind, args, delay_minutes=minutes)
                result = {'scheduled': title, 'minutes': minutes, 'id': identity,
                          'runs_while': 'Sweety is running and unpaused'}
        else:raise ValueError('Task not connected')
        return result if isinstance(result,str) else json.dumps(result,ensure_ascii=False,default=str)[:18000]
