"""Sentinel V2 — research-only position sizing."""

import math


def calculate_v2_position(direction, entry_price, equity,
                          risk_pct=1.0, stop_pct=1.0, reward_ratio=2.0):
    """Calculate a hypothetical position. Never submits orders."""

    values = (entry_price, equity, risk_pct, stop_pct, reward_ratio)

    if any(
        isinstance(v, bool)
        or not isinstance(v, (int, float))
        or not math.isfinite(v)
        for v in values
    ):
        return None

    if direction not in ("LONG", "SHORT"):
        return None

    if entry_price <= 0 or equity <= 0:
        return None

    if not (0 < risk_pct <= 100):
        return None

    if not (0 < stop_pct < 100):
        return None

    if reward_ratio <= 0:
        return None

    risk_amount = equity * risk_pct / 100
    stop_distance = entry_price * stop_pct / 100
    quantity = risk_amount / stop_distance
    target_distance = stop_distance * reward_ratio

    if direction == "LONG":
        stop_price = entry_price - stop_distance
        target_price = entry_price + target_distance
    else:
        stop_price = entry_price + stop_distance
        target_price = entry_price - target_distance

    return {
        "research_only": True,
        "direction": direction,
        "entry_price": entry_price,
        "stop_price": stop_price,
        "target_price": target_price,
        "quantity": quantity,
        "position_notional": quantity * entry_price,
        "risk_amount": risk_amount,
        "risk_pct": risk_pct,
        "risk_reward_ratio": reward_ratio,
    }
