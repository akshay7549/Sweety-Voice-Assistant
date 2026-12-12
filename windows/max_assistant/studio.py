"""Sweety desktop dashboard. Every action is explicit and reports its actual result."""
import ast,datetime as dt,json,os,shutil,subprocess,threading,time,urllib.parse,uuid
from pathlib import Path
import tkinter as tk
from tkinter import ttk,filedialog,messagebox,simpledialog
from .avatar import Avatar,GESTURES
from .personality import clean_name
from . import vault,web_reader,research,file_tools,system_tools,integrations
from .scheduler import Scheduler
from .platform_windows import open_chrome

BG='#0d1422';FG='#e8f1ff';MUTED='#9fadc4';ACCENT='#6dd7e5'

class ToolWindow:
    def __init__(self,studio,title,note=''):
        self.studio=studio;self.app=studio.app;self.fields={};self.buttons=[];self.last=None
        self.feature_tool=getattr(studio,'_feature_tool','')
        self.feature_tool={'WhatsApp contacts & calling':'whatsapp','SMTP email':'email','Stable Diffusion images':'images',
            'Office to PDF':'office','Compare product pages':'comparison','Reminders':'reminders',
            'Tasks & reminders':'tasks','Secure file vault':'vault','Web reader':'web',
            'Files, PDF & Excel':'files','System control & security':'system','Research & presentation studio':'research',
            'Code & website builder':'code','Website template editor':'website','Connected services':'services'}.get(title,self.feature_tool)
        self.window=tk.Toplevel(self.app.root);self.window.title('Sweety / '+title);self.window.geometry('960x760');self.window.configure(bg=BG)
        ttk.Label(self.window,text=title,font=('Segoe UI',20,'bold')).pack(anchor='w',padx=22,pady=(18,8))
        if note:ttk.Label(self.window,text=note,wraplength=900).pack(anchor='w',padx=22,pady=(0,12))
        self.form=ttk.Frame(self.window,padding=12);self.form.pack(fill='x',padx=10)
        self.actions=ttk.Frame(self.window,padding=8);self.actions.pack(fill='x',padx=14)
        self.output=tk.Text(self.window,wrap='word',height=12,bg='#090e18',fg=FG,insertbackground=FG,font=('Consolas',10),padx=14,pady=12)
        self.output.pack(fill='both',expand=True,padx=22,pady=(5,20))
    def field(self,name,value='',choices=None,secret=False,multiline=False,pick=None):
        row=ttk.Frame(self.form);row.pack(fill='x',pady=3)
        ttk.Label(row,text=name,width=20).pack(side='left',anchor='n')
        if multiline:
            box=tk.Text(row,height=4,bg='#182235',fg=FG,insertbackground=FG,wrap='word');box.insert('1.0',value);box.pack(side='left',fill='x',expand=True);self.fields[name]=box
        else:
            var=tk.StringVar(value=value);self.fields[name]=var
            box=ttk.Combobox(row,textvariable=var,values=choices,state='readonly') if choices else ttk.Entry(row,textvariable=var,show='•' if secret else '')
            box.pack(side='left',fill='x',expand=True)
            if pick:
                def choose():
                    result=filedialog.askdirectory(parent=self.window) if pick=='folder' else filedialog.asksaveasfilename(parent=self.window) if pick=='save' else filedialog.askopenfilename(parent=self.window)
                    if result:var.set(result)
                ttk.Button(row,text='Browse',command=choose).pack(side='right',padx=4)
        return self.fields[name]
    def values(self):return {k:(v.get('1.0','end-1c') if isinstance(v,tk.Text) else v.get()) for k,v in self.fields.items()}
    def show(self,value):
        self.last=value;self.output.delete('1.0','end');self.output.insert('1.0',json.dumps(value,ensure_ascii=False,indent=2,default=str) if isinstance(value,(dict,list)) else str(value))
    def button(self,label,callback):
        def guarded():
            from .feature_controls import require_studio
            try:
                if not label.startswith('Stop'):require_studio(self.app.store.data,self.feature_tool)
            except PermissionError as error:self.show(str(error));return
            return callback()
        b=ttk.Button(self.actions,text=label,command=guarded);b.pack(side='left',padx=3,pady=3);return b
    def go(self,label,fn,confirmation=None):
        def start():
            from .feature_controls import require_studio
            try:require_studio(self.app.store.data,self.feature_tool)
            except PermissionError as error:self.show(str(error));return
            if self.app.actions.stop_event.is_set():self.show('Sweety paused hai. Assistant tab mein Resume dabaiye.');return
            values=self.values()
            if label=='Send email':
                from .feature_controls import require_action
                from .core import Action
                try:require_action(self.app.store.data,Action('email_send_draft'))
                except PermissionError as error:self.show(str(error));return
            if confirmation and self.app.store.data.get('confirm_every_task', True) and not messagebox.askyesno('Sweety',confirmation(values) if callable(confirmation) else confirmation,parent=self.window):return
            generation=self.app.epoch
            self.show('Working…');button.configure(state='disabled')
            def work():
                try:
                    require_studio(self.app.store.data,self.feature_tool)
                    value=fn(values)
                except Exception as error:
                    # External SDK exceptions may contain credential URLs; only safe local errors are detailed.
                    code=getattr(error,'code',None)
                    reason={429:'Provider quota/rate limit; check your API account.',503:'Provider busy; retry later.',404:'Configured provider/model not available.',403:'Provider access denied; check key permissions.'}.get(code)
                    value=('Failed: '+reason) if reason else ('Failed: '+str(error)) if type(error).__module__.startswith(('builtins','max_assistant')) else 'Failed: '+type(error).__name__+'. Check provider/account/permissions.'
                def complete():
                    if not self.window.winfo_exists():return
                    button.configure(state='normal');self.show('Task stopped; check any already-created files.' if self.app.epoch!=generation else value)
                self.app.ui(complete)
            threading.Thread(target=work,daemon=True,name='max-el-tool').start()
        button=self.button(label,start);return button

class Studio:
    def __init__(self,app,parent):
        self.app=app;self.parent=parent;self.closed=False
        head=ttk.Frame(parent,padding=20);head.pack(fill='x')
        ttk.Label(head,text='SWEETY',font=('Segoe UI',28,'bold'),foreground=FG).pack(side='left')
        ttk.Label(head,text='PERSONAL DESKTOP  /  VOICE · VISION · TOOLS',foreground=ACCENT).pack(side='left',padx=25)
        ttk.Button(head,text='Workspace',command=self.workspace).pack(side='right')
        ttk.Button(head,text='Updates',command=self.open_updates).pack(side='right',padx=6)
        main=ttk.Frame(parent,padding=16);main.pack(fill='both',expand=True)
        left=ttk.Frame(main,width=320);left.pack(side='left',fill='y',padx=(0,20));left.pack_propagate(False)
        self.avatar=Avatar(left);self.avatar.configure(height=240);self.avatar.pack(fill='x')
        self.profile_label=ttk.Label(left,text=app.store.data.get('assistant_name','Sweety')+' · Hinglish companion',font=('Segoe UI',13,'bold'));self.profile_label.pack(pady=10)
        gestures=ttk.Frame(left);gestures.pack(fill='x')
        for i,name in enumerate(GESTURES):ttk.Button(gestures,text=name.title(),command=lambda n=name:self.avatar.gesture(n)).grid(row=i//2,column=i%2,padx=3,pady=3,sticky='ew')
        gestures.columnconfigure((0,1),weight=1)
        ttk.Label(left,text='Lip sync uses Gemini Live audio.\n8 original gesture animations.\nWake words: Hey Sweety / Bolo Sweety.',wraplength=290,foreground=MUTED).pack(pady=16)
        right=ttk.Frame(main);right.pack(side='left',fill='both',expand=True)
        cards=[('Voice & identity','Natural Hinglish, display names and Live settings','voice'),('Secure vault','Password encryption, folder lock, hide / unhide','vault'),('Research & PPT','Source-backed drafts, DOCX and slide decks','research'),('Web reader','URL paragraphs, tables and links','web'),('Code & websites','Explain, fix, build and review source','code'),('Files & documents','PDF, ZIP, Excel, images and organization','files'),('System & security','Power, Wi-Fi, Defender and process monitor','system'),('Connected services','Email, markets, shopping, music and images','services'),('Tasks & reminders','Timers, cron jobs and pending actions','tasks')]
        for i,(title,desc,key) in enumerate(cards):
            card=tk.Frame(right,bg='#172237',highlightthickness=1,highlightbackground='#263b55',padx=16,pady=14)
            card.grid(row=i//3,column=i%3,sticky='nsew',padx=6,pady=6)
            tk.Label(card,text=title,bg='#172237',fg=FG,font=('Segoe UI',12,'bold'),anchor='w',wraplength=190).pack(fill='x')
            tk.Label(card,text=desc,bg='#172237',fg=MUTED,font=('Segoe UI',10),anchor='w',justify='left',wraplength=190).pack(fill='x',pady=8)
            ttk.Button(card,text='Open →',command=lambda k=key:self.open(k)).pack(anchor='w')
        for i in range(3):right.columnconfigure(i,weight=1);right.rowconfigure(i,weight=1)
        self.scheduler=Scheduler(app.store.directory/'scheduler.db',self.scheduled)
        app.status.trace_add('write',lambda *_:self.avatar.set_state(app.status.get()) if not self.closed else None)
    @property
    def root(self):return Path(self.app.store.data['file_root'])
    def output_dir(self,name):p=self.root/name;p.mkdir(parents=True,exist_ok=True);return p
    def workspace(self):
        folder=filedialog.askdirectory(parent=self.app.root,title='Choose folder Sweety may manage')
        if folder:
            self.app.store.data['file_root']=folder;self.app.store.save();self.app.actions.file_root=Path(folder).resolve()
            self.app.append('Sweety','Workspace: '+folder)
    def open(self,tool,query=''):
        from .feature_controls import require_studio
        try:require_studio(self.app.store.data,tool)
        except PermissionError as error:self.app.append('Sweety',str(error));return
        self._feature_tool=tool
        self.app.root.deiconify();self.app.tabs.select(self.parent)
        return getattr(self,'open_'+tool)() if not query else getattr(self,'open_'+tool)(query)
    def open_updates(self):
        from . import updates
        from .branding import VERSION
        w=ToolWindow(self,'Sweety updates','Official GitHub releases. Download checks SHA-256; setup runs only when you open it. Quit Sweety before installing.')
        w.field('Download folder',str(Path.home()/'Downloads'),pick='folder')
        enabled=tk.BooleanVar(value=self.app.store.data.get('check_updates_on_startup',True))
        def save_auto():
            self.app.store.data['check_updates_on_startup']=enabled.get();self.app.store.save()
        ttk.Checkbutton(w.form,text='Check official releases automatically after startup (once daily)',variable=enabled,command=save_auto).pack(anchor='w',pady=8)
        w.go('Check for updates',lambda _:updates.check(VERSION))
        def download(values):
            return updates.download(updates.check(VERSION),values['Download folder'],
                                    cancelled=self.app.actions.stop_event.is_set,progress=self.app.update_task_progress)
        w.go('Download verified update',download)
    def open_voice(self):
        w=ToolWindow(self,'Voice & identity','Custom names affect conversation/display. Wake phrases remain Hey Sweety / Bolo Sweety. Key values stay hidden.')
        w.field('Assistant name',self.app.store.data.get('assistant_name','Sweety'));w.field('Your name',self.app.store.data.get('owner_name',''))
        w.field('Style',self.app.store.data.get('conversation_style','friendly'),choices=['friendly','calm','concise'])
        def save():
            d=w.values()
            try:
                self.app.store.data.update(assistant_name=clean_name(d['Assistant name'],'Sweety'),owner_name=clean_name(d['Your name'],''),conversation_style=d['Style']);self.app.store.save()
                self.profile_label.configure(text=self.app.store.data['assistant_name']+' · Hinglish companion');w.show('Saved. New identity applies to the next conversation session.')
            except Exception as e:w.show(str(e))
        w.button('Save identity',save);w.button('Reload saved key',lambda:w.show(self.app.refresh_credential()))
        w.button('Start Live',self.app.start_live);w.button('Stop Live',self.app.stop_live)
        w.button('Voice profile (experimental)',self.open_voice_profile)
        w.show('Native Live voice + local task control. Avatar lip sync follows the played native audio.\nOwner voice matching can filter spoken tasks. Vaults still require their password.')
    def open_voice_profile(self):
        from . import voice_profile
        import tempfile
        w=ToolWindow(self,'Experimental voice profile','Enroll three 3–5 second voice samples before using spoken device commands. Matching can accept recordings, synthetic speech or similar voices. Windows login and vault passwords are separate.')
        def capture(enrollment):
            if self.app.live and self.app.live.running:raise ValueError('Stop Gemini Live before voice profile recording')
            with tempfile.TemporaryDirectory(prefix='max-el-voice-') as directory:
                paths=[]
                for i in range(3 if enrollment else 1):
                    if self.app.actions.stop_event.is_set():raise RuntimeError('Cancelled')
                    path=Path(directory)/f'sample-{i}.wav'
                    self.app.ui(lambda n=i:w.show(f'After the beep, speak your phrase. Sample {n+1}.') if w.window.winfo_exists() else None)
                    with self.app.voice.pause_wake():self.app.voice.offline.record(path,lambda:self.app.actions.stop_event.is_set(),lambda _:None)
                    paths.append(path)
                return voice_profile.enroll(paths) if enrollment else voice_profile.verify(paths[0])
        w.go('Record three enrollment samples',lambda d:capture(True),confirmation='Record 3 voice samples locally now? Keep Gemini Live stopped first.')
        w.go('Record verification sample',lambda d:capture(False),confirmation='Record one local voice sample now?')
    def open_vault(self):
        w=ToolWindow(self,'Secure file vault','AES-256-GCM + scrypt password encryption. Keep your password: there is no recovery backdoor. Lock removes originals only after archive verification. Hiding is not encryption.')
        w.field('Source folder',str(self.root),pick='folder');w.field('Vault file',str(self.root/'private.maxvault'),pick='save');w.field('Restore NEW folder',str(self.root/'Restored'),pick='save')
        def password(confirm=False):
            p=simpledialog.askstring('Vault password','Password (10+ characters):',show='•',parent=w.window)
            if p is None:return None
            if confirm and p!=simpledialog.askstring('Confirm password','Repeat password:',show='•',parent=w.window):messagebox.showerror('Vault','Passwords do not match',parent=w.window);return None
            return p
        def encrypt(remove):
            d=w.values()
            if remove and self.app.store.data.get('confirm_every_task', True) and not messagebox.askyesno('Lock folder','Close all editing apps first. After encryption + verification, original files in this exact folder will be removed:\n'+d['Source folder']+'\n\nKeep your vault password and backup. Continue?',parent=w.window):return
            p=password(True)
            if p is not None:self.background(w,lambda:vault.encrypt_folder(d['Source folder'],d['Vault file'],p,remove))
        def unlock():
            d=w.values();p=password()
            if p is not None:self.background(w,lambda:vault.unlock_folder(d['Vault file'],d['Restore NEW folder'],p))
        w.button('Encrypt copy',lambda:encrypt(False));w.button('Lock folder',lambda:encrypt(True));w.button('Unlock / restore',unlock)
        w.go('Hide source',lambda d:vault.set_hidden(d['Source folder'],True));w.go('Unhide source',lambda d:vault.set_hidden(d['Source folder'],False))
    def background(self,w,fn):
        from .feature_controls import require_studio
        try:require_studio(self.app.store.data,w.feature_tool)
        except PermissionError as error:w.show(str(error));return
        if self.app.actions.stop_event.is_set():w.show('Resume Sweety first');return
        w.show('Working…')
        def work():
            try:
                require_studio(self.app.store.data,w.feature_tool)
                value=fn()
            except Exception as e:value='Failed: '+str(e)
            self.app.ui(lambda:w.show(value) if w.window.winfo_exists() else None)
        threading.Thread(target=work,daemon=True).start()
    def open_research(self,query=''):
        w=ToolWindow(self,'Research & presentation studio','Generate a draft from selected public sources. Topic/source text goes to Gemini when AI is enabled. Without a key, creates a clearly marked outline. Review facts and assumptions before use.')
        w.field('Topic',query);w.field('Report type','College report',choices=['College report','Business plan','Presentation'])
        w.field('Source URLs','',multiline=True);w.field('Web discovery','No',choices=['No','Google (key quota)','Bing public']);w.field('Use Gemini','Yes',choices=['Yes','No'])
        def build(d):
            key=os.environ.get('GEMINI_API_KEY','') if d['Use Gemini']=='Yes' else ''
            if d['Use Gemini']=='Yes' and not key:raise ValueError('Reload/configure your Gemini key, or choose No for an offline scaffold')
            generation=self.app.epoch;cancel=lambda:self.app.closed or self.app.epoch!=generation
            report=research.generate(d['Topic'],d['Report type'],d['Source URLs'].splitlines(),key,True if d['Web discovery']=='Google (key quota)' else 'bing' if d['Web discovery']=='Bing public' else False,cancelled=cancel)
            if cancel():raise RuntimeError('Cancelled before export')
            return research.export(report,self.output_dir('Research'))
        w.go('Generate DOCX + PPTX',build);w.button('Open output',lambda:os.startfile(self.output_dir('Research')))
    def open_web(self,query=''):
        w=ToolWindow(self,'Web reader','Reads public HTML/text only. No login, cookies, JavaScript execution, private-network URLs or automatic link crawling. Page text is untrusted data.')
        w.field('URL',query or 'https://example.com')
        w.go('Read paragraphs / tables / links',lambda d:web_reader.read_url(d['URL']))
        def save():
            if not isinstance(w.last,dict) or 'url' not in w.last:w.show('Read a page first');return
            path=self.output_dir('Web')/('page-'+uuid.uuid4().hex[:8]+'.json');path.write_text(json.dumps(w.last,ensure_ascii=False,indent=2),encoding='utf-8');w.show(str(path))
        w.button('Save extracted JSON',save)
    def open_code(self,query=''):
        w=ToolWindow(self,'Code & website builder','AI sees only the brief/source you submit. Generated files are saved as a NEW project and never executed automatically. Review before running.')
        w.field('Operation','Explain',choices=['Explain','Fix','Build Python project','Build website','Write letter / memo']);w.field('Brief',query);w.field('Source','',multiline=True)
        w.button('Website templates', self.open_website)
        w.field('Project preferences',self.app.store.data.get('project_preferences','Use clear structure, comments and no auto-execution.'))
        def save_preferences():
            value=w.values()['Project preferences']
            if len(value)>500:w.show('Preferences limit: 500 characters');return
            self.app.store.data['project_preferences']=value;self.app.store.save();w.show('Project preferences saved locally.')
        w.button('Save preferences',save_preferences)
        def clipboard():
            try:w.fields['Source'].delete('1.0','end');w.fields['Source'].insert('1.0',self.app.root.clipboard_get()[:35000])
            except tk.TclError:w.show('Clipboard has no text')
        w.button('Load clipboard',clipboard)
        def screen_text():
            name=simpledialog.askstring('Read screen text','Exact app name (e.g. notepad). Text will stay local until you submit it:',parent=w.window)
            if not name:return
            def read():
                self.app.actions.focus_app(name);return self.app.vision.read(self.app.actions)
            self.background(w,read)
        w.button('Read app OCR locally',screen_text)
        def use_output():
            if isinstance(w.last,str):w.fields['Source'].delete('1.0','end');w.fields['Source'].insert('1.0',w.last[:35000])
        w.button('Use OCR/output as source',use_output)
        w.go('Validate Python syntax',lambda d:ast.dump(ast.parse(d['Source']),indent=2)[:25000])
        def generate(d):
            value=integrations.ai_code(os.environ.get('GEMINI_API_KEY',''),d['Brief']+'\nOwner project preferences: '+d['Project preferences'],d['Operation'],d['Source'])
            if value['files']:return {'project':integrations.save_project(value,self.output_dir('Projects')),'explanation':value['explanation']}
            return value
        w.go('Generate / explain with Gemini',generate)
        def vscode():
            path=w.last.get('project') if isinstance(w.last,dict) else str(self.output_dir('Projects'))
            code=shutil.which('code.cmd') or shutil.which('code')
            if not code:w.show('Install VS Code with its code CLI on PATH');return
            subprocess.Popen([code,path],creationflags=0x08000000);w.show('VS Code workspace opened: '+path)
        w.button('Open project in VS Code',vscode)
        def vscode_tasks():
            code=shutil.which('code.cmd') or shutil.which('code')
            if not code:w.show('Install VS Code and enable its code CLI');return
            project=w.last.get('project') if isinstance(w.last,dict) else str(self.output_dir('Projects'))
            subprocess.Popen([code,'--folder-uri',Path(project).resolve().as_uri(),'--command','workbench.action.tasks.runTask'],creationflags=0x08000000)
            w.show('VS Code task picker requested. Review/select the project task in VS Code; no task was auto-approved.')
        w.button('VS Code task picker',vscode_tasks)
    def open_website(self):
        from .website_canvas import THEMES, export_page, make_page, preview_page

        w = ToolWindow(self, 'Website template editor')
        w.field('Template', 'Portfolio', choices=tuple(THEMES))
        w.field('Site name', 'My website')
        w.field('Headline', 'Welcome to my website')
        w.field('Hero image', '', pick='file')
        w.field('Intro', '', multiline=True)
        w.field('Section heading', 'About')
        w.field('Section text', '', multiline=True)

        def render(fields):
            image = file_tools.inside(self.root, fields['Hero image']) if fields['Hero image'].strip() else None
            return make_page(fields['Template'], fields['Site name'], fields['Headline'],
                             fields['Intro'], fields['Section heading'], fields['Section text'], image)

        def preview(fields):
            page = export_page(self.output_dir('Website Previews'), 'preview', preview_page(render(fields)))
            open_chrome(page.as_uri())
            return f'Chrome mein desktop aur mobile preview khola.\n{page}'

        def export(fields):
            page = export_page(self.output_dir('Websites'), fields['Site name'], render(fields))
            return f'Website export ho gayi.\n{page}'

        w.go('Preview desktop and mobile', preview)
        w.go('Export HTML', export)

    def open_files(self):
        w=ToolWindow(self,'Files, PDF & Excel','Write operations are scoped to Workspace. Outputs must be NEW paths. Organize/rename actions show a preview before Apply. Choose Workspace on the dashboard to manage another folder.')
        w.field('Operation','Search',choices=['Search','Duplicates','Organize preview','Rename preview','ZIP folder','Inspect ZIP','Extract ZIP','Read document','Search document','Merge PDFs','Split PDF','Excel append','Excel sum','Excel bold','Excel sort','Convert image'])
        w.field('Input',str(self.root),pick='file');w.field('Output',str(self.root/'new-output'),pick='save');w.field('Data / query','*',multiline=True)
        def execute(d):
            op=d['Operation'];value=d['Data / query'];root=self.root
            if op=='Search':return file_tools.search_files(root,value)
            if op=='Duplicates':return file_tools.duplicates(root,lambda:self.app.actions.stop_event.is_set())
            source=file_tools.inside(root,d['Input'])
            if op=='Organize preview':return {'move_plan':file_tools.organize_plan(root,source)}
            if op=='Rename preview':return {'move_plan':file_tools.rename_plan(root,source,value.strip())}
            if op=='Read document':return file_tools.document_text(source)
            if op=='Search document':return file_tools.document_search(source,value,self.app.store.directory/'document-cache.db')
            if op=='Inspect ZIP':
                import zipfile
                with zipfile.ZipFile(source) as z:return [{'name':i.filename,'bytes':i.file_size} for i in z.infolist()[:10000]]
            destination=file_tools.inside(root,d['Output'],False)
            if op=='ZIP folder':return file_tools.zip_folder(root,source,destination)
            if op=='Extract ZIP':return file_tools.extract_zip(root,source,destination)
            if op=='Merge PDFs':return file_tools.pdf_merge([source]+[file_tools.inside(root,p.strip()) for p in value.splitlines() if p.strip()],destination)
            if op=='Split PDF':return file_tools.pdf_split(source,destination)
            if op.startswith('Excel '):return file_tools.excel_edit(source,destination,op.split()[1].lower(),value)
            if op=='Convert image':return file_tools.image_convert(source,destination)
        w.go('Run / preview',execute)
        def apply():
            if not isinstance(w.last,dict) or 'move_plan' not in w.last:w.show('Generate a move/rename preview first');return
            plan=w.last['move_plan']
            if not self.app.store.data.get('confirm_every_task', True) or messagebox.askyesno('Apply changes',f'Move/rename these {len(plan)} files exactly as previewed?',parent=w.window):self.background(w,lambda:file_tools.apply_moves(self.root,plan))
        w.button('Apply previewed moves',apply);w.button('Open Workspace',lambda:os.startfile(self.root))
    def open_system(self):
        w=ToolWindow(self,'System control & security','Hardware/Windows permissions apply. No power action, scan or process termination starts automatically. Defender may quarantine detected threats according to Windows policy.')
        w.field('Action','Monitor CPU / RAM',choices=['Monitor CPU / RAM','Hardware status','Brightness','Volume 0-100','Wi-Fi scan','Wi-Fi profiles','Wi-Fi connect','Wi-Fi disconnect','Defender quick scan','Defender file scan','Wallpaper','Screenshot','Screenshot all monitors','Power lock','Power shutdown','Power restart','Power sleep','Power hibernate','Power sign out','Cancel power','Media play/pause','Media next','Media previous','Media mute','Media volume up','Media volume down'])
        w.field('Value / path','50',pick='file')
        def execute(d):
            action=d['Action'];value=d['Value / path']
            if action=='Monitor CPU / RAM':return system_tools.snapshot()
            if action=='Hardware status':return system_tools.hardware()
            if action=='Brightness':return system_tools.brightness(value)
            if action=='Volume 0-100':return system_tools.volume(value)
            if action.startswith('Wi-Fi '):return system_tools.wifi(action[6:].replace('profiles','profiles'),value)
            if action=='Defender quick scan':return system_tools.defender()
            if action=='Defender file scan':return system_tools.defender(value)
            if action=='Wallpaper':return system_tools.wallpaper(value)
            if action.startswith('Screenshot'):return system_tools.screenshot(self.output_dir('Screenshots')/(dt.datetime.now().strftime('%Y%m%d-%H%M%S')+'.png'),'all monitors' in action)
            if action.startswith('Power '):return system_tools.power(action[6:])
            if action=='Cancel power':return system_tools.power('cancel')
            if action.startswith('Media '):return system_tools.media(action[6:])
        w.go('Run selected action',execute,lambda d:'Ye action karun?\n'+d['Action']+'\n'+d['Value / path'])
        def terminate():
            if not isinstance(w.last,dict) or 'processes' not in w.last:w.show('Run Monitor CPU / RAM first');return
            pid=simpledialog.askinteger('Terminate app','PID from the displayed list:',parent=w.window)
            row=next((p for p in w.last['processes'] if p['pid']==pid),None)
            if row and (not self.app.store.data.get('confirm_every_task', True) or messagebox.askyesno('Unsaved work may be lost','Terminate '+row['name']+' (PID '+str(pid)+')?',parent=w.window)):self.background(w,lambda:system_tools.terminate_process(pid,row['created']))
        w.button('Terminate selected PID',terminate);w.button('Windows storage cleaner',lambda:os.startfile('ms-settings:storagesense'))
        w.go('Clean Chrome cache',lambda d:system_tools.clean_browser_cache('Chrome'),'Close Chrome first. Remove only its default-profile disk cache?')
    def open_services(self):
        w=ToolWindow(self,'Connected services','Accounts/backends are configured by you. Website searches open the selected provider; listings may block scraping. Quotes may be delayed. No purchase or trade is placed.')
        w.field('Service','Stock',choices=['Stock','Crypto','Exchange','Shopping / food','Spotify','YouTube','Image generator','Email / Gmail','Office to PDF','Compare product URLs','WhatsApp chat / call'])
        w.field('Query / ticker','MSFT')
        def start():
            d=w.values();kind=d['Service'];query=d['Query / ticker']
            if kind in ('Stock','Crypto','Exchange'):self.background(w,lambda:integrations.market(kind.lower(),query))
            elif kind=='Shopping / food':
                links=integrations.shopping_links(query);w.show(links)
                provider=simpledialog.askstring('Open provider','Amazon / Flipkart / Zomato / Swiggy:',parent=w.window)
                if provider:
                    url=next((v for k,v in links.items() if k.casefold()==provider.casefold()),None)
                    if url:open_chrome(url)
            elif kind=='Spotify':os.startfile('spotify:search:'+urllib.parse.quote(query))
            elif kind=='YouTube':open_chrome('https://www.youtube.com/results?search_query='+urllib.parse.quote_plus(query))
            elif kind=='Image generator':self.open_images()
            elif kind=='Email / Gmail':self.open_email()
            elif kind=='Compare product URLs':self.open_compare()
            elif kind=='WhatsApp chat / call':self.open_whatsapp()
            else:self.open_convert()
        w.button('Open / fetch',start)
    def open_compare(self):
        w=ToolWindow(self,'Compare product pages','Reads prices only if the public page exposes structured Offer data. Blocked pages or missing prices are reported; no guessed price comparison.')
        w.field('Product URLs','',multiline=True)
        def compare(d):
            urls=[u.strip() for u in d['Product URLs'].splitlines() if u.strip()]
            if not 1<=len(urls)<=5:raise ValueError('Enter 1–5 public product URLs')
            rows=[]
            for url in urls:
                try:
                    page=web_reader.read_url(url);rows.append({'title':page['title'],'url':page['url'],'offers':page['offers'] or 'Price not exposed; check provider manually'})
                except Exception as e:rows.append({'url':url,'status':'Unavailable: '+type(e).__name__})
            return rows
        w.go('Fetch comparison',compare)
    def open_whatsapp(self):
        w=ToolWindow(self,'WhatsApp contacts & calling','Uses the exact existing WhatsApp saved name or optional local alias. Unsupported or ambiguous layouts stop.')
        w.field('Saved contact','');w.field('Message','');w.field('Action','Open chat',choices=['Open chat','Prepare draft only','Send message','Voice call','Video call'])
        def act():
            from .core import Action
            d=w.values()
            action=d['Action']
            if action=='Send message':
                self.background(w,lambda:self.app.run_request('WhatsApp '+d['Saved contact']+' | '+d['Message'],'desktop'));return
            if action in ('Open chat', 'Prepare draft only'):
                args = {'contact': d['Saved contact']}
                if action == 'Prepare draft only':
                    args['text'] = d['Message']
                kind = 'whatsapp_prepare_draft' if 'text' in args else 'whatsapp_open_chat'
                self.background(w,lambda:self.app.run_live_action(Action(kind,args)));return
            if action in ('Voice call','Video call'):
                self.background(w,lambda:self.app.run_live_action(Action('whatsapp_call',{'contact':d['Saved contact'],'call_type':'video' if action=='Video call' else 'voice'})));return
        w.button('Run',act)
        def repair_accessibility():
            if self.app.store.data.get('confirm_every_task', True) and not messagebox.askyesno('WhatsApp accessibility repair','WhatsApp ko band karke accessibility mode mein dobara kholun? Pehle unsent draft/kaam save kar lein. Koi message nahi bheja jayega. Windows ki security settings nahi badlengi.',parent=w.window):return
            from .whatsapp_accessibility import repair
            self.background(w,lambda:repair(self.app.actions.stop_event))
        w.button('Repair WhatsApp accessibility',repair_accessibility)
    def open_images(self):
        w=ToolWindow(self,'Stable Diffusion images','Requires your own running AUTOMATIC1111-compatible WebUI with --api on localhost. Model weights/backend are not bundled. Prompt stays on that local backend.')
        w.field('Prompt','');w.field('Width','512',choices=['256','512','768','1024']);w.field('Height','512',choices=['256','512','768','1024']);w.field('Local API','http://127.0.0.1:7860')
        w.go('Generate image',lambda d:integrations.stable_diffusion(d['Prompt'],d['Width'],d['Height'],self.output_dir('Images'),d['Local API']))
        w.button('Open images',lambda:os.startfile(self.output_dir('Images')))
    def open_email(self):
        config=integrations.load_smtp();w=ToolWindow(self,'SMTP email','SMTP password is encrypted for your Windows user and is never sent to Gemini. An app password may be required. Sending always shows the exact recipients/body once.')
        for name,default in [('SMTP host',config.get('host','smtp.gmail.com')),('Port',str(config.get('port',465))),('From',config.get('sender','')),('Username',config.get('username','')),('Password',''),('To',''),('CC',''),('Subject','')]:w.field(name,default,secret=name=='Password')
        w.field('Message','',multiline=True)
        def settings(d):return {'host':d['SMTP host'],'port':int(d['Port']),'sender':d['From'],'username':d['Username'],'password':d['Password'] or config.get('password','')}
        def save():
            try:integrations.save_smtp(settings(w.values()));w.fields['Password'].set('');w.show('SMTP configuration encrypted and saved.')
            except Exception as e:w.show(str(e))
        w.button('Save encrypted SMTP',save);w.button('Open Gmail',lambda:open_chrome('https://mail.google.com/'))
        w.go('Send email',lambda d:integrations.send_email(settings(d),d['To'],d['CC'],d['Subject'],d['Message']),lambda d:'Email bhej doon?\nTo: '+d['To']+'\nCC: '+d['CC']+'\nSubject: '+d['Subject']+'\n\n'+d['Message'])
    def open_convert(self):
        w=ToolWindow(self,'Office to PDF','Requires installed Microsoft Word, Excel or PowerPoint. A separate PDF is created; source is not overwritten. Images can be converted in Files & documents.')
        w.field('Office file','',pick='file');w.field('PDF output',str(self.root/'converted.pdf'),pick='save')
        w.go('Export PDF',lambda d:self.office_pdf(d['Office file'],d['PDF output']))
    def office_pdf(self,source,destination):
        from .office_export import export_pdf

        return export_pdf(self.root, source, destination, cancelled=self.app.actions.stop_event.is_set)
    def open_tasks(self):
        self.open_reminders()

    def open_reminders(self):
        from .reminders import create_reminder
        w=ToolWindow(self,'Reminders','One-time ya repeat reminder. Windows awake aur Sweety background mein running ho to alert + chime milega. Restart ke baad missed reminders ek baar dikhte hain. Time 24-hour format mein dein (08:00=subah, 20:00=raat).')
        w.field('Reminder text','')
        w.field('Date (YYYY-MM-DD)','')
        w.field('Time (HH:MM)','08:00')
        repeats={'Once':'once','Daily':'daily','Every Monday':'weekly:mon','Every Tuesday':'weekly:tue','Every Wednesday':'weekly:wed','Every Thursday':'weekly:thu','Every Friday':'weekly:fri','Every Saturday':'weekly:sat','Every Sunday':'weekly:sun','Monthly':'monthly','Every N minutes':'interval'}
        w.field('Repeat','Once',choices=list(repeats))
        w.field('Monthly day / minutes','15')
        w.field('Timezone',self.app.store.data.get('reminder_timezone','Asia/Kolkata'))
        def add(d):
            repeat=repeats[d['Repeat']]
            if repeat in ('monthly','interval'):repeat+= ':'+d['Monthly day / minutes'].strip()
            when=((d['Date (YYYY-MM-DD)'].strip()+' ') if d['Date (YYYY-MM-DD)'].strip() else '')+d['Time (HH:MM)'].strip()
            if repeat.startswith('interval:') and not d['Date (YYYY-MM-DD)'].strip():when='+'+d['Monthly day / minutes'].strip()+'m'
            return create_reminder(self.scheduler,d['Reminder text'],when,repeat,d['Timezone'])
        w.go('Save reminder',add)
        w.go('List reminders',lambda d:[r for r in self.scheduler.list() if r['kind']=='reminder' and r['enabled']])
        def cancel():
            identity=simpledialog.askstring('Cancel reminder','List se reminder ID:',parent=w.window)
            if identity:w.show({'cancelled':self.scheduler.cancel_pending(identity)})
        w.button('Cancel reminder',cancel)
        w.button('Advanced scheduled tasks',self.open_scheduled_tasks)

    def open_scheduled_tasks(self):
        w=ToolWindow(self,'Tasks & reminders','Tasks run only while Sweety is running. Missed non-reminder actions older than five minutes are skipped after restart. Cron uses this laptop timezone.')
        w.field('Title','Reminder');w.field('Kind','reminder',choices=['reminder','open_app','lock','volume']);w.field('Delay minutes','5');w.field('Cron (optional)','');w.field('App / volume value','notepad')
        def add(d):
            args={'app':d['App / volume value']} if d['Kind']=='open_app' else {'direction':d['App / volume value']} if d['Kind']=='volume' else {}
            return self.scheduler.add(d['Title'],d['Kind'],args,d['Delay minutes'],d['Cron (optional)'])
        w.go('Add scheduled task',add,lambda d:'Schedule '+d['Kind']+' / '+d['Title']+'?');w.go('List tasks',lambda d:self.scheduler.list())
        def remove():
            identity=simpledialog.askstring('Cancel task','Task ID from list:',parent=w.window)
            if identity:self.scheduler.remove(identity);w.show(self.scheduler.list())
        w.button('Cancel task',remove)
    def scheduled(self,kind,args,title):
        from .feature_controls import require_action
        from .core import Action
        try:
            require_action(self.app.store.data,Action('set_reminder' if kind=='reminder' else kind,args))
        except PermissionError:return 'Skipped: feature blocked in local Features settings'
        if kind=='reminder':
            def alert():
                if self.closed or self.app.closed:return
                try:require_action(self.app.store.data,Action('set_reminder',args))
                except PermissionError:return
                from .reminder_popup import show_reminder
                show_reminder(self.app.root,args.get('text') or title,
                    snooze=lambda:self.scheduler.add(title,'reminder',{'text':args.get('text') or title},delay_minutes=5))
            self.app.ui(alert)
            return 'Reminder alert queued; assistant wake/pause state unchanged'
        if self.app.actions.stop_event.is_set():return 'Skipped: Sweety paused'
        if kind not in ('open_app', 'lock', 'volume', 'set_volume'):
            return 'Skipped: unsupported scheduled action'
        category = 'apps' if kind == 'open_app' else 'system'
        settings = self.app.store.data
        with self.app.execution:
            if self.closed or self.app.actions.stop_event.is_set():
                return 'Skipped: Sweety paused or closing'
            if not settings['permissions'].get(category, False) or not settings.get('device_access', {}).get('execute', True):
                return 'Skipped: execute access off'
            if kind == 'lock':
                return system_tools.power('lock')
            if kind == 'set_volume':
                percent = args.get('percent')
                if type(percent) is not int or not 0 <= percent <= 100:
                    return 'Skipped: invalid volume'
                return system_tools.volume(percent)
            from .core import Action
            return self.app.actions.execute(Action(kind, args))
    def close(self):self.closed=True;self.scheduler.close()
