# EXP006 — Maker (limit-order) execution on Injective

**Date:** 2026-11-10
**Script:** `strategy_lab/research/maker_fill_simulation.py`
**Data (read-only):** `sentinel_history.db`
- Book snapshots: `position_price_integrity_history`, VALID only, ~30 s apart.
- Every Injective trade print: `market_price_observations`, TRADE. Counts
  match `market_windows.trade_count`.
- Period: 2026-09-30 → 2026-11-10.

## Correction to earlier experiments: fees

Injective mainnet perp markets (all 298) have a maker and taker fee rate of
**0.000001 (0.0001%)**, read from the chain on 2026-11-10. EXP002–EXP005
assumed 0.05% per side. Rerunning EXP004 with the real fee changes little,
because daily strategies are dominated by spread and funding:

| OOS net Sharpe | 0.05% fee | real fee |
|---|---:|---:|
| ML Ridge | −0.27 | −0.17 |
| ML HGB | −0.44 | −0.29 |
| Trend 60d | 0.19 | 0.23 |
| Trend 60d, vol-targeted | 0.12 | 0.18 |

EXP005 (lead-lag), largest-gap bucket, 5 min, without the 10 bp fee:
- BTC −2.7 bp
- INJ −8.6 bp

Still negative. Conclusions of EXP003–EXP005 stand.

## Method (fixed before results were seen)

At every book snapshot, for a buy and a sell decision:
- **Taker:** fill now at the ask (buy) or bid (sell).
- **Maker:** rest at the bid (buy) or ask (sell) for W minutes.
  - **Conservative fill:** only when a later trade prints *through* the
    price, or the opposite side of the book reaches it.
  - **If unfilled:** cross the spread at t + W.
- **Cost:** shortfall vs the mid at decision time. Buys and sells are
  averaged so that drift cancels.
- **Markout:** for filled orders, gain marked to the mid 5 minutes after
  the fill. Positive means the spread captured exceeded adverse selection.

## Results (conservative fills, cost per side in bp)

| | Taker | Maker, wait 5 min | Saving | Fill rate | Cost if unfilled | Markout after fill |
|---|---:|---:|---:|---:|---:|---:|
| BTC | 3.9 | 1.7 | 2.1 | 57% | 8.9 | −0.1 |
| ETH | 3.7 | 2.8 | 1.0 | 57% | 10.9 | −1.8 |
| INJ | 10.8 | 4.9 | 5.9 | 63% | 30.5 | −1.4 |
| SOL | 20.1 | 19.3 | 0.8 | 9% | 22.5 | −5.0 |

Optimistic fills (trades printing exactly at our price also count) change
savings by less than 1 bp.

## Conclusions

- **Maker execution is a real saving, not an edge.**
  - BTC: about 2 bp per side, so ~4 bp per round trip.
  - INJ: about 6 bp per side.
  - Longer waits save more, but a missed order costs much more (8–55 bp)
    because the price has run away.
- **Quoting both sides (naive market making) is about break-even or
  worse.** After a fill, adverse selection eats the half spread captured:
  5-minute markout is ~0 on BTC and negative on ETH, INJ and SOL. That is
  before inventory risk and before the cost of competing for queue
  position. Conservative fills are biased toward adverse fills, so true
  markouts may be a little better, but not enough to change this.
- **SOL on Injective is too illiquid** (~280 trades/day) for resting
  orders.
- Real round-trip costs on BTC/ETH are therefore about 4–8 bp (maker to
  taker). That is the bar for any signal. None of the signals tested so
  far (EXP002–EXP005) clears it at short horizons.

## Implications

1. Use maker-first entries (rest 1–5 minutes, then cross) for any future
   strategy on BTC, ETH or INJ. Do not trade SOL or thinner markets.
2. Restrict cost assumptions in research to the real fee (≈0) and
   measured spreads. The paper engine charges no fee at all, which now
   turns out to be close to reality; only the EXP002 replay overstated
   fees (by 0.1R per trade at a 1% stop, so ~−0.2R instead of ~−0.3R).
3. The remaining candidate is still slow, low-turnover exposure on BTC
   and ETH (vol-targeted 60-day trend, OOS Sharpe ~0.2). It is modest,
   so it must be judged forward, not on more backtests.
