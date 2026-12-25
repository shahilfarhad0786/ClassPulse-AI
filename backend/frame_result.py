from .confidence import confidence_display


def summarize_frame(
    teacher_scores: list[float] | None,
    decision_threshold: float,
) -> dict:
    if not 0 <= decision_threshold <= 1:
        raise ValueError("Decision threshold must be between 0 and 1.")

    # None means the frame was unavailable or could not be analysed.
    if teacher_scores is None:
        return {"teacher_present": "No data", "confidence": confidence_display([])}

    accepted = []
    for score in teacher_scores:
        if not 0 <= score <= 1:
            raise ValueError("Teacher score must be between 0 and 1.")
        if score >= decision_threshold:
            accepted.append(score)

    return {
        "teacher_present": "YES" if accepted else "NO",
        "confidence": confidence_display(accepted),
    }