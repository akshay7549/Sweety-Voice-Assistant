"""Initialize a fresh user's install without importing another machine's profile."""
from pathlib import Path
from .core import Store
import datetime as dt
import json

INSTALL_CHOICES=('microphone','apps','files','screen','camera','whatsapp','email','browser',
                 'system','notifications','ai','memory','shell')


def read_install_permissions(path):
    path=Path(path)
    if not path.is_file() or path.stat().st_size>16000:raise ValueError('Invalid installation permission file')
    return validate_install_permissions(json.loads(path.read_text(encoding='utf-8-sig')))


def validate_install_permissions(value):
    if (not isinstance(value,dict) or set(value)!={'version','choices','replace_existing'}
            or type(value['version']) is not int or value['version']!=1
            or type(value['replace_existing']) is not bool or not isinstance(value['choices'],list)
            or any(not isinstance(choice,str) or choice not in INSTALL_CHOICES for choice in value['choices'])
            or len(value['choices'])!=len(set(value['choices']))):
        raise ValueError('Invalid installation permission choices')
    return value


def apply_install_permissions(store,consent,enable_wake):
    allowed=set(consent['choices']);yes=allowed.__contains__
    if yes('camera') and not yes('ai'):raise ValueError('Camera scene analysis needs the AI choice')
    if yes('whatsapp') and not yes('apps'):raise ValueError('WhatsApp automation needs app control permission')
    if enable_wake and not yes('microphone'):raise ValueError('Hey Sweety needs microphone permission')
    permissions={key:False for key in store.data['permissions']}
    permissions.update(info=True,apps=yes('apps'),input=yes('apps'),files=yes('files'),
                       browser=yes('browser'),system=yes('system'),camera=yes('camera'),
                       vision=any(yes(key) for key in ('screen','apps','whatsapp')),
                       messaging=yes('whatsapp') or yes('email'),notifications=yes('notifications'),shell=yes('shell'))
    flags=dict(store.data.get('feature_switches',{}))
    mapping={'microphone':'microphone','apps':'apps','files':'files','screen':'screen','camera':'camera',
             'whatsapp':'whatsapp','email':'email','browser':'browser','system':'system',
             'power':'system','notifications':'notifications','ai':'ai','live':'ai',
             'vault':'files','research':'ai','coding':'ai','shell':'shell','personalization':'memory'}
    flags.update({'group:'+group:yes(choice) for group,choice in mapping.items()})
    flags['group:media']=yes('system') or yes('browser')
    flags['group:services']=any(yes(key) for key in ('browser','email','ai'))
    flags['group:reminders']=yes('system')
    flags['group:info']=True
    store.data.update(permissions=permissions,feature_switches=flags,
        device_access={'read':bool(allowed),
                       'write':any(yes(key) for key in ('apps','files','screen','whatsapp','email','memory','shell')),
                       'execute':any(yes(key) for key in ('apps','browser','system','whatsapp','email','shell'))},
        wake_word=bool(enable_wake and yes('microphone')),live_on_wake=False,check_updates_on_startup=False,
        memory_enabled=yes('memory'),activity_enabled=yes('memory'),conversation_enabled=yes('ai'),
        desktop_notifications=yes('notifications'),phone_notifications=False,announce_notifications=False,
        battery_alerts=yes('system') and yes('notifications'),
        disk_space_alerts=yes('files') and yes('notifications'),download_alerts=yes('browser') and yes('notifications'),
        permission_setup={'version':1,'choices':sorted(allowed),'reviewed_utc':dt.datetime.now(dt.timezone.utc).isoformat()})


def initialize(directory, *, enable_wake=False, workspace=None, consent=None):
    if consent is not None:validate_install_permissions(consent)
    directory=Path(directory)
    exists=(directory/'settings.json').exists()
    if exists and (consent is None or not consent['replace_existing']):
        return {'created':False,'existing_profile_preserved':True}
    if exists:
        store=Store(directory)
        apply_install_permissions(store,consent,enable_wake)
        store.save()
        return {'created':False,'existing_profile_preserved':True,'permission_choices_updated':True}
    if workspace is None:
        from .folder_navigation import known_folders
        documents=known_folders().get('Documents',Path.home()/'Documents')
        workspace=documents/'SweetyWorkspace'
    workspace=Path(workspace)
    try:workspace.mkdir(parents=True,exist_ok=True)
    except OSError:
        workspace=directory/'Workspace';workspace.mkdir(parents=True,exist_ok=True)
    store=Store(directory)
    store.data.update(assistant_name='Sweety',file_root=str(workspace),wake_word=bool(enable_wake),
                      background_mode=True,speech_backend='auto',speech_language='auto',
                      recognition_language='',live_on_wake=False)
    if consent is not None:apply_install_permissions(store,consent,enable_wake)
    store.save()
    return {'created':True,'existing_profile_preserved':False}
