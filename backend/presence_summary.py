from datetime import timedelta


def summarize_presence(scheduled: timedelta, detected: timedelta) -> dict:
    """Summarize a class whose full scheduled period has usable footage."""
    if scheduled <= timedelta(0):
        raise ValueError("Scheduled duration must be positive.")
    if not timedelta(0) <= detected <= scheduled:
        raise ValueError("Detected duration must be within the scheduled period.")

    ratio = detected / scheduled

    return {
        "detected_minutes": detected.total_seconds() / 60,
        "presence_ratio": ratio,
        "presence_percentage": ratio * 100,
        "meets_75_percent": detected * 4 >= scheduled * 3,
    }