from dataclasses import dataclass, field
from datetime import UTC, datetime

from .end_status import classify_confirmed_departure


@dataclass
class EarlyEndEvent:
    scheduled_end: datetime
    departed_at: datetime
    return_time: datetime | None = field(default=None, init=False)

    def __post_init__(self):
        if classify_confirmed_departure(self.scheduled_end, self.departed_at) != "Ended early":
            raise ValueError("An early-end event requires an early departure.")

    def record_confirmed_return(self, returned_at: datetime) -> bool:
        """Save the first confirmed return within this class period."""
        if returned_at.utcoffset() is None:
            raise ValueError("Return time must include a timezone.")

        at = returned_at.astimezone(UTC)
        if self.return_time is not None:
            return False
        if self.departed_at.astimezone(UTC) < at < self.scheduled_end.astimezone(UTC):
            self.return_time = at
            return True
        return False