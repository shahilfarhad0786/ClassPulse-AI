"""Local checkpoint storage for scheduled feeds, separate from accounts and recordings."""
from contextlib import closing
from datetime import datetime, UTC, timedelta
import json
from pathlib import Path
import sqlite3


class Journal:
    def __init__(self, directory):
        self.path = Path(directory)/"live-periods-v1.sqlite3"
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS periods (
                room TEXT, start TEXT, stamp TEXT, done INTEGER, payload TEXT,
                PRIMARY KEY(room,start))""")

    @staticmethod
    def key(slot):
        return slot.room.casefold(), slot.start.astimezone(UTC).isoformat()

    def save(self, session, at, done=False):
        # One atomic summary per scheduled period. Returns update the same events.
        row = session.summary(done)
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("""INSERT INTO periods VALUES (?,?,?,?,?)
                ON CONFLICT(room,start) DO UPDATE SET stamp=excluded.stamp,
                done=excluded.done, payload=excluded.payload
                WHERE periods.done=0 AND excluded.stamp>=periods.stamp""",
                (*self.key(session.s),at.astimezone(UTC).isoformat(),int(done),
                 json.dumps(row,allow_nan=False)))

    def restore(self, session):
        slot = session.s
        with closing(sqlite3.connect(self.path)) as db:
            saved = db.execute("SELECT stamp,done,payload FROM periods WHERE room=? AND start=?",
                               self.key(slot)).fetchone()
        if not saved:
            return None
        stamp, done, raw = saved
        row = json.loads(raw)
        if (row['teacher']!=slot.assigned_teacher or row['period']!=slot.period or
                datetime.fromisoformat(row['end_assessment']['scheduled_end'])!=slot.end):
            raise ValueError("Schedule changed since checkpoint")
        if done:
            return row
        m = session.m
        m.events = row['events']
        m.last_early = next((e for e in reversed(m.events) if e['status']=='Ended early'),None)
        m.start_status = row['status'] if row['status']!='Awaiting teacher' else 'No data'
        if row['first_confirmed_at']:
            m.first = datetime.fromisoformat(row['first_confirmed_at'])
        stats = row['presence_summary']
        session.detected_time = timedelta(seconds=stats['detected_seconds'])
        session.covered_time = session.detected_time + timedelta(seconds=stats['undetected_seconds'])
        # Never restore a visual identity or continue an unconfirmed exit across downtime.
        session.prev = (datetime.fromisoformat(stamp),None)
        return None
