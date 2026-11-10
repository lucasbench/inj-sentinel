"""
Would resting limit orders (maker) beat market orders (taker) on Injective?
Research only; reads sentinel_history.db read-only.

Inputs:
  - position_price_integrity_history: best bid/ask every ~15-35 s.
  - market_price_observations (price_source='TRADE'): every Injective
    trade print (counts match market_windows.trade_count).

Method (fixed before results were seen):
  At every book snapshot t, for both a BUY and a SELL decision:
    taker: fill now at the ask (buy) / bid (sell).
    maker: rest a limit order at the bid (buy) / ask (sell) for W minutes.
      Filled (conservative) if a later trade prints strictly through the
      price, or a later snapshot shows the opposite side at or through it.
      Joining the queue at the same price is not assumed to fill.
      Filled (optimistic) additionally if a trade prints exactly at it.
      If unfilled after W, cross the spread at the first snapshot at or
      after t + W (fallback).
  Cost = implementation shortfall vs the mid at decision time t, in
  basis points (positive = worse than mid). Buys and sells are averaged,
  so market drift cancels. Fees: Injective mainnet perp fee rate, read on
  2026-11-10, is 0.0001% for maker and taker (negligible, included).
"""

import sqlite3

import numpy as np
import pandas as pd

from lead_lag_okx_injective import SENTINEL_DB, load_injective

SYMBOLS = ("BTC", "ETH", "INJ", "SOL")
FEE_PER_SIDE = 0.000001
WAIT_MINUTES = (1, 2, 5, 15)
MARKOUT_MINUTES = 5
MAX_FALLBACK_DELAY_S = 120


def load_trades(symbol, db_path=SENTINEL_DB):
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=30)
    try:
        frame = pd.read_sql(
            """SELECT observed_at, price FROM market_price_observations
               WHERE symbol = ? AND price_source = 'TRADE' AND price > 0
               ORDER BY observed_at""",
            conn, params=(symbol,))
    finally:
        conn.close()
    return frame.observed_at.to_numpy(np.int64), frame.price.to_numpy(float)


def first_fill_times(book_t, bid, ask, trade_t, trade_p, side, horizon_s,
                     optimistic=False):
    """For each snapshot i, the first time in (t_i, t_i + horizon] at which
    a limit order resting at bid_i (side=+1 buy) or ask_i (side=-1 sell)
    is filled. np.inf when not filled."""
    n = len(book_t)
    out = np.full(n, np.inf)
    price = bid if side > 0 else ask
    for i in range(n):
        p, t0, t1 = price[i], book_t[i], book_t[i] + horizon_s
        lo = np.searchsorted(trade_t, t0, side="right")
        hi = np.searchsorted(trade_t, t1, side="right")
        if hi > lo:
            tp = trade_p[lo:hi]
            hit = (tp <= p) if (optimistic and side > 0) else \
                  (tp >= p) if (optimistic and side < 0) else \
                  (tp < p) if side > 0 else (tp > p)
            if hit.any():
                out[i] = trade_t[lo + int(np.argmax(hit))]
        j0, j1 = i + 1, np.searchsorted(book_t, t1, side="right")
        if j1 > j0:
            through = (ask[j0:j1] <= p) if side > 0 else (bid[j0:j1] >= p)
            if through.any():
                out[i] = min(out[i], book_t[j0 + int(np.argmax(through))])
    return out


def fill_markout(book_t, mid, limit, fill_time, side, mask,
                 minutes=MARKOUT_MINUTES):
    """Gain of a filled maker order marked to the mid `minutes` after the
    fill: positive means the passive fill made money (spread captured
    exceeds adverse selection). NaN where not filled or no later mid."""
    out = np.full(len(book_t), np.nan)
    idx = np.flatnonzero(mask)
    target = fill_time[idx] + minutes * 60
    k = np.searchsorted(book_t, target, side="left")
    ok = k < len(book_t)
    kc = np.where(ok, k, len(book_t) - 1)
    ok &= (book_t[kc] - target) <= MAX_FALLBACK_DELAY_S
    gain = side * (mid[kc] - limit[idx]) / limit[idx] - FEE_PER_SIDE
    out[idx[ok]] = gain[ok]
    return out


def shortfall_table(book, trade_t, trade_p, waits=WAIT_MINUTES,
                    optimistic=False):
    book_t = book.observed_at.to_numpy(np.int64)
    bid = book.best_bid.to_numpy(float)
    ask = book.best_ask.to_numpy(float)
    mid = (bid + ask) / 2
    max_h = max(waits) * 60
    rows = []
    fills = {side: first_fill_times(book_t, bid, ask, trade_t, trade_p,
                                    side, max_h, optimistic)
             for side in (+1, -1)}
    taker = np.concatenate([(ask - mid) / mid, (mid - bid) / mid]) + FEE_PER_SIDE
    for w in waits:
        h = w * 60
        target = book_t + h
        k = np.searchsorted(book_t, target, side="left")
        ok = k < len(book_t)
        kc = np.where(ok, k, len(book_t) - 1)
        ok &= (book_t[kc] - target) <= MAX_FALLBACK_DELAY_S
        costs, filled_flags, filled_costs, unfilled_costs = [], [], [], []
        markouts = []
        for side in (+1, -1):
            filled = fills[side] <= target
            limit = bid if side > 0 else ask
            fallback = ask[kc] if side > 0 else bid[kc]
            price = np.where(filled, limit, fallback)
            cost = side * (price - mid) / mid + FEE_PER_SIDE
            valid = ok | filled
            costs.append(cost[valid])
            filled_flags.append(filled[valid])
            filled_costs.append(cost[valid & filled])
            unfilled_costs.append(cost[valid & ~filled])
            markouts.append(fill_markout(book_t, mid, limit, fills[side],
                                         side, filled & valid))
        cost = np.concatenate(costs)
        rows.append({
            "wait_min": w,
            "fill_rate": round(np.concatenate(filled_flags).mean(), 3),
            "maker_bp": round(cost.mean() * 1e4, 2),
            "taker_bp": round(taker.mean() * 1e4, 2),
            "saving_bp": round((taker.mean() - cost.mean()) * 1e4, 2),
            "if_filled_bp": round(np.concatenate(filled_costs).mean() * 1e4, 2),
            "if_unfilled_bp": round(np.concatenate(unfilled_costs).mean() * 1e4, 2),
            f"markout_{MARKOUT_MINUTES}m_bp": round(
                np.nanmean(np.concatenate(markouts)) * 1e4, 2),
        })
    return pd.DataFrame(rows)


def main():
    pd.set_option("display.width", 200)
    for symbol in SYMBOLS:
        book = load_injective(symbol).reset_index()
        trade_t, trade_p = load_trades(symbol)
        start = max(book.observed_at.min(), trade_t.min())
        book = book[book.observed_at >= start].reset_index(drop=True)
        days = (book.observed_at.max() - start) / 86400
        print(f"=== {symbol}: {len(book)} snapshots, {len(trade_t)} trades "
              f"({len(trade_t) / days:.0f}/day), median spread "
              f"{book.spread.median() * 1e4:.1f} bp")
        for label, optimistic in (("conservative", False), ("optimistic", True)):
            print(f"-- {label} fills")
            print(shortfall_table(book, trade_t, trade_p,
                                  optimistic=optimistic).to_string(index=False))
        print()


if __name__ == "__main__":
    main()
