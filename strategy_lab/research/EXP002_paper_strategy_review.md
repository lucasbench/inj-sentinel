# EXP002 — Paper strategy review against production DB

**Date:** 2026-11-09
**Data:** `sentinel_history.db` (read-only), 1,012 closed paper trades
2026-09-26 → 2026-11-09; 808 with recorded MARK paths.
**Script:** `strategy_lab/research/exit_geometry_replay.py`

## Recorded performance

| | Trades | Win rate | Mean pnl % | Net P&L |
|---|---:|---:|---:|---:|
| All | 1,012 | 32.6% | −0.022 | −$48.72 |
| LONG | 532 | 30.6% | −0.081 | −$86.54 |
| SHORT | 480 | 34.8% | +0.044 | +$37.82 |

The breakeven win rate for 1% stop / 2R is 33.3% **before** costs. The recorded
figures exclude fees and spread, and fill stops at the stop level.

## Findings

1. **No out-of-sample signal edge.** Alert features (anomaly score, trade/notional/range
   ratios, buy %, price change, hour) were bucketed on the first 60% of trades and
   checked on the last 40%. Every bucket that was profitable in train flipped or
   went flat in test. Do not tune thresholds on these features.
2. **Realistic accounting is much worse.** Replaying 1% / 2R / 6h on MARK paths with
   0.10% round-trip fees and gap-through stop fills: **−0.38R (train), −0.20R (test)**.
3. **No exit geometry is profitable after costs in both halves.** Best grid cell
   (inverted direction, 3% stop, 1R, 1h): +0.008R train / −0.029R test, which is noise.
4. **Spread is a large hidden cost.** Median pre-entry spread was ~0.4%, about 0.4R per
   round trip at a 1% stop. Spread did not predict direction.
5. **Unmanageable positions.** PONS (LONG, trade 817) and XAUT (LONG, trade 981) were
   opened on markets that later had no order book or were delisted. The exit gate
   correctly blocks them, so they kept 2 of 5 slots occupied indefinitely. PONS mark
   is about 36% below entry.

## Changes made (paper_trading.py / sentinel_scanner.py)

- Entry gate: an entry requires a VALID top-of-book integrity reading for the exact
  market ID, no older than 90s, with spread ≤ 0.5 × stop distance. It fails closed.
- Stop exits fill at the worse of the stop and trigger price. Targets still fill at
  the target.
- Fixed `KeyError: 'open_trades_checked'`, which ended every paper cycle in an error.

## Not changed (needs owner decision)

- Direction filter (LONG-only losses): the evidence is consistent but small and not
  validated forward.
- Fee deduction in recorded paper P&L (schema/dashboard semantics).
- Manual resolution of trades 817 (PONS) and 981 (XAUT).
- Exit policy when a held market's order book disappears.
