from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class ExecutionEstimate:
    direction: str
    quantity: float
    entry_price: float
    exit_price: float
    gross_pnl: float
    entry_fee: float
    exit_fee: float
    total_fees: float
    net_pnl: float
    entry_notional: float
    exit_notional: float


def estimate_execution(
    direction,
    quantity,
    entry_bid,
    entry_ask,
    exit_bid,
    exit_ask,
    fee_rate=0.0005,
    slippage_rate=0.0,
):
    """
    Estimate a round-trip trade using quoted bid/ask prices.

    fee_rate and slippage_rate are fractions, not percentages.
    Example: 0.0005 = 0.05%.

    These are hypothetical fills, not exchange executions.
    """

    if direction not in ("LONG", "SHORT"):
        raise ValueError("Direction must be LONG or SHORT")

    values = (
        quantity,
        entry_bid,
        entry_ask,
        exit_bid,
        exit_ask,
        fee_rate,
        slippage_rate,
    )

    if any(not isfinite(float(v)) for v in values):
        raise ValueError("All values must be finite")

    quantity, entry_bid, entry_ask, exit_bid, exit_ask, fee_rate, slippage_rate = (
        float(v) for v in values
    )

    if quantity <= 0:
        raise ValueError("Quantity must be positive")

    if min(entry_bid, entry_ask, exit_bid, exit_ask) <= 0:
        raise ValueError("Prices must be positive")

    if entry_bid > entry_ask or exit_bid > exit_ask:
        raise ValueError("Crossed order book")

    if fee_rate < 0 or slippage_rate < 0 or slippage_rate >= 1:
        raise ValueError("Invalid fee or slippage rate")

    if direction == "LONG":
        entry_price = entry_ask * (1 + slippage_rate)
        exit_price = exit_bid * (1 - slippage_rate)
        gross_pnl = (exit_price - entry_price) * quantity
    else:
        entry_price = entry_bid * (1 - slippage_rate)
        exit_price = exit_ask * (1 + slippage_rate)
        gross_pnl = (entry_price - exit_price) * quantity

    entry_notional = entry_price * quantity
    exit_notional = exit_price * quantity

    entry_fee = entry_notional * fee_rate
    exit_fee = exit_notional * fee_rate
    total_fees = entry_fee + exit_fee

    return ExecutionEstimate(
        direction=direction,
        quantity=quantity,
        entry_price=entry_price,
        exit_price=exit_price,
        gross_pnl=gross_pnl,
        entry_fee=entry_fee,
        exit_fee=exit_fee,
        total_fees=total_fees,
        net_pnl=gross_pnl - total_fees,
        entry_notional=entry_notional,
        exit_notional=exit_notional,
    )
