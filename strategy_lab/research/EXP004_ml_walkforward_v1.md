# EXP004 — First ML model, walk-forward by year

**Date:** 2026-11-10
**Script:** `strategy_lab/research/ml_walkforward_v1.py`
**Data:** `strategy_lab/data/market_history.db` (see EXP003). Research only;
no connection to the scanner, the production DB, or execution.

## Design (fixed before results were seen)

- One row per (day, symbol), 12 symbols, daily closes.
- 17 features, all known at day *t* close: volatility-adjusted momentum
  (1/5/20/60/120 days), 20-day volatility, volatility ratio (20d/60d),
  distance from the 60-day high/low, cross-sectional rank of 20- and 60-day
  momentum, BTC 20- and 60-day momentum (regime), Hyperliquid funding
  (3-day mean, 30-day mean, change, cross-sectional rank).
- Target: next 5-day return ÷ (20-day volatility × √5), clipped at ±5.
- Models, untuned: Ridge (alpha 10) and HistGradientBoosting (depth 3,
  200 iterations, min 200 rows per leaf).
- Walk-forward: for each test year 2022–2026, train on every row whose
  target window ends before Jan 1 of that year (5-day embargo).
- Position: clip(prediction ÷ std of training predictions, −1, 1) × the
  same 1%-daily volatility scale as `TREND_60_VT`. Same costs as EXP003.
- Tests (`strategy_lab/tests/test_ml_walkforward.py`) check that features
  ignore future prices, the target is the forward 5-day return, and the
  model never trains on data overlapping the test year.

## Results (out of sample, 2022 → 2026-11)

Net Sharpe by year:

| Strategy | 2022 | 2023 | 2024 | 2025 | 2026 | OOS | Gross OOS | Max DD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| ML Ridge | −1.44 | 1.93 | −0.50 | −1.66 | 0.22 | −0.27 | 0.25 | −36% |
| ML HGB | −1.62 | −1.42 | 0.14 | 0.11 | 0.99 | −0.44 | 0.23 | −41% |
| Buy & hold | −1.19 | 2.11 | 1.04 | −0.53 | −0.24 | 0.09 | 0.20 | −76% |
| Trend 60d | −0.07 | −0.01 | 0.48 | 0.39 | 0.21 | 0.19 | 0.49 | −76% |
| Trend 60d, vol-targeted | −0.24 | −0.28 | 0.53 | 0.48 | 0.22 | 0.12 | 0.51 | −32% |

Out-of-sample Spearman IC of predictions vs the realized target:

| Model | Split | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---:|---:|---:|---:|---:|
| Ridge | pooled | −0.060 | 0.175 | −0.088 | −0.055 | 0.037 |
| HGB | pooled | −0.041 | 0.069 | 0.020 | 0.079 | 0.114 |
| HGB | cross-sectional (mean per day) | −0.035 | 0.026 | 0.045 | 0.030 | 0.050 |
| HGB | market timing (daily mean) | −0.028 | 0.104 | 0.051 | 0.108 | 0.172 |

## Conclusions

- **Neither model beats the simple 60-day trend.** Both lose money net of
  costs out of sample. Gross Sharpe (~0.25) is half that of the trend rule.
- **Costs decide the outcome.** HGB trades almost twice as much as
  vol-targeted trend; a gross Sharpe of 0.23 does not survive the spread.
- **Ridge is unstable:** one good year (2023), negative in three others.
- **HGB shows a faint, improving signal** (IC positive in 4 of 5 years,
  0.11 in 2026), mostly from market timing. With overlapping 5-day targets
  there are only ~50 independent observations a year, so an IC of 0.1 is
  within noise (standard error ≈ 0.14). Not evidence of an edge.
- Descriptively, the linear model leans on short-term mean reversion
  (negative 20/60-day momentum), BTC 20-day momentum, and funding level.

## What would be a fair next test (pre-registered here)

1. **Lower turnover, not more features:** rebalance HGB weekly and only
   when the target position changes by more than 0.25. Decided now, after
   seeing the cost problem, so it is a post-hoc fix and must be judged on
   2026 data that arrives after this date, not on the backtest.
2. Collect Injective's own funding and open interest going forward; the
   Hyperliquid proxy may be why funding features are weak.
3. Do not tune hyperparameters or add feature sets on these same years:
   with five test years, every extra variant makes a lucky result likelier.
