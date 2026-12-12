import datetime as dt
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock,patch
from zoneinfo import ZoneInfo
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from max_assistant.core import parse_command,Store,Action
from max_assistant.reminders import create_reminder
from max_assistant.scheduler import Scheduler
from max_assistant.studio import Studio
from max_assistant.task_executor import TaskExecutor


class Reminders(unittest.TestCase):
    def test_hinglish_hindi_voice_patterns(self):
        cases={
            'roz subah 8 baje dawa yaad dilana':('dawa','08:00','daily'),
            'har Monday subah 10 baje meeting yaad dilana':('meeting','10:00','weekly:monday'),
            'har 15 minute paani peena yaad dilana':('paani peena','+15m','interval:15'),
            'har ghante paani yaad dilana':('paani','+60m','interval:60'),
            'do ghante baad call yaad dilana':('call','+120m','once'),
            'har mahine 15 tarikh shaam 6 baje bill yaad dilana':('bill','18:00','monthly:15'),
            '25/12/2027 shaam 6 baje call yaad dilana':('call','2027-12-25 18:00','once'),
            'रोज सुबह आठ बजे दवा याद दिलाना':('दवा','08:00','daily'),
            'roz raat 12 baje dawa yaad dilana':('dawa','00:00','daily'),
            'roz raat 1 baje dawa yaad dilana':('dawa','01:00','daily'),
            'roz raat 8 baje dawa yaad dilana':('dawa','20:00','daily'),
            'roz dopahar 12 baje dawa yaad dilana':('dawa','12:00','daily'),
        }
        for command,expected in cases.items():
            action=parse_command(command)
            self.assertEqual(action.kind,'set_reminder',command)
            self.assertEqual(tuple(action.args[k] for k in ('text','when','repeat')),expected,command)
        with self.assertRaisesRegex(ValueError,'Subah ya shaam'):
            parse_command('roz 8 baje dawa yaad dilana')

    def test_exact_timezone_and_next_occurrences_without_host_timezone(self):
        zone=ZoneInfo('Asia/Kolkata');now=dt.datetime(2026,11,22,20,0,tzinfo=zone)
        scheduler=Mock();scheduler.add.return_value='fixture'
        cases=[('08:00','daily','2026-11-23T08:00+05:30'),
               ('10:00','weekly:mon','2026-11-23T10:00+05:30'),
               ('18:00','monthly:15','2026-12-15T18:00+05:30'),
               ('+15m','interval:15','2026-11-22T20:15+05:30'),
               ('2027-12-25 18:00','once','2027-12-25T18:00+05:30')]
        for when,repeat,expected in cases:
            self.assertEqual(create_reminder(scheduler,'fixture',when,repeat,now=now)['next_local'],expected)
        for when,repeat in [('2026-11-21 10:00','once'),('25:00','daily'),('08:00','weekly:invalid')]:
            with self.assertRaises(ValueError):create_reminder(scheduler,'fixture',when,repeat,now=now)

    def test_interval_survives_restart_and_cancel_prevents_next_alert(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'jobs.db'
            first=Scheduler(path,Mock())
            identity=first.add('persistent','reminder',{'text':'persistent','_repeat':'interval:15'},
                               interval_minutes=15,timezone='Asia/Kolkata')
            first.close()
            event=threading.Event();execute=Mock(side_effect=lambda *args:event.set())
            second=Scheduler(path,execute)
            try:
                with second.db() as db:db.execute('UPDATE jobs SET next=? WHERE id=?',(time.time()-3600,identity))
                self.assertTrue(event.wait(4))
                # Missed repetitions coalesce into one alert, not a burst.
                deadline=time.monotonic()+2
                while not second.list()[0]['result'] and time.monotonic()<deadline:time.sleep(.01)
                row=second.list()[0]
                self.assertTrue(row['enabled']);self.assertGreater(row['next'],time.time())
                self.assertEqual(execute.call_count,1)
                self.assertEqual(json.loads(row['args'])['_timezone'],'Asia/Kolkata')
                self.assertTrue(second.cancel_pending(identity))
                self.assertFalse(second.list()[0]['enabled'])
            finally:second.close()

    def test_executor_create_list_cancel_and_ambiguity(self):
        with tempfile.TemporaryDirectory() as folder:
            store=Store(Path(folder)/'profile');scheduler=Scheduler(Path(folder)/'jobs.db',Mock())
            executor=TaskExecutor(store,threading.Event(),scheduler=lambda:scheduler)
            try:
                action=parse_command('har 15 minute paani yaad dilana')
                result=json.loads(executor.execute(action))
                self.assertEqual(result['repeat'],'interval:15')
                self.assertEqual(result['timezone'],'Asia/Kolkata')
                listed=json.loads(executor.execute(Action('list_scheduled_tasks')))
                self.assertEqual(listed[0]['repeat'],'interval:15')
                executor.execute(action)
                with self.assertRaisesRegex(ValueError,'exact reminder'):
                    executor.execute(Action('cancel_reminder',{'title':'paani'}))
                executor.execute(Action('cancel_reminder',{'title':result['id']}))
                self.assertEqual(sum(bool(r['enabled']) for r in scheduler.list()),1)
            finally:scheduler.close()

    def test_background_reminder_alert_keeps_paused_assistant_paused(self):
        stop=threading.Event();stop.set()
        app=NS(closed=False,root=Mock(),store=NS(data={}),actions=NS(stop_event=stop),ui=lambda fn:fn())
        studio=Studio.__new__(Studio);studio.app=app;studio.closed=False;studio.scheduler=Mock()
        with patch('max_assistant.reminder_popup.show_reminder') as show:
            result=studio.scheduled('reminder',{'text':'medicine'},'fixture')
        show.assert_called_once()
        self.assertEqual(show.call_args.args,(app.root,'medicine'))
        self.assertTrue(stop.is_set())
        self.assertIn('wake/pause state unchanged',result)


if __name__=='__main__':unittest.main()
