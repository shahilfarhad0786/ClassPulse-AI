from datetime import UTC, datetime, timedelta


def classify_arrival(scheduled_start: datetime, arrival: datetime) -> str:
    """Classify a confirmed teacher sighting in the first 15 minutes."""
    if scheduled_start.utcoffset() is None or arrival.utcoffset() is None:
        raise ValueError("Both timestamps must include a timezone.")

    delay = arrival.astimezone(UTC) - scheduled_start.astimezone(UTC)

    if delay < timedelta(0) or delay > timedelta(minutes=15):
        raise ValueError("Arrival must be within the first 15 minutes.")

    if delay <= timedelta(minutes=5):
        return "Started on time"

    return "Late start"