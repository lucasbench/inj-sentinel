# EXP009 — A carry the user can legally run from the US

**Date:** 2026-11-18
**Status:** research, public data only. No account, no keys, no orders.

**Why:** the user is in the US. Hyperliquid's terms restrict US persons, and
Helix (Injective's main front end) restricts US persons from trading perps.
So FC3 stage 3 (a real INJ perp short on Injective) and a Hyperliquid
cross-venue carry are both off the table. This note looks at the two
CFTC-regulated US perp venues instead.

## Venues

| | Coinbase (CFM, US perp-style futures) | Kraken US perps (listed on Bitnomial) |
|---|---|---|
| Live since | 2025-07-21 | 2026-06-15 (Bitnomial funding data from 2026-05-17) |
| Assets | BTC, ETH, SOL, XRP, SUI, DOGE, and ~20 more | BTC, ETH, SOL, XRP, SUI, AVAX, and others |
| Funding | hourly rate, paid twice a day | per 8h interval, settled daily |
| Public funding **history** | **not published** (only the current rate) | **yes**, `bitnomial.com/exchange/api/v1/funding-rates/` |

## Coinbase US: current rates only (snapshot 2026-11-18)
Hourly rate × 8,760, from `api.coinbase.com/api/v3/brokerage/market/products`
(product venue FCM):
- **BTC:** about −2% a year.
- **ETH:** about −13% a year.
- **Most others:** about 0–20% a year, in either direction.

There's no history to test a rule on. These rates look like a free-floating
premium with **no fixed interest component**, so a carry here would be thin
and unstable. Not pursued for now.

## Kraken US / Bitnomial: the funding rate is nearly fixed
All Bitnomial perp funding prints from 2026-05-17 to 2026-11-18: 14,368
prints across 36 product IDs, with active products listed twice. Now
collected by `strategy_lab/collectors/bitnomial_funding.py` (see Update below).
- **Most products:** **every single print is exactly 0.0001 per 8h**, i.e.
  **~11% a year paid by longs to shorts**. The rate equals the exchange's
  fixed `interest_rate` component. The price premium almost never moves it.
- **A few products:** a handful of prints off that level. One spiked to
  0.93% per 8h; one dipped to −0.30%. Their averages are 10.3%–18.5% a year.
- **Product 1547:** an older product, 2025-04 → 2026-06. It averaged 10.9% a
  year, with 56 of 1,233 prints different from 0.0001.

**What it means:** a short perp on Kraken US hedged with spot bought on
Kraken would collect about 11% a year on notional, almost every day.
- **Unlike FC3,** there's nothing to time: FC3's "is funding high enough"
  rule would have stayed in the whole time.
- **The open question is costs and capital,** not the signal.

## Rough economics (before verifying fees)
- **Capital split:** buy $X of spot, and post margin for a $X short. At 2×
  that's $X/2.
  - Notional is then about two-thirds of capital, so 11% on notional is
    **~7% a year on capital**.
  - At 3×, about 75% of capital, so ~8%.
- **Fees:** Kraken's US futures fee pages disagree with each other. One says
  ~0.5 bp of notional per side; another says ~$0.15 per contract per side.
  Kraken Pro spot taker fees at small size are tens of basis points.
  - If the position is held for months, a ~0.5–1% round trip is paid once.
- **Compare with US cash yield:** ~7% a year beats that only modestly. This
  is a low-risk income idea, not a high-return one.

## Update 2026-11-18: collector and cost sampler built
**Product IDs are mapped,** via the products API at
`bitnomial.com/exchange/api/v1/prod/product/specs/`. The most-traded perps
(24h notional) are:
- **BTC** `PBTCURZ50`, about $8.2M a day.
- **ETH** `PETHULZ50`, about $1.5M.
- **SOL** `PSOLUIZ50`, about $1.9M.
- **XRP** `PXRPUSZ50`, about $0.3M.

**Funding per coin,** from `bitnomial_funding.py`, stored in
`market_history.db` as venue `BITNOMIAL`:

| Coin | Prints | Per year (all) | Prints at exactly 0.01%/8h | Negative prints |
|---|---:|---:|---:|---:|
| BTC | 1,709 (from 2025-04-28) | 11.2% | 97% | 23 |
| ETH | 555 | 11.0% | 100% | 0 |
| SOL | 555 | 10.9% | 99% | 2 |
| XRP | 555 | 11.0% | 100% | 0 |

**Costs.** First book samples from `us_carry_sampler.py`, with Kraken spot
and the Bitnomial perp read over the public websocket. Crossing both books
costs about **0.01–0.06% per side** for all four coins, at both $300 and
$5,000, so the books are deep and tight.
- **Fees are the real cost.** Assuming Kraken Pro's 0.40% spot taker fee and
  0.5 bp for the perp, a round trip is **~0.8%**.
- **Payback:** about four weeks of funding at 11% a year. Held for months,
  that's small.
- **These fees are assumptions until checked** against your actual Kraken
  fee tier. Maker orders would cost less.

## What this does not show
- **Short history:** 6 months for most coins, 19 months for BTC, all in one
  market regime. The fixed 0.01% could change if Bitnomial changes its
  formula.
- **Assumed fees:** not yet confirmed. Spot withdrawal and transfer costs
  aren't included.
- **Capital efficiency:** how much margin Kraken US actually requires for
  the short, which sets the return on capital.
- **Kraken's own terms and eligibility** for the user's state weren't checked.

## Next steps
1. Hourly sampling runs (task `Sentinel US Carry Sampler`, launcher
   `strategy_lab/carry/run_us_carry_sample_hidden.vbs`). Judge the costs
   after ~2 weeks with `us_carry_sampler.py --report`.
2. If it holds up: write a frozen spec for a new candidate (FC5) and paper
   trade it. No real money without the user's explicit approval.

Sources: Kraken US perpetual futures and US futures fee support pages;
Bitnomial REST docs (funding rates, products); press coverage of the Coinbase
(2025-07-21) and Kraken (2026-06-15) US perp launches.
