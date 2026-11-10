# EXP003 — Long-history, cost-aware baselines

**Date:** 2026-11-10
**Data:** `strategy_lab/data/market_history.db` (not committed), built by
`strategy_lab/collectors/market_history.py`:
- OKX USDT-perpetual 1h candles, 12 symbols (BTC, ETH, SOL, INJ, BNB, XRP, DOGE,
  AVAX, LINK, SUI, TIA, SEI), from 2020-12-29 where listed; ~434k bars, no gaps.
- Hyperliquid hourly funding, same symbols, from 2023-05-12; ~360k rows.
- Binance and Bybit refuse requests from this location (HTTP 451 / CloudFront
  geo-block) and are not used.

**Script:** `strategy_lab/research/baselines_v1.py`
Daily rebalance, equal weight, costs = 0.05% fee per side + half the measured
Injective spread per unit of position change, funding charged to longs and paid
to shorts (Hyperliquid as a proxy for Injective).

## Sharpe ratio by year (net)

| Strategy | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 | All | Max DD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Buy & hold | 0.90 | −1.19 | 2.11 | 1.04 | −0.53 | −0.24 | 0.26 | −81% |
| Trend 20d | 0.05 | −0.17 | 0.37 | −0.20 | −0.07 | 0.00 | −0.02 | −81% |
| Trend 60d | 0.59 | −0.06 | −0.01 | 0.48 | 0.39 | 0.21 | 0.27 | −76% |
| Trend 120d | −0.51 | 0.81 | 0.68 | 0.40 | −0.06 | −0.32 | 0.15 | −69% |
| Trend 60d, vol-targeted | 0.27 | −0.23 | −0.28 | 0.53 | 0.48 | 0.22 | 0.14 | −32% |
| Trend 120d, vol-targeted | −0.99 | 0.99 | 0.63 | 0.41 | −0.06 | −0.59 | 0.13 | −19% |
| Funding contrarian | – | – | −1.71 | −0.65 | −0.41 | −0.55 | −0.68 | −63% |
| Funding with-crowd (post hoc) | – | – | 1.45 | 0.24 | −0.11 | −0.08 | 0.33 | −27% |

## Conclusions

- **No baseline is good enough to trade.** The best whole-period Sharpe ratios are
  ~0.3, which is below the ~1.0 that would justify execution and model risk.
- **60-day trend is the most consistent:** never clearly negative, positive in 4 of
  6 years. Volatility targeting cuts drawdowns sharply (−76% → −32%) but also cuts
  return.
- **Funding positioning carries information, but it is decaying.** Fading crowded
  funding lost every year. The mirror (chosen after seeing that) was strong in 2023
  and slightly negative in 2025–2026.
- **Funding is a material cost to longs:** 4–16% a year on average across these
  symbols.
- Short horizons (minutes to hours) remain dominated by costs (see EXP002).

## Next steps

1. Treat these as the bar any ML model must beat net of the same costs, on the
   same chronological years.
2. Candidate ML features with an economic rationale: multi-horizon trend and
   volatility, funding level and change, cross-sectional rank (relative strength
   across symbols), BTC regime.
3. Daily or multi-day horizons only; evaluate walk-forward by year.
4. Collect Injective's own funding and open interest going forward, since
   Hyperliquid funding is only a proxy.
