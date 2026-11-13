# Sentinel H1 — Frozen Forward Research Specification

Status: EXPLORATORY — NOT APPROVED FOR TRADING

## Hypothesis
Short-term mean reversion after strong upward market moves.

## Signal
- Market window duration: 300 seconds
- Direction: hypothetical SHORT
- Trigger: price_change_pct >= 1.0
- Require trade_count > 0
- No market-specific exclusions or optimization

## Outcome
- Reference price source: MARK only
- Entry: first MARK observation at or after window_end
- Exit: first MARK observation at or after window_end + 900 seconds
- Maximum observation delay: 120 seconds at entry and exit
- Gross hypothetical SHORT return: -(exit / entry - 1) * 100
- Assumed round-trip cost: 0.10 percentage points
- Net hypothetical return: gross return - 0.10

## Forward Evaluation
- Freeze date: 2026-10-12
- First eligible window_end: 2026-10-13 00:00:00 UTC
- Do not change thresholds based on forward results
- Preserve every eligible signal, including those without a valid outcome
- Report missing prices, overlapping signals and market concentration
- Do not treat MARK returns as executable trading P&L

## Implementation note (2026-11-13)
Until this date the evaluator marked any signal it noticed more than
120 seconds after the window closed as `LATE_DETECTION` and never
evaluated it. The 120-second limit above applies to the MARK entry and
exit observations, not to when the script runs, and the scheduled task
runs every five minutes, so most signals were dropped. The evaluator
now queues every eligible signal and re-queues the ones marked late.
`detected_at` still records when each was noticed. No rule, threshold or
cost in this spec changed.

## Safety
- Research only
- No order creation or broadcasting
- No changes to V1 strategy or risk parameters
- No writes to production SQLite
- No additional market scanner

## Historical Findings
- 675 exploratory signals
- Average gross return: +0.06978%
- Average net return at 0.10% cost: -0.03022%
- Only 2 of 9 observed days positive after assumed costs

Historical findings are hypothesis-generating, not validation.
