from datetime import UTC, datetime, timedelta

from .coverage import summarize_coverage


def as_utc(value: datetime) -> datetime:
    if value.utcoffset() is None:
        raise ValueError("Timestamp must include a timezone.")
    return value.astimezone(UTC)


def summarize_intervals(
    class_start: datetime,
    class_end: datetime,
    intervals: list[tuple[datetime, datetime, bool]],
) -> dict:
    """Summarize ordered, non-overlapping intervals of usable footage."""
    start = as_utc(class_start)
    end = as_utc(class_end)
    previous_end = start
    usable = timedelta(0)
    detected = timedelta(0)

    for interval_start, interval_end, present in intervals:
        left = as_utc(interval_start)
        right = as_utc(interval_end)

        if not (previous_end <= left < right <= end):
            raise ValueError("Check interval order, overlap and class boundaries.")
        if not isinstance(present, bool):
            raise ValueError("Each usable interval needs True or False.")

        duration = right - left
        usable += duration
        if present:
            detected += duration
        previous_end = right

    return summarize_coverage(end - start, usable, detected)