"""Single active generated run. Never store real frames or accounts here."""
from contextlib import closing
from datetime import datetime
import json
import sqlite3


class SimStore:
    def __init__(self, path):
        self.path = path

    def update(self, start=None):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS run (origin TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS progress (room TEXT PRIMARY KEY, tick INTEGER)")
            db.execute("""CREATE TABLE IF NOT EXISTS reports (
                room TEXT, status TEXT, confirmed TEXT, payload TEXT,
                PRIMARY KEY(room,status,confirmed))""")
            for table in ("run", "progress", "reports"):
                db.execute("DELETE FROM " + table)
            if start:
                db.execute("INSERT INTO run VALUES (?)", (start.isoformat(),))

    def load(self):
        if not self.path.exists():
            return None
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT origin FROM run").fetchone()
            if row:
                return datetime.fromisoformat(row[0]), dict(db.execute("SELECT * FROM progress"))

    def save(self, snapshot):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT OR REPLACE INTO progress VALUES (?,?)",
                       (snapshot["room"], snapshot["second"]))
            for event in snapshot["summary"]["events"]:
                db.execute("""INSERT OR REPLACE INTO reports VALUES (?,?,?,?)""",
                           (event["room"], event["status"], event["confirmed_at"],
                            json.dumps(event, allow_nan=False)))
