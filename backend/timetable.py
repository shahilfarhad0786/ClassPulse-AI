from dataclasses import dataclass
from datetime import datetime

from .observation_time import as_utc


@dataclass(frozen=True)
class ScheduledClass:
    room: str
    period: str
    assigned_teacher: str
    start: datetime
    end: datetime

    def __post_init__(self):
        if as_utc(self.end) <= as_utc(self.start):
            raise ValueError("Class end must be after class start.")


def find_scheduled_class(
    timetable: list[ScheduledClass],
    room: str,
    frame_time: datetime,
) -> ScheduledClass | None:
    at = as_utc(frame_time)
    matches = [
        session for session in timetable
        if session.room == room
        and as_utc(session.start) <= at < as_utc(session.end)
    ]

    if len(matches) > 1:
        raise ValueError(f"Overlapping classes in the timetable for {room}.")

    return matches[0] if matches else None