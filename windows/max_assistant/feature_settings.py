"""Owner-controlled local feature switches; not remotely editable tools."""
import tkinter as tk
import threading
from tkinter import ttk,messagebox
from .feature_controls import GROUPS,enabled,group_for

RUNTIME={
 'wake_word':'Hey Sweety wake listening (microphone)',
 'voice':'Speak replies aloud',
 'live_on_wake':'Start Gemini Live after wake word',
 'conversation_enabled':'AI conversations / task plans',
 'memory_enabled':'Remember conversations locally',
 'empathy_voice':'Mood / tone cues',
 'battery_alerts':'Battery alerts',
 'disk_space_alerts':'Low disk-space alerts',
 'download_alerts':'Download-complete alerts',
 'announce_notifications':'Speak enabled notifications',
 'check_updates_on_startup':'Check for updates automatically',
}


class FeatureSettings:
    def __init__(self,app,tabs):
        from .core import KINDS
        self.app=app;self.values={};self.runtime={}
        frame=ttk.Frame(tabs,padding=12);tabs.add(frame,text='Features')
        ttk.Label(frame,text='Active rakhein ya block karein',font=('Segoe UI',16,'bold')).pack(anchor='w')
        ttk.Label(frame,text='Checked = feature allowed. Unchecked = blocked, even after task approval.\nExisting Permissions still apply. Save only on this laptop; nothing is uploaded.',wraplength=880).pack(anchor='w',pady=8)
        buttons=ttk.Frame(frame);buttons.pack(fill='x')
        ttk.Button(buttons,text='Save feature choices',command=self.save).pack(side='left',padx=3)
        ttk.Button(buttons,text='Select all',command=lambda:self.select(True)).pack(side='left',padx=3)
        ttk.Button(buttons,text='Block all',command=lambda:self.select(False)).pack(side='left',padx=3)
        ttk.Button(buttons,text='Reload saved',command=self.reload).pack(side='left',padx=3)
        self.status=tk.StringVar(value='Voice: WhatsApp calling band karo / chalu karo. Stop, Help aur feature on/off hamesha available.')
        ttk.Label(frame,textvariable=self.status,wraplength=880).pack(anchor='w',pady=8)
        pages=ttk.Notebook(frame);pages.pack(fill='both',expand=True)
        def page(title):
            outer=ttk.Frame(pages);pages.add(outer,text=title)
            canvas=tk.Canvas(outer,highlightthickness=0,bg='#111827')
            scroll=ttk.Scrollbar(outer,orient='vertical',command=canvas.yview);scroll.pack(side='right',fill='y')
            canvas.pack(side='left',fill='both',expand=True);canvas.configure(yscrollcommand=scroll.set)
            body=ttk.Frame(canvas,padding=8);item=canvas.create_window(0,0,window=body,anchor='nw')
            body.bind('<Configure>',lambda _:canvas.configure(scrollregion=canvas.bbox('all')))
            canvas.bind('<Configure>',lambda e:canvas.itemconfigure(item,width=e.width))
            canvas.bind('<MouseWheel>',lambda e:canvas.yview_scroll(-int(e.delta/120),'units'))
            return body
        groups=page('Feature groups')
        for group,label in GROUPS.items():self.row(groups,'group:'+group,label)
        actions=page('Voice / typed / Live actions')
        query=tk.StringVar();ttk.Label(actions,text='Search actions (example: WhatsApp, screenshot, shutdown)').pack(anchor='w')
        ttk.Entry(actions,textvariable=query).pack(fill='x',pady=6)
        rows=[]
        for kind in sorted(KINDS,key=lambda kind:(group_for(kind),kind)):
            if kind in ('stop','help','set_feature'):continue
            label=GROUPS.get(group_for(kind),group_for(kind))+'  →  '+kind.replace('_',' ')
            widget=self.row(actions,'action:'+kind,label);rows.append((label.casefold(),widget))
        def filter_rows(*_):
            for label,widget in rows:
                widget.pack_forget()
                if query.get().strip().casefold() in label:widget.pack(anchor='w',pady=4)
        query.trace_add('write',filter_rows)
        runtime=page('Voice and background')
        for key,label in RUNTIME.items():
            value=tk.BooleanVar(value=bool(app.store.data.get(key,False)));self.runtime[key]=value
            ttk.Checkbutton(runtime,text=label,variable=value).pack(anchor='w',pady=5)
        self.alarm=tk.BooleanVar(value=False);self.alarm_saved=None
        self.alarm_button=ttk.Checkbutton(runtime,text='Daily Windows wake alarm (even when Sweety is closed)',variable=self.alarm,state='disabled')
        self.alarm_button.pack(anchor='w',pady=5)
        ttk.Label(runtime,text='Windows sign-in startup and Close-to-background options remain in Assistant mode.\nIn-app reminders and the independent Windows wake alarm have separate switches.',wraplength=850).pack(anchor='w',pady=12)
        def read_alarm():
            from .feature_controls import native_alarm
            try:state=native_alarm()
            except Exception:return
            def show():
                if app.closed:return
                if state['installed']:
                    self.alarm_saved=state['enabled'];self.alarm.set(state['enabled']);self.alarm_button.configure(state='normal')
            app.ui(show)
        self.alarm_requested=False
        def selected(_):
            if tabs.select()==str(frame) and not self.alarm_requested:
                self.alarm_requested=True
                threading.Thread(target=read_alarm,daemon=True).start()
        tabs.bind('<<NotebookTabChanged>>',selected,add='+')

    def row(self,parent,key,label):
        value=tk.BooleanVar(value=enabled(self.app.store.data,key));self.values[key]=value
        widget=ttk.Checkbutton(parent,text=label,variable=value);widget.pack(anchor='w',pady=4)
        return widget

    def select(self,active):
        for value in self.values.values():value.set(active)
        self.status.set('Unsaved choices. Save feature choices dabayein.')

    def reload(self):
        for key,value in self.values.items():value.set(enabled(self.app.store.data,key))
        for key,value in self.runtime.items():value.set(bool(self.app.store.data.get(key,False)))
        if self.alarm_saved is not None:self.alarm.set(self.alarm_saved)
        self.status.set('Saved local choices loaded.')

    def save(self):
        app=self.app;old=app.store.data.copy()
        flags=dict(app.store.data.get('feature_switches',{}));flags.update({key:value.get() for key,value in self.values.items()})
        changed=any(enabled(old,key) and not value.get() for key,value in self.values.items())
        try:
            with app.store.lock:
                app.store.data['feature_switches']=flags
                app.store.data.update({key:value.get() for key,value in self.runtime.items()})
                app.store.save()
        except Exception as error:
            app.store.data.clear();app.store.data.update(old)
            messagebox.showerror('Features','Choices save nahi hue: '+str(error),parent=app.root);return
        if changed:app.stop()
        if self.alarm_saved is not None and self.alarm.get()!=self.alarm_saved:
            from .feature_controls import native_alarm
            try:self.alarm_saved=native_alarm(self.alarm.get())['enabled']
            except Exception as error:
                self.alarm.set(self.alarm_saved)
                messagebox.showerror('Wake alarm','Other choices saved; alarm change failed: '+str(error),parent=app.root)
        for attribute,key in (('wake_var','wake_word'),('voice_var','voice'),('live_wake_var','live_on_wake'),('conversation_var','conversation_enabled'),('memory_var','memory_enabled')):
            if hasattr(app,attribute):getattr(app,attribute).set(app.store.data[key])
        if not enabled(app.store.data,'group:live') or not app.store.data['live_on_wake']:app.stop_live()
        if not app.store.data['voice']:app.voice.cancel()
        app.wake.configure(app.store.data['wake_word'] and not (app.live and app.live.running),app.store.data['recognition_language'])
        app.update_alert_listener()
        self.status.set('Saved locally. Blocked features cannot run. '+('Current task stopped; Hey Sweety / Resume se continue.' if changed else ''))
