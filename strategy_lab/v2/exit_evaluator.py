"""Sentinel V2 — research-only hypothetical exit evaluator."""

import math

ROUND_TRIP_COST_BPS = 10.0


def evaluate_v2_exit(position, current_price, price_source,
                     price_updated_at, market_id, symbol=None):
    """Evaluate a hypothetical exit without modifying any position."""

    if not isinstance(position, dict):
        return None

    if not market_id or market_id != position.get("market_id"):
        return None

    if not symbol or not position.get("symbol") or symbol != position["symbol"]:
        return None

    if price_source not in ("TRADE", "MARK"):
        return None

    try:
        price = float(current_price)
        entry = float(position["entry_price"])
        stop = float(position["stop_price"])
        target = float(position["target_price"])
        quantity = float(position["quantity"])
        opened_at = int(position["opened_at"])
        updated_at = int(price_updated_at)
    except (TypeError, ValueError, KeyError, OverflowError):
        return None

    if not all(math.isfinite(v) for v in (price, entry, stop, target, quantity)):
        return None

    if min(price, entry, stop, target, quantity) <= 0:
        return None

    if updated_at < opened_at:
        return None

    direction = position.get("direction")

    if direction == "LONG":
        if price <= stop:
            exit_price, reason = stop, "STOP_LOSS"
        elif price >= target:
            exit_price, reason = target, "TAKE_PROFIT"
        else:
            return None
        gross_pnl = (exit_price - entry) * quantity

    elif direction == "SHORT":
        if price >= stop:
            exit_price, reason = stop, "STOP_LOSS"
        elif price <= target:
            exit_price, reason = target, "TAKE_PROFIT"
        else:
            return None
        gross_pnl = (entry - exit_price) * quantity

    else:
        return None

    entry_notional = entry * quantity
    exit_notional = exit_price * quantity
    estimated_cost = (
        (entry_notional + exit_notional)
        * ROUND_TRIP_COST_BPS / 20000
    )

    return {
        "research_only": True,
        "market_id": market_id,
        "direction": direction,
        "exit_price": exit_price,
        "exit_reason": f"{price_source}_{reason}",
        "trigger_price": price,
        "gross_pnl": gross_pnl,
        "estimated_cost": estimated_cost,
        "estimated_net_pnl": gross_pnl - estimated_cost,
        "price_updated_at": updated_at,
    }

