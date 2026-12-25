from datetime import UTC, datetime, timedelta


def classify_confirmed_departure(
    scheduled_end: datetime,
    departed_at: datetime,
) -> str:
    """Classify the time of an already-confirmed teacher departure."""
    if scheduled_end.utcoffset() is None or departed_at.utcoffset() is None:
        raise ValueError("Both timestamps must include a timezone.")

    time_remaining = scheduled_end.astimezone(UTC) - departed_at.astimezone(UTC)

    if time_remaining > timedelta(minutes=5):
        return "Ended early"

    return "Ended on time"