import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "classpulse.db"


def initialize_database():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    with closing(sqlite3.connect(DB_PATH)) as connection:
        with connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS recordings (
                    video_id TEXT PRIMARY KEY NOT NULL,
                    room TEXT NOT NULL CHECK (length(trim(room)) > 0),
                    recording_started_at_utc TEXT NOT NULL
                )
            """)


def save_recording(video_id: str, room: str, started_at: datetime):
    room = room.strip()
    if not room:
        raise ValueError("Room is required.")
    if started_at.utcoffset() is None:
        raise ValueError("Recording start time must include a timezone.")

    started_at_utc = started_at.astimezone(UTC).isoformat()

    with closing(sqlite3.connect(DB_PATH)) as connection:
        with connection:
            connection.execute("""
                INSERT INTO recordings (video_id, room, recording_started_at_utc)
                VALUES (?, ?, ?)
                ON CONFLICT(video_id) DO UPDATE SET
                    room = excluded.room,
                    recording_started_at_utc = excluded.recording_started_at_utc
            """, (video_id, room, started_at_utc))


if __name__ == "__main__":
    initialize_database()
    print(f"Database ready: {DB_PATH}")
def get_recording(video_id: str) -> tuple[str, datetime] | None:
    with closing(sqlite3.connect(DB_PATH)) as connection:
        row = connection.execute(
            "SELECT room, recording_started_at_utc FROM recordings WHERE video_id = ?",
            (video_id,),
        ).fetchone()
    return (row[0], datetime.fromisoformat(row[1])) if row else None
