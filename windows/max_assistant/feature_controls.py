"""Local capability preferences, checked independently of task approval."""
GROUPS={
 'microphone':'Microphone / voice input',
 'apps':'Apps / multi-step control', 'whatsapp':'WhatsApp / chat, send, calls',
 'email':'Email / drafts, CC, send', 'browser':'Chrome / websites and tabs',
 'screen':'Screen reading / OCR / screenshot', 'camera':'Camera analysis',
 'files':'Files / folders / documents', 'media':'Music / VLC / Spotify',
 'system':'Daily PC settings / hardware', 'power':'Shutdown / restart / lock / sleep',
 'reminders':'Reminders / scheduled tasks', 'vault':'Secure file vault',
 'research':'Research / reports / presentations', 'coding':'Coding / website builder',
 'shell':'PowerShell commands', 'notifications':'Notification access',
 'personalization':'Preference / profile tools', 'info':'Basic information / avatar',
 'ai':'AI conversation / provider AI tools', 'live':'Gemini Live voice',
 'services':'Connected-services studio',
}
STUDIO_GROUPS={'voice':'ai','vault':'vault','research':'research','web':'browser',
 'code':'coding','website':'coding','files':'files','system':'system','services':'services',
 'tasks':'reminders','reminders':'reminders','music':'media'}
STUDIO_GROUPS.update(whatsapp='whatsapp',email='email',images='files',office='files',comparison='browser')


def enabled(settings,key):
    flags=settings.get('feature_switches',{})
    return isinstance(flags,dict) and flags.get(key,True) is True


def require(settings,key,label=None):
    if not enabled(settings,key):
        raise PermissionError((label or key)+' blocked hai. Features tab se active karein.')


def group_for(kind):
    from .core import KINDS
    if kind in ('open_app','close_app','focus_app','app_controls','app_workflow','resume_app_workflow','activate_app_control','set_app_field','wait_for_app_text','write_in_app','list_added_apps'):return 'apps'
    if kind.startswith('whatsapp_'):return 'whatsapp'
    if kind.startswith('email_') or kind in ('smtp_send','send_email'):return 'email'
    if kind.startswith('vault_'):return 'vault'
    if kind.startswith(('browser_','web_')) or kind in ('open_url','search_web','read_url'):return 'browser'
    if 'remind' in kind or 'scheduled_task' in kind or kind in ('schedule_task','list_tasks','cancel_task'):return 'reminders'
    if kind.startswith(('vlc_','spotify_')) or kind in ('music_playback','media_control'):return 'media'
    if kind in ('power_action','shutdown','lock'):return 'power'
    if kind in ('research_report',):return 'research'
    if kind in ('generate_project','open_website_builder','solve_screen_code'):return 'coding'
    if kind in ('camera_scene',):return 'camera'
    if kind in ('read_screen','inspect_screen','screen_text','copy_screen_text','screenshot','capture_monitors','ocr_click'):return 'screen'
    if kind in ('run_command',):return 'shell'
    if kind in ('notifications','read_notifications','reply_notification'):return 'notifications'
    if 'preference' in kind or 'memory' in kind or 'profile' in kind:return 'personalization'
    category=KINDS.get(kind,'apps')
    return {'vision':'screen','input':'apps','messaging':'email','shell':'shell'}.get(category,category) if category in ('vision','input','messaging','shell','apps','files','info','system','browser','camera','notifications') else 'apps'


def require_action(settings,action):
    # Stop/help remain usable even with all capability switches blocked.
    if action.kind in ('stop','help','set_feature'):return
    if action.kind in ('camera_scene','generate_gemini_image','research_report','generate_project'):
        require(settings,'group:ai',GROUPS['ai'])
    require(settings,'action:'+action.kind,action.kind.replace('_',' '))
    group=group_for(action.kind)
    require(settings,'group:'+group,GROUPS.get(group,group))
    app=action.args.get('app','').strip().casefold()
    from pathlib import PureWindowsPath
    executable=PureWindowsPath(settings.get('apps',{}).get(app,'')).stem.casefold()
    if executable in ('whatsapp','whatsapp.root'):require(settings,'group:whatsapp',GROUPS['whatsapp'])
    if executable=='chrome':require(settings,'group:browser',GROUPS['browser'])
    if app in ('whatsapp','whatsapp desktop'):require(settings,'group:whatsapp',GROUPS['whatsapp'])
    if app in ('chrome','google chrome','browser'):require(settings,'group:browser',GROUPS['browser'])
    if action.kind=='desktop_tool':require_studio(settings,action.args.get('tool',''))


def require_studio(settings,tool):
    group=STUDIO_GROUPS.get(tool)
    if group:require(settings,'group:'+group,GROUPS[group])


def native_alarm(active=None):
    """Read/toggle only the already-installed, current-user Sweety alarm task."""
    import json
    from .platform_windows import powershell
    script='''$p=[Console]::In.ReadToEnd()|ConvertFrom-Json
$sid=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$service=New-Object -ComObject Schedule.Service;$service.Connect()
try {$task=$service.GetFolder('\\').GetTask('Sweety Wake Alarm '+$sid)} catch {@{installed=$false;enabled=$false}|ConvertTo-Json -Compress;exit}
if(-not $task.Definition.RegistrationInfo.Description.StartsWith('Sweety wake alarm v1;')){throw 'Alarm task ownership mismatch'}
if($null -ne $p.active){$task.Enabled=[bool]$p.active}
@{installed=$true;enabled=[bool]$task.Enabled}|ConvertTo-Json -Compress'''
    return json.loads(powershell(script,input_text=json.dumps({'active':active})))
