"""Exact local feature-setting commands; never infer changes from model output."""
import re
import unicodedata
from .core import Action
from .feature_controls import GROUPS,enabled,group_for

TARGETS={
 'whatsapp calling':('action:whatsapp_call','WhatsApp calling'),
 'whatsapp calls':('action:whatsapp_call','WhatsApp calling'),
 'whatsapp call':('action:whatsapp_call','WhatsApp calling'),
 'whatsapp messaging':('bundle:whatsapp_messages','WhatsApp message sending'),
 'whatsapp message sending':('bundle:whatsapp_messages','WhatsApp message sending'),
 'whatsapp messages':('bundle:whatsapp_messages','WhatsApp message sending'),
 'whatsapp sending':('bundle:whatsapp_messages','WhatsApp message sending'),
 'whatsapp chat':('action:whatsapp_open_chat','WhatsApp chat opening'),
 'email sending':('action:email_send_draft','Email sending'),
 'screen reading':('group:screen','Screen reading / OCR'),
 'screen reader':('group:screen','Screen reading / OCR'),
 'ocr':('group:screen','Screen reading / OCR'),
 'screenshots':('action:capture_screenshot','Screenshots'),
 'screenshot':('action:capture_screenshot','Screenshots'),
 'gemini live':('group:live','Gemini Live'),
 'ai conversation':('group:ai','AI conversation and planning'),
 'memory':('runtime:memory_enabled','Conversation memory'),
 'voice replies':('runtime:voice','Spoken replies'),
 'spoken replies':('runtime:voice','Spoken replies'),
 'wake word':('runtime:wake_word','Hey Sweety wake listening'),
 'battery alerts':('runtime:battery_alerts','Battery alerts'),
 'download alerts':('runtime:download_alerts','Download alerts'),
 'mood detection':('runtime:empathy_voice','Mood cues'),
 'windows alarm':('native:alarm','Windows wake alarm'),
 'morning alarm':('native:alarm','Windows wake alarm'),
}
BUNDLES={'whatsapp_messages':('whatsapp_message','whatsapp_send_draft')}
GROUP_NAMES={'microphone':'microphone','whatsapp':'whatsapp','chrome':'browser','browser':'browser','camera':'camera',
 'files':'files','file management':'files','apps':'apps','app control':'apps',
 'music':'media','media':'media','pc controls':'system','system controls':'system',
 'power controls':'power','shutdown':'power','reminders':'reminders','vault':'vault',
 'research':'research','coding':'coding','website builder':'coding','notifications':'notifications',
 'powershell':'shell','email':'email'}
ON=r'(?:chalu|chaalu|on|enable|active|activate|चालू|ऑन|एक्टिव|सक्रिय)'
OFF=r'(?:band|off|disable|block|blocked|deactivate|inactive|बंद|बन्द|ऑफ|ब्लॉक|निष्क्रिय)'
SUFFIX=r'(?:\s*(?:karo|kar\s*do|kr\s*do|kar\s+dijiye|rakho|karna|kar\s+de|करो|कर\s*दो|कर\s+दीजिए|रखो))?'


def parse_feature_command(text):
    if not isinstance(text,str) or len(text)>300 or any(char in text for char in '\n\r"\'“”‘’?'):return None
    value=unicodedata.normalize('NFKC',text).strip().casefold().rstrip('.!।').strip()
    value=re.sub(r'^(?:(?:hey|bolo|हे|बोलो)\s+)?(?:sweety|स्वीटी)[,: ]+','',value)
    value=re.sub(r'^(?:please|kripya|कृपया)\s+','',value)
    # Limit transliteration to feature words, never contacts or arbitrary payloads.
    for source,target in {'व्हाट्सएप':'whatsapp','व्हाट्सऐप':'whatsapp','वॉट्सऐप':'whatsapp',
                          'कॉलिंग':'calling','कॉल':'call','मेमोरी':'memory'}.items():value=value.replace(source,target)
    value=re.sub(r'\s+',' ',value)
    match=re.fullmatch(r'(.+?)\s+('+ON+'|'+OFF+')'+SUFFIX,value)
    if match:target,state=match.groups()
    else:
        match=re.fullmatch(r'(enable|disable|block|activate|deactivate)\s+(.+)',value)
        if match:state,target=match.groups()
        else:
            match=re.fullmatch(r'turn\s+(.+?)\s+(on|off)',value)
            if not match:return None
            target,state=match.groups()
    if target.startswith('turn ') and state in ('on','off'):target=target[5:]
    marked=bool(re.search(r'\b(?:features?|automation|integration)\b|फीचर',target))
    target=re.sub(r'\b(?:features?|automation|integration|ko|ki|ka|ke)\b|फीचर',' ',target)
    target=re.sub(r'(?<!\S)(?:को|की|का|के)(?!\S)',' ',target)
    target=' '.join(target.split())
    selected=TARGETS.get(target)
    if selected is None and target in GROUP_NAMES and (marked or state in ('enable','disable','block','activate','deactivate')):
        group=GROUP_NAMES[target];selected=('group:'+group,GROUPS[group])
    if selected is None and marked:
        from .core import KINDS
        if target in GROUPS:selected=('group:'+target,GROUPS[target])
        else:
            for kind in KINDS:
                if kind not in ('stop','help','set_feature') and target in (kind,kind.replace('_',' ')):
                    selected=('action:'+kind,kind.replace('_',' '));break
    if selected is None:return None
    active=bool(re.fullmatch(ON,state))
    return Action('set_feature',{'target':selected[0],'state':'on' if active else 'off'})


def apply_feature_command(store,action):
    """Persist a whitelisted change; no application, message or call executes here."""
    from .core import KINDS
    valid=({key for key,_ in TARGETS.values()}|{'group:'+group for group in GROUPS}
           |{'action:'+kind for kind in KINDS if kind not in ('stop','help','set_feature')})
    if set(action.args)!={'target','state'} or action.args['target'] not in valid or action.args['state'] not in ('on','off'):
        raise ValueError('Unknown feature setting')
    target=action.args['target'];active=action.args['state']=='on'
    if target=='runtime:wake_word' and active and not enabled(store.data,'group:microphone'):
        raise PermissionError('Hey Sweety ke liye pehle Microphone feature allow karein.')
    label=next((label for key,label in TARGETS.values() if key==target),GROUPS.get(target.removeprefix('group:'),target))
    if target=='native:alarm':
        from .feature_controls import native_alarm
        result=native_alarm(active)
        if not result['installed']:raise ValueError('Windows wake alarm pehle configure karein; naya alarm create nahi hua.')
        if result['enabled']!=active:raise RuntimeError('Alarm setting verify nahi hui')
    else:
        with store.lock:
            old=store.data.copy();flags=dict(store.data.get('feature_switches',{}))
            if target.startswith('runtime:'):
                store.data[target.removeprefix('runtime:')]=active
            else:
                keys=['action:'+kind for kind in BUNDLES[target[7:]]] if target.startswith('bundle:') else [target]
                if active:
                    # Enabling calling must not silently enable messages when the
                    # WhatsApp master group had been blocked.
                    from .core import KINDS
                    for key in keys:
                        if key.startswith('action:'):
                            group=group_for(key[7:])
                            if not enabled(store.data,'group:'+group):
                                for kind in KINDS:
                                    if group_for(kind)==group:flags['action:'+kind]=False
                                flags['group:'+group]=True
                for key in keys:flags[key]=active
                store.data['feature_switches']=flags
            try:store.save()
            except Exception:
                store.data.clear();store.data.update(old);raise
    return label+(' active kar diya.' if active else ' block kar diya. Ye feature ab nahi chalega.')
