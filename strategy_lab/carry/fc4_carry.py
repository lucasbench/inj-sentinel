"""
FC4-CARRY dry-run bot: FC3 with one rule changed. A rebalance of a position
that is already held is never skipped for cost.

FC3 skips any increase, including a rebalance, when buying spot and selling
the perp would cost more than 0.40% of the notional. On 2026-11-15 that left
the FC3 position at 1.17x leverage, outside its 1.25x-3.0x band. FC4 trades
the rebalance anyway. Everything else is FC3's code and FC3's constants:

  - a NEW entry from flat is still skipped above the 0.40% cost limit;
  - every order still needs the book to fill it within 1% of the top;
  - the funding signal, hurdle, sizing, kill rule and accounting are FC3's.

FC3's spec says a rule change is a new candidate with its own record, so
FC4 keeps its own state and journal and FC3 is not touched. On its first
run FC4 copies FC3's state at that moment, so the two start from the same
position and differ only by this rule from then on.

DRY RUN ONLY, like FC3: public mainnet data in, paper accounting out. No
wallet, no keys, nothing signed or broadcast.

    .venv\\Scripts\\python.exe strategy_lab\\carry\\fc4_carry.py           # daily step
    .venv\\Scripts\\python.exe strategy_lab\\carry\\fc4_carry.py --status
"""

import argparse
import asyncio
import json
import math
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import fc3_carry as fc  # noqa: E402

STATE_PATH = fc.DATA / "fc4_state.json"
JOURNAL_PATH = fc.DATA / "fc4_journal.jsonl"
FORWARD_START = "2026-11-16"


def step(state, rows, spot, perp, maintenance_ratio, now):
    """One daily decision with FC3's logic. While a position is held, the
    entry-cost limit is lifted for that call only."""
    frozen_limit = fc.MAX_ENTRY_COST
    if state.perp_qty > 0:
        fc.MAX_ENTRY_COST = math.inf
    try:
        record = fc.step(state, rows, spot, perp, maintenance_ratio, now)
    finally:
        fc.MAX_ENTRY_COST = frozen_limit
    record["candidate"] = "FC4"
    return record


def load_state(path=STATE_PATH, fork_from=fc.STATE_PATH):
    """FC4's state. On the first run it starts as a copy of FC3's."""
    path = Path(path)
    if not path.exists() and Path(fork_from).exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(fork_from, path)
    return fc.load_state(path)


def status(state_path, journal_path):
    print(f"FC4-CARRY dry run (forward start {FORWARD_START}): "
          "FC3 with rebalances never skipped for cost")
    if not Path(state_path).exists():
        print("No runs yet.")
        return
    fc.status(state_path, journal_path)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--state", default=str(STATE_PATH))
    parser.add_argument("--journal", default=str(JOURNAL_PATH))
    parser.add_argument("--db", default=str(fc.DB_PATH))
    args = parser.parse_args()
    assert fc.DRY_RUN, "FC4 is dry-run only"

    if args.status:
        status(args.state, args.journal)
        return
    now = datetime.now(timezone.utc)
    spot, perp, maintenance = asyncio.run(fc.fetch_books())
    state = load_state(args.state)
    record = step(state, fc.load_funding(args.db), spot, perp, maintenance, now)
    fc.save_state(state, args.state)
    with open(args.journal, "a") as fh:
        fh.write(json.dumps(record) + "\n")
    print(f"{record['time']} FC4 {record['action']} | signal "
          f"{record['signal_apr']} | equity {record['equity']:.2f} "
          f"({record['return_pct']:+.2f}%) | lev {record['leverage']}")
    for o in record["orders"]:
        print(f"  WOULD {o['side'].upper()} {o['quantity']} {o['market']} "
              f"~{o['expected_price']} (limit {o['limit_price']})")


if __name__ == "__main__":
    main()
