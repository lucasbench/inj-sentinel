# EXP005 — Does Injective lag OKX by more than it costs to trade?

**Date:** 2026-11-10
**Script:** `strategy_lab/research/lead_lag_okx_injective.py`
**Data (both read-only):**
- Injective best bid/ask from `position_price_integrity_history` in
  `sentinel_history.db`, VALID rows only, sampled every ~15–35 s.
  2026-09-30 → 2026-11-10 (SOL from 2026-10-20).
- OKX USDT-perpetual 1-minute candles in `market_history.db`, collected with
  `market_history.py --interval 1m --no-funding`.

## Method (fixed before results were seen)

- OKX reference at time *t* = close of the last 1-minute candle that had
  fully closed by *t* (no look-ahead).
- Deviation = ln(Injective mid / OKX reference) minus its median over the
  previous 60 minutes, which removes the persistent offset between venues.
- If Injective lags, a deviation should close: Injective should move
  toward OKX over the next 1, 5 and 15 minutes.
- Tradeable test: trade against the deviation as a taker (buy at the ask
  if Injective is cheap, sell at the bid if it is rich). Exit on the
  opposite side of the book after *h* minutes. Pay 0.05% fee per side.

## Results

| | BTC | ETH | INJ | SOL |
|---|---:|---:|---:|---:|
| Observations | 146,966 | 120,380 | 69,502 | 53,361 |
| Median spread | 7.5 bp | 6.5 bp | 20.7 bp | 32.7 bp |
| Std of deviation | 3.9 bp | 4.8 bp | 11.3 bp | 6.0 bp |
| Catch-up slope, 5 min (−1 = full) | −0.11 | −0.04 | −0.06 | −0.04 |
| Gap closed in 5 min when \|dev\| ≥ 2× spread | 0.6 bp | 0.2 bp | 2.7 bp | 2.2 bp |
| Taker P&L per trade, 5 min, same bucket | −12.7 bp | −15.0 bp | −18.6 bp | −16.6 bp |

Every bucket, horizon and symbol loses, and both halves of the period lose.
The t-statistics in the script's output come from overlapping 30-second
samples and overstate precision, but the losses are so large and
consistent that this does not change the conclusion.

## Conclusions

- **Injective does not lag OKX in a way we can trade.** Its price stays
  within a few basis points of OKX, and only about 5–10% of a deviation
  closes within 5 minutes. Market makers and the oracle already keep
  Injective aligned.
- **The fee alone makes this impossible.** The 0.05% fee per side costs
  10 bp per round trip, more than the typical deviation (4–11 bp) before
  any spread is paid.
- **Two limits on this test:**
  - The OKX reference is 0–60 s old.
  - Injective is sampled only every ~30 s.

  A lag of a few seconds could exist below this resolution. Capturing it
  would need a low-latency bot co-located with Injective nodes, plus maker
  or zero fees. That is a different project, not something the scanner
  could do.

## What this rules in and out

- **Out:** taker strategies on Injective that follow other venues, at any
  horizon the scanner can see. Together with EXP002–EXP004, taker trading
  on minute-to-day signals has failed every honest test so far.
- **Still open:**
  1. Maker execution, meaning earning the spread instead of paying it.
     Check Injective's maker fee and how often resting orders fill.
  2. Funding carry between Injective and other venues. This needs
     Injective funding history, which is not collected yet.
  3. Slower risk-managed exposure, for example vol-targeted 60-day trend
     on BTC/ETH only, where spreads are smallest.
