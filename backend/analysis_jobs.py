"""Persistent queue for the local, single-process ClassPulse server."""
from contextlib import closing
import json
import logging
import sqlite3
from threading import Event, Thread

from .database import DB_PATH


def connect():
    db = sqlite3.connect(DB_PATH, timeout=10)
    db.row_factory = sqlite3.Row
    return db


def setup():
    with closing(connect()) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS analysis_jobs (
            video TEXT PRIMARY KEY, signature TEXT NOT NULL, state TEXT NOT NULL,
            updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, result TEXT, error TEXT
        )""")
        db.execute("UPDATE analysis_jobs SET state='queued' WHERE state='running'")


def submit(video, signature):
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT signature,state FROM analysis_jobs WHERE video=?", (video,)).fetchone()
        if row and row["state"] in ("running", "queued"):
            return row["state"] if signature == row["signature"] else "conflict"
        if row and row["state"] == "complete" and row["signature"] == signature:
            return "complete"
        db.execute("""INSERT OR REPLACE INTO analysis_jobs(video,signature,state)
                      VALUES (?,?,'queued')""", (video, signature))
        return "queued"


def list_jobs():
    with closing(connect()) as db:
        return [dict(row) for row in db.execute(
            """SELECT j.video AS video_id,j.state,j.updated,j.error,r.room
               FROM analysis_jobs j LEFT JOIN recordings r ON j.video=r.video_id
               ORDER BY j.updated DESC,j.rowid DESC""")]


def result(video):
    with closing(connect()) as db:
        row = db.execute("SELECT result FROM analysis_jobs WHERE video=? AND state='complete'", (video,)).fetchone()
        return json.loads(row[0]) if row else None


def worker(stop, run):
    while not stop.is_set():
        with closing(connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT video,signature FROM analysis_jobs WHERE state='queued' ORDER BY rowid LIMIT 1").fetchone()
            if row:
                db.execute("UPDATE analysis_jobs SET state='running',updated=CURRENT_TIMESTAMP WHERE video=?", (row["video"],))
        if row is None:
            stop.wait(1)
            continue
        video = row["video"]
        try:
            payload = json.dumps(run(video, row["signature"], stop), separators=(",", ":"))
            state, error = "complete", None
        except InterruptedError:
            if stop.is_set():
                return  # startup requeues interrupted work
            state, payload, error = "failed", None, "Processing was interrupted. Retry the recording."
        except Exception as exc:
            logging.getLogger(__name__).exception("Analysis job failed for %s", video)
            state, payload, error = "failed", None, getattr(exc, "detail", None) or str(exc)
        with closing(connect()) as db, db:
            db.execute("""UPDATE analysis_jobs SET state=?,result=?,error=?,updated=CURRENT_TIMESTAMP
                          WHERE video=?""", (state, payload, error, video))


def start(run):
    setup()
    stop = Event()
    thread = Thread(target=worker, args=(stop, run), daemon=True, name="classpulse-analysis")
    thread.start()
    return stop, thread
