# FC3-CARRY — frozen spec (dry run, stage 1)

**Frozen:** 2026-11-10
**Code:** `strategy_lab/carry/fc3_carry.py`
**Evidence:** `strategy_lab/research/EXP007_funding_carry.md`

Stage 1 of the go-live plan. The bot reads public Injective mainnet data,
decides what it would hold, writes the exact orders it would place, and
tracks paper profit and loss. **It has no wallet, no keys and no code
path that signs or broadcasts a transaction.** A test enforces this.

Do not change these rules based on forward results. A change makes a new
candidate (FC4) with its own forward record.

## Trade
- **Long INJ on the INJ/USDC spot market, and short the same quantity of
  the INJ/USDC perpetual**, both on Injective, in one subaccount.
- Price moves cancel. The short collects funding when the rate is
  positive (longs pay shorts, verified on-chain).

## Rules
| Rule | Value |
|---|---|
| Signal | Mean daily INJ perp funding over the last 7 complete UTC days (≥23 hourly prints each), annualized |
| Hold when | signal > 5% a year |
| Decision time | Once a day, ~01:30 UTC (scheduled task at 20:30 US Eastern) |
| Paper capital | $500 |
| Hedged notional | 98% of equity ÷ 1.5 (spot leg + perp margin at 2×; 2% free cash buffer) |
| Perp leverage at entry or rebalance | 2× |
| Rebalance | When perp leverage leaves 1.25×–3.0×, trade both legs back to the target notional and reset margin to 2× |
| Entry gate | Skip entry (and any increase) if the cost of buying spot and selling perp at the live books exceeds 0.40% of notional. Exits and size reductions are never gated |
| Order limit | Planned orders carry a limit 1% past the top of book. If the book cannot fill the size inside that, no trade that day |
| Stale data | If the newest funding print is over 6 hours old, make no trades |
| Kill | If paper equity falls 10% below its peak, close everything and stop for good |

## Accounting (paper)
- **Fills:** volume-weighted price from walking the live order book (taker), plus the market's taker fee (currently 0.0001%).
- **Funding:** each hourly rate × short quantity × perp mid at the daily run. The mid at each hour isn't recorded, so this is an approximation.
- **Spot leg:** marked at the spot mid. **Perp leg:** marked at the perp mid.
- **Liquidation price:** taken from the market's maintenance margin ratio (2%).

## Data the bot records
- **Daily journal:** `strategy_lab/data/fc3_journal.jsonl`. It holds the decision, signal, books, planned orders, equity, leverage and liquidation price.
- **State:** `strategy_lab/data/fc3_state.json`.
- **Hourly book samples:** table `injective_carry_books` in `market_history.db`. It holds the spot–perp basis and the cost of entering and exiting at the paper size. This measures the basis risk that EXP007 did not model.

All of these are git-ignored runtime data.

## Gate to stage 2 (testnet) and stage 3 (small mainnet)
Review after **14 days** (2026-11-25). All of these must hold before stage 3:
1. Every daily run completed, and the journal has no unexplained gaps.
2. The book samples show a median round-trip cost (entry plus exit) below 0.5%, and no sample above 1.5%.
3. Paper equity has not fallen more than 2% below its peak.
4. Stage 2 testnet orders matched the planned orders in quantity, side and price limits.
5. You explicitly approve stage 3, including the live amount.

Positive returns over 14 days are **not** required. In a low-funding
period the correct behavior is to stay flat.
