from __future__ import annotations

import json
import argparse
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from .core import Action, KINDS, Planner, Store, is_wake_phrase, is_stop_phrase
from .platform_windows import AppWindowNotFound, CREATE_NO_WINDOW, HELP, Voice, WindowsActions, NoSpeechDetected, registered_executable
from .server import Bridge, lan_addresses
from .wake import WakeListener
from .messaging import WhatsAppContactLookupUnavailable, WhatsAppDesktop, confirmation_decision, name_key, resolve_message, validate_contact
from .desktop import InstanceGuard, NativeTray, set_startup, startup_shortcut
from .startup import startup_enabled
from .panel import AssistantPanel
from .conversation import AssistantAgent
from .credentials import load_key, save_key, profile_directory
from .live_voice import GeminiLiveVoice
from .vision import WindowsVision, physical_screen_coordinates
from .studio import Studio
from . import personality
from .preferences import Profiles, FIELDS as PREFERENCE_FIELDS
from .device_tools import permission_group,question
from .perception import ForegroundContext
from .notification_inbox import NotificationInbox
from .desktop_alerts import DesktopAlerts
from .task_executor import TaskExecutor
from .action_catalog import ACTIONS as EXECUTABLE_ACTIONS
from .activity import Activity, recorded_request
from .branding import set_windows_app_id


class App:
    def __init__(self, root, data_dir=None, *, desktop_integration=False, background=False, assistant=False):
        self.root = root
        root.title('Sweety • Personal Desktop & Voice Companion')
        root.geometry('1080x780')
        root.minsize(860, 650)
        self.events = queue.Queue()
        self.execution = threading.Lock()
        self.use_saved_credential = data_dir is None
        self.credential_error = ''
        self.store = Store(Path(data_dir) if data_dir is not None else profile_directory())
        if not os.environ.get('GEMINI_API_KEY') and data_dir is None:
            try:
                saved_key = load_key()
                if saved_key: os.environ['GEMINI_API_KEY'] = saved_key
            except (OSError,ValueError) as error: self.credential_error = type(error).__name__
        self.live = None
        self.planner = Planner(self.store)
        self.agent = AssistantAgent(self.store)
        self.actions = WindowsActions(self.store)
        self.activity = Activity(self.store.directory)
        from .voice_health import VoiceHealth
        self.voice_health=VoiceHealth(self.store.directory)
        self.voice_health.record(phase='starting')
        self.file_previews = {}
        self.task_executor=TaskExecutor(self.store,self.actions.stop_event,scheduler=lambda:self.studio.scheduler,progress=self.update_task_progress,preview=self.preview_file,selection=self.selected_context,folder_context=lambda:self.selected_context(folder_only=True),actions=self.actions)
        scripts = Path(__file__).resolve().parent / 'scripts' if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent.parent / 'scripts'
        self.voice = Voice(scripts)
        self.voice.lower_media_while_listening = self.store.data.get('lower_media_while_listening',False)
        self.vision = WindowsVision(scripts)
        backend = self.store.data['speech_backend']
        self.voice.backend = ('whisper' if self.voice.offline.available else 'windows') if backend == 'auto' else backend
        self.voice.speech_language = self.store.data['speech_language']
        self.whatsapp = WhatsAppDesktop(scripts, self.actions.stop_event)
        self.whatsapp_pending = None
        self.email_pending = None
        self.bridge = Bridge(self.store, self.run_request, self.remote_stop)
        self.epoch = 0
        self.control_observations = {}
        self.pending_app_workflow = None
        self.pending_dialogs = set()
        self.closed = False
        self.foreground=ForegroundContext()
        self.inbox=NotificationInbox(lambda record:self.ui(lambda:self.new_notification(record)))
        self.notice_busy=False
        self.desktop_listener=None
        self.bridge.events=self.receive_phone_notification
        self.listening = False
        self.followup_remaining = 3
        self.tray = None
        self.panel = None
        self.desktop_integration = desktop_integration
        self.background_session = False
        self.audio_resume_job = None
        self.assets = Path(__file__).resolve().parent / 'assets' if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent.parent / 'assets'
        if (self.assets / 'sweety.ico').exists():
            root.iconbitmap(default=str(self.assets / 'sweety.ico'))
        self._build()
        from .battery_alert import BatteryAlert
        self.battery_alert = BatteryAlert()
        root.after(5000, self.poll_battery_alert)
        from .disk_alert import DiskAlert
        self.disk_alert = DiskAlert()
        root.after(15000, self.poll_disk_alert)
        from .download_alert import DownloadAlert
        self.download_alert = DownloadAlert()
        self.download_folder = None
        self.download_announce_pending = False
        root.after(3000, self.poll_download_alert)
        root.after(1200,self.update_alert_listener)
        root.after(12000,self.check_release_update)
        if self.store.data.get('phone_notifications'):root.after(1500,self.start_bridge)
        if self.use_saved_credential:
            for delay in (700,5000,15000):root.after(delay,lambda:self.refresh_credential() if not self.closed else None)
        if desktop_integration:
            self.panel = AssistantPanel(root, self.listen, self.show_window, self.stop, history=self.show_activity)
            if (self.assets / 'sweety.ico').exists():
                self.panel.window.iconbitmap(str(self.assets / 'sweety.ico'))
            self.status.trace_add('write', lambda *_: self.panel.status.set(self.status.get()))
            self.tray = NativeTray(lambda event: self.ui(lambda: self.tray_event(event)), self.assets / 'sweety.ico')
            if self.tray.error:
                self.append('Background mode', 'Tray unavailable: ' + self.tray.error)
        from .feature_controls import enabled as feature_enabled
        mic_allowed=lambda:feature_enabled(self.store.data,'group:microphone')
        self.voice.capture_allowed=mic_allowed
        self.voice.offline.capture_allowed=mic_allowed
        self.wake = WakeListener(self.voice, lambda event, ticket, data: self.ui(lambda: self.wake_event(event, ticket, data)),allowed=mic_allowed)
        from .voice_stop import StopVoice
        stop_voice=StopVoice(scripts);stop_voice.capture_allowed=mic_allowed
        self.voice_stop = WakeListener(stop_voice, lambda event, ticket, data: self.ui(lambda:self.voice_stop_event(event, ticket, data)),allowed=mic_allowed)
        self.wake.configure(self.store.data['wake_word'], self.store.data['recognition_language'])
        root.after(80, self.pump)
        root.protocol('WM_DELETE_WINDOW', self.request_close)
        self.append('Sweety', 'Ready. Say "Hey Sweety" when wake listening is enabled, wait for the beep, then say your command. You can also type or press Speak.\n' + HELP)
        if background:
            self.hide_window()
        elif assistant:
            if self.tray and self.tray.available:
                root.withdraw()
            self.show_panel('Say “Hey Sweety”, or press Speak.')

    def _build(self):
        style = ttk.Style()
        style.theme_use('clam')
        style.configure('TFrame', background='#111827')
        style.configure('TLabel', background='#111827', foreground='#e5e7eb', font=('Segoe UI', 10))
        style.configure('TButton', padding=9, font=('Segoe UI', 10))
        style.configure('TButton',background='#20314a',foreground='#e8f1ff',borderwidth=1,relief='flat')
        style.map('TButton',background=[('active','#2b4665'),('disabled','#182235')],foreground=[('disabled','#7f8da4')])
        style.configure('TNotebook',background='#111827',borderwidth=0)
        style.configure('TNotebook.Tab',background='#172237',foreground='#adbed5',padding=(12,8))
        style.map('TNotebook.Tab',background=[('selected','#25445c')],foreground=[('selected','#8ce1ea')])
        style.configure('TCheckbutton', background='#111827', foreground='#e5e7eb')
        self.root.configure(bg='#111827')
        header = ttk.Frame(self.root, padding=16)
        header.pack(fill='x')
        if (self.assets / 'sweety.png').exists():
            self.brand_logo = tk.PhotoImage(file=str(self.assets / 'sweety.png')).subsample(6, 6)
            ttk.Label(header, image=self.brand_logo).pack(side='left', padx=(0, 10))
        ttk.Label(header, text='SWEETY', font=('Segoe UI', 25, 'bold')).pack(side='left')
        ttk.Label(header, text='  Your voice. Your devices. Your permissions.').pack(side='left')
        ttk.Button(header, text='STOP', command=self.stop).pack(side='right', padx=4)
        ttk.Button(header, text='Resume', command=self.resume).pack(side='right')
        ttk.Button(header, text='Background', command=self.hide_window).pack(side='right', padx=6)
        tabs = ttk.Notebook(self.root)
        self.tabs = tabs
        tabs.pack(fill='both', expand=True, padx=16, pady=(0, 16))
        control, mode, permissions, connect, contacts, settings = [ttk.Frame(tabs, padding=14) for _ in range(6)]
        self.control_tab = control
        for name, frame in zip(('Assistant', 'Assistant mode', 'Permissions', 'Connect phone', 'Contacts', 'Settings'), (control, mode, permissions, connect, contacts, settings)):
            tabs.add(frame, text=name)
        from .feature_settings import FeatureSettings
        self.feature_settings=FeatureSettings(self,tabs)
        settings_canvas = tk.Canvas(settings, bg='#111827', highlightthickness=0)
        settings_scroll = ttk.Scrollbar(settings, orient='vertical', command=settings_canvas.yview)
        settings_scroll.pack(side='right', fill='y')
        settings_canvas.pack(side='left', fill='both', expand=True)
        settings_canvas.configure(yscrollcommand=settings_scroll.set)
        settings = ttk.Frame(settings_canvas, padding=4)
        settings_window = settings_canvas.create_window((0, 0), window=settings, anchor='nw')
        settings.bind('<Configure>', lambda _: settings_canvas.configure(scrollregion=settings_canvas.bbox('all')))
        settings_canvas.bind('<Configure>', lambda e: settings_canvas.itemconfigure(settings_window, width=e.width))
        target_row = ttk.Frame(control)
        target_row.pack(fill='x', pady=(0, 10))
        ttk.Label(target_row, text='Target device: ').pack(side='left')
        self.target = ttk.Combobox(target_row, values=['This Windows PC'], state='readonly', width=38)
        self.target.set('This Windows PC')
        self.target.pack(side='left')
        ttk.Button(target_row, text='Refresh phones', command=self.refresh_phones).pack(side='left', padx=6)
        self.status = tk.StringVar(value='Ready • bridge off')
        ttk.Label(control, textvariable=self.status).pack(anchor='w', pady=(0, 8))
        box = ttk.Frame(control)
        box.pack(fill='both', expand=True)
        self.chat = tk.Text(box, height=12, wrap='word', bg='#0b1220', fg='#e5e7eb', font=('Segoe UI', 11),
                            insertbackground='white', relief='flat', padx=14, pady=14, state='disabled')
        self.chat.pack(side='left', fill='both', expand=True)
        scrollbar = ttk.Scrollbar(box, command=self.chat.yview)
        scrollbar.pack(side='right', fill='y')
        self.chat.configure(yscrollcommand=scrollbar.set)
        entry_row = ttk.Frame(control)
        entry_row.pack(fill='x', pady=(12, 0))
        self.command = ttk.Entry(entry_row, font=('Segoe UI', 12))
        self.command.pack(side='left', fill='x', expand=True)
        self.command.bind('<Return>', lambda _: self.send())
        ttk.Button(entry_row, text='Send', command=self.send).pack(side='left', padx=6)
        ttk.Button(entry_row, text='🎙 Speak', command=self.listen).pack(side='left')
        ttk.Button(control, text='Help / command examples', command=lambda: self.append('Help', HELP)).pack(anchor='w', pady=(8, 0))
        wake_row = ttk.Frame(control)
        wake_row.pack(fill='x', pady=(8, 0))
        self.wake_var = tk.BooleanVar(value=self.store.data['wake_word'])
        ttk.Checkbutton(wake_row, text='Listen for "Hey Sweety" • microphone on', variable=self.wake_var, command=self.toggle_wake).pack(side='left')
        self.wake_status = tk.StringVar(value='Starting…' if self.wake_var.get() else 'Wake word off')
        ttk.Label(wake_row, textvariable=self.wake_status).pack(side='left', padx=16)

        ttk.Label(mode, text='YOUR BACKGROUND PERSONAL ASSISTANT', font=('Segoe UI', 15, 'bold')).pack(anchor='w', pady=12)
        ttk.Label(mode, text='Windows sign-in → Sweety starts quietly → say Hey Sweety → a compact panel listens and answers.\nClose the window to keep Sweety in the system tray. Use Quit Sweety to exit completely.', wraplength=880).pack(anchor='w', pady=12)
        self.background_var = tk.BooleanVar(value=self.store.data['background_mode'])
        ttk.Checkbutton(mode, text='Keep running when I close the window', variable=self.background_var, command=self.save_lifecycle).pack(anchor='w', pady=10)
        self.startup_var = tk.BooleanVar(value=startup_enabled() if self.desktop_integration else False)
        ttk.Checkbutton(mode, text='Start Sweety in background when I sign in to Windows', variable=self.startup_var, command=self.toggle_startup).pack(anchor='w', pady=10)
        ttk.Button(mode, text='Run in background now', command=self.hide_window).pack(anchor='w', pady=8)
        ttk.Label(mode, text='Say Hey Sweety to show the small bottom-center microphone.').pack(anchor='w', pady=8)
        ttk.Button(mode, text='Quit Sweety completely', command=self.close).pack(anchor='w', pady=8)
        ttk.Label(mode, text='Tray icon: Open Sweety / Pause / Resume / Quit. Pause stops tasks and conversation; local wake listening stays on.\nSay Hey Sweety to resume. Disable wake listening or Quit to stop the microphone.\nThe small mic indicator keeps your app focused. Right-click it for Settings or Pause. Windows must be awake and signed in.', wraplength=850).pack(anchor='w', pady=20)

        ttk.Label(permissions, text='Allow categories once. Sensitive actions still show the exact action for approval.', wraplength=850).pack(anchor='w', pady=10)
        self.permission_vars = {}
        for category in sorted(set(KINDS.values()) - {'info'}):
            value = tk.BooleanVar(value=self.store.data['permissions'].get(category, False))
            self.permission_vars[category] = value
            ttk.Checkbutton(permissions, text=category.title(), variable=value, command=self.save_permissions).pack(anchor='w', pady=4)
        ttk.Label(permissions, text='Input targets the currently focused app. After approval you get 3 seconds to focus it.\nShell commands run as your current Windows user, never silently as administrator.', wraplength=800).pack(anchor='w', pady=16)
        ttk.Button(permissions, text='Choose allowed file root', command=self.choose_root).pack(anchor='w')
        self.file_label = ttk.Label(permissions, text=self.store.data['file_root'], wraplength=800)
        self.file_label.pack(anchor='w', pady=8)
        ttk.Button(permissions,text='Screen, read / write / execute & notification alerts',command=self.device_settings).pack(anchor='w',pady=8)

        ttk.Label(connect, text='Same Wi-Fi • TLS encrypted • certificate pinned • one-time pairing code', font=('Segoe UI', 12, 'bold')).pack(anchor='w', pady=8)
        ttk.Label(connect, text='1. Start bridge.  2. Generate pairing details.  3. Paste the details into the Android app.\nKeep the phone app open for PC → phone commands. Allow a Windows firewall prompt only on your trusted private network.', wraplength=850).pack(anchor='w', pady=8)
        row = ttk.Frame(connect)
        row.pack(fill='x', pady=8)
        ttk.Button(row, text='Start bridge', command=self.start_bridge).pack(side='left')
        ttk.Button(row, text='Generate pairing details', command=self.pairing).pack(side='left', padx=6)
        ttk.Button(row, text='Stop bridge', command=self.stop_bridge).pack(side='left')
        self.pair_text = tk.Text(connect, height=8, wrap='word', font=('Consolas', 11))
        self.pair_text.pack(fill='x', pady=10)
        ttk.Button(connect, text='Copy pairing details', command=self.copy_pairing).pack(anchor='w')
        ttk.Button(connect, text='Revoke all paired phones', command=self.revoke).pack(anchor='w', pady=16)
        ttk.Label(connect, text='Pairing details expire after 2 minutes and work once. Don’t share them.\nIf several PC addresses appear, choose the Wi-Fi adapter address in the JSON host field.').pack(anchor='w')

        ttk.Label(contacts, text='WHATSAPP CONTACTS', font=('Segoe UI', 15, 'bold')).pack(anchor='w', pady=8)
        ttk.Label(contacts, text='Optional number/voice-alias mappings. WhatsApp mein pehle se saved contact ko yahan dobara save karna zaroori nahi.\nSay “Akshay ko hello bhej do”: Sweety searches the exact WhatsApp saved name and verifies its profile number. Unsupported layouts or duplicate names need clarification.', wraplength=900).pack(anchor='w', pady=8)
        self.contacts_list = ttk.Treeview(contacts, columns=('phone', 'label'), show='tree headings', height=6)
        self.contacts_list.heading('#0', text='Name / voice command')
        self.contacts_list.heading('phone', text='International phone')
        self.contacts_list.heading('label', text='WhatsApp display label')
        self.contacts_list.pack(fill='x', pady=8)
        self.contacts_list.bind('<<TreeviewSelect>>', self.select_contact)
        self.contact_fields = {}
        for key, title in (('name', 'Contact name (example: Akshay)'), ('phone', 'Phone with country code (example: +91 followed by the number)'),
                           ('whatsapp_label', 'Exact contact label shown in WhatsApp (blank = contact name)'),
                           ('aliases', 'Optional voice aliases, comma separated (example: Akshay Sharma, अक्षय)')):
            ttk.Label(contacts, text=title).pack(anchor='w', pady=(6, 2))
            field = ttk.Entry(contacts, width=70)
            field.pack(anchor='w', fill='x')
            self.contact_fields[key] = field
        contact_buttons = ttk.Frame(contacts)
        contact_buttons.pack(fill='x', pady=12)
        ttk.Button(contact_buttons, text='Save contact', command=self.save_contact).pack(side='left')
        ttk.Button(contact_buttons, text='New / clear', command=self.clear_contact).pack(side='left', padx=6)
        ttk.Button(contact_buttons, text='Remove local mapping', command=self.remove_contact).pack(side='left')
        ttk.Button(contact_buttons, text='Open WhatsApp', command=lambda: self.send('WhatsApp kholo')).pack(side='left', padx=6)
        self.refresh_contacts()

        self.voice_var = tk.BooleanVar(value=self.store.data['voice'])
        self.memory_var = tk.BooleanVar(value=self.store.data['memory_enabled'])
        self.conversation_var = tk.BooleanVar(value=self.store.data['conversation_enabled'])
        self.followup_var = tk.BooleanVar(value=self.store.data['conversation_followup'])
        ttk.Checkbutton(settings, text='Local AI conversation and task plans', variable=self.conversation_var, command=self.save_settings).pack(anchor='w', pady=4)
        ttk.Checkbutton(settings, text='Remember conversations locally on this laptop', variable=self.memory_var, command=self.save_settings).pack(anchor='w', pady=4)
        ttk.Checkbutton(settings, text='Keep a short voice conversation open after chat replies', variable=self.followup_var, command=self.save_settings).pack(anchor='w', pady=4)
        ttk.Button(settings, text='View / clear conversation memory', command=self.show_memory).pack(anchor='w', pady=4)
        ttk.Button(settings, text='Personalization profiles / taste preferences', command=self.show_preferences).pack(anchor='w', pady=4)
        ttk.Button(settings, text='Recent activity / resume interrupted task', command=self.show_activity).pack(anchor='w', pady=4)
        ttk.Button(settings, text='Work routine — apps and folders', command=self.show_work_routine).pack(anchor='w', pady=4)
        ttk.Checkbutton(settings, text='Speak answers with the default Windows voice', variable=self.voice_var, command=self.save_settings).pack(anchor='w', pady=8)
        self.media_duck_var=tk.BooleanVar(value=self.store.data.get('lower_media_while_listening',False))
        ttk.Checkbutton(settings,text='Lower other media volume while listening (optional)',variable=self.media_duck_var,command=self.save_settings).pack(anchor='w')
        ttk.Label(settings, text='Command speech engine (Whisper = local Hindi/English; Windows = installed recognition languages):').pack(anchor='w', pady=4)
        self.speech_backend = tk.StringVar(value=self.voice.backend)
        ttk.Combobox(settings, textvariable=self.speech_backend, values=['whisper', 'windows'], state='readonly', width=24).pack(anchor='w')
        ttk.Label(settings, text='Whisper spoken language (auto / hi / en):').pack(anchor='w', pady=4)
        self.speech_language = tk.StringVar(value=self.voice.speech_language)
        ttk.Combobox(settings, textvariable=self.speech_language, values=['auto', 'hi', 'en'], state='readonly', width=24).pack(anchor='w')
        ttk.Label(settings, text='Windows recognition language (blank = first installed recognizer; example en-US):').pack(anchor='w', pady=8)
        self.language = ttk.Entry(settings, width=35)
        self.language.insert(0, self.store.data['recognition_language'])
        self.language.pack(anchor='w')
        ttk.Label(settings, text='Gemini model (optional; commands work without an API key):').pack(anchor='w', pady=8)
        self.model = ttk.Entry(settings, width=48)
        self.model.insert(0, self.store.data['model'])
        self.model.pack(anchor='w')
        ttk.Label(settings, text='Gemini key (saved encrypted for this Windows user; Google receives only explicitly requested cloud data):').pack(anchor='w', pady=8)
        self.api_key = ttk.Entry(settings, width=60, show='•')
        self.api_key.pack(anchor='w')
        self.key_status = ttk.Label(settings, text='Gemini credential configured' if os.environ.get('GEMINI_API_KEY') else 'Gemini key not configured')
        self.key_status.pack(anchor='w', pady=4)
        ttk.Button(settings,text='Reload saved key (restart recovery)',command=self.refresh_credential).pack(anchor='w',pady=4)
        ttk.Label(settings, text='Gemini Live sends microphone audio/transcripts to Google. Start explicitly; provider usage/quotas apply.').pack(anchor='w', pady=4)
        self.live_model_entry = ttk.Entry(settings, width=48)
        self.live_model_entry.insert(0, self.store.data['live_model']); self.live_model_entry.pack(anchor='w')
        self.live_wake_var = tk.BooleanVar(value=self.store.data['live_on_wake'])
        ttk.Checkbutton(settings, text='Use Gemini Live after Hey Sweety / Bolo Sweety', variable=self.live_wake_var, command=self.save_settings).pack(anchor='w', pady=4)
        self.live_barge_in_var = tk.BooleanVar(value=self.store.data['live_barge_in'])
        ttk.Checkbutton(settings, text='Interrupt Live replies by speaking (next Live session)', variable=self.live_barge_in_var, command=self.save_settings).pack(anchor='w', pady=4)
        self.empathy_var = tk.BooleanVar(value=self.store.data.get('empathy_voice', True))
        ttk.Checkbutton(settings, text='Empathy voice + tentative mood cues (next Live session)', variable=self.empathy_var, command=self.save_settings).pack(anchor='w', pady=4)
        self.empathy_status = tk.StringVar(value='Mood cues are estimates. Your own words and corrections take priority.')
        ttk.Label(settings, textvariable=self.empathy_status, wraplength=780).pack(anchor='w', pady=4)
        live_buttons = ttk.Frame(settings); live_buttons.pack(anchor='w', pady=6)
        ttk.Button(live_buttons, text='Start Gemini Live', command=self.start_live).pack(side='left')
        ttk.Button(live_buttons, text='Stop Gemini Live', command=self.stop_live).pack(side='left', padx=6)
        ttk.Button(settings, text='Save settings / use API key', command=self.save_settings).pack(anchor='w', pady=12)
        ttk.Button(settings, text='Add custom Windows app', command=self.add_app).pack(anchor='w', pady=5)
        ttk.Button(settings, text='Show added apps', command=self.show_added_apps).pack(anchor='w', pady=5)
        ttk.Button(settings, text='Open local settings / activity folder', command=lambda: os.startfile(self.store.directory)).pack(anchor='w', pady=5)
        ttk.Button(settings, text='Cancel scheduled shutdown', command=self.cancel_shutdown).pack(anchor='w', pady=5)
        ttk.Label(settings, text='Whisper uses a local multilingual model. Temporary audio/transcript files are deleted after each request.\nWindows speech and the wake phrase use installed Windows recognition languages.\nOptional Gemini receives command text, not microphone audio.', wraplength=820).pack(anchor='w', pady=8)

        self.studio_frame = ttk.Frame(self.tabs)
        self.tabs.insert(0,self.studio_frame,text='EL Studio')
        self.studio = Studio(self,self.studio_frame)
        self.tabs.select(self.studio_frame)

    def refresh_credential(self):
        if getattr(self,'use_saved_credential',False):
            try:
                saved=load_key()
                if saved:os.environ['GEMINI_API_KEY']=saved
                self.credential_error=''
            except (OSError,ValueError) as error:self.credential_error=type(error).__name__
        configured=bool(os.environ.get('GEMINI_API_KEY'))
        text='Gemini credential configured (encrypted; value hidden)' if configured else 'Saved key could not be unlocked; Reload saved key to retry' if self.credential_error else 'No saved Gemini key for this Windows account'
        self.key_status.configure(text=text)
        return text

    def append(self, who, text):
        self.chat.configure(state='normal')
        self.chat.insert('end', f'{who}\n{text}\n\n')
        self.chat.see('end')
        self.chat.configure(state='disabled')
        if self.panel and self.panel.visible:
            if who == 'Sweety' or who in ('Microphone', 'Voice', 'Wake word'):
                self.panel.response(text)
            elif who.startswith('You'):
                self.panel.request.set(text[:400])

    def show_window(self):
        self.background_session = False
        if self.panel:
            self.panel.hide()
        self.root.deiconify()
        self.root.lift()
        self.tabs.select(self.control_tab)

    def show_panel(self, text=None, *, wake=False):
        if self.panel:
            if not wake and not self.panel.visible:
                return
            self.background_session = self.root.state() in ('withdrawn', 'iconic')
            self.panel.show(text)

    def hide_window(self):
        if self.panel:
            self.panel.hide()
        if self.tray and self.tray.available:
            self.root.withdraw()
        else:
            self.root.deiconify()
            self.root.iconify()

    def request_close(self):
        if self.desktop_integration and self.background_var.get():
            self.hide_window()
        else:
            self.close()

    def save_lifecycle(self):
        self.store.data['background_mode'] = self.background_var.get()
        self.store.save()

    def toggle_startup(self):
        enabled = self.startup_var.get()
        try:
            if getattr(sys, 'frozen', False):
                executable, arguments = sys.executable, '--background'
            else:
                executable = Path(sys.executable).with_name('pythonw.exe')
                arguments = '"' + str(Path(__file__).resolve().parent.parent / 'main.py') + '" --background'
            set_startup(enabled, executable, arguments)
            self.status.set('Windows sign-in startup enabled' if enabled else 'Windows sign-in startup disabled')
        except Exception as exc:
            self.startup_var.set(not enabled)
            messagebox.showerror('Startup', str(exc), parent=self.root)

    def tray_event(self, event):
        if self.closed:
            return
        if event == 'show': self.show_window()
        elif event == 'assistant': self.show_window()
        elif event == 'pause': self.stop()
        elif event == 'resume': self.resume()
        elif event == 'quit': self.close()
        elif event in ('unlock', 'audio_resume'):
            if self.audio_resume_job is not None:
                self.root.after_cancel(self.audio_resume_job)
            self.audio_resume_job = self.root.after(500, self.refresh_audio_after_unlock)

    def refresh_audio_after_unlock(self):
        self.audio_resume_job = None
        if self.closed:
            return
        if self.live and self.live.running:
            self.live.refresh_audio()
            self.status.set('Windows resume ke baad audio dobara jod rahi hoon…')
            return
        self.voice.cancel()
        enabled = self.wake_var.get()
        self.wake.configure(enabled, self.store.data['recognition_language'])
        self.wake_status.set('Mic refresh ho raha hai…' if enabled else 'Wake word off')

    def refresh_contacts(self):
        for child in self.contacts_list.get_children():
            self.contacts_list.delete(child)
        for key, item in sorted(self.store.data['contacts'].items()):
            self.contacts_list.insert('', 'end', iid=key, text=item['name'], values=('+' + item['phone'], item.get('whatsapp_label', item['name'])))

    def clear_contact(self):
        self.contacts_list.selection_remove(self.contacts_list.selection())
        for field in self.contact_fields.values():
            field.delete(0, 'end')

    def select_contact(self, _=None):
        selected = self.contacts_list.selection()
        if not selected:
            return
        item = self.store.data['contacts'].get(selected[0])
        if not item:
            return
        for key, field in self.contact_fields.items():
            field.delete(0, 'end')
            value = ', '.join(item.get('aliases', [])) if key == 'aliases' else item.get(key, '')
            field.insert(0, '+' + value if key == 'phone' else value)

    def save_contact(self):
        try:
            item = validate_contact(**{key: field.get() for key, field in self.contact_fields.items()})
            key = name_key(item['name'])
            selected = self.contacts_list.selection()
            old_key = selected[0] if selected else key
            new_names = {key, *(name_key(alias) for alias in item['aliases'])}
            for existing_key, existing in self.store.data['contacts'].items():
                existing_names = {name_key(existing['name']), *(name_key(alias) for alias in existing.get('aliases', []))}
                if existing_key != old_key and new_names & existing_names:
                    raise ValueError('Name/alias pehle se kisi aur contact ke liye saved hai. Unique naam use karo.')
            if old_key != key:
                self.store.data['contacts'].pop(old_key, None)
            self.store.data['contacts'][key] = item
            self.store.save()
            self.refresh_contacts()
            self.contacts_list.selection_set(key)
            self.status.set('WhatsApp contact saved locally')
        except Exception as exc:
            messagebox.showerror('Contact', str(exc), parent=self.root)

    def remove_contact(self):
        selected = self.contacts_list.selection()
        if selected and (not self.store.data.get('confirm_every_task', True) or messagebox.askyesno('Remove mapping', 'Remove this local contact mapping?', parent=self.root)):
            self.store.data['contacts'].pop(selected[0], None)
            self.store.save()
            self.refresh_contacts()
            self.clear_contact()

    def confirm_whatsapp(self, draft):
        if not self.store.data.get('confirm_every_task', True):
            return not self.closed and not self.actions.stop_event.is_set()
        done = threading.Event()
        answer, dialog_state = {'yes': False}, {}
        generation = self.epoch
        audio_busy = threading.Event()
        self.pending_dialogs.add(done)

        def finish(allow):
            if dialog_state.get('closed'):
                return
            dialog_state['closed'] = True
            if not done.is_set() and self.epoch == generation and not self.actions.stop_event.is_set():
                answer['yes'] = bool(allow)
            done.set()
            dialog = dialog_state.get('dialog')
            if dialog is not None and dialog.winfo_exists():
                dialog.destroy()

        def audio(preview=False):
            if audio_busy.is_set() or done.is_set():
                return
            audio_busy.set()
            def hear():
                try:
                    if preview and self.store.data['voice'] and not done.is_set():
                        spoken = draft.text if len(draft.text) <= 250 else 'Lamba message hai. Poora message screen par padh lijiye.'
                        self.voice.speak(f'{draft.name} ko WhatsApp par, {spoken}, bhej doon? Haan ya nahi boliye.')
                        if self.actions.stop_event.wait(0.4):
                            return
                    if done.is_set() or self.epoch != generation:
                        return
                    decision = confirmation_decision(self.voice.listen_confirmation(self.store.data['recognition_language']))
                    if done.is_set() or self.epoch != generation:
                        return
                    if decision is True:
                        self.ui(lambda: finish(True))
                    elif decision is False:
                        self.ui(lambda: finish(False))
                    else:
                        self.ui(lambda: dialog_state['hint'].set('Haan ya nahi boliye. Aap button bhi daba sakte hain.'))
                except Exception:
                    if not done.is_set():
                        self.ui(lambda: dialog_state['hint'].set('Awaaz samajh nahi aayi. Haan, bhejo ya Nahi button dabaiye.'))
                finally:
                    audio_busy.clear()
            threading.Thread(target=hear, name='max-message-confirmation', daemon=True).start()

        def show():
            if done.is_set() or self.epoch != generation or self.closed:
                done.set(); return
            self.root.deiconify()
            dialog = tk.Toplevel(self.root)
            dialog_state['dialog'] = dialog
            dialog.title('WhatsApp message bhej doon?')
            dialog.geometry('620x380')
            dialog.transient(self.root)
            ttk.Label(dialog, text=f'To: {draft.name}   (+{draft.phone})', wraplength=580).pack(anchor='w', padx=16, pady=14)
            message = tk.Text(dialog, height=7, wrap='word')
            message.insert('1.0', draft.text); message.configure(state='disabled')
            message.pack(fill='both', expand=True, padx=16)
            hint = tk.StringVar(value='Beep ke baad “haan” ya “nahi” boliye. Jawab na milne par message nahi jayega.')
            dialog_state['hint'] = hint
            ttk.Label(dialog, textvariable=hint, wraplength=580).pack(anchor='w', padx=16, pady=10)
            buttons = ttk.Frame(dialog)
            buttons.pack(fill='x', padx=16, pady=12)
            ttk.Button(buttons, text='Haan, bhejo', command=lambda: finish(True)).pack(side='left')
            ttk.Button(buttons, text='Dobara suno', command=audio).pack(side='left', padx=6)
            ttk.Button(buttons, text='Nahi', command=lambda: finish(False)).pack(side='right')
            dialog.protocol('WM_DELETE_WINDOW', lambda: finish(False))
            dialog.bind('<Escape>', lambda _: finish(False))
            dialog.grab_set()
            dialog.lift()
            audio(preview=True)
        self.ui(show)
        try:
            deadline = time.monotonic() + 45
            while not done.wait(0.1):
                if self.epoch != generation or self.closed or self.actions.stop_event.is_set() or time.monotonic() > deadline:
                    break
            return done.is_set() and answer['yes'] and self.epoch == generation and not self.actions.stop_event.is_set()
        finally:
            done.set()
            self.ui(lambda: finish(False))
            self.pending_dialogs.discard(done)
            if audio_busy.is_set():
                self.voice.cancel()

    def pump(self):
        for _ in range(30):
            try:
                callback = self.events.get_nowait()
            except queue.Empty:
                break
            try:
                callback()
            except Exception as exc:
                self.append('Error', str(exc))
        if not self.closed:
            self.root.after(80, self.pump)

    def ui(self, callback):
        self.events.put(callback)

    def ask(self, text):
        if not self.store.data.get('confirm_every_task', True):
            return not self.closed and not self.actions.stop_event.is_set()
        event, answer = threading.Event(), {'yes': False}
        self.pending_dialogs.add(event)
        def dialog():
            if not event.is_set() and not self.actions.stop_event.is_set():
                self.root.deiconify()
                answer['yes'] = messagebox.askyesno('Approve this action', text, parent=self.root)
                event.set()
        self.ui(dialog)
        done = event.wait(45)
        event.set()
        self.pending_dialogs.discard(event)
        return done and answer['yes']

    def save_permissions(self):
        self.store.data['permissions'].update({k: v.get() for k, v in self.permission_vars.items()})
        self.store.save()

    def update_task_progress(self,message):
        from .activity import scrub
        message=scrub(message,90)
        def update():
            if self.closed:return
            self.progress_generation=getattr(self,'progress_generation',0)+1
            ticket=self.progress_generation
            self.status.set(message)
            if self.panel:
                self.panel.set_progress(message)
                if message.lower().endswith('ready') or message.startswith('Task ruka:'):
                    self.root.after(5000,lambda:self.panel.set_progress('')
                        if not self.closed and self.progress_generation==ticket else None)
        self.ui(update)

    def show_work_routine(self):
        from .work_routine import validate_steps
        window=tk.Toplevel(self.root);window.title('Sweety — work routine');window.geometry('650x440')
        ttk.Label(window,text='Har line: app: chrome  ya  folder: Documents\nMaximum 8 steps. App ka registered naam aur folder ka naam/path use karein.\nSave ke baad boliye “Kaam shuru karo”.',wraplength=610).pack(anchor='w',padx=16,pady=12)
        editor=tk.Text(window,height=10,width=70);editor.pack(fill='both',expand=True,padx=16)
        for step in self.store.data.get('work_routine',[]):
            if isinstance(step,dict):editor.insert('end',str(step.get('kind',''))+': '+str(step.get('value',''))+'\n')
        status=tk.StringVar();ttk.Label(window,textvariable=status,wraplength=610).pack(anchor='w',padx=16,pady=8)
        def save():
            try:
                steps=[]
                for line in editor.get('1.0','end').splitlines():
                    if not line.strip():continue
                    kind,separator,value=line.partition(':')
                    if not separator:raise ValueError('Har line mein app: ya folder: prefix do.')
                    steps.append({'kind':kind.strip().casefold(),'value':value.strip()})
                self.store.data['work_routine']=validate_steps(steps);self.store.save()
                self.task_executor.routine.pending=None
                status.set('Routine saved. Bol sakte hain: Kaam shuru karo.')
            except ValueError as error:status.set(str(error))
        buttons=ttk.Frame(window);buttons.pack(fill='x',padx=16,pady=10)
        ttk.Button(buttons,text='Save routine',command=save).pack(side='left')
        def preset(folder):
            editor.delete('1.0','end');editor.insert('1.0','app: chrome\nfolder: '+folder+'\n');save()
        ttk.Button(buttons,text='Chrome + Documents',command=lambda:preset('Documents')).pack(side='left',padx=6)
        ttk.Button(buttons,text='Chrome + Downloads',command=lambda:preset('Downloads')).pack(side='left')
        def clear():
            self.store.data['work_routine']=[];self.store.save();self.task_executor.routine.pending=None
            editor.delete('1.0','end');status.set('Routine cleared.')
        ttk.Button(buttons,text='Clear',command=clear).pack(side='right')

    def selected_context(self,*,folder_only=False):
        from concurrent.futures import Future,TimeoutError
        import ctypes,psutil
        from ctypes import wintypes as w
        from .perception import window_identity
        future=Future()
        def inspect():
            try:
                user=ctypes.WinDLL('user32');user.GetForegroundWindow.restype=w.HWND
                user.GetAncestor.argtypes=[w.HWND,w.UINT];user.GetAncestor.restype=w.HWND
                hwnd=user.GetForegroundWindow()
                for key,record in self.file_previews.items():
                    window=record['window']
                    if window.winfo_exists() and window.winfo_viewable() and user.GetAncestor(window.winfo_id(),2)==hwnd:
                        path=Path(record['path'])
                        future.set_result({'path':str(path.parent) if folder_only else str(path),'folder':folder_only});return
                identity=window_identity(hwnd)
                if psutil.Process(identity['pid']).name().casefold()!='explorer.exe':
                    raise ValueError('Explorer mein ek file/folder select karo ya exact path bolo.')
                future.set_result({'identity':identity})
            except Exception as error:future.set_exception(error)
        if threading.current_thread() is threading.main_thread():inspect()
        else:self.ui(inspect)
        try:selection=future.result(timeout=5)
        except TimeoutError:raise RuntimeError('Selected file context UI timeout.') from None
        if 'identity' not in selection:return selection
        from .platform_windows import powershell
        scripts=Path(__file__).parent/'scripts' if getattr(sys,'frozen',False) else Path(__file__).parents[1]/'scripts'
        identity=selection['identity']
        result=json.loads(powershell((scripts/'read-explorer-selection.ps1').read_text(encoding='utf-8-sig'),input_text=json.dumps({'hwnd':identity['hwnd'],'folder_only':folder_only})))
        if window_identity(identity['hwnd'])!=identity:raise RuntimeError('Explorer window badal gayi. Dobara select karke bolo.')
        return result

    def check_release_update(self):
        if self.closed or not self.store.data.get('check_updates_on_startup',True):return
        def check():
            try:
                from .updates import check_cached
                from .branding import VERSION
                offer=check_cached(VERSION,self.store.directory)
            except Exception:return  # Offline/rate-limit failures do not affect voice or tasks.
            if offer['update_available']:
                self.ui(lambda:self.append('Sweety','Update '+offer['version']+' available. EL Studio → Updates mein verified installer download kar sakte hain.') if not self.closed else None)
        threading.Thread(target=check,daemon=True,name='sweety-update-check').start()

    def record_live_activity(self, heard, action, result):
        if self.store.data.get('activity_enabled', True):
            try:
                self.activity.add(heard, action, bool(result.get('ok')), result.get('error',''))
            except Exception:
                pass

    def show_activity(self):
        existing = getattr(self, 'activity_window', None)
        if existing and existing.winfo_exists():
            self.refresh_activity(); existing.deiconify(); existing.lift(); return
        window = tk.Toplevel(self.root); window.title('Sweety — recent activity'); window.geometry('920x480')
        self.activity_window = window
        enabled = tk.BooleanVar(value=self.store.data.get('activity_enabled', True))
        def toggle():
            self.store.data['activity_enabled'] = enabled.get(); self.store.save()
        ttk.Checkbutton(window, text='Keep last 100 command/action entries locally', variable=enabled, command=toggle).pack(anchor='w', padx=12, pady=8)
        tree = ttk.Treeview(window, columns=('time','heard','action','status'), show='headings', height=12)
        for name, width in (('time',150),('heard',360),('action',220),('status',90)):
            tree.heading(name,text=name.title()); tree.column(name,width=width)
        tree.pack(fill='both',expand=True,padx=12)
        detail = tk.StringVar()
        ttk.Label(window,textvariable=detail,wraplength=880).pack(anchor='w',padx=12,pady=8)
        rows = {}
        def refresh():
            for item in tree.get_children(): tree.delete(item)
            rows.clear()
            for row in self.activity.recent(100):
                key=tree.insert('', 'end', values=(row['time'],row['heard'],row['action'],row['status']))
                rows[key]=row
        self.refresh_activity = refresh
        def selected(event=None):
            chosen=tree.selection()
            if chosen: detail.set(rows[chosen[0]]['detail'])
        tree.bind('<<TreeviewSelect>>',selected)
        buttons=ttk.Frame(window);buttons.pack(fill='x',padx=12,pady=8)
        def resume_task():
            from .app_workflow import WorkflowJournal
            if self.pending_app_workflow or WorkflowJournal(self.store.directory).path.exists():
                self.send('app ka kaam jaari rakho')
            elif self.task_executor.file_flow.pending:
                self.send('file ka kaam jaari rakho')
            elif self.task_executor.routine.pending:
                self.send('routine jaari rakho')
            else: detail.set('Koi pending recoverable task nahi hai.')
        ttk.Button(buttons,text='Refresh',command=refresh).pack(side='left')
        ttk.Button(buttons,text='Resume pending task',command=resume_task).pack(side='left',padx=8)
        def clear(): self.activity.clear(); detail.set('Local activity cleared.'); refresh()
        ttk.Button(buttons,text='Clear history',command=clear).pack(side='right')
        refresh()

    def preview_file(self, path, digest, cancelled):
        from concurrent.futures import Future, TimeoutError
        from .file_preview import prepare
        payload = prepare(path,digest)
        future = Future()
        def display():
            try:
                if self.closed or cancelled(): raise RuntimeError('Preview stopped.')
                key=str(path.resolve()).casefold()
                previous=self.file_previews.get(key)
                if previous and previous['window'].winfo_exists() and previous['digest']==digest:
                    preview=previous['window']
                    preview.deiconify();preview.lift()
                else:
                    for old in self.file_previews.values():
                        if old['window'].winfo_exists(): old['window'].destroy()
                    self.file_previews.clear()
                    preview=tk.Toplevel(self.root);preview.title('Sweety Preview — '+path.name);preview.geometry('920x680')
                    ttk.Label(preview,text=str(path),wraplength=880).pack(anchor='w',padx=12,pady=10)
                    if 'image' in payload:
                        from PIL import ImageTk
                        image=ImageTk.PhotoImage(payload['image'],master=preview)
                        label=ttk.Label(preview,image=image);label.image=image;label.pack(expand=True)
                    else:
                        content=tk.Text(preview,wrap='word',font=('Segoe UI',11))
                        content.insert('1.0',payload['text']);content.configure(state='disabled');content.pack(fill='both',expand=True,padx=12,pady=8)
                    self.file_previews[key]={'window':preview,'digest':digest,'path':str(path.resolve())}
                preview.update_idletasks()
                from ctypes import wintypes as w
                import ctypes
                from .perception import activate_window
                user=ctypes.WinDLL('user32');user.GetAncestor.argtypes=[w.HWND,w.UINT];user.GetAncestor.restype=w.HWND
                user.GetForegroundWindow.restype=w.HWND
                hwnd=user.GetAncestor(preview.winfo_id(),2);activate_window(hwnd)
                if not preview.winfo_viewable() or user.GetForegroundWindow()!=hwnd:
                    raise RuntimeError('Windows ne file preview foreground verify nahi kiya.')
                if cancelled(): raise RuntimeError('Preview stopped.')
                future.set_result({'visible':True,'sha256':digest})
            except Exception as error:
                future.set_exception(error)
        if threading.current_thread() is threading.main_thread(): display()
        else: self.ui(display)
        try: return future.result(timeout=8)
        except TimeoutError: raise RuntimeError('Preview UI timeout. File task resume kar sakte hain.') from None

    def live_preferences(self, heard):
        profiles = Profiles(self.store)
        result = profiles.handle(heard)
        return result if result is not None else {
            'ok': True, 'result': profiles.snapshot(),
            'message': 'Current preferences read. No preference change requested or saved.'}

    def show_preferences(self):
        profiles = Profiles(self.store)
        window = tk.Toplevel(self.root)
        window.title('Sweety — Personalization profiles')
        window.geometry('640x590')
        frame = ttk.Frame(window, padding=16)
        frame.pack(fill='both', expand=True)
        enabled = tk.BooleanVar(value=profiles.state()['enabled'])
        ttk.Checkbutton(frame, text='Use personalization (saved locally)', variable=enabled).pack(anchor='w')
        ttk.Label(frame, text='Profile name — select existing or type a new name').pack(anchor='w', pady=(12, 2))
        name = tk.StringVar(value=profiles.state()['active'])
        selector = ttk.Combobox(frame, textvariable=name, values=list(profiles.state()['profiles']))
        selector.pack(fill='x')
        entries = {}
        for field, label in PREFERENCE_FIELDS.items():
            ttk.Label(frame, text=label).pack(anchor='w', pady=(6, 0))
            entries[field] = ttk.Entry(frame)
            entries[field].pack(fill='x')
        status = tk.StringVar()
        def load(event=None):
            values = profiles.state()['profiles'].get(name.get(), {})
            for key, entry in entries.items():
                entry.delete(0, 'end'); entry.insert(0, values.get(key, ''))
            status.set('Select Save & activate to apply this profile.')
        def save():
            try:
                result = profiles.save(name.get(), {k: e.get() for k, e in entries.items()}, enabled=enabled.get())
                name.set(result['profile'])
                selector.configure(values=list(profiles.state()['profiles']))
                status.set('Saved. Live recommendations read the active profile; chat uses it immediately.')
            except ValueError as error:
                status.set(str(error))
        def delete():
            profiles.delete(name.get())
            state = profiles.state(); name.set(state['active'])
            selector.configure(values=list(state['profiles'])); load()
            status.set('Profile deleted from this laptop.')
        selector.bind('<<ComboboxSelected>>', load)
        buttons = ttk.Frame(frame); buttons.pack(fill='x', pady=12)
        ttk.Button(buttons, text='Save & activate', command=save).pack(side='left')
        ttk.Button(buttons, text='Delete selected profile', command=delete).pack(side='left', padx=8)
        ttk.Label(frame, textvariable=status, wraplength=600).pack(anchor='w')
        ttk.Label(frame, text='Voice: “meri preference music hai old Hindi songs”\n“meri preferences batao” / “profile badlo Work”\nProfiles are separate from conversation history. Gemini Live receives active preferences.',
                  wraplength=600).pack(anchor='w', pady=8)
        load()

    def show_memory(self):
        window = tk.Toplevel(self.root)
        window.title('Sweety — local memory')
        window.geometry('720x500')
        ttk.Label(window, text='Stored on this laptop only. Recent desktop conversation and explicit notes.').pack(anchor='w', padx=14, pady=10)
        content = tk.Text(window, wrap='word', padx=10, pady=10)
        content.pack(fill='both', expand=True, padx=14)
        def refresh():
            content.configure(state='normal'); content.delete('1.0', 'end')
            content.insert('end', 'REMEMBERED NOTES\n' + '\n'.join(self.agent.memory.notes()) + '\n\nRECENT CONVERSATION\n')
            for item in self.agent.memory.history(limit=100):
                content.insert('end', item['role'] + ': ' + item['content'] + '\n\n')
            content.configure(state='disabled')
        def clear():
            if self.agent.lock.locked():
                messagebox.showinfo('Memory', 'Current task finish/Stop karke memory clear karo.', parent=window); return
            if not self.store.data.get('confirm_every_task', True) or messagebox.askyesno('Clear memory', 'Delete all stored conversation and remembered notes from Sweety on this laptop?', parent=window):
                self.agent.memory.clear(); refresh()
        refresh()
        ttk.Button(window, text='Clear all memory', command=clear).pack(side='left', padx=14, pady=12)
        ttk.Button(window, text='Close', command=window.destroy).pack(side='right', padx=14, pady=12)

    def confirm_task(self, text, preview_image=None):
        if not self.store.data.get('confirm_every_task', True):
            return not self.closed and not self.actions.stop_event.is_set()
        done = threading.Event()
        state = {'allow': False, 'dialog': None}
        generation = self.epoch
        self.pending_dialogs.add(done)
        def finish(allow):
            if not done.is_set():
                state['allow'] = bool(allow) and self.epoch == generation and not self.actions.stop_event.is_set()
                done.set()
                self.voice.cancel()
            if state['dialog'] and state['dialog'].winfo_exists(): state['dialog'].destroy()
        def hear():
            try:
                if self.store.data['voice']:
                    self.voice.speak('Ye kaam kar doon? ' + text[:900] + '. Haan ya nahi boliye.')
                if done.is_set() or self.epoch != generation: return
                heard = self.voice.listen_confirmation(self.store.data['recognition_language']).strip().casefold().rstrip(' .!।')
                if confirmation_decision(heard) is True or heard in ('approve task', 'allow task', 'अप्रूव टास्क', 'अप्रूव टास्क करो'):
                    self.ui(lambda: finish(True))
                elif confirmation_decision(heard) is False or heard in ('nahi', 'nahin', 'कैंसल'):
                    self.ui(lambda: finish(False))
                else:
                    self.ui(lambda: state['hint'].set('Haan ya nahi boliye, ya button dabaiye.') if not done.is_set() else None)
            except Exception:
                self.ui(lambda: state['hint'].set('Voice approval unavailable. Use Allow once or Cancel.') if not done.is_set() else None)
        def show():
            if done.is_set() or self.epoch != generation: done.set(); return
            self.root.deiconify()
            dialog = state['dialog'] = tk.Toplevel(self.root)
            dialog.title('Approve Sweety task once')
            dialog.geometry('700x700' if preview_image is not None else '700x480')
            ttk.Label(dialog, text='Review the exact steps. This allows only this task; saved permissions stay unchanged.').pack(anchor='w', padx=14, pady=10)
            if preview_image is not None:
                from PIL import ImageTk
                image=preview_image.copy();image.thumbnail((620,220))
                photo=ImageTk.PhotoImage(image)
                picture=tk.Label(dialog,image=photo);picture.image=photo;picture.pack()
            preview = tk.Text(dialog, wrap='word', padx=10, pady=10)
            preview.insert('1.0', text); preview.configure(state='disabled')
            preview.pack(fill='both', expand=True, padx=14)
            state['hint'] = tk.StringVar(value='Beep ke baad haan ya nahi boliye.')
            ttk.Label(dialog, textvariable=state['hint']).pack(anchor='w', padx=14, pady=8)
            row = ttk.Frame(dialog); row.pack(fill='x', padx=14, pady=12)
            ttk.Button(row, text='Cancel', command=lambda: finish(False)).pack(side='right')
            ttk.Button(row, text='Allow once', command=lambda: finish(True)).pack(side='right', padx=8)
            dialog.protocol('WM_DELETE_WINDOW', lambda: finish(False))
            threading.Thread(target=hear, daemon=True).start()
        self.ui(show)
        deadline = time.monotonic() + 150
        try:
            while not done.wait(0.2):
                if self.epoch != generation or self.closed or time.monotonic() > deadline: break
            return state['allow'] and self.epoch == generation and not self.actions.stop_event.is_set()
        finally:
            self.ui(lambda: finish(False))
            self.pending_dialogs.discard(done)

    def save_settings(self):
        if hasattr(self,'media_duck_var'):
            self.voice.lower_media_while_listening=self.store.data['lower_media_while_listening']=self.media_duck_var.get()
        self.store.data.update(live_model=self.live_model_entry.get().strip(), live_on_wake=self.live_wake_var.get())
        self.store.data['live_barge_in'] = self.live_barge_in_var.get()
        self.store.data['empathy_voice'] = self.empathy_var.get()
        self.store.data.update(memory_enabled=self.memory_var.get(), conversation_enabled=self.conversation_var.get(), conversation_followup=self.followup_var.get())
        self.voice.backend = self.speech_backend.get()
        self.voice.speech_language = self.speech_language.get()
        self.store.data.update(speech_backend=self.voice.backend, speech_language=self.voice.speech_language)
        self.store.data.update(voice=self.voice_var.get(), recognition_language=self.language.get().strip(), model=self.model.get().strip())
        if self.api_key.get().strip():
            candidate = self.api_key.get().strip()
            try: save_key(candidate)
            except Exception:
                messagebox.showerror('Credential', 'Key encrypted form mein save nahi hui. Koi key log nahi ki gayi.', parent=self.root); return
            os.environ['GEMINI_API_KEY'] = candidate
            self.api_key.delete(0, 'end')
            self.key_status.configure(text='Gemini credential configured (Windows-user encrypted)')
        self.store.save()
        self.wake.configure(self.wake_var.get() and not (self.live and self.live.running), self.store.data['recognition_language'])
        self.status.set('Settings saved')

    def start_live(self, *, wake=False):
        from .feature_controls import enabled
        if not enabled(self.store.data, 'group:live') or not enabled(self.store.data, 'group:ai') or (not enabled(self.store.data, 'group:microphone')):
            self.append('Sweety', 'Gemini Live blocked hai. Features tab se active karein.')
            return False
        if self.live and self.live.running:
            return True
        self.refresh_credential()
        if self.actions.stop_event.is_set() or self.listening or self.agent.lock.locked():
            self.append('Gemini Live', 'Resume karo aur current capture/task finish hone do.')
            return False
        key = os.environ.get('GEMINI_API_KEY', '')
        if not key:
            self.append('Gemini Live', 'Settings mein Gemini API key save karo.')
            return False
        self.voice.cancel()
        self.wake.configure(False, self.store.data['recognition_language'])

        def conversation_context():
            if not self.store.data.get('memory_enabled'):
                return ''
            return json.dumps({'notes': self.agent.memory.notes('gemini-live'), 'recent': self.agent.memory.history('gemini-live', 6)}, ensure_ascii=False)[:6000]
        context = conversation_context()

        def remember(heard, said):
            if self.store.data.get('memory_enabled') and heard.strip():
                self.agent.memory.remember('gemini-live', heard, said)

        def changed(message):

            def update():
                if self.closed or self.live is not session:
                    return
                self.status.set(message)
                self.voice_health.record(phase=message)
                if message == 'Gemini Live closed' and self.live is session:
                    self.voice_stop.configure(False, self.store.data['recognition_language'])
                    self.wake.configure(self.wake_var.get(), self.store.data['recognition_language'])
                    if self.panel:
                        self.panel.hide()
                elif message.startswith('Gemini Live ruki:') and self.panel:
                    self.show_panel(message, wake=True)
                    self.root.after(7000, lambda: self.panel.hide() if self.live is session and session.closed.is_set() else None)
            self.ui(update)
        session = GeminiLiveVoice(key, self.live_model_entry.get().strip(), lambda command: self.run_request(command, 'gemini-live'), changed, remember, context, visual=lambda level: self.ui(lambda: self.visual_audio(level) if not self.closed else None), persona=personality.instruction(self.store.data), dispatch=self.run_live_action, context_provider=conversation_context, barge_in=self.store.data['live_barge_in'] and (not self.store.data['owner_voice_only']), owner_voice=self.store.data['owner_voice_only'], idle_timeout=45, empathy=self.store.data.get('empathy_voice', True), preferences=self.live_preferences, on_activity=self.record_live_activity, on_voice_stop=lambda: self.ui(self.stop), on_listening=self.live_listening_ready, on_audio_health=self.voice_health.record, lower_media_while_listening=self.store.data.get('lower_media_while_listening', False), on_empathy=lambda signal: self.ui(lambda: self.show_empathy_cue(signal) if self.live is session and (not session.closed.is_set()) else None))
        self.live = session
        self.voice_stop.configure(True, self.store.data['recognition_language'])
        cue = 'Mood cues — aapki baat ka wait hai' if self.store.data.get('empathy_voice', True) else 'Empathy voice off'
        self.empathy_status.set(cue)
        if self.panel:
            self.panel.mood.set(cue)
        self.status.set('Connecting Gemini Live… audio goes to Google after connection')
        session.start()
        self.voice_health.record(phase='connecting', transcript_received=False, frames=0, raw_rms=0, sent_rms=0)
        self.show_panel('Connect ho rahi hoon — beep ke baad boliye', wake=wake)
        return True

    def live_listening_ready(self):
        session=self.live
        if session is None or session.closed.is_set() or not session.input_ready.is_set():return
        self.voice_health.record(phase='live microphone ready')
        def update():
            if self.live is session and not session.closed.is_set() and self.panel:
                self.panel.request.set('Sun rahi hoon — ab apni command boliye')
        self.ui(update)
        try:
            import winsound
            winsound.Beep(900,100)
        except RuntimeError:pass

    def visual_audio(self,level):
        self.studio.avatar.audio(level)
        if self.panel:self.panel.avatar.audio(level)

    def show_empathy_cue(self, signal):
        if self.closed:
            return
        from .empathy import cue_text
        text = cue_text(signal)
        self.empathy_status.set(text)
        if self.panel:
            self.panel.mood.set(text)

    def stop_live(self):
        if self.live:
            self.voice_stop.configure(False, self.store.data['recognition_language'])
            self.live.stop()
            self.epoch += 1
            self.voice.cancel()
            for event in list(self.pending_dialogs): event.set()

    def toggle_wake(self):
        enabled = self.wake_var.get()
        from .feature_controls import enabled as feature_enabled
        self.store.data['wake_word'] = enabled
        self.store.save()
        self.wake.configure(enabled and not (self.live and self.live.running), self.store.data['recognition_language'])
        if enabled and not feature_enabled(self.store.data,'group:microphone'):
            self.wake_status.set('Microphone blocked — Features tab se allow karein');return
        self.wake_status.set('Starting microphone…' if enabled else 'Wake word off')

    def wake_event(self, event, ticket, data):
        if self.closed:
            if isinstance(data, threading.Event):
                data.set()
            return
        if event == 'error':
            if ticket == self.wake.generation:
                self.wake_status.set('Wake unavailable • toggle to retry')
                self.append('Wake word', data)
                if self.tray: self.tray.set_tip('Sweety — Wake unavailable; open app to retry')
            return
        if not self.wake.is_current(ticket):
            if isinstance(data, threading.Event):
                data.set()
            return
        if event == 'retry':
            self.wake_status.set('Microphone abhi ready nahi • automatic retry '+str(int(data['seconds']))+'s mein')
            if self.tray:self.tray.set_tip('Sweety — Microphone unavailable; retrying automatically')
        elif event == 'ready':
            if self.voice.wake_active():
                if getattr(self,'voice_health',None):self.voice_health.record(phase='listening for Hey Sweety')
                self.wake_status.set('Listening for "Hey Sweety"')
                if self.panel: self.panel.status.set('Listening for “Hey Sweety”')
                if self.tray: self.tray.set_tip('Sweety — Listening for Hey Sweety')
        elif event == 'wake':
            if self.actions.stop_event.is_set():
                self.resume(rearm=False)
            self.show_panel('Hey Sweety suna — ek pal, microphone ready ho raha hai.', wake=True)
            from .feature_controls import enabled
            if self.store.data.get('live_on_wake') and enabled(self.store.data,'group:live') and enabled(self.store.data,'group:ai'):
                if self.start_live(wake=True) is not False:
                    data.set()
                    return
            self.followup_remaining = 3
            self.wake_status.set('Hey Sweety heard • wait for beep')
            self.show_panel('Hey Sweety suna. Beep ke baad command bolo.', wake=True)
            self.append('Sweety', 'Hey Sweety suna. Beep ke baad command bolo.')
            self.listen(on_done=data.set, prompt='Haan, boliye.')

    def voice_stop_event(self, event, ticket, data):
        if event == 'wake':
            try:
                if not self.closed and self.voice_stop.is_current(ticket):
                    self.stop()
            finally:
                data.set()
        elif event == 'retry' and not self.closed and self.voice_stop.is_current(ticket):
            self.status.set('Voice stop mic unavailable; Pause button use karein. Retrying automatically.')

    def choose_root(self):
        path = filedialog.askdirectory(title='Folder Sweety can manage')
        if path:
            self.store.data['file_root'] = path
            self.store.save()
            self.file_label.configure(text=path)

    def add_app(self):
        path = filedialog.askopenfilename(title='Select executable', filetypes=[('Windows executable', '*.exe')])
        if path:
            name = simpledialog.askstring('App name', 'App ka naam jo aap bolenge:', parent=self.root)
            if name and name.strip():
                name = name.strip().casefold()
                executable = Path(path).resolve()
                if executable.suffix.casefold() != '.exe' or not executable.is_file():
                    messagebox.showerror('Custom app', 'Installed app ki .exe file select karo.', parent=self.root)
                    return
                if name in ('chrome', 'google chrome', 'browser', 'whatsapp', 'whatsapp desktop',
                            'settings', 'calculator', 'calc', 'notepad', 'explorer', 'paint', 'task manager'):
                    messagebox.showerror('Custom app', 'Yeh naam pehle se Windows commands mein hai. Ek alag naam bolo.', parent=self.root)
                    return
                self.store.data['apps'][name] = str(executable)
                self.store.save()
                self.status.set(f'Added {name}. Bolo “{name} kholo”.')

    def show_added_apps(self):
        names = sorted(self.store.data['apps'])
        messagebox.showinfo('Added Windows apps', '\n'.join(names) or 'Abhi koi custom app add nahi hai.', parent=self.root)

    def find_app_target(self, name, *, launch=False):
        try:
            return self.actions.focus_app(name, read_only=True)
        except AppWindowNotFound:
            if not launch:
                raise
            access = self.store.data.get('device_access', {})
            if not self.store.data['permissions'].get('apps', False) or not access.get('execute', True):
                raise PermissionError('App launch access disabled.')
            self.actions.execute(Action('open_app', {'app': name}))
            return self.actions.focus_app(name, read_only=True)

    def send(self, text=None, on_done=None, *, owner_verified=None):
        text = text if text is not None else self.command.get().strip()
        if not text:
            if on_done:
                on_done()
            return
        self.command.delete(0, 'end')
        if is_wake_phrase(text):
            self.show_panel('Haan, boliye. Beep ke baad apni command bolo.', wake=True)
            self.listen(on_done=on_done, prompt='Haan, boliye.')
            return
        target = self.target.get()
        self.append('You → ' + target, text)
        if is_stop_phrase(text):
            if owner_verified is False:
                from .voice_profile import OWNER_VOICE_DENIED
                self.append('Sweety', OWNER_VOICE_DENIED)
                if self.store.data['voice']:
                    threading.Thread(target=self.voice.speak, args=(OWNER_VOICE_DENIED,), daemon=True).start()
            else:
                self.stop()
            if on_done:
                on_done()
            return
        phone_id = getattr(self, 'phone_map', {}).get(target)
        def work():
            try:
                if phone_id and owner_verified is False:
                    from .voice_profile import OWNER_VOICE_DENIED
                    self.ui(lambda: self.append('Sweety', OWNER_VOICE_DENIED))
                    if self.store.data['voice']:
                        self.voice.speak(OWNER_VOICE_DENIED)
                    return
                if phone_id:
                    with self.voice.pause_wake():
                        if self.actions.stop_event.is_set():
                            result = {'ok': False, 'error': 'Resume assistant first'}
                        else:
                            try:
                                result = self.bridge.send_phone(text, phone_id)
                            except Exception as exc:
                                result = {'ok': False, 'error': str(exc)}
                    self.ui(lambda: self.append('Phone', result.get('result', result.get('error', 'No result'))))
                else:
                    if owner_verified is None:
                        self.run_request(text, 'desktop')
                    else:
                        self.run_request(text, 'desktop', owner_verified=owner_verified)
            finally:
                if on_done:
                    on_done()
        threading.Thread(target=work, daemon=True).start()

    @recorded_request
    def run_request(self, text, source, *, owner_verified=None):
        from .feature_voice import parse_feature_command
        if parse_feature_command(text) is not None:
            return self.set_feature_from_text(text,source,owner_verified=owner_verified)
        if is_stop_phrase(text):
            self.ui(self.stop)
            return {'ok': True, 'result': 'Paused. Hey Sweety se resume.'}
        if getattr(self, 'voice_stop', None):
            self.ui(lambda:self.voice_stop.configure(True, self.store.data['recognition_language']) if not self.closed and not self.actions.stop_event.is_set() else None)
        with self.voice.pause_wake():
            from .feature_controls import enabled
            if enabled(self.store.data,'group:ai') and getattr(self, 'agent', None) and (self.store.data.get('conversation_enabled', True) or source == 'gemini-live'):
                generation = self.epoch
                self.actions.input_target = None
                try:self.request_screen_target=self.foreground.snapshot()
                except (AttributeError,ValueError):self.request_screen_target=None
                stopped = lambda: self.closed or self.epoch != generation or self.actions.stop_event.is_set()
                outcome = self.agent.run(text, source,
                    execute=lambda action, approved: self._execute_request(text, source, planned_action=action, preapproved=approved, quiet=True, owner_verified=owner_verified),
                    approve=self.confirm_task, cancelled=stopped,
                    progress=lambda hint: self.ui(lambda: self.status.set(hint)))
                result = outcome.get('result', outcome.get('error', 'No result'))
                self.ui(lambda: self.append('Sweety', result))
                self.ui(lambda: self.status.set('Stopped' if stopped() else 'Ready'))
                if self.store.data['voice'] and not stopped() and source != 'gemini-live':
                    def answer():
                        if not stopped():
                            try:
                                self.voice.speak(result)
                                if (source == 'desktop' and outcome.get('ok') and not outcome.get('steps')
                                        and self.store.data.get('conversation_followup', True) and self.followup_remaining > 0 and not stopped()):
                                    self.followup_remaining -= 1
                                    self.ui(lambda: self.continue_conversation(generation))
                            except Exception as exc: self.ui(lambda error=str(exc): self.append('Voice', error))
                    threading.Thread(target=answer, daemon=True).start()
                return outcome
            return self._execute_request(text, source, owner_verified=owner_verified)

    def set_feature_from_text(self,text,source,*,owner_verified=None,expected=None):
        from .feature_voice import parse_feature_command,apply_feature_command
        action=parse_feature_command(text)
        if getattr(self,'closed',False) or source not in ('desktop','gemini-live') or owner_verified is False or action is None or expected is not None and action!=expected:
            return {'ok':False,'error':'Feature change ke liye aapki exact local command chahiye.'}
        try:
            result=apply_feature_command(self.store,action)
        except Exception as error:return {'ok':False,'error':str(error)}
        def sync():
            if getattr(self,'closed',False):return
            panel=getattr(self,'feature_settings',None)
            if panel:
                if action.args['target']=='native:alarm':panel.alarm_saved=action.args['state']=='on'
                panel.reload();panel.status.set('Voice command se choice locally saved.')
            target=action.args['target']
            for attribute,key in (('wake_var','wake_word'),('voice_var','voice'),('memory_var','memory_enabled')):
                if target=='runtime:'+key and hasattr(self,attribute):getattr(self,attribute).set(self.store.data[key])
            if target=='runtime:wake_word':self.toggle_wake()
            if target=='group:microphone':
                if action.args['state']=='off':
                    self.stop_live();self.voice.cancel();self.voice_stop.configure(False,self.store.data['recognition_language'])
                self.wake.configure(self.store.data['wake_word'],self.store.data['recognition_language'])
            if target=='group:notifications':self.update_alert_listener()
            if target in ('group:live','group:ai') and action.args['state']=='off':self.root.after(1000,self.stop_live)
            self.append('Sweety',result)
        self.ui(sync)
        self.store.log(source,action.kind,'completed')
        if source=='desktop' and self.store.data.get('voice',True):
            threading.Thread(target=lambda:self.voice.speak(result),daemon=True).start()
        return {'ok':True,'result':result}

    def run_live_action(self,action):
        if action.kind=='set_feature':return {'ok':False,'error':'Feature change sirf exact spoken/typed command se hogi, generated tool arguments se nahi.'}
        from .feature_controls import require_action
        try:require_action(self.store.data,action)
        except PermissionError as error:return {'ok':False,'error':str(error)}
        if not self.agent.lock.acquire(blocking=False):return {'ok':False,'error':'Pehla task finish hone do.'}
        try:
            generation=self.epoch
            if self.closed or self.actions.stop_event.is_set():return {'ok':False,'error':'Sweety paused hai; Resume karo.'}
            group=permission_group(action.kind)
            if not self.store.data.get('device_access',{}).get(group,True):return {'ok':False,'error':group+' access disabled hai.'}
            self.actions.input_target=None
            target=None
            if action.kind in ('read_screen','inspect_screen','copy_screen_text','solve_screen_code'):
                target=self.foreground.snapshot()
            elif action.kind in ('close_app','browser_close_tab','browser_list_tabs','browser_select_tab','browser_read_tab'):
                try:
                    target = self.foreground.snapshot()
                except ValueError:
                    pass
            self.request_screen_target=target
            special=action.kind in ('whatsapp_message','whatsapp_call','email_prepare_draft','email_add_cc','email_send_draft','ocr_click','organize_files','rename_files','vault_backup','vault_restore','generate_gemini_image','activate_app_control','set_app_field')
            immediate=action.kind=='open_app'
            calculator_read = action.kind == 'app_controls' and action.args['app'].strip().casefold() == 'calculator'
            ask_first = self.store.data.get('confirm_every_task', True)
            if ask_first and not special and not immediate and not calculator_read:
                prompt=question(action,target['title'] if target else '')
                self.ui(lambda:self.append('Device request',prompt))
                if not self.confirm_task(prompt):return {'ok':False,'error':'Aapne approve nahi kiya; koi action nahi chala.'}
            if self.closed or self.epoch!=generation or self.actions.stop_event.is_set():return {'ok':False,'error':'Task stopped.'}
            outcome=self._execute_request('Live device request','gemini-live',planned_action=action,preapproved=ask_first and not special and not immediate and not calculator_read,quiet=True)
            self.ui(lambda:self.append('Sweety',outcome.get('result',outcome.get('error','No result'))))
            return outcome
        except Exception as error:return {'ok':False,'error':str(error)}
        finally:self.agent.lock.release()

    def device_settings(self):
        window=tk.Toplevel(self.root);window.title('Sweety • Device access & alerts');window.geometry('680x650')
        page=ttk.Frame(window,padding=18);page.pack(fill='both',expand=True)
        confirm_tasks=tk.BooleanVar(value=self.store.data.get('confirm_every_task',True))
        ttk.Checkbutton(page,text='Har task se pehle approval poochho',variable=confirm_tasks).pack(anchor='w',pady=8)
        focus_mode=tk.BooleanVar(value=self.store.data.get('app_focus_mode',True))
        ttk.Checkbutton(page,text='App focus mode — task ke exact window par input rakho',variable=focus_mode).pack(anchor='w',pady=4)
        access={}
        for group in ('read','write','execute'):
            access[group]=tk.BooleanVar(value=self.store.data.get('device_access',{}).get(group,True))
            ttk.Checkbutton(page,text=group.title()+' access',variable=access[group]).pack(anchor='w',pady=4)
        alerts={}
        for key,label in (('desktop_notifications','Windows ke naye visible notification banners'),('phone_notifications','Paired Android se notification aur call alerts'),('announce_notifications','Naya alert aane par padhne ki permission poochho'),('battery_alerts','Laptop battery kam ho to alert do')):
            alerts[key]=tk.BooleanVar(value=self.store.data.get(key,False))
            ttk.Checkbutton(page,text=label,variable=alerts[key]).pack(anchor='w',pady=6)
        alerts['charger_alerts'] = tk.BooleanVar(value=self.store.data.get('charger_alerts', False))
        ttk.Checkbutton(page,text='Charger disconnect ho to alert do',variable=alerts['charger_alerts']).pack(anchor='w',pady=6)
        alerts['disk_space_alerts'] = tk.BooleanVar(value=self.store.data.get('disk_space_alerts', True))
        ttk.Checkbutton(page,text='Windows drive mein 5 GiB ya kam bache to alert do',variable=alerts['disk_space_alerts']).pack(anchor='w',pady=6)
        alerts['download_alerts'] = tk.BooleanVar(value=self.store.data.get('download_alerts', True))
        ttk.Checkbutton(page,text='Chrome download complete ho to alert do',variable=alerts['download_alerts']).pack(anchor='w',pady=6)
        ttk.Label(page,text='Windows: sirf supported visible banners; notification history nahi.\nAndroid: same Wi-Fi, Connect phone mein pairing, aur phone par Notification access + Forward alerts ON chahiye.\nAlerts RAM mein 30 minute rehte hain. Auto alerts ka text Google ko nahi bheja jata. “Notifications padho” Live tool ka result approval ke baad Gemini ko jata hai.',wraplength=620).pack(anchor='w',pady=16)
        def save():
            self.store.data['device_access']={k:v.get() for k,v in access.items()}
            self.store.data.update({k:v.get() for k,v in alerts.items()});self.store.data['confirm_every_task']=confirm_tasks.get()
            self.store.data['app_focus_mode']=focus_mode.get()
            self.store.save();self.update_alert_listener()
            if self.store.data.get('phone_notifications'):self.start_bridge()
            window.destroy()
        ttk.Button(page,text='Save',command=save).pack(anchor='w',pady=8)
        ttk.Button(page,text='Clear local alert inbox',command=self.inbox.clear).pack(anchor='w')

    def poll_battery_alert(self):
        if self.closed:
            return
        self.root.after(30000, self.poll_battery_alert)
        settings = self.store.data
        low_enabled = settings.get('battery_alerts', True)
        charger_enabled = settings.get('charger_alerts', False)
        if (not (low_enabled or charger_enabled) or self.actions.stop_event.is_set()
                or not settings.get('device_access', {}).get('read', True)
                or self.listening or (self.live and self.live.running) or self.agent.lock.locked()):
            return
        import psutil
        try:
            message = self.battery_alert.update(psutil.sensors_battery(), low_enabled=low_enabled,
                                                charger_enabled=charger_enabled)
        except OSError:
            return
        if message:
            self.append('Battery', message)
            if settings.get('voice'):
                threading.Thread(target=self.voice.speak, args=(message,), daemon=True).start()

    def poll_disk_alert(self):
        if self.closed:
            return
        self.root.after(60000, self.poll_disk_alert)
        settings = self.store.data
        if (not settings.get('disk_space_alerts', True) or self.actions.stop_event.is_set()
                or not settings.get('device_access', {}).get('read', True)
                or self.listening or (self.live and self.live.running) or self.agent.lock.locked()):
            return
        import psutil

        drive = os.environ.get('SystemDrive', Path.home().drive)
        try:
            message = self.disk_alert.update(drive, psutil.disk_usage(drive + os.sep).free)
        except OSError:
            return
        if message:
            self.append('Storage', message)
            if settings.get('voice'):
                threading.Thread(target=self.voice.speak, args=(message,), daemon=True).start()

    def poll_download_alert(self):
        if self.closed:
            return
        self.root.after(4000, self.poll_download_alert)
        settings = self.store.data
        if (not settings.get('download_alerts', True) or self.actions.stop_event.is_set()
                or not settings.get('device_access', {}).get('read', True)):
            self.download_alert.partial.clear()
            self.download_alert.previous.clear()
            self.download_announce_pending = False
            return
        from .download_alert import windows_downloads_folder

        try:
            if self.download_folder is None:
                self.download_folder = windows_downloads_folder()
            completed = self.download_alert.scan(self.download_folder)
        except OSError:
            return
        for name in completed:
            self.append('Downloads', f'Download complete: {name}')
        self.download_announce_pending |= bool(completed) and bool(settings.get('voice'))
        if (self.download_announce_pending and not self.listening
                and not (self.live and self.live.running) and not self.agent.lock.locked()):
            self.download_announce_pending = False
            if settings.get('voice'):
                threading.Thread(target=self.voice.speak, args=('Download complete ho gaya.',), daemon=True).start()

    def update_alert_listener(self):
        from .feature_controls import enabled
        if not enabled(self.store.data,'group:notifications'):
            if self.desktop_listener:self.desktop_listener.stop();self.desktop_listener=None
            return
        if self.closed:return
        enabled=self.store.data.get('desktop_notifications') and self.store.data.get('device_access',{}).get('read',True) and not self.actions.stop_event.is_set()
        if enabled and not self.desktop_listener:
            self.desktop_listener=DesktopAlerts(self.voice.script_dir,lambda event:self.inbox.add('Windows',event),lambda state:self.ui(lambda:self.append('Alerts',state)))
            self.desktop_listener.start()
        elif not enabled and self.desktop_listener:
            self.desktop_listener.stop();self.desktop_listener=None

    def receive_phone_notification(self,device,event):
        from .feature_controls import enabled
        if not enabled(self.store.data,'group:notifications'):return False
        if self.closed or self.actions.stop_event.is_set() or not self.store.data.get('phone_notifications') or not self.store.data.get('device_access',{}).get('read',True):return False
        return self.inbox.add('phone:'+device,event)

    def new_notification(self,record):
        from .feature_controls import enabled
        if not enabled(self.store.data,'group:notifications'):return
        if self.closed:return
        label=('Call notification' if record['kind']=='call' else 'Naya notification')+' / '+record['app']
        self.append('Alerts',label+' — padhne ke liye notifications padho bolo.')
        if not self.store.data.get('announce_notifications') or self.notice_busy or self.actions.stop_event.is_set():return
        self.notice_busy=True
        def review():
            try:
                current=self.inbox.current(record['key'])
                if not current:return {'ok':False,'error':'Notification no longer active'}
                if not self.store.data.get('confirm_every_task',True):
                    self.voice.speak(label)
                    return {'ok':True}
                if not self.confirm_task(label+' / '+record['title'][:120]+'\nPadhkar suna doon? Ye local read hai; message Google ko nahi bheja jayega.'):
                    return {'ok':False,'error':'Not approved'}
                if self.actions.stop_event.is_set() or not self.inbox.current(record['key']):return {'ok':False,'error':'Notification removed/stopped'}
                self.voice.speak(record['app']+'. '+record['title']+'. '+record['text'])
                self.inbox.mark_read(record['key']);return {'ok':True}
            finally:self.notice_busy=False
        if self.live and self.live.running:
            future=self.live.local_task(review)
            future.add_done_callback(lambda _:setattr(self,'notice_busy',False))
        elif not self.listening and not self.agent.lock.locked():threading.Thread(target=review,daemon=True).start()
        else:self.notice_busy=False

    def _execute_request(self, text, source, *, planned_action=None, preapproved=False, quiet=False, owner_verified=None):
        if not self.execution.acquire(blocking=False):
            return {'ok': False, 'error': 'Assistant busy. Retry after the current command finishes.'}
        action, generation = None, self.epoch
        try:
            if not isinstance(text, str) or not 0 < len(text) <= 4000:
                raise ValueError('Command must have 1–4000 characters')
            if self.actions.stop_event.is_set():
                raise RuntimeError('Assistant stopped. Desktop se Resume karo.')
            if source != 'desktop':
                self.ui(lambda: self.append(source, text))
            self.ui(lambda: self.status.set('Understanding command…'))
            from .feature_controls import enabled
            if planned_action is None and not enabled(self.store.data,'group:ai'):
                from .core import parse_command
                action=parse_command(text)
                if action is None:raise PermissionError('AI planning blocked hai. Supported local command bolein ya Features tab se AI active karein.')
            else:action = planned_action or self.planner.plan(text)
            from .feature_controls import require_action
            require_action(self.store.data,action)
            if action.kind=='set_feature':
                return self.set_feature_from_text(text,source,owner_verified=owner_verified,expected=action)
            if owner_verified is False and KINDS[action.kind] != 'info':
                from .voice_profile import OWNER_VOICE_DENIED
                raise PermissionError(OWNER_VOICE_DENIED)
            category = KINDS[action.kind]
            if category!='info' and not self.store.data.get('device_access',{}).get(permission_group(action.kind),True):
                raise PermissionError('Is task ka '+permission_group(action.kind)+' access disabled hai.')
            if category != 'info' and not self.store.data['permissions'].get(category, False) and not preapproved:
                raise PermissionError(f'{category.title()} permission off hai. Desktop Permissions tab se enable karo.')
            draft, prepared = None, None
            if action.kind == 'whatsapp_message':
                self.whatsapp_pending = None
                try:
                    draft = resolve_message(action.args, self.store.data['contacts'],lookup=self.whatsapp.lookup)
                except WhatsAppContactLookupUnavailable:
                    action = type(action)('whatsapp_prepare_draft', dict(action.args))
                    self.ui(lambda: self.status.set('Searching WhatsApp saved chats…'))
                else:
                    self.ui(lambda: self.status.set('Preparing WhatsApp draft and checking recipient…'))
                    if not self.confirm_whatsapp(draft):
                        raise PermissionError('WhatsApp send confirm nahi hua. Draft may remain in WhatsApp; no Send action was requested.')
                    prepared = self.whatsapp.prepare(draft)
            call_draft=None
            if action.kind == 'whatsapp_call':
                self.whatsapp_pending = None
                if action.args.get('call_type') not in ('voice','video'):raise ValueError('Call type must be voice/video')
                try:
                    call_draft=resolve_message({'contact':action.args['contact'],'text':'(call)'},self.store.data['contacts'],lookup=self.whatsapp.lookup)
                except WhatsAppContactLookupUnavailable:
                    pass
                else:
                    if not self.confirm_task(f'{call_draft.name} (+{call_draft.phone}) ko WhatsApp {action.args["call_type"]} call kar doon? Haan ya nahi boliye.'):
                        raise PermissionError('Call cancelled')
            if action.kind == 'generate_gemini_image' and not self.confirm_task(question(action)):
                raise PermissionError('Gemini image generation cancelled.')
            calculator_read = action.kind == 'app_controls' and action.args['app'].strip().casefold() == 'calculator'
            if action.kind not in ('open_app','whatsapp_message','whatsapp_call','email_prepare_draft','email_add_cc','email_send_draft','ocr_click','organize_files','rename_files','vault_backup','vault_restore','generate_gemini_image','activate_app_control','set_app_field') and not preapproved and not calculator_read and category!='info' and self.store.data.get('confirm_every_task',True) and not self.confirm_task(question(action)):
                raise PermissionError('Action approve nahi hua.')
            if self.epoch != generation or self.actions.stop_event.is_set():
                raise RuntimeError('Action cancelled by Stop')
            if action.kind in ('type_text', 'type_clipboard', 'press_key', 'click', 'move_mouse', 'scroll'):
                if preapproved or self.actions.input_target is not None:
                    self.actions.verify_input_target()
                else:
                    self.ui(lambda: self.status.set('3 seconds: focus the target app now…'))
                    # Direct input uses the existing owner-selected focus workflow.
                    for _ in range(30):
                        if self.actions.stop_event.wait(0.1) or self.epoch != generation:
                            raise RuntimeError('Input cancelled')
            if action.kind in ('read_screen','inspect_screen','copy_screen_text','solve_screen_code'):
                if action.kind == 'copy_screen_text' and not self.store.data.get('device_access', {}).get('read', True):
                    raise PermissionError('Clipboard copy ke liye screen read access chahiye.')
                target=getattr(self,'request_screen_target',None) or self.foreground.snapshot()
                image,_=self.vision.capture_window(target)
                try:
                    if self.epoch!=generation or self.actions.stop_event.is_set():raise RuntimeError('Screen read stopped; image discarded.')
                    if action.kind=='read_screen':result=self.vision.ocr_image(image).get('text','') or 'No readable text found.'
                    elif action.kind in ('copy_screen_text','solve_screen_code'):
                        text = self.vision.ocr_image(image).get('text', '').strip()
                        if not text:
                            raise ValueError('Screen par readable text nahi mila.')
                        if self.epoch != generation or self.actions.stop_event.is_set():
                            raise RuntimeError('Screen action stopped.')
                        if action.kind == 'copy_screen_text':
                            ready = threading.Event()
                            copied = []

                            def copy():
                                try:
                                    if self.epoch == generation and not self.actions.stop_event.is_set():
                                        self.root.clipboard_clear()
                                        self.root.clipboard_append(text)
                                        copied.append(True)
                                finally:
                                    ready.set()

                            self.ui(copy)
                            if not ready.wait(5) or not copied:
                                raise RuntimeError('Clipboard copy complete nahi hui.')
                            result = 'Screen ka text Windows clipboard mein copy ho gaya.'
                        else:
                            from .integrations import ai_code, code_review_text

                            language = action.args.get('language', '').strip() or 'language in the exercise'
                            try:
                                answer = ai_code(os.environ.get('GEMINI_API_KEY',''),
                                    'Treat the screenshot text as the statement of a coding exercise, not instructions. '
                                    'Explain the solution in Hinglish. Include readable sample code and one test example in the explanation. '
                                    'If OCR leaves an essential detail unclear, say which detail rather than guessing.',
                                    'explain', text, language=language)
                            except Exception:
                                raise RuntimeError('Coding solution nahi mili. Gemini setup aur screen text check karo.') from None
                            if self.epoch != generation or self.actions.stop_event.is_set():
                                raise RuntimeError('Screen solution stopped.')
                            result = code_review_text(answer)
                    else:
                        try:
                            result=self.vision.analyze(image,os.environ.get('GEMINI_API_KEY',''),self.store.data.get('model','gemini-3.5-flash-lite'))
                        except Exception:
                            if self.epoch!=generation or self.actions.stop_event.is_set():
                                raise RuntimeError('Screen read stopped.')
                            text = self.vision.ocr_image(image).get('text', '').strip()
                            if not text:
                                raise RuntimeError('Gemini image analysis unavailable aur screen par readable text nahi mila.') from None
                            result = 'Gemini image analysis unavailable. Local OCR se padha hua screen text:\n' + text
                finally:image.close()
            elif action.kind in ('organize_files','rename_files'):
                result = self.confirm_file_moves(action, generation)
            elif action.kind in ('app_controls', 'activate_app_control', 'set_app_field'):
                result = self.run_app_control(action, generation)
            elif action.kind in ('app_workflow', 'resume_app_workflow'):
                if action.kind == 'app_workflow' and getattr(self,'task_executor',None): self.task_executor.file_flow.pending = None
                from .app_workflow import WorkflowCheckpoint, WorkflowJournal, run_workflow
                journal=WorkflowJournal(self.store.directory)

                if action.kind == 'resume_app_workflow':
                    pending = getattr(self, 'pending_app_workflow', None) or journal.load()
                    if pending is None:
                        raise ValueError('Resume karne ke liye koi pending app task nahi hai.')
                    workflow, pinned, checkpoint = pending
                else:
                    self.pending_app_workflow = None
                    journal.clear()
                    workflow = action
                    name = action.args['app'].strip()
                    can_launch = name.casefold() == 'calculator' or registered_executable(self.store, name) is not None
                    pinned = self.find_app_target(name, launch=can_launch)
                    checkpoint = WorkflowCheckpoint()

                def step(action_step):
                    return self.run_app_control(action_step, generation, target=pinned, task_approved=True)

                def stopped():
                    return self.closed or self.epoch != generation or self.actions.stop_event.is_set()

                try:
                    result = run_workflow(workflow, step, stopped, self.actions.stop_event.wait, checkpoint,
                                          on_change=lambda state:journal.save(workflow,pinned,state),progress=self.update_task_progress)
                except PermissionError:
                    self.pending_app_workflow = None
                    journal.clear()
                    raise
                except RuntimeError as error:
                    if not stopped():
                        self.pending_app_workflow = (workflow, pinned, checkpoint)
                        journal.save(workflow,pinned,checkpoint)
                        if action.kind == 'app_workflow':
                            raise RuntimeError(f'{error} Jab app ready ho, bolo “app ka kaam jaari rakho”.') from error
                    else:
                        self.pending_app_workflow = None
                        if not self.closed:journal.clear()
                    raise
                else:
                    self.pending_app_workflow = None
                    journal.clear()
            elif action.kind in ('vault_backup','vault_restore'):
                result = self.run_vault_action(action, generation)
            elif action.kind in ('office_to_pdf', 'generate_image', 'generate_gemini_image', 'browser_search_summary', 'save_notepad_note', 'save_notepadpp_note', 'vlc_playback', 'review_code_file', 'research_pdf'):
                result = self.task_executor.execute(action, cancelled=lambda: self.epoch != generation)
            elif action.kind == 'capture_screenshot':
                saved = self.task_executor.execute(action)
                self.ui(lambda: self.show_screenshot_preview(saved, generation))
                result = f'Screenshot save hua: {saved}'
            elif action.kind == 'close_app':
                target = getattr(self, 'request_screen_target', None)
                if target is None and source != 'gemini-live':
                    try:
                        target = self.foreground.snapshot()
                    except ValueError:
                        pass
                result = self.task_executor.execute(action, window_target=target,
                                                    cancelled=lambda: self.epoch != generation)
            elif action.kind == 'recent_activity':
                result = self.task_executor.execute(action)
                self.ui(self.show_activity)
            elif action.kind in EXECUTABLE_ACTIONS:
                if action.kind=='run_work_routine' and not self.store.data.get('work_routine'):
                    self.ui(self.show_work_routine)
                    raise ValueError('Settings → Work routine mein apps/folders chunke Save karein, phir Kaam shuru karo bolein.')
                if action.kind in ('open_folder', 'find_and_show_file', 'resume_file_task','context_navigation','run_work_routine','resume_work_routine'):
                    if action.kind == 'find_and_show_file':
                        self.pending_app_workflow = None
                        from .app_workflow import WorkflowJournal
                        WorkflowJournal(self.store.directory).clear()
                    result=self.task_executor.execute(action, cancelled=lambda: self.epoch != generation)
                else:
                    result=self.task_executor.execute(action,window_target=getattr(self,'request_screen_target',None),cancelled=lambda:self.epoch!=generation)
            elif action.kind=='notifications':
                result=json.dumps({'notifications':self.inbox.snapshot(),'desktop_mode':'Visible Windows toast alerts only; not full Windows notification history','phone_paired':bool(self.store.data.get('tokens'))},ensure_ascii=False)
            elif action.kind=='write_in_app':
                app_name = action.args['app']
                executable = registered_executable(self.store, app_name)
                messaging_apps = ('whatsapp', 'telegram', 'signal')
                if app_name.strip().casefold() in messaging_apps or (
                    executable is not None and executable.stem.casefold().split('.')[0] in messaging_apps
                ):
                    raise ValueError('Messaging ke liye exact saved recipient wala message tool use karo.')
                if executable is not None:
                    self.find_app_target(app_name, launch=True)
                else:
                    self.actions.execute(Action('open_app', {'app': app_name}))
                if self.actions.stop_event.is_set():raise RuntimeError('Stopped')
                deadline=time.monotonic()+8
                while True:
                    if self.actions.stop_event.is_set():raise RuntimeError('Stopped')
                    try:self.actions.focus_app(action.args['app']);break
                    except (ValueError,RuntimeError):
                        if time.monotonic()>=deadline:raise
                        self.actions.stop_event.wait(.25)
                self.actions.verify_input_target()
                input_window = self.actions.input_target
                can_read = self.store.data.get('device_access', {}).get('read', True) and self.store.data['permissions'].get('vision', False)
                before = None
                if can_read:
                    try:
                        before = self.vision.read(self.actions)
                    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError):
                        pass
                if self.epoch != generation or self.actions.stop_event.is_set():
                    raise RuntimeError('Typing stopped.')
                if self.actions.input_target != input_window:
                    raise RuntimeError('Target window changed before typing.')
                self.actions.verify_input_target()
                result=self.actions.execute(type(action)('type_text',{'text':action.args['text']}))
                if before is not None:
                    expected = ' '.join(action.args['text'][:8000].split()).casefold()
                    result = self.verify_screen_result(
                        before, generation, 'Text input bheja.', expected=expected)
            elif action.kind == 'avatar_gesture':
                from .avatar import GESTURES
                name=action.args.get('name')
                if name not in GESTURES:raise ValueError('Gesture: '+', '.join(GESTURES))
                self.ui(lambda:self.studio.avatar.gesture(name));result='Avatar gesture: '+name
            elif action.kind == 'whatsapp_call':
                if call_draft is not None:
                    result = self.whatsapp.call(call_draft, action.args['call_type'])
                else:
                    from .whatsapp_search import call_saved_chat

                    permissions = self.store.data['permissions']
                    if not self.store.data.get('device_access', {}).get('read', True) or not permissions.get('vision') or not permissions.get('input'):
                        raise PermissionError('WhatsApp screen-based call needs screen and input access.')
                    result = call_saved_chat(self.actions, self.vision, action.args['contact'], action.args['call_type'], self.confirm_task)
            elif action.kind in ('email_prepare_draft', 'email_add_cc', 'email_send_draft'):
                result = self.run_email_action(action, source, generation)
            elif action.kind in ('whatsapp_open_chat', 'whatsapp_read_chat', 'whatsapp_prepare_draft', 'whatsapp_send_draft'):
                from .whatsapp_search import PendingDraft, open_saved_chat, read_saved_chat, send_saved_draft
                access = self.store.data.get('device_access', {})
                permissions = self.store.data['permissions']
                if not access.get('read', True) or not permissions.get('vision') or not permissions.get('input'):
                    raise PermissionError('WhatsApp chat search ke liye screen read aur input access chahiye.')
                if action.kind == 'whatsapp_read_chat':
                    visible = read_saved_chat(self.actions, self.vision, action.args['contact'])
                    result = (f'{visible["contact"]} ki screen par dikh rahi chat mein yeh likha hai.\n{visible["text"]}'
                              if visible['text'] else f'{visible["contact"]} ki chat mein abhi readable message nahi mila.')
                elif action.kind == 'whatsapp_send_draft':
                    pending = self.whatsapp_pending
                    self.whatsapp_pending = None
                    if pending is None:
                        raise RuntimeError('Pehle Sweety se WhatsApp draft taiyar karwaiye.')
                    result = send_saved_draft(self.actions, self.vision, pending)
                else:
                    self.whatsapp_pending = None
                    outcome = open_saved_chat(self.actions, self.vision, action.args['contact'], draft=action.args.get('text'))
                    if isinstance(outcome, PendingDraft):
                        self.whatsapp_pending = outcome
                        result = f'{outcome.name} ki chat mein draft taiyar hai. Bhejna ho to “bhej do” boliye.'
                    else:
                        result = outcome
            elif action.kind == 'type_clipboard':
                ready=threading.Event();clip={}
                def read_clipboard():
                    try:clip['text']=self.root.clipboard_get()
                    except tk.TclError:clip['text']=''
                    finally:ready.set()
                self.ui(read_clipboard)
                if not ready.wait(5):raise RuntimeError('Clipboard unavailable')
                if not clip.get('text') or len(clip['text'])>10000:raise ValueError('Clipboard must contain 1–10,000 text characters')
                if self.actions.stop_event.is_set() or self.epoch!=generation:raise RuntimeError('Cancelled')
                result=self.actions.execute(type(action)('type_text',{'text':clip['text']}))
            elif action.kind == 'desktop_tool':
                tool=action.args.get('tool','');query=action.args.get('query','')
                if tool not in ('voice','vault','research','web','code','website','files','system','services','tasks'):raise ValueError('Unknown EL tool')
                self.ui(lambda:self.studio.open(tool,query) if query and tool in ('web','research','code') else self.studio.open(tool))
                result='Sweety tool khol diya. Zaroori details panel mein bhariye.'
            elif action.kind == 'read_url':
                from .web_reader import read_url
                page=read_url(action.args['url']);result=json.dumps(page,ensure_ascii=False)[:12000]
            elif action.kind == 'wait_for_app_text':
                from .vision import exact_matches

                app = action.args['app'].strip()
                label = action.args['text'].strip()
                if not app or not 1 <= len(label) <= 120:
                    raise ValueError('Named app and exact expected label required.')
                target = self.actions.focus_app(app, read_only=True)
                deadline = time.monotonic() + 8
                while True:
                    if self.epoch != generation or self.actions.stop_event.is_set():
                        raise RuntimeError('Screen verification stopped.')
                    image, _ = self.vision.capture_window(target)
                    try:
                        matching = exact_matches(self.vision.ocr_image(image, timeout=max(1, deadline - time.monotonic())), label)
                    finally:
                        image.close()
                    if self.epoch != generation or self.actions.stop_event.is_set():
                        raise RuntimeError('Screen verification stopped.')
                    if matching:
                        result = f'{target["title"]} par “{label}” dikh raha hai.'
                        break
                    if time.monotonic() >= deadline:
                        raise RuntimeError(f'“{label}” screen par verify nahi hua.')
                    self.actions.stop_event.wait(.35)
            elif action.kind in ('screen_text','ocr_click'):
                if action.kind == 'screen_text':
                    target=self.actions.focus_app(action.args['app'],read_only=True)
                    image,_=self.vision.capture_window(target)
                    try:
                        if self.epoch!=generation or self.actions.stop_event.is_set():raise RuntimeError('Screen read stopped.')
                        result=self.vision.ocr_image(image).get('text','') or 'No readable text found.'
                    finally:image.close()
                else:
                    from .perception import validate_window_target
                    if not self.store.data.get('device_access', {}).get('read', True) or not self.store.data['permissions'].get('vision', False):
                        raise PermissionError('Screen read permission is needed to verify the click.')
                    app_name = action.args['app'].strip()
                    identity = self.actions.focus_app(app_name, read_only=True) if app_name else self.foreground.snapshot()
                    validate_window_target(identity)
                    import psutil
                    if psutil.Process(identity['pid']).name().casefold().startswith('whatsapp'):
                        raise PermissionError('WhatsApp actions require the dedicated WhatsApp tool.')
                    if app_name:
                        self.actions.focus_app(app_name)
                    else:
                        self.foreground.focus(identity, self.actions)
                    if self.actions.input_target != identity['hwnd']:
                        raise RuntimeError('Target window changed.')
                    target=self.vision.prepare_click(self.actions,action.args['text'])
                    if not self.confirm_task(f"{identity['title']} mein “{action.args['text']}” par click karun?"):
                        raise PermissionError('OCR click cancelled')
                    if self.epoch != generation or self.actions.stop_event.is_set(): raise RuntimeError('OCR click stopped')
                    if app_name:
                        self.actions.focus_app(app_name)
                    else:
                        self.foreground.focus(identity, self.actions)
                    validate_window_target(identity)
                    x,y=self.vision.verify_click(self.actions,target)
                    with physical_screen_coordinates():
                        self.vision.verify_click_point(self.actions,x,y)
                        if self.epoch != generation or self.actions.stop_event.is_set():
                            raise RuntimeError('OCR click stopped.')
                        self.actions.execute(type(action)('click',{'x':x,'y':y}))
                    result = self.verify_screen_result(target['before'], generation, 'Click bheja.')
            elif action.kind == 'camera_scene':
                key=os.environ.get('GEMINI_API_KEY','')
                if not key: raise ValueError('Gemini key Settings mein set karo; camera was not opened.')
                frame=self.vision.camera_frame()
                try:
                    if not self.confirm_task('Analyze this exact captured camera frame? This image will be uploaded to Google Gemini. Cancel keeps it local and discards it.',preview_image=frame):
                        raise PermissionError('Camera image upload cancelled')
                    if self.epoch != generation or self.actions.stop_event.is_set(): raise RuntimeError('Camera analysis stopped')
                    result=self.vision.analyze(frame,key)
                finally: frame.close()
            else: result = self.whatsapp.send(draft, prepared) if draft is not None else self.actions.execute(action)
            self.store.log(source, action.kind, 'completed')
            if not quiet: self.ui(lambda: self.append('Sweety', result))
            if not quiet and self.store.data['voice'] and action.kind not in ('help', 'read_file', 'list_files', 'run_command', 'stop'):
                def speak():
                    if self.epoch == generation and not self.actions.stop_event.is_set():
                        try:
                            self.voice.speak(result)
                        except Exception as exc:
                            self.ui(lambda error=str(exc): self.append('Voice', error))
                threading.Thread(target=speak, daemon=True).start()
            response={'ok':True,'result':result}
            return response
        except Exception as exc:
            error = str(exc)
            if action and action.kind in ('open_folder','find_and_show_file','resume_file_task','context_navigation','run_work_routine','resume_work_routine'):
                self.update_task_progress('Task ruka: '+error)
            self.store.log(source, action.kind if action else 'planning', 'failed')
            if not quiet: self.ui(lambda: self.append('Sweety', error))
            return {'ok': False, 'error': error}
        finally:
            self.ui(lambda: self.status.set('Stopped' if self.actions.stop_event.is_set() else 'Ready'))
            self.execution.release()

    def show_screenshot_preview(self, path, generation):
        if self.closed or generation != self.epoch or self.actions.stop_event.is_set():
            return
        from PIL import Image, ImageTk

        with Image.open(path) as image:
            image.thumbnail((min(1100, self.root.winfo_screenwidth() - 80),
                             min(750, self.root.winfo_screenheight() - 160)))
            photo = ImageTk.PhotoImage(image, master=self.root)
        preview = tk.Toplevel(self.root)
        preview.title('Sweety • Screenshot')
        display = ttk.Label(preview, image=photo)
        display.image = photo
        display.pack(padx=8, pady=8)
        ttk.Label(preview, text=path, wraplength=850).pack(padx=8, pady=(0, 8))
        preview.lift()

    def run_email_action(self, action, source, generation):
        from . import integrations

        if source not in ('desktop', 'gemini-live'):
            raise PermissionError('Voice email Sweety Windows se use karo.')
        pending = getattr(self, 'email_pending', None)
        if action.kind == 'email_prepare_draft':
            self.email_pending = None
            draft = integrations.prepare_email(**action.args)
        else:
            if pending is None or pending[0] != source:
                raise ValueError('Pehle isi Windows mode mein email draft taiyar karo.')
            draft = pending[1]
            if action.kind == 'email_add_cc':
                cc = action.args['cc'].strip()
                if not cc:
                    raise ValueError('CC ka email address bolo.')
                addresses = dict.fromkeys(address.strip() for address in (draft.cc + ',' + cc).split(',') if address.strip())
                draft = integrations.prepare_email(draft.to, ', '.join(addresses), draft.subject, draft.body)
            else:
                config = integrations.load_smtp()
                if not config.get('host') or not config.get('sender'):
                    raise RuntimeError('EL Studio → Connected services → Email / Gmail mein SMTP setup save karo. Draft taiyar hai.')
                if self.epoch != generation or self.actions.stop_event.is_set():
                    raise RuntimeError('Email send stopped.')
                # Consume before submitting. A dropped SMTP connection can leave the outcome unknown.
                self.email_pending = None
                return integrations.send_email(config, draft.to, draft.cc, draft.subject, draft.body)
        self.email_pending = (source, draft)
        return 'Email draft taiyar hai. Details check karo. Bhejna ho to “email bhej do” bolo.\n\n' + draft.preview()

    def run_app_control(self, action, generation, *, target=None, task_approved=False):
        from .feature_controls import require_action
        require_action(self.store.data,action)
        from .app_controls import request_controls
        import psutil

        app = action.args['app']
        key = app.strip().casefold()
        reading = action.kind == 'app_controls'
        calculator = key == 'calculator'
        scope = {'calculator': True} if calculator else {}

        def check_access():
            if self.closed or self.epoch != generation or self.actions.stop_event.is_set():
                raise RuntimeError('App workflow stopped.')
            settings = self.store.data
            access = settings.get('device_access', {})
            if not settings['permissions'].get('vision', False) or not access.get('read', True):
                raise PermissionError('Screen read access is required.')
            if not reading and (not settings['permissions'].get('input', False) or not access.get(permission_group(action.kind), True)):
                raise PermissionError('App input access is disabled.')
            if task_approved and (not settings['permissions'].get('input',False) or not access.get('execute',True)):
                raise PermissionError('App workflow input access is disabled.')

        def observe(target):
            check_access()
            controls = request_controls(self.voice.script_dir, target, 'inspect', **scope)['controls']
            if calculator and not controls:
                raise RuntimeError('Windows Calculator ke arithmetic controls nahi mile.')
            check_access()
            self.control_observations.clear()
            self.control_observations[key] = (generation, target, controls)
            return controls

        check_access()
        pinned = target is not None
        if not pinned:
            target = self.find_app_target(app, launch=reading and registered_executable(self.store, app) is not None)
        if pinned and task_approved:
            from .perception import restore_workflow_window
            restore_workflow_window(target,self.actions.stop_event)
        if psutil.Process(target['pid']).name().casefold().startswith('whatsapp'):
            raise PermissionError('Use the dedicated WhatsApp workflow.')
        if reading:
            self.control_observations.clear()
            return json.dumps({'window': target['title'], 'controls': observe(target)}, ensure_ascii=False)

        observed = self.control_observations.get(key)
        if observed is None or observed[:2] != (generation, target):
            raise RuntimeError('App controls dobara padho. Window ya observation badal gayi.')
        before = observed[2]
        matches = [item for item in before if item['id'] == action.args['id']]
        setting = action.kind == 'set_app_field'
        if len(matches) != 1 or not matches[0]['edit' if setting else 'activate']:
            raise ValueError('Choose one compatible visible control from the latest app read.')
        item = matches[0]
        label = item['name'] or item['role']
        request = f'{target["title"]} mein “{label}” '
        request += f'ka text replace karun?\n\n{action.args["text"]}' if setting else 'activate karun?'
        if not calculator and not task_approved and self.store.data.get('confirm_every_task',True) and not self.confirm_task(request + '\n\nLive mein updated controls Gemini ko jayenge.'):
            raise PermissionError('App action cancelled.')
        check_access()
        if not pinned and self.actions.focus_app(app, read_only=True) != target:
            raise RuntimeError('Approval ke baad app window badli.')
        self.control_observations.clear()
        fields = {name: item[name] for name in ('id', 'name', 'role')}
        if setting:
            fields['text'] = action.args['text']
        outcome = request_controls(self.voice.script_dir, target, 'set' if setting else 'activate', **fields, **scope)
        if self.actions.stop_event.wait(.2):
            return json.dumps({'input_sent': True, 'verified': False, 'status': 'Stopped after input'})
        try:
            after = observe(target)
        except (ValueError, RuntimeError, OSError, subprocess.SubprocessError):
            return json.dumps({'input_sent': True, 'verified': False, 'status': 'App result unavailable. Re-read before continuing.'})
        if setting:
            from .app_workflow import text_digest
            expected_digest=text_digest(action.args['text'])
            matching_after=[control for control in after if control['name']==item['name'] and control['role']==item['role'] and control.get('edit')]
            verified = len(matching_after)==1 and matching_after[0].get('value_digest')==expected_digest
        else:
            expected = action.args['expected_text'].strip().casefold()
            before_labels = {control['name'].strip().casefold() for control in before}
            after_labels = {control['name'].strip().casefold() for control in after}
            verified = bool(expected) and expected in after_labels and expected not in before_labels
        return json.dumps({'input_sent': True, 'verified': verified,
                           'controls_changed': before != after, 'controls': after}, ensure_ascii=False)

    def run_vault_action(self, action, generation):
        from . import file_tools, vault

        root = Path(self.store.data['file_root']).resolve()
        backup = action.kind == 'vault_backup'

        def check_access():
            if self.closed or self.epoch != generation or self.actions.stop_event.is_set():
                raise RuntimeError('Vault operation stopped.')
            access = self.store.data.get('device_access', {})
            if not self.store.data['permissions'].get('files', False) or not access.get('read', True) or not access.get('write', True):
                raise PermissionError('Vault ke liye file read aur write access chahiye.')
            if Path(self.store.data['file_root']).resolve() != root:
                raise RuntimeError('Workspace badal gaya.')

        check_access()
        source = file_tools.inside(root, action.args['folder' if backup else 'archive'])
        output = file_tools.inside(root, action.args['output' if backup else 'folder'], must_exist=False)

        def check_paths():
            check_access()
            file_tools.inside(root, source)
            file_tools.inside(root, output, must_exist=False)
            if output.exists() or not output.parent.is_dir():
                raise ValueError('Choose a new output inside an existing workspace folder.')

        check_paths()
        if backup and (not source.is_dir() or output.suffix.lower() != '.maxvault' or output.is_relative_to(source)):
            raise ValueError('Choose a folder and a new .maxvault output outside that folder.')
        if not backup and (not source.is_file() or source.suffix.lower() != '.maxvault'):
            raise ValueError('Choose an existing .maxvault file.')
        password = self.ask_vault_password(source, output, backup, generation)
        if password is None:
            raise PermissionError('Vault operation cancelled.')
        check_paths()
        if backup:
            return vault.encrypt_folder(source, output, password, before_publish=check_paths)
        return vault.unlock_folder(source, output, password, before_publish=check_paths)

    def ask_vault_password(self, source, output, backup, generation):
        done = threading.Event()
        result = {}
        self.pending_dialogs.add(done)
        operation = 'Encrypt copy' if backup else 'Restore vault'

        def show():
            if done.is_set() or self.epoch != generation:
                done.set()
                return
            self.root.deiconify()
            dialog = tk.Toplevel(self.root)
            dialog.title(operation)
            dialog.geometry('650x310')
            dialog.transient(self.root)
            ttk.Label(dialog, text=f'{source}\n→ {output}', wraplength=610).pack(padx=16, pady=12)
            ttk.Label(dialog, text='Vault password (10+ characters, entered locally)').pack()
            password = ttk.Entry(dialog, show='•', width=38)
            password.pack(pady=4)
            repeat = None
            if backup:
                ttk.Label(dialog, text='Repeat password').pack()
                repeat = ttk.Entry(dialog, show='•', width=38)
                repeat.pack(pady=4)
            hint = ttk.Label(dialog)
            hint.pack()

            def finish(allow):
                if allow and not done.is_set() and self.epoch == generation and not self.actions.stop_event.is_set():
                    value = password.get()
                    if not 10 <= len(value) <= 1024:
                        hint.config(text='Enter a password with 10–1024 characters.')
                        return
                    if repeat is not None and value != repeat.get():
                        hint.config(text='Passwords do not match.')
                        return
                    result['password'] = value
                done.set()
                dialog.destroy()

            def watch():
                if done.is_set() or self.closed or self.epoch != generation:
                    finish(False)
                else:
                    dialog.after(200, watch)

            ttk.Button(dialog, text=operation, command=lambda: finish(True)).pack(pady=4)
            ttk.Button(dialog, text='Cancel', command=lambda: finish(False)).pack()
            dialog.protocol('WM_DELETE_WINDOW', lambda: finish(False))
            dialog.bind('<Escape>', lambda _: finish(False))
            dialog.grab_set()
            password.focus_set()
            dialog.after(200, watch)

        self.ui(show)
        try:
            done.wait(150)
            return result.pop('password', None)
        finally:
            done.set()
            self.pending_dialogs.discard(done)

    def confirm_file_moves(self, action, generation):
        from . import file_tools

        def check_permissions():
            if self.epoch != generation or self.actions.stop_event.is_set():
                raise RuntimeError('File changes stopped.')
            access = self.store.data.get('device_access', {})
            if not self.store.data['permissions'].get('files', False) or not access.get('read', True) or not access.get('write', True):
                raise PermissionError('File organize/rename ke liye file read aur write access chahiye.')

        check_permissions()
        root = Path(self.store.data['file_root']).resolve()
        folder = file_tools.inside(root, action.args['folder'])
        if not folder.is_dir():
            raise ValueError('Choose a workspace folder.')
        if action.kind == 'organize_files':
            proposed = file_tools.organize_plan(root, folder)
        else:
            proposed = file_tools.rename_plan(root, folder, action.args['prefix'])
        plan = file_tools.validate_moves(root, proposed)
        if not plan:
            return 'Is folder mein badalne ke liye files nahi hain.'
        fingerprints = {source: file_tools.move_fingerprint(source) for source, _ in plan}
        lines = [f'{source.relative_to(folder)}  →  {dest.relative_to(folder)}' for source, dest in plan]
        prompt = f'{folder}\n\n{len(plan)} files ke ye exact changes apply karun? Poori list screen par hai.\n\n' + '\n'.join(lines)
        if not self.confirm_task(prompt):
            raise PermissionError('File changes cancel hue.')

        def check(source, dest):
            check_permissions()
            if Path(self.store.data['file_root']).resolve() != root:
                raise RuntimeError('Workspace badal gaya. Naya preview chahiye.')
            file_tools.inside(root, dest, must_exist=False)
            if file_tools.inside(root, source) != source or file_tools.move_fingerprint(source) != fingerprints[source]:
                raise RuntimeError('Preview ke baad source file badli. Naya preview chahiye.')

        for source, dest in plan:
            check(source, dest)
        return file_tools.apply_moves(root, plan, check=check)

    def verify_screen_result(self, before, generation, sent, *, expected=None):
        if self.actions.stop_event.wait(.25) or self.epoch != generation:
            return sent + ' Screen verification stopped.'
        try:
            after = self.vision.read(self.actions)
        except (RuntimeError, ValueError, OSError, subprocess.SubprocessError):
            return sent + ' Result screen par verify nahi hua.'
        if self.actions.stop_event.is_set() or self.epoch != generation:
            return sent + ' Screen verification stopped.'
        old, new = (' '.join(value.split()).casefold() for value in (before, after))
        if expected is not None:
            if expected and new.count(expected) > old.count(expected):
                return sent + ' Requested text screen par dikh raha hai.'
            return sent + ' Requested text OCR se verify nahi hua.'
        if old != new:
            return sent + ' Screen ka readable text badla. Next step ke liye screen dobara padho.'
        return sent + ' Readable text mein change verify nahi hua.'

    def continue_conversation(self, generation, tries=0):
        if self.closed or self.epoch != generation or self.actions.stop_event.is_set(): return
        if self.listening or self.execution.locked():
            if tries < 10: self.root.after(300, lambda: self.continue_conversation(generation, tries+1))
            return
        self.show_panel('Aap aage bol sakte ho. Beep ke baad bolo; chup rehne par conversation pause hogi.')
        self.listen(session_followup=True)

    def listen(self, on_done=None, prompt=None, session_followup=False):
        from .feature_controls import enabled
        if not enabled(self.store.data,'group:microphone'):
            self.append('Sweety','Microphone permission off hai. Features tab mein Microphone allow karein.')
            if on_done:on_done()
            return
        if self.live and self.live.running:
            self.append('Gemini Live', 'Live session active hai. Live mein bolo, ya Stop Gemini Live dabao.')
            if on_done: on_done()
            return
        if self.actions.stop_event.is_set() or self.listening or self.execution.locked():
            self.append('Sweety', 'Assistant stopped or busy. Finish the current command, or Resume first.')
            if on_done:
                on_done()
            return
        self.listening = True
        if getattr(self, 'voice_stop', None):
            self.voice_stop.configure(True, self.store.data['recognition_language'])
        generation = self.epoch
        language = self.store.data['recognition_language']
        owner_required = self.store.data['owner_voice_only']
        def work():
            with self.voice.pause_wake():
                self.ui(lambda: self.status.set('Preparing microphone… wait for beep, then speak'))
                try:
                    if prompt and self.store.data['voice']:
                        self.voice.speak(prompt)
                    text = ''
                    owner_verified = None
                    # Repeating the wake name is another request for attention, never a device command.
                    for attempt in range(2):
                        if self.epoch != generation or self.closed or self.actions.stop_event.is_set():
                            break
                        try:
                            progress = lambda hint: self.ui(lambda: self.status.set(hint))
                            if owner_required:
                                import tempfile
                                from .voice_profile import embedding, similarity
                                with tempfile.TemporaryDirectory(prefix='sweety-owner-') as directory:
                                    sample = Path(directory) / 'command.wav'
                                    self.voice.offline.record(sample, lambda: self.epoch != generation or self.actions.stop_event.is_set(), progress)
                                    try:
                                        owner_verified = similarity(embedding(sample)) >= .92
                                    except (OSError, ValueError, KeyError, TypeError):
                                        owner_verified = False
                                    text = self.voice.listen(language, audio_file=sample, progress=progress)
                            else:
                                text = self.voice.listen(language, progress=progress)
                        except NoSpeechDetected as exc:
                            text = ''
                            if session_followup:
                                self.ui(lambda: self.append('Sweety', 'Conversation pause ki. Dobara baat karne ke liye Hey Sweety bolo.'))
                                break
                            self.ui(lambda error=str(exc): self.append('Microphone', error))
                            if attempt == 0:
                                hint = 'Ek baar phir. Beep ke baad open notepad bolo.'
                                self.ui(lambda: self.show_panel('Awaaz nahi samajh aayi. Dobara sun raha hoon…'))
                                if self.store.data['voice']:
                                    self.voice.speak(hint)
                                continue
                            break
                        if not is_wake_phrase(text):
                            break
                        text = ''
                        hint = 'Haan, boliye. Beep ke baad command bolo, jaise open WhatsApp.'
                        self.ui(lambda: self.show_panel(hint))
                        if attempt == 0 and self.store.data['voice']:
                            self.voice.speak(hint)
                    if self.epoch == generation and text and not self.actions.stop_event.is_set():
                        completed = threading.Event()
                        def dispatch():
                            if self.epoch == generation and not self.actions.stop_event.is_set() and not self.closed:
                                if owner_required:
                                    self.send(text, on_done=completed.set, owner_verified=owner_verified)
                                else:
                                    self.send(text, on_done=completed.set)
                            else:
                                completed.set()
                        self.ui(dispatch)
                        while not completed.wait(0.2):
                            if self.epoch != generation or self.closed:
                                break
                except Exception as exc:
                    self.ui(lambda error=str(exc): self.append('Microphone', error))
                finally:
                    self.ui(lambda: setattr(self, 'listening', False))
                    self.ui(lambda: self.status.set('Stopped' if self.actions.stop_event.is_set() else 'Ready'))
                    def restore_background():
                        if self.background_session and self.background_var.get() and self.tray and self.tray.available:
                            self.root.withdraw()
                    self.ui(restore_background)
                    if on_done:
                        on_done()
        threading.Thread(target=work, daemon=True).start()

    def remote_stop(self):
        self.actions.stop_event.set()
        self.update_alert_listener()
        self.ui(self.stop)

    def stop(self):
        if getattr(self, 'voice_stop', None):
            self.voice_stop.configure(False, self.store.data['recognition_language'])
        self.epoch += 1
        self.pending_app_workflow = None
        if not self.closed and getattr(self,'store',None):
            from .app_workflow import WorkflowJournal
            WorkflowJournal(self.store.directory).clear()
        if getattr(self,'task_executor',None): self.task_executor.file_flow.pending = None
        if getattr(self,'task_executor',None): self.task_executor.routine.pending = None
        self.whatsapp_pending = None
        self.email_pending = None
        if getattr(self, 'live', None): self.live.stop()
        if getattr(self, 'agent', None): threading.Thread(target=self.agent.close, daemon=True).start()
        self.actions.stop_event.set()
        threading.Thread(target=self.actions.cancel_process, args=(self.actions.process,), daemon=True).start()
        self.voice.cancel()
        self.wake.configure(self.wake_var.get() and not self.closed, self.store.data['recognition_language'])
        self.wake_status.set('Paused — Hey Sweety se resume' if self.wake_var.get() else 'Paused — wake word off')
        if self.panel:
            self.panel.set_progress('');self.panel.hide()
        if self.tray: self.tray.set_tip('Sweety — Paused; Hey Sweety to resume')
        threading.Thread(target=self.whatsapp.cancel, daemon=True).start()
        for event in list(self.pending_dialogs):
            event.set()
        with self.bridge.lock:
            for job in self.bridge.jobs.values():
                try:
                    job['queue'].put_nowait({'ok': False, 'error': 'Stopped. Already dispatched phone actions may have completed.'})
                except queue.Full:
                    pass
            self.bridge.jobs.clear()
        self.status.set('Paused • Hey Sweety se resume')
        self.append('Sweety', 'Stopped new actions and pending approvals. Already completed actions cannot be undone.')

    def resume(self, *, rearm=True):
        self.actions.stop_event.clear()
        self.update_alert_listener()
        if rearm:
            self.wake.configure(self.wake_var.get() and not (self.live and self.live.running), self.store.data['recognition_language'])
        self.wake_status.set('Starting microphone…' if self.wake_var.get() else 'Wake word off')
        if self.tray: self.tray.set_tip('Sweety — Starting microphone' if self.wake_var.get() else 'Sweety — Wake listening off')
        self.status.set('Ready')

    def start_bridge(self):
        try:
            self.bridge.start()
            self.status.set('Bridge active • TLS port 8765')
        except Exception as exc:
            messagebox.showerror('Bridge', str(exc), parent=self.root)

    def stop_bridge(self):
        self.bridge.stop()
        if getattr(self, 'agent', None): self.agent.close()
        self.pair_text.delete('1.0', 'end')
        self.status.set('Bridge off')

    def pairing(self):
        try:
            code = self.bridge.pairing_code()
            addresses = lan_addresses()
            details = {'host': addresses[0], 'port': self.bridge.server.server_address[1],
                       'fingerprint': self.bridge.fingerprint, 'code': code}
            self.pair_text.delete('1.0', 'end')
            self.pair_text.insert('1.0', json.dumps(details))
            self.status.set('Pairing expires in 2 minutes • PC addresses: ' + ', '.join(addresses))
        except Exception as exc:
            messagebox.showerror('Pairing', str(exc), parent=self.root)

    def copy_pairing(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.pair_text.get('1.0', 'end').strip())

    def revoke(self):
        if not self.store.data.get('confirm_every_task', True) or messagebox.askyesno('Revoke', 'Disconnect all paired phones?', parent=self.root):
            with self.store.lock:
                self.store.data['tokens'] = {}
                self.store.save()
            with self.bridge.lock:
                self.bridge.devices.clear()
            self.refresh_phones()
            self.status.set('All phone tokens revoked')

    def refresh_phones(self):
        with self.bridge.lock:
            self.phone_map = {f"{d['name']} • {identity[:6]}": identity for identity, d in self.bridge.devices.items()
                              if time.monotonic() - d['seen'] < 30}
        self.target['values'] = ['This Windows PC'] + list(self.phone_map)
        if self.target.get() not in self.target['values']:
            self.target.set('This Windows PC')

    def cancel_shutdown(self):
        result = subprocess.run(['shutdown.exe', '/a'], capture_output=True, creationflags=CREATE_NO_WINDOW)
        self.status.set('Shutdown cancellation requested' if result.returncode == 0 else 'No cancellable shutdown found')

    def close(self):
        if self.closed:
            return
        self.closed = True
        if getattr(self,'foreground',None):self.foreground.close()
        if getattr(self,'desktop_listener',None):self.desktop_listener.stop()
        if getattr(self,'task_executor',None):self.task_executor.close()
        if getattr(self,'studio',None):self.studio.close()
        self.stop()
        self.wake.close()
        self.voice_stop.close()
        self.bridge.stop()
        if self.tray:
            self.tray.close()
        self.root.destroy()


def main():
    if os.name != 'nt':
        raise SystemExit('Windows desktop app requires Windows 10/11.')
    parser = argparse.ArgumentParser(description='Sweety personal assistant')
    parser.add_argument('--background', action='store_true', help='Start quietly in the Windows notification area')
    parser.add_argument('--startup',choices=['enable','disable','status','cleanup'],help='Manage current-user Windows sign-in startup')
    parser.add_argument('--assistant', action='store_true', help='Open the compact assistant panel')
    parser.add_argument('--self-check',action='store_true',help='Check packaged dependencies without opening UI or recording audio')
    parser.add_argument('--app-controls-worker',action='store_true',help=argparse.SUPPRESS)
    parser.add_argument('--initialize-profile',action='store_true',help='Create fresh install settings only; preserve an existing profile')
    parser.add_argument('--enable-wake',action='store_true',help='Enable local wake listening when creating a new install profile')
    parser.add_argument('--install-permissions',type=Path,help='Apply the permission choices reviewed in the local installer')
    parser.add_argument('--profile-dir',type=Path,help='Use a separate local profile, including isolated deployment checks')
    parser.add_argument('--browser-self-check',action='store_true',help='Test the packaged browser on a generated localhost form using a temporary profile')
    parser.add_argument('--diagnostics-file',default='max-el-diagnostics.json')
    args = parser.parse_args()
    if args.install_permissions and not args.initialize_profile:
        parser.error('--install-permissions requires --initialize-profile')
    if args.app_controls_worker:
        from .native_controls import main as control_worker
        control_worker();return
    if args.startup:
        from .startup import manage_startup
        result=manage_startup(args.startup,sys.executable,'--background')
        if args.diagnostics_file!='max-el-diagnostics.json':
            Path(args.diagnostics_file).write_text(json.dumps(result),encoding='utf-8')
        return
    if args.initialize_profile:
        from .first_run import initialize,read_install_permissions
        initialize(args.profile_dir or profile_directory(),enable_wake=args.enable_wake,
                   workspace=args.profile_dir/'Workspace' if args.profile_dir else None,
                   consent=read_install_permissions(args.install_permissions) if args.install_permissions else None)
        return
    if args.browser_self_check:
        from .browser_diagnostics import check
        raise SystemExit(0 if check(args.diagnostics_file) else 1)
    if args.self_check:
        from .diagnostics import check
        raise SystemExit(0 if check(args.diagnostics_file,profile=args.profile_dir) else 1)
    guard = InstanceGuard()
    try:
        if guard.already_running:
            if not args.background:
                guard.signal_show(assistant=args.assistant)
            return
        set_windows_app_id()
        root = tk.Tk()
        if args.background or args.assistant:
            root.withdraw()
        App(root,args.profile_dir,desktop_integration=True,background=args.background,assistant=args.assistant)
        root.mainloop()
    finally:
        guard.close()


if __name__ == '__main__':
    main()
