"""Safe package health check: no credential values, microphone, camera or external actions."""
import importlib,json,sys
from pathlib import Path
from .credentials import load_key,profile_directory

def check(destination,*,profile=None):
    result={'product':'Sweety','frozen':bool(getattr(sys,'frozen',False)),'modules':{},'profile':str(profile or profile_directory())}
    for module in ('cryptography','google.genai','sounddevice','PIL','cv2','docx','pptx','bs4','psutil','croniter','pypdf','openpyxl','pycaw.pycaw','max_assistant.device_tools','max_assistant.perception','max_assistant.notification_inbox','max_assistant.desktop_alerts','max_assistant.task_executor','max_assistant.browser_workspace','playwright.sync_api','greenlet','pyee'):
        try:importlib.import_module(module);result['modules'][module]=True
        except Exception as error:result['modules'][module]=type(error).__name__
    try:result['encrypted_key_loads']=bool(load_key()) if profile is None else False
    except Exception as error:result['credential_error']=type(error).__name__
    try:
        from .native_controls import engine
        result['modules']['native_app_controls']=bool(engine().CreateTrueCondition())
    except Exception as error:result['modules']['native_app_controls']=type(error).__name__
    try:
        import webrtcvad
        result['modules']['speech_activity_detector']=not webrtcvad.Vad(3).is_speech(bytes(640),16000)
    except Exception as error:result['modules']['speech_activity_detector']=type(error).__name__
    try:
        from zoneinfo import ZoneInfo
        importlib.import_module('max_assistant.reminders')
        result['modules']['reminder_timezone_data']=bool(ZoneInfo('Asia/Kolkata'))
    except Exception as error:result['modules']['reminder_timezone_data']=type(error).__name__
    from .speech import OfflineSpeech
    result['offline_speech_available']=OfflineSpeech().available
    from .conversation import LocalModel
    result['offline_brain_available']=LocalModel().available
    result['ok']=all(value is True for value in result['modules'].values())
    path=Path(destination);path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(result,indent=2),encoding='utf-8')
    return result['ok']
