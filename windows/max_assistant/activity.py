"""Bounded local command history. Never retain result bodies or raw audio."""
from contextlib import closing
from functools import wraps
import datetime as dt
import re
import sqlite3
import threading


def scrub(value, limit=400):
    value = str(value)
    value = re.sub(r'(?:AIza|AQ\.|gh[pousr]_|github_pat_)[A-Za-z0-9_.-]{20,}', '[key hidden]', value)
    value = re.sub(r'(?i)\b(password|api[ _-]?key|token|secret)\b\s*(?:(?:is|hai)\s+|[:=]\s*)?\S+', r'\1=[hidden]', value)
    return ' '.join(value.split())[:limit]


class Activity:
    def __init__(self, directory):
        self.path = directory / 'activity.sqlite3'
        self.lock = threading.RLock()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS activity (id INTEGER PRIMARY KEY, time TEXT, heard TEXT, action TEXT, status TEXT, detail TEXT)')

    def add(self, heard, action, ok, detail=''):
        with self.lock, closing(sqlite3.connect(self.path)) as db, db:
            db.execute('INSERT INTO activity(time,heard,action,status,detail) VALUES(?,?,?,?,?)',
                       (dt.datetime.now().astimezone().isoformat(timespec='seconds'), scrub(heard), scrub(action, 120),
                        'done' if ok else 'failed', scrub(detail) if not ok else 'Completed'))
            db.execute('DELETE FROM activity WHERE id NOT IN (SELECT id FROM activity ORDER BY id DESC LIMIT 100)')

    def recent(self, limit=30):
        with self.lock, closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute('SELECT * FROM activity ORDER BY id DESC LIMIT ?', (min(100, max(1, int(limit))),))]

    def clear(self):
        with self.lock, closing(sqlite3.connect(self.path)) as db, db:
            db.execute('DELETE FROM activity')
            db.commit(); db.execute('VACUUM')


def recorded_request(method):
    @wraps(method)
    def wrapped(self, text, source, *args, **kwargs):
        result = method(self, text, source, *args, **kwargs)
        history = getattr(self, 'activity', None)
        if history and self.store.data.get('activity_enabled', True):
            try:
                from .core import parse_command
                try: parsed = parse_command(text)
                except ValueError: parsed = None
                label = parsed.kind if parsed else source + ' request'
                history.add(text, label, bool(result.get('ok')), result.get('error', ''))
            except (OSError, sqlite3.Error):
                pass  # History must never interrupt an executed command.
        return result
    return wrapped
