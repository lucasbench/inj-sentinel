# Sentinel FC1 — Frozen Forward Candidates

Status: EXPLORATORY — NOT APPROVED FOR TRADING

## Origin
Selected from a 96-cell momentum/reversal grid in EXP002 follow-up
(2026-11-10), 39 days of MARK data, chronological 60/40 split. The two cells
below were the only ones positive net of costs in both halves, on small
samples (14–35 trades per half). With 96 cells tried, chance alone is a
plausible explanation. This spec exists to test them on unseen data.

**Robustness check before freezing:** shifting the entry-bar alignment
through all start offsets on the same history gives average net returns of
−0.13% (FC1-MOM) and −0.05% (FC1-REV) per trade, ranging from −0.72% to +0.64%
depending on offset. The grid result was largely alignment luck; expect FAIL.

## Common rules
- Universe: BTC, ETH, INJ, SOL (continuous MARK coverage, lowest spreads)
- Bars: 5-minute mean MARK price, forward-filled at most 3 bars
- Move: log(price_t / price_{t-L})
- z-score: move / rolling std of move over 864 bars (3 days, min 288)
- Entries only on bars where (bar_epoch / 300) mod H == 0 (non-overlapping)
- Exit: H bars after entry, at bar mean MARK
- Cost per trade (percentage points): 0.10 fee + frozen average spread
  BTC 0.081, ETH 0.075, INJ 0.217, SOL 0.402

## Candidates
| ID | Mode | L (bars) | H (bars) | z threshold |
|---|---|---:|---:|---:|
| FC1-MOM | momentum: trade in direction of move | 12 (1h) | 48 (4h) | 2.0 |
| FC1-REV | reversal: trade against the move | 144 (12h) | 144 (12h) | 1.0 |

## Forward evaluation
- Freeze: 2026-11-10 01:00:00 UTC (epoch 1794272400). Only entries at or
  after this time count.
- Verdict per candidate: PENDING until 30 forward trades; then PASS if mean
  net return > 0 and t-statistic ≥ 2.0, otherwise FAIL.
- Do not change parameters, universe or costs based on forward results.
  Any change is a new candidate with a new freeze time.

## Safety
- Research only. Read-only access to `sentinel_history.db`.
- No orders, no changes to V1 paper strategy, no writes anywhere by default.

## Run
    .venv\Scripts\python.exe strategy_lab\research\forward_candidates.py
