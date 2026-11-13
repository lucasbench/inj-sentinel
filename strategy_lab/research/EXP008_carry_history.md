# EXP008 — Carry on more assets, and FC3 on 4.5 years of history

**Date:** 2026-11-13
**Scripts:**
- `strategy_lab/collectors/injective_legacy_funding.py` (new backfill)
- `strategy_lab/research/carry_history.py`

**Question:** can the FC3 carry run on more assets than INJ (BTC, ETH, BNB,
SUI, ...)? And does FC3's rule hold up over a longer history than the 6
months EXP007 had?

## New data: legacy USDT perps
Injective's current USDC perps only carry ~6 months of funding (from May
2026). Before that, the same assets traded as **USDT-quoted perps**, which
are now paused but whose funding history is still on the public indexer.
They are stored as venue `INJECTIVE_USDT` in `market_history.db`.

| | From | Hourly prints |
|---|---|---:|
| INJ | 2021-11-26 | 39,306 |
| BTC | 2021-09-01 | 41,862 |
| ETH | 2021-11-22 | 39,117 |
| BNB | 2021-11-22 | 39,246 |
| SOL | 2022-05-14 | 35,087 |
| XRP | 2023-07-17 | 24,861 |
| TIA | 2023-12-05 | 21,316 |
| SUI | 2024-01-30 | 20,065 |

Each asset's series is the legacy perp up to the day its USDC perp starts,
then the USDC perp.

## Which assets can be hedged on Injective (checked 2026-11-13)
The carry needs a spot market to hold the long leg.

| Spot market | Spread | Depth within 1% (bid / ask) | Usable? |
|---|---:|---:|---|
| INJ/USDC | 11 bp | $74k / $14k | **Yes** |
| WETH/USDC | 2 bp | $9k / $0.1k | No, only ~$100 can be bought within 1% |
| WBTC/USDC | 100 bp | ~$0 | No |
| BNB, SUI, SOL, XRP, TIA | — | no USDC spot market | No |

**Only INJ can be carried spot-hedged on Injective.** The other assets
would need the long leg on another venue (cross-venue carry, EXP007), which
means two venues, two balances and transfers between them.

## Results: the frozen FC3 rule, nothing tuned
Rule: hold when the mean of the last 7 complete days of funding exceeds 5% a
year, decided daily. Costs: the INJ round trip the FC3 sampler measured
(entry 0.363%, exit 0.129% of notional), charged on every entry and exit.
Returns are % of hedged notional.

**INJ, year by year:**

| Year | Funding (always short) | Days held | FC3 rule return | Entries | Worst 30 days |
|---|---:|---:|---:|---:|---:|
| 2022 | 28.6% | 267 | **+30.5%** | 6 | −1.1% |
| 2023 | −2.1% | 112 | **+5.4%** | 6 | −1.2% |
| 2024 | 52.8% | 339 | **+48.9%** | 5 | −0.9% |
| 2025 | 25.8% | 284 | **+21.5%** | 8 | −1.1% |
| 2026 (to Nov) | 27.5% | 205 | **+18.5%** | 10 | −1.3% |

- **Positive every year,** including the 2022 crash and 2023, when funding
  overall was negative. In 2023 the 5% hurdle kept it out of the
  negative-funding stretches.
- **Overall:** 25.4% a year on notional over 5 years, held 67% of days.
- **Losing months:** 14 of 61, the worst 30 days −1.3%.

**All assets** (upper bounds for everything except INJ, since they can't be
hedged on Injective):

| | Funding/yr | FC3 rule/yr | Held | Losing months |
|---|---:|---:|---:|---:|
| **INJ** | 26.3% | **25.4%** | 67% | 14 / 61 |
| XRP | 22.2% | 22.6% | 67% | 4 / 41 |
| BTC | 12.7% | 8.6% | 63% | 16 / 63 |
| BNB | 6.3% | 7.5% | 42% | 23 / 61 |
| ETH | 10.8% | 7.1% | 50% | 24 / 61 |
| SUI | 1.3% | 5.0% | 38% | 13 / 35 |
| TIA | 4.4% | 4.5% | 29% | 12 / 36 |
| SOL | 5.4% | 4.1% | 34% | 11 / 55 |

INJ funding has been persistently the highest of these on Injective for 5
years. The only other strong one, XRP, has no spot market here.

## INJ price-spike risk for the short
The short is liquidated at 2× if INJ rises ~47% before the daily rebalance.
OKX INJ hourly candles since 2023-11-30 (1,075 days), measuring the highest
price in the 24 hours after each 01:30 UTC rebalance:
- **Largest 24h rise: +29.8%.**
- **Over +25%:** 4 days.
- **Past the rebalance trigger** (+12.5%, leverage 3×): 59 days.
- **Past liquidation:** none.

No liquidation in three years at FC3's settings, but INJ has done +30% in a
day, so the margin is about 1.6× the worst case seen. Candles before
2023-11 aren't collected, so the 2021–22 spikes aren't covered here.

## What this does not show
- **Legacy funding is a proxy.** USDT-perp funding before May 2026 came
  from a different market (different collateral, maybe different traders).
  Since the switch, the USDC perp has paid similar rates (27% this year).
- **Costs are today's,** measured at ~$300 per side. Historical spreads
  aren't known; in thin periods they were likely wider.
- **The basis** between spot and perp while held isn't modeled; EXP007 and
  the FC3 journal show it moving tens of basis points.
- **Rebalances** (59 days past the 3× trigger) cost a partial round trip
  each. Not included; at ~0.5% of the traded part each, roughly 1–2% a
  year.

## Measured INJ entry and exit cost vs the stage 3 gate
74 hourly FC3 book samples (2026-11-11 → 11-13), at ~$300 per side:
- **Round trip:** median **0.524%**, 90th percentile 0.68%, max 1.13%.
- **Split:** entry 0.363%, exit 0.129%.

The FC3 spec's stage 3 gate requires a median below 0.5% and no sample above
1.5%. **The median is currently just above it.** The gate is not changed by
this note. It is reviewed on 2026-11-25 with the full 14 days of samples.

## What it means in money
FC3's notional is 98% of equity ÷ 1.5, about 65% of capital, so a return on
notional becomes about two-thirds of that on capital:

| Funding level | On notional | On capital | Per day on $10k |
|---|---:|---:|---:|
| 5-year average (25%) | 25% | ~16% | ~$4.50 |
| A strong year, like 2024 (49%) | 49% | ~32% | ~$8.70 |
| A weak year, like 2023 (5%) | 5% | ~3.5% | ~$1 |

Before rebalances, basis and real-size costs.

## Conclusions
1. **Don't add assets to FC3.** Only INJ has a spot market deep enough to
   hedge on Injective. ETH, BTC and the rest would need a second venue.
2. **The history strongly supports FC3 on INJ.** The unchanged rule was
   profitable every year from 2022 to 2026, held through most of the
   high-funding periods, and stepped aside when funding turned negative.
   The main open risks are a spike past ~+47% in a day, and costs at real
   size.
3. **Cross-venue carry** (short the Injective perp, long the same asset
   elsewhere) is the only way to add XRP, BTC or ETH. It needs a second
   exchange account available where you live, and is a separate project
   (EXP007 estimated ~16% a year for an equal-weight basket, with
   thin-market caveats).
4. The FC3 gate and rules are unchanged. This note is evidence for the
   2026-11-25 review, not a change to it.
