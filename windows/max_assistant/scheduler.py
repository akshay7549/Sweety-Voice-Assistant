"""Local cron/reminder scheduler. Runs only while Sweety is running; no arbitrary shell."""
import datetime as dt,json,math,sqlite3,threading,time,uuid
from zoneinfo import ZoneInfo
from contextlib import contextmanager
from croniter import croniter

ALLOWED={'reminder','open_app','lock','volume','set_volume'}
class Scheduler:
    def __init__(self,path,execute):
        self.path=str(path);self.execute=execute;self.closed=threading.Event()
        with self.db() as db:db.execute('CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,title TEXT,kind TEXT,args TEXT,cron TEXT,next REAL,enabled INT,result TEXT)')
        self.thread=threading.Thread(target=self.loop,daemon=True);self.thread.start()
    @contextmanager
    def db(self):
        connection=sqlite3.connect(self.path,timeout=15)
        try:
            with connection:yield connection
        finally:connection.close()
    def add(self,title,kind,args,delay_minutes=None,cron='',*,at_time=None,interval_minutes=None,timezone=''):
        if kind not in ALLOWED:raise ValueError('Only reminders, app opening, volume and screen lock can be scheduled')
        if not title.strip() or len(title)>200:raise ValueError('Enter a short title')
        if kind=='open_app' and (not isinstance(args.get('app'),str) or not args['app'].strip() or len(args['app'])>100):raise ValueError('Enter app name')
        if kind=='volume' and args.get('direction') not in ('up','down','mute'):raise ValueError('Volume: up/down/mute')
        if kind=='set_volume' and (type(args.get('percent')) is not int or not 0<=args['percent']<=100):raise ValueError('Percent must be 0–100')
        args=dict(args)
        zone=ZoneInfo(timezone) if timezone else None
        if zone:args['_timezone']=zone.key
        interval=None
        if interval_minutes is not None:
            interval=float(interval_minutes)
            if kind!='reminder' or not math.isfinite(interval) or not 0<interval<=525600 or cron:raise ValueError('Reminder repeat interval must be positive and under a year')
            args['_interval_minutes']=interval
        if cron:
            if len(cron.split())!=5 or not croniter.is_valid(cron):raise ValueError('Use a valid five-field cron expression')
            next_run=croniter(cron,dt.datetime.now(zone).astimezone() if zone is None else dt.datetime.now(zone)).get_next(dt.datetime).timestamp()
        elif interval is not None:
            next_run=time.time()+interval*60
        elif at_time is not None:
            next_run=float(at_time)
        else:
            minutes=float(delay_minutes)
            if not 0<minutes<=525600:raise ValueError('Delay must be >0 and under a year')
            next_run=time.time()+minutes*60
        if at_time is not None:next_run=float(at_time)
        if not math.isfinite(next_run) or next_run<=time.time():raise ValueError('Reminder ka date/time future mein hona chahiye')
        identity=uuid.uuid4().hex
        with self.db() as db:db.execute('INSERT INTO jobs VALUES(?,?,?,?,?,?,1,?)',(identity,title.strip(),kind,json.dumps(args),cron,next_run,''))
        return identity
    def list(self):
        with self.db() as db:
            return [dict(zip(('id','title','kind','args','cron','next','enabled','result'),r)) for r in db.execute('SELECT * FROM jobs ORDER BY next')]
    def remove(self,identity):
        with self.db() as db:db.execute('DELETE FROM jobs WHERE id=?',(identity,))
    def cancel_pending(self, identity):
        with self.db() as db:
            return db.execute(
                "UPDATE jobs SET enabled=0,result='Cancelled' WHERE id=? AND enabled=1",
                (identity,),
            ).rowcount == 1
    def loop(self):
        while not self.closed.wait(1):
            now=time.time()
            with self.db() as db:
                due=db.execute('SELECT id,title,kind,args,cron,next FROM jobs WHERE enabled=1 AND next<=?',(now,)).fetchall()
            for identity,title,kind,args,cron,scheduled in due:
                if self.closed.is_set():
                    return
                with self.db() as db:
                    data=json.loads(args)
                    zone=ZoneInfo(data['_timezone']) if data.get('_timezone') else None
                    interval=data.get('_interval_minutes')
                    if cron:next_run=croniter(cron,dt.datetime.fromtimestamp(now,zone).astimezone() if zone is None else dt.datetime.fromtimestamp(now,zone)).get_next(dt.datetime).timestamp()
                    elif interval:next_run=scheduled+(math.floor(max(0,now-scheduled)/(interval*60))+1)*interval*60
                    else:next_run=scheduled
                    claimed = db.execute(
                        'UPDATE jobs SET next=?,enabled=? WHERE id=? AND enabled=1 AND next=?',
                        (next_run, 1 if cron or interval else 0, identity, scheduled),
                    ).rowcount
                if not claimed:
                    continue
                # Stale power/app tasks are not replayed after a long shutdown.
                if now-scheduled>300 and kind!='reminder':result='Missed while app off; action skipped'
                else:
                    try:result=self.execute(kind,json.loads(args),title)
                    except Exception as error:result='Failed: '+type(error).__name__
                with self.db() as db:db.execute("UPDATE jobs SET result=? WHERE id=? AND result!='Cancelled'",(str(result)[:500],identity))
    def close(self):
        self.closed.set()
        if threading.current_thread() is not self.thread:self.thread.join(timeout=2)
