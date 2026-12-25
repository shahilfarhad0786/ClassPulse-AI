from datetime import timedelta


def summarize_coverage(
    scheduled: timedelta,
    usable: timedelta,
    detected: timedelta,
) -> dict:
    """Split a scheduled class into detected, undetected and missing time."""
    if scheduled <= timedelta(0):
        raise ValueError("Scheduled duration must be positive.")

    if not timedelta(0) <= detected <= usable <= scheduled:
        raise ValueError("Expected: 0 <= detected <= usable <= scheduled.")

    return {
        "meets_75": detected * 4 >= scheduled * 3 if usable == scheduled else None,
        "detected_minutes": detected.total_seconds() / 60,
        "undetected_minutes": (usable - detected).total_seconds() / 60,
        "missing_minutes": (scheduled - usable).total_seconds() / 60,
    }