# EXP007 — Funding carry on Injective

**Date:** 2026-11-10
**Scripts:**
- `strategy_lab/collectors/injective_funding.py` (new collector)
- `strategy_lab/research/carry_cross_venue.py`

**Data:** Injective hourly funding for 12 perps (USDC markets,
2026-05-10 → 2026-11-09, ~4,300 hours each) and Hyperliquid hourly funding,
both in `market_history.db`. Injective's funding history is available
from its public indexer; this is the first time the project has collected
it.

## Facts checked on-chain (2026-11-10)
- **Who pays:** a positive rate means longs pay shorts. Confirmed from
  individual funding payments in the BTC/USDC perp, where longs show
  negative amounts and shorts positive ones.
- **Fees:** perp and INJ/USDC, WBTC/USDC, WETH/USDC spot fee rates are
  0.0001%.
- **Spot spreads:**
  - INJ/USDC ~1 bp (deep)
  - WETH/USDC ~5 bp
  - WBTC/USDC ~100 bp (too wide to use)
- **Open interest per perp (one side):**

| Market | Open interest |
|---|---:|
| INJ | ~$195k |
| ETH | ~$119k |
| BNB | ~$49k |
| SUI | ~$29k |
| BTC | ~$25k |
| AVAX, SEI | $5–7k |
| TIA, SOL, DOGE, XRP, LINK | $1–3k |

## Funding levels (annualized, 6 months)

| | Injective | Hyperliquid |
|---|---:|---:|
| INJ | 43% | 2% |
| XRP | 49% | 6% |
| TIA | 32% | 4% |
| ETH | 17% | 8% |
| BTC | 14% | 8% |

Injective and Hyperliquid funding are almost uncorrelated hour to hour,
but each is persistent day to day (lag-1 autocorrelation 0.56–0.87).

## Rules (fixed before results were seen)
- **Signal:** trailing 7-day mean funding, decided daily.
- **Hold when:** the annualized level exceeds 5%.
- **Costs:** measured half-spreads on every leg, with Hyperliquid at a
  0.045% taker fee plus 1 bp.
- **Cross-venue:** short the venue with higher funding, long the other.
- **Spot-perp on Injective:** long spot plus short perp, long-carry only
  (spot cannot be shorted).

## Results (net of trading costs, % of hedged notional per year)

**Injective spot-perp, single venue:**

| | APR | Days held | Worst day | Sharpe |
|---|---:|---:|---:|---:|
| INJ | 38.4% | 129/172 | −25 bp | 13.1 |
| ETH | 15.7% | 131/177 | −47 bp | 9.6 |

Monthly INJ carry: May −0.3%, Jun −0.2%, Jul +0.3%, Aug +3.6%, Sep +8.7%,
Oct +5.0%, Nov (9 days) +1.1%.

**Cross-venue (Injective vs Hyperliquid):** equal-weight 12-coin
portfolio 15.7% APR. Per coin it ranged from −10% (SOL) to +45% (SUI).
Most of the coins that earned the most have only a few thousand dollars
of open interest.

## Why the Sharpe ratios are not real
These Sharpe ratios count funding only. Not modeled:
- the basis between spot and perp (or between venues) while held, and at
  exit
- margin needed for the short perp, and liquidation risk if price spikes
- funding regimes changing (INJ earned almost nothing May–July)
- our own effect on thin markets

Realistic risk is much higher than these numbers suggest. The return
level, though, is plausible: it is simply what Injective longs have
been paying.

## Conclusions
- **This is the first real, structural source of return the project has
  found.** Injective longs pay persistently more funding than on other
  venues, and a hedged short collects it with costs of ~10–25 bp per
  round trip.
- **The cleanest form is INJ spot-perp carry on Injective:** one venue,
  one wallet, a 1 bp spot spread and the deepest perp. Over 6 months it
  earned ~38% a year on notional while held. All of it came from Aug–Nov;
  May–July was flat.
- **Capacity is small.** Injective's perp open interest is tens to
  hundreds of thousands of dollars. That suits a $500–$20k account, not
  more, and only on INJ, ETH and perhaps BNB/SUI/BTC.
- **Six months is one sample of one regime.** It must be tracked forward
  before any money is used.

## Next steps
1. Freeze an INJ (+ETH) spot-perp carry forward candidate with these rules.
   Track it daily from collected funding plus spot/perp basis from the
   scanner's book snapshots.
2. Measure the spot-perp basis and its exit cost from recorded INJ/USDC
   spot and perp books.
3. Work out margin: at 2× on the perp short, a +50% INJ spike needs a
   top-up from the spot leg. Define the rebalancing rule before going live.
4. Any live use requires explicit approval and the existing safety
   limits. No ML or research change enables trading.
