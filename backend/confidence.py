from collections.abc import Iterable


def confidence_display(accepted_scores: Iterable[float]) -> dict:
    highest = None

    for score in accepted_scores:
        if not 0 <= score <= 1:
            raise ValueError("Confidence score must be between 0 and 1.")
        if highest is None or score > highest:
            highest = score

    if highest is None:
        return {"percentage": None, "colour": None, "text": "N/A"}

    if highest >= 0.90:
        colour = "Green"
    elif highest >= 0.70:
        colour = "Yellow"
    else:
        colour = "Red"

    percentage = highest * 100
    return {"percentage": percentage, "colour": colour, "text": f"{percentage:.2f}%"}