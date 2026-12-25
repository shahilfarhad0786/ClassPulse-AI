from datetime import UTC, datetime, timedelta


class DepartureTracker:
    def __init__(self, confirmation: timedelta, max_gap: timedelta):
        if confirmation <= timedelta(0) or max_gap <= timedelta(0):
            raise ValueError("Confirmation duration and maximum gap must be positive.")

        self.confirmation = confirmation
        self.max_gap = max_gap
        self.last_seen_at = None
        self.was_present = False
        self.absent_since = None

    def observe(self, at: datetime, present: bool | None) -> datetime | None:
        """Return the first absence time once a departure is confirmed."""
        if at.utcoffset() is None:
            raise ValueError("Observation time must include a timezone.")
        at = at.astimezone(UTC)

        if self.last_seen_at is not None:
            gap = at - self.last_seen_at
            if gap <= timedelta(0):
                raise ValueError("Observations must arrive in increasing time order.")
            if gap > self.max_gap:
                self.was_present = False
                self.absent_since = None
        self.last_seen_at = at

        if present is None:
            # Camera unavailable. A departure during this gap cannot be timed.
            self.was_present = False
            self.absent_since = None
            return None

        if present:
            self.was_present = True
            self.absent_since = None
            return None

        if not self.was_present:
            return None

        if self.absent_since is None:
            self.absent_since = at

        if at - self.absent_since < self.confirmation:
            return None

        departed_at = self.absent_since
        self.was_present = False
        self.absent_since = None
        return departed_at