import csv
from datetime import datetime
from pathlib import Path

from .timetable import ScheduledClass


def load_timetable(path: Path) -> list[ScheduledClass]:
    required = ("room", "period", "assigned_teacher", "start", "end")
    sessions = []

    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        missing = set(required).difference(reader.fieldnames or [])
        if missing:
            raise ValueError(f"Missing CSV columns: {', '.join(sorted(missing))}")

        for row in reader:
            try:
                values = {name: (row[name] or "").strip() for name in required}
                for name, value in values.items():
                    if not value:
                        raise ValueError(f"Empty field: {name}")

                session = ScheduledClass(
                    room=values["room"],
                    period=values["period"],
                    assigned_teacher=values["assigned_teacher"],
                    start=datetime.fromisoformat(values["start"]),
                    end=datetime.fromisoformat(values["end"]),
                )
            except ValueError as error:
                raise ValueError(f"CSV line {reader.line_num}: {error}") from error

            sessions.append(session)

    return sessions