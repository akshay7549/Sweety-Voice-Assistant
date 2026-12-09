"""Explicit timezone-aware reminders and common offline Hindi/Hinglish schedules."""
import datetime as dt
import re
from zoneinfo import ZoneInfo,ZoneInfoNotFoundError
from croniter import croniter

DEFAULT_ZONE='Asia/Kolkata'


def localize(value,zone):
    candidate=value.replace(tzinfo=zone)
    if candidate.astimezone(dt.timezone.utc).astimezone(zone).replace(tzinfo=None)!=value:
        raise ValueError('Timezone mein ye clock time exist nahi karta; doosra time dein.')
    if candidate.utcoffset()!=candidate.replace(fold=1).utcoffset():
        raise ValueError('Timezone mein ye clock time do baar aata hai; ISO date/time mein UTC offset bhi dein.')
    return candidate
DAYS={'monday':0,'mon':0,'somvar':0,'सोमवार':0,'tuesday':1,'tue':1,'mangalvar':1,'मंगलवार':1,
      'wednesday':2,'wed':2,'budhvar':2,'बुधवार':2,'thursday':3,'thu':3,'guruwar':3,'गुरुवार':3,
      'friday':4,'fri':4,'shukravar':4,'शुक्रवार':4,'saturday':5,'sat':5,'shanivar':5,'शनिवार':5,
      'sunday':6,'sun':6,'ravivar':6,'रविवार':6}
NUMBERS={'one':1,'ek':1,'एक':1,'two':2,'do':2,'दो':2,'three':3,'teen':3,'तीन':3,
         'four':4,'char':4,'चार':4,'five':5,'paanch':5,'पांच':5,'six':6,'chhe':6,'छह':6,
         'seven':7,'saat':7,'सात':7,'eight':8,'aath':8,'आठ':8,'nine':9,'nau':9,'नौ':9,
         'ten':10,'das':10,'दस':10,'eleven':11,'gyarah':11,'ग्यारह':11,'twelve':12,'barah':12,'बारह':12}


def create_reminder(scheduler,text,when,repeat='once',timezone=DEFAULT_ZONE,*,now=None):
    text=str(text).strip()
    if not text or len(text)>200:raise ValueError('Reminder ka short text (1–200 letters) dein.')
    try:zone=ZoneInfo(timezone or DEFAULT_ZONE)
    except ZoneInfoNotFoundError:raise ValueError('Valid timezone dein, jaise Asia/Kolkata.') from None
    now=now.astimezone(zone) if now is not None else dt.datetime.now(zone)
    when=str(when).strip();repeat=str(repeat).strip().lower() or 'once'
    cron='';interval=None
    if repeat.startswith('interval:'):
        interval=float(repeat.split(':',1)[1])
        if not 0<interval<=525600:raise ValueError('Repeat interval positive minutes mein dein.')
    relative=re.fullmatch(r'\+(\d+(?:\.\d+)?)m',when)
    clock=re.fullmatch(r'(\d{1,2}):(\d{2})',when)
    if relative:
        first=now+dt.timedelta(minutes=float(relative[1]))
    elif clock:
        hour,minute=map(int,clock.groups())
        if not 0<=hour<24 or not 0<=minute<60:raise ValueError('Time 24-hour HH:MM mein dein.')
        first=localize(dt.datetime.combine(now.date(),dt.time(hour,minute)),zone)
        if repeat=='once' and first<=now:first=localize(dt.datetime.combine(now.date()+dt.timedelta(days=1),dt.time(hour,minute)),zone)
    else:
        try:first=dt.datetime.fromisoformat(when)
        except ValueError:raise ValueError('Date/time YYYY-MM-DD HH:MM, HH:MM, ya +15m jaise dein.') from None
        first=localize(first,zone) if first.tzinfo is None else first.astimezone(zone)
    if repeat=='daily':cron=f'{first.minute} {first.hour} * * *'
    elif repeat.startswith('weekly:'):
        day=repeat.split(':',1)[1]
        if day not in DAYS:raise ValueError('Weekly reminder ke liye weekday ka naam dein.')
        cron=f'{first.minute} {first.hour} * * {(DAYS[day]+1)%7}'
    elif repeat.startswith('monthly:'):
        day=int(repeat.split(':',1)[1])
        if not 1<=day<=31:raise ValueError('Monthly day 1–31 dein.')
        cron=f'{first.minute} {first.hour} {day} * *'
    elif repeat!='once' and interval is None:raise ValueError('Repeat: once, daily, weekly:mon, monthly:15, ya interval:60.')
    if cron and clock:first=croniter(cron,now).get_next(dt.datetime)
    elif cron:
        expected=croniter(cron,first-dt.timedelta(seconds=1)).get_next(dt.datetime)
        if expected!=first:raise ValueError('First date/time repeat schedule se match nahi karta.')
    if first<=now:raise ValueError('Ye time beet chuka hai; future date/time dein.')
    identity=scheduler.add(text,'reminder',{'text':text,'_repeat':repeat},cron=cron,
                           at_time=first.timestamp(),interval_minutes=interval,timezone=zone.key)
    return {'id':identity,'text':text,'next_local':first.isoformat(timespec='minutes'),
            'timezone':zone.key,'repeat':repeat,'runs_while':'Sweety background mein running aur Windows awake ho. Off hone par next start par ek missed alert milega.'}


def parse_reminder_command(command):
    from .core import Action
    value=command.strip().rstrip(' .!।')
    if value.casefold() in ('reminders dikhao','mere reminders dikhao','list reminders','मेरे रिमाइंडर दिखाओ'):
        return Action('list_scheduled_tasks')
    cancel=re.fullmatch(r'(?:reminder cancel karo|cancel reminder)\s+(.+)',value,re.I)
    if cancel:return Action('cancel_reminder',{'title':cancel[1].strip()})
    match=re.fullmatch(r'(?:mujhe\s+|मुझे\s+)?(.+?)\s+(?:yaad dilana|yaad dilao|याद दिलाना|याद दिलाओ)',value,re.I)
    if not match:return None
    body=match[1];repeat='once';date=None
    body=re.sub(r'^(har|every|हर)\s+(ghante|hour|घंटे)\s+',r'\1 1 hour ',body,flags=re.I)
    number=r'(?:\d+(?:\.\d+)?|'+'|'.join(NUMBERS)+r')'
    interval=re.match(r'(har|every|हर)\s+('+number+r')\s*(minutes?|mins?|मिनट|ghanta|ghante|hours?|घंटे|din|days?|दिन)\s+(.+)',body,re.I)
    delay=re.match(r'('+number+r')\s*(minutes?|mins?|मिनट|ghanta|ghante|hours?|घंटे|din|days?|दिन)\s+(?:baad|बाद)\s+(.+)',body,re.I)
    if interval or delay:
        groups=(interval or delay).groups();amount,unit,text=groups[1:] if interval else groups
        amount=float(NUMBERS.get(amount.casefold(),amount))
        minutes=amount*(1440 if unit.casefold() in ('din','day','days','दिन') else 60 if unit.casefold() in ('ghanta','ghante','hour','hours','घंटे') else 1)
        if minutes<=0:raise ValueError('Reminder ka delay zero se zyada hona chahiye.')
        return Action('set_reminder',{'text':text,'when':f'+{minutes:g}m','repeat':f'interval:{minutes:g}' if interval else 'once','timezone':''})
    daily=re.match(r'(?:roz|daily|every day|हर दिन|रोज|रोज़)\s+',body,re.I)
    weekly=re.match(r'(?:har|every|हर)\s+('+'|'.join(DAYS)+r')\s+',body,re.I)
    monthly=re.match(r'(?:har mahine|every month|हर महीने)\s+(\d{1,2})(?:\s+tarikh|\s+तारीख)?\s+',body,re.I)
    if daily:repeat='daily';body=body[daily.end():]
    elif weekly:repeat='weekly:'+weekly[1].casefold();body=body[weekly.end():]
    elif monthly:repeat='monthly:'+monthly[1];body=body[monthly.end():]
    relative_date=re.match(r'(aaj|today|आज|kal|tomorrow|कल)\s+',body,re.I)
    exact=re.match(r'(\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{4})(?:\s+ko|\s+को)?\s+',body)
    if relative_date:
        date=(dt.datetime.now(ZoneInfo(DEFAULT_ZONE)).date()+dt.timedelta(days=int(relative_date[1].casefold() in ('kal','tomorrow','कल')))).isoformat()
        body=body[relative_date.end():]
    elif exact:
        raw=exact[1];date=raw if re.match(r'\d{4}-',raw) else dt.datetime.strptime(raw.replace('/','-'),'%d-%m-%Y').date().isoformat();body=body[exact.end():]
    time_match=re.match(r'(?:(subah|morning|shaam|sham|evening|raat|night|dopahar|afternoon|सुबह|शाम|रात|दोपहर)\s+)?('+number+r')(?::(\d{2}))?\s*(am|pm)?\s*(?:baje|बजे|at)?\s+(.+)',body,re.I)
    if not time_match:raise ValueError('Reminder ka time bataiye: jaise roz subah 8 baje dawa yaad dilana.')
    period,hour,minute,meridiem,text=time_match.groups();hour=int(NUMBERS.get(hour.casefold(),hour));minute=int(minute or 0)
    period=(meridiem or period or '').casefold()
    if period:
        if not 1<=hour<=12:raise ValueError('Subah/shaam ke saath hour 1–12 dein.')
        if period in ('raat','night','रात'):
            hour=0 if hour==12 else hour if hour<=5 else hour+12
        else:
            hour=hour%12+(12 if period in ('pm','shaam','sham','evening','dopahar','afternoon','शाम','दोपहर') else 0)
    elif hour<=12 and time_match[3] is None:raise ValueError('Subah ya shaam? Jaise subah 8 baje ya raat 8 baje boliye.')
    if not 0<=hour<24 or not 0<=minute<60:raise ValueError('Reminder ka valid hour/minute dein.')
    when=f'{hour:02}:{minute:02}'
    if date:when=date+' '+when
    return Action('set_reminder',{'text':text,'when':when,'repeat':repeat,'timezone':''})
