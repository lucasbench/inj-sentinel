# Sentinel FC2-TREND — Frozen Forward Candidate

Status: EXPLORATORY — NOT APPROVED FOR TRADING
Evaluator: `strategy_lab/research/fc2_trend.py` (read-only, no orders)

## Origin
- **EXP003:** 60-day trend was the most consistent simple rule.
- **EXP004:** an ML model did not beat it.
- **EXP006:** Injective fees are ≈0, and maker entries cut BTC/ETH costs
  to ~2–3 bp per side.

FC2 restricts the rule to the two cheapest, deepest markets. The choice
of BTC/ETH comes from costs, not from comparing performance across symbols.
The rebalance band was proposed in EXP004 before this backtest was run.

## Rules
- **Universe:** BTC, ETH.
- **Signal:** sign of the 60-day return, using complete UTC daily closes
  of OKX USDT perpetuals.
- **Size:** 1% daily volatility per symbol, using the trailing 20-day
  standard deviation of daily returns, capped at 1× equity per symbol.
  The portfolio is the equal-weight average of the two.
- **Rebalance:** at the daily close.
  - Move to target only if it differs from the held position by more
    than 0.25.
  - Always move when the direction flips.
- **Execution assumption:** maker entry with a 5-minute rest, then cross.
  Cost per unit change, from EXP006: BTC 1.73 bp, ETH 2.75 bp.
- **Funding:** Hyperliquid hourly funding as a proxy. Longs pay, shorts
  receive.

## Backtest reference (2021-01 → 2026-11-10; not evidence)
- Total +85%, Sharpe 0.62, worst drawdown −29.8%.
- Average daily turnover 0.085.
- Positive in 5 of 6 years. 2022 was −13% (Sharpe −0.54).
- The same rule on 12 symbols scored much lower (EXP003, 0.14). This
  difference partly reflects costs, and partly that BTC/ETH happened to
  trend better. Treat the BTC/ETH result as optimistic.

## Forward evaluation
- **Freeze:** 2026-11-10. Only daily returns from 2026-11-11 (UTC) onward
  count.
- **STOP** if the forward drawdown reaches −30% (the backtest worst).
- **REVIEW** after 180 forward days: compare return, volatility and
  drawdown with the backtest and with BTC/ETH buy-and-hold.
- **Statistical honesty:** at Sharpe ~0.6, 180 days gives a t-statistic
  of ~0.4. Six months can catch a broken implementation or a regime
  failure, but cannot prove the edge. Confirmation takes years.
- **No changes on forward results.** Do not change parameters, universe,
  costs or band based on forward results. Any change is a new candidate
  with a new freeze date.

## Daily routine
Run the evaluator once a day after 00:00 UTC. `--update` fetches new data
into the research DB only.

    .venv\Scripts\python.exe strategy_lab\research\fc2_trend.py --update

It prints the position to hold, the forward ledger and the verdict.
Nothing in FC2 connects to the scanner, the production DB or execution.
