from datetime import UTC, datetime, timedelta


def status_without_arrival(
    scheduled_start: datetime,
    checked_through: datetime,
    coverage_complete: bool,
) -> str:
    """Decide start status when no teacher arrival has been confirmed."""
    if scheduled_start.utcoffset() is None or checked_through.utcoffset() is None:
        raise ValueError("Both timestamps must include a timezone.")

    elapsed = checked_through.astimezone(UTC) - scheduled_start.astimezone(UTC)
    if elapsed < timedelta(0):
        raise ValueError("The class has not started yet.")

    if not coverage_complete:
        return "No data"

    if elapsed < timedelta(minutes=15):
        return "Awaiting teacher"

    return "Not attended"