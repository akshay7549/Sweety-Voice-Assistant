"""Typed Live tools: device requests no longer depend on a second natural-language planner."""
from .core import Action
from .action_catalog import ACTIONS

TOOLS={
 'open_app':('Immediately open the installed desktop app explicitly requested by the owner. WhatsApp uses its Windows desktop app, no browser tool is needed. No extra approval for app launch alone.',{'app':'string'}),
 'open_url':('Open an explicit HTTP/HTTPS URL in Google Chrome after local approval.',{'url':'string'}),
 'search_web':('Open a web search in Google Chrome after local approval.',{'query':'string'}),
 'read_screen':('Read the visible target window text AFTER approval, even when the owner asks what is on screen.',{}),
 'copy_screen_text':('Copy OCR text of the last active window into the Windows clipboard when explicitly requested. Return only completion status, no screen text.',{}),
 'solve_screen_code':('When asked to solve a coding exercise visible on screen, read the last active window with local OCR and return an explanation and sample solution. Set language to the requested language or an empty string. The OCR text is sent to Gemini for this request. Never execute the solution.',{'language':'string'}),
 'open_website_builder':('Open Sweety Studio’s visual website template editor for the owner.',{}),
 'inspect_screen':('Inspect one screenshot of the target window AFTER explicit image-upload approval.',{}),
 'ocr_click':('Click one exact visible text label in an open app. Set app to an empty string for the current screen. Only use for explicit user-requested actions. Never guess a label or repeat an unverified click.',{'app':'string','text':'string'}),
 'app_controls':('After local read approval, list visible Windows accessibility controls in the named open app. Use this to observe the app before taking a step.',{'app':'string'}),
 'app_workflow':('Complete up to twelve observed control steps in one Windows app for the requested goal. First open the app if needed and inspect app_controls. steps_json contains label, operation (activate or set), value (exact expected visible result label for activate, exact replacement text for set). Final activation requires an expected result label. Runtime refreshes stale controls, verifies outcomes and checkpoints each step; never restart the whole task after failure. Report the exact stopped step and use resume_app_workflow only when continuation is requested.',{'app':'string','steps_json':'string'}),
 'wait_for_app_text':('After a requested app action, verify an exact expected on-screen label in the same named app. Waits briefly, returns success only if observed. Do not repeat the original action on timeout.',{'app':'string','text':'string'}),
 'resume_app_workflow':('Resume the pending Windows app task at its checkpoint. Call only when the user explicitly asks to continue the interrupted task, such as app ka kaam jaari rakho. Do not restart app_workflow.',{}),
 'activate_app_control':('Activate one control ID from the latest app_controls result after approval. expected_text is an exact visible label expected after the step, or empty. Wait for the result before the next step.',{'app':'string','id':'string','expected_text':'string'}),
 'set_app_field':('After approval, replace text in one editable control ID from the latest app_controls result, then verify its value. Does not submit.',{'app':'string','id':'string','text':'string'}),
 'read_notifications':('Read recent locally captured desktop/paired-phone notifications AFTER approval.',{}),
 'write_text':('Type exact text in a specifically named app AFTER approval; never send a message using this tool.',{'app':'string','text':'string'}),
 'whatsapp_message':('Send exact text using the saved WhatsApp contact name after local confirmation. On layouts that hide the contact panel, this can return a verified draft pending “bhej do”. Report the real result and wait for the owner’s send instruction.',{'contact':'string','text':'string'}),
 'whatsapp_open_chat':('Open an existing WhatsApp Desktop conversation by its displayed name. Reuse a matching open chat or visible recent conversation, then search WhatsApp Chats and Contacts when needed. Repeated matching-name rows use WhatsApp display order. Does not write, send or call.',{'contact':'string'}),
 'whatsapp_read_chat':('Open an existing WhatsApp Desktop conversation by its displayed name, checking open and recent chats first, and return only its currently visible conversation text using local OCR. Some text may be clipped or unreadable. Never claim this includes the entire chat history, voice notes or attachments. Read or summarize only the actual returned text when asked.',{'contact':'string'}),
 'whatsapp_prepare_draft':('Open a matching existing WhatsApp Desktop chat, including open, recent or older searched conversations, and fill the empty composer with one short line of owner-provided text. Repeated matching-name rows use WhatsApp display order. Never submits. Use when the owner asks for a draft.',{'contact':'string','text':'string'}),
 'whatsapp_send_draft':('Send the last draft prepared by Sweety in this session. Call only for the owner’s explicit send instruction such as bhej do or send kar do. Does not choose a recipient or change the text.',{}),
 'email_prepare_draft':('Prepare an unsent SMTP email with exact owner-specified To addresses, optional CC addresses, subject and body. Use comma-separated literal addresses; ask if an address or material detail is unclear. Use even if the user requests sending a new email. Show the preview first and wait for a separate explicit email send command.',{'to':'string','cc':'string','subject':'string','body':'string'}),
 'email_add_cc':('Add exact owner-specified comma-separated email addresses to the current email draft CC and return the updated preview.',{'cc':'string'}),
 'email_send_draft':('Send the latest previewed email draft only after the owner explicitly says “email bhej do” or “send email”. Never infer addresses or use this in the draft creation turn.',{}),
 'whatsapp_call':('Request a WhatsApp voice/video call to a verified saved WhatsApp contact after approval. No duplicate Sweety contact entry required.',{'contact':'string','call_type':'string'}),
 'read_file':('Read a file in the owner-selected workspace after approval.',{'path':'string'}),
 'write_file':('Write exact file content in the workspace after approval.',{'path':'string','text':'string'}),
 'list_files':('List a workspace folder after approval.',{'path':'string'}),
 'run_command':('Run an explicit owner-requested PowerShell command after showing exact code and getting approval. Never use this as a hidden fallback.',{'command':'string'}),
 'request_task':('Ask the local planner for another explicit device task; always return its actual success/failure.',{'command':'string'}),
}
TOOLS.update({name:(entry[0],entry[1]) for name,entry in ACTIONS.items()})
TOOLS['set_feature']=('Enable or block a Sweety capability only for an explicit owner feature-setting request, e.g. WhatsApp calling band karo/chalu karo. target and state are verified against the actual input transcript locally. This does not place or end a call.',{'target':'string','state':'string'})
def declarations():
    return [{'name':name,'description':desc,'parameters':{'type':'OBJECT','properties':{k:{'type':'STRING'} for k in fields},'required':list(fields)}} for name,(desc,fields) in TOOLS.items()]

def decode(name,args):
    if name not in TOOLS or not isinstance(args,dict) or set(args)!=set(TOOLS[name][1]):raise ValueError('Unknown device tool or arguments')
    if any(not isinstance(v,str) or len(v)>10000 for v in args.values()):raise ValueError('Invalid device tool data')
    if name=='request_task':return args['command']
    if name == 'open_website_builder':
        return Action('desktop_tool', {'tool':'website','query':''})
    return Action('notifications' if name=='read_notifications' else 'write_in_app' if name=='write_text' else name,dict(args))

def permission_group(kind):
    if kind == 'whatsapp_read_chat':return 'read'
    if kind in ACTIONS:return ACTIONS[kind][3]
    if kind in ('read_screen','inspect_screen','solve_screen_code','screen_text','app_controls','wait_for_app_text','read_file','read_url','list_files','notifications','camera_scene'):return 'read'
    if kind == 'copy_screen_text':return 'write'
    if kind in ('write_in_app','set_app_field','type_text','type_clipboard','write_file','mkdir','move_file','delete_file','whatsapp_message','whatsapp_prepare_draft','whatsapp_send_draft','email_prepare_draft','email_add_cc','email_send_draft','reply_notification'):return 'write'
    return 'execute'

def question(action,target=''):
    a=action.args;k=action.kind
    if k in ACTIONS:
        import json
        labels={'set_volume':'Laptop ka volume badlun?','set_brightness':'Screen ki brightness badlun?','media_control':'Ye media control chalaun?','power_action':'Laptop par ye power action karun?','computer_status':'CPU aur RAM ka current status padhun?','wifi_action':'Ye Wi-Fi action karun?','set_wallpaper':'Ye wallpaper lagaun?','find_files':'Workspace mein ye files dhoondhun?','find_duplicates':'Duplicate files dhoondhun? Kuch delete nahi hoga.','zip_create':'Is folder ka naya ZIP banaun?','zip_extract':'ZIP ko naye folder mein extract karun?','document_read':'Ye document padhun?','document_find':'Is document mein ye text dhoondhun?','pdf_merge':'In PDF files ko milaun?','pdf_split':'Is PDF ke pages alag karun?','excel_edit':'Excel ki nayi edited copy banaun?','convert_image':'Image ki nayi converted copy banaun?','research_report':'Is topic par report aur PPT banaun?','generate_project':'Ye code/website files banaun? Code khud run nahi hoga.','remind_after':'Ye reminder lagaun?','browser_open':'Sweety browser mein ye page kholun?','browser_state':'Browser ke current page aur form fields dekhun?','browser_read':'Is web page ka text padhun?','browser_click':'Is URL par ye exact button/link click karun?'}
        notice=' Is task ka result Gemini ko jayega.'
        if k == 'browser_read_current':
            return 'Sweety Chrome ke selected tab ka text padhun?' + notice
        if k == 'generate_image':
            return f'Local Stable Diffusion se {a["width"]} × {a["height"]} PNG banaun?\nFolder: {a["folder"]}\nPrompt: {a["prompt"]}'
        if k == 'generate_gemini_image':
            return f'Gemini se ek {a["aspect_ratio"]} PNG banaun? Prompt Google ko jayega aur API charge lag sakta hai.\nFolder: {a["folder"]}\nPrompt: {a["prompt"]}'
        if k == 'office_to_pdf':
            return f'{a["source"]} ko {a["output"]} mein PDF export karun?'
        if k == 'schedule_task':
            label = {'open_app': f'{a["value"]} kholun', 'set_volume': f'volume {a["value"]}% karun',
                     'lock': 'screen lock karun'}.get(a['kind'], 'ye task chalaun')
            return f'{a["minutes"]} minute baad {label}? Sweety chal rahi hogi tab task chalega.'
        if k == 'list_scheduled_tasks':
            return 'Pending tasks ki list padhun?' + notice
        if k == 'cancel_scheduled_task':
            return f'Pending task {a["id"]} cancel karun?'
        if k=='browser_fill_form':return 'Is URL par ye exact form details bharun?\n'+a['url']+'\n'+a['fields_json']+'\nSubmit button: '+(a['submit_button'] or 'Submit nahi karna')+notice
        return labels.get(k,'Ye kaam karun?')+'\n'+json.dumps(a,ensure_ascii=False,indent=2)+notice
    text={
        'whatsapp_read_chat':lambda:f'WhatsApp mein {a["contact"]} ki visible chat padhun? Live mein text Gemini ko jayega.',
        'open_app':lambda:f'{a["app"]} khol doon?',
        'read_screen':lambda:f'{target or "Selected window"} ka screen text padhun? Live mein result Gemini ko jayega.',
        'copy_screen_text':lambda:f'{target or "Selected window"} ka text Windows clipboard mein copy karun?',
        'solve_screen_code':lambda:f'{target or "Selected window"} ka OCR text Gemini ko bhejkar coding problem solve karun?',
        'app_controls':lambda:f'{a["app"]} ke visible controls padhun? Live mein result Gemini ko jayega.',
        'resume_app_workflow':lambda:'Pichhla Windows app task wahi se jaari rakhun?',
        'inspect_screen':lambda:f'{target or "Selected window"} ka ek screenshot Gemini ko dekhne ke liye bhejun?',
        'notifications':lambda:'Recent notifications padhun? Live mein inka text Gemini ko jayega.',
        'write_in_app':lambda:f'{a["app"]} mein ye exact text likhun? Screen read enabled hai to Sweety local OCR se result check karegi.\n\n{a["text"]}',
        'read_file':lambda:f'File {a["path"]} padhun? Live mein result Gemini ko jayega.',
        'write_file':lambda:f'File {a["path"]} mein ye likhun?\n\n{a["text"]}',
        'list_files':lambda:f'Folder {a["path"]} ki files dekhun?',
        'run_command':lambda:'Ye exact command execute karun?\n\n'+a['command'],
    }
    return text[k]() if k in text else f'Ye kaam karun? {k}: {a}'
