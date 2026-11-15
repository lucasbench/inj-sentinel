# FC4-CARRY — frozen spec (dry run)

**Frozen:** 2026-11-15
**Code:** `strategy_lab/carry/fc4_carry.py`
**Parent:** FC3 (`FC3_FROZEN_SPEC.md`). FC3 is unchanged and keeps its own record.

FC4 is FC3 with one rule changed. It exists because FC3's rules say a change
is a new candidate. Dry run only: no wallet, no keys, nothing signed.

## The one difference
| | FC3 | FC4 |
|---|---|---|
| Rebalance of a held position when adding costs more than 0.40% | Skipped | **Traded** |

Everything else is FC3's code and constants, including:
- a new entry from flat is still skipped above the 0.40% cost limit;
- every order must still fill within 1% of the top of the book;
- signal, hurdle, sizing, leverage band, kill rule and accounting.

## Why
On 2026-11-15 INJ had fallen about 18% since entry. The short's gain pushed
FC3's leverage to 1.17x, below its 1.25x-3.0x band. Adding to both legs would
have cost 0.55% (spreads 0.29%, perp 0.24% below spot), so FC3 skipped it and
stayed under-sized. FC4 pays the cost and returns to 2x.

## What to expect
- FC4 pays more in trading costs than FC3. It earns more funding only while
  it holds the larger position.
- Being under-leveraged is safe, so the skip costs FC3 income, not safety.
  Whether trading through the cost is worth it is the question FC4 answers.

## Record
- Starts as a copy of FC3's state at FC4's first run, so both begin from the
  same position.
- **Forward start:** 2026-11-16. State `strategy_lab/data/fc4_state.json`,
  journal `strategy_lab/data/fc4_journal.jsonl` (git-ignored).
- Runs nightly just before FC3. `fc3_report.py` shows the last FC4 runs.
- Do not change FC4 on forward results. Compare it with FC3 at FC3's review
  dates. FC4 has no testnet mirror and no stage 3 plan of its own.
