"""Sentinel V2 — isolated research-only signal filter."""

MIN_ANOMALY_SCORE = 60
MAX_ANOMALY_SCORE = 79

DIRECTION_MAP = {
    "BULLISH": "LONG",
    "BEARISH": "SHORT",
}


def evaluate_signal(signal):
    """Evaluate signal eligibility without placing trades."""

    if not isinstance(signal, dict):
        return {"eligible": False, "reason": "invalid signal"}

    score = signal.get("anomaly_score")
    direction = signal.get("direction")
    price = signal.get("reference_price")

    if isinstance(score, bool) or not isinstance(score, (int, float)):
        return {"eligible": False, "reason": "invalid anomaly score"}

    if not MIN_ANOMALY_SCORE <= score <= MAX_ANOMALY_SCORE:
        return {"eligible": False, "reason": "outside V2 score range"}

    if direction not in DIRECTION_MAP:
        return {"eligible": False, "reason": "invalid direction"}

    if isinstance(price, bool) or not isinstance(price, (int, float)) or not 0 < price < float("inf"):
        return {"eligible": False, "reason": "invalid reference price"}

    return {
        "eligible": True,
        "research_only": True,
        "alert_id": signal.get("id"),
        "symbol": signal.get("symbol"),
        "direction": DIRECTION_MAP[direction],
        "anomaly_score": score,
        "reference_price": price,
    }
