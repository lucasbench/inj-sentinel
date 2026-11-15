"""FC3 profit-and-loss report: one command for both accounts.

    .venv/Scripts/python.exe strategy_lab/carry/fc3_report.py            # live prices
    .venv/Scripts/python.exe strategy_lab/carry/fc3_report.py --offline  # files only

Read-only. It reads the bot's state and journal files and public market and
balance data. It loads no keys and cannot place, sign or cancel anything.

1. Paper account (stage 1). The $500 the dry run trades on paper with real
   mainnet prices and funding. Profit is split into:
   - funding earned: the actual income of the carry;
   - trading costs and fees: paid on entry, rebalances and exit;
   - price gap: the spot and perp legs are marked at different prices, so
     equity moves when the gap between them changes. It is not income and
     mostly disappears when the position closes.
   With live prices it also shows what you would keep if both legs were
   closed right now at the live order books (exit cost included).
2. Order-book costs. The hourly samples of what it costs to enter and
   leave at the paper size, checked against the stage 3 cost condition.
3. Testnet wallet (stage 2). Test tokens only; prices there are not real,
   so it shows activity and balance changes, never profit.
"""
import argparse
import asyncio
import json
import sqlite3
import statistics
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import fc3_carry as fc  # noqa: E402
import fc3_testnet as ft  # noqa: E402

TESTNET_USDT = "peggy0x87aB3B4C8661e07D6372361211B96ed4Dc36B1B5"
TESTNET_START = {"INJ": Decimal("1"), "USDT": Decimal("10")}   # faucet, 2026-10-11


# ----------------------------------------------------------------- paper
def paper_breakdown(state, equity, capital=fc.PAPER_CAPITAL):
    fees = state.fees_paid
    income = state.funding_earned - state.trading_cost - fees
    return {
        "capital": capital,
        "funding": state.funding_earned,
        "trading_cost": -state.trading_cost,
        "fees": -fees,
        "income": income,
        "price_gap": equity - capital - income,
        "equity": equity,
    }


def close_now(state, spot, perp):
    """Equity at live mids, and what is left after closing both legs at the
    live books. None for the close if the books are too thin."""
    now = fc.equity(state, spot.mid, perp.mid)
    qty = min(state.spot_qty, state.perp_qty)
    if qty <= 0:
        return now, 0.0, now
    cost_frac = fc.exit_cost(spot, perp, qty)
    if cost_frac is None:
        return now, None, None
    cost = cost_frac * qty * spot.mid
    return now, cost, now - cost


def read_journal(path):
    path = Path(path)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def short_error(text, width=110):
    """The chain's reason from a gRPC error, on one line."""
    for marker in ("message index: 0: ", "details = "):
        if marker in text:
            text = text.split(marker, 1)[1]
    text = " ".join(text.replace('"', "").split()).split(" [/src")[0]
    return text[:width]


def money(x):
    return "n/a" if x is None else f"{'-' if x < 0 else '+'}${abs(x):,.2f}"


def paper_section(state_path, journal_path, live):
    state = fc.load_state(state_path)
    journal = read_journal(journal_path)
    print("=" * 64)
    print("1. PAPER ACCOUNT  (dry run, real mainnet prices, no real money)")
    print("=" * 64)
    if not journal:
        print("No daily runs yet.")
        return
    last = journal[-1]
    b = paper_breakdown(state, last["equity"])
    print(f"As of the last daily run, {last['time'][:16].replace('T', ' ')} UTC:")
    print(f"  Starting capital           ${b['capital']:,.2f}")
    print(f"  Funding earned             {money(b['funding'])}   <- the income")
    print(f"  Trading costs              {money(b['trading_cost'])}")
    print(f"  Exchange fees              {money(b['fees'])}")
    print(f"  = Net income so far        {money(b['income'])}")
    print(f"  Price gap (not locked in)  {money(b['price_gap'])}")
    print(f"  = Equity                   ${b['equity']:,.2f}  ({last['return_pct']:+.2f}%)")
    print()
    if state.perp_qty > 0:
        mid = (last["spot_bid"] + last["spot_ask"]) / 2
        print(f"  Holding: long {state.spot_qty:g} INJ spot, short {state.perp_qty:g} INJ perp"
              f"  (~${state.spot_qty * mid:,.0f} each side)")
        signal = last.get("signal_apr")
        if signal is None:   # a funding day was incomplete at the last run
            print("  Funding rate signal unavailable at the last run")
        else:
            print(f"  Funding rate signal {signal:.1%} a year, "
                  f"~${state.perp_qty * mid * signal / 365:,.2f} a day at this size")
        liquidation = last.get("liquidation_price")
        print(f"  Perp leverage {last['leverage']}x, liquidation if INJ reaches "
              + ("n/a" if liquidation is None else f"${liquidation:.2f}"))
    else:
        print("  Holding: nothing (flat)")
    if state.killed:
        print("  KILLED: equity fell 10% below its peak; the bot has stopped.")

    if live and state.perp_qty > 0:
        try:
            spot, perp, _ = asyncio.run(fc.fetch_books())
        except Exception as error:   # report still useful without live prices
            print(f"\n  Live prices unavailable: {type(error).__name__}: {error}")
        else:
            now, cost, kept = close_now(state, spot, perp)
            print(f"\nRight now (INJ ${spot.mid:.3f}, live books):")
            print(f"  Equity at live prices      ${now:,.2f}")
            print(f"  Closing both legs costs(-)/earns(+)  {money(None if cost is None else -cost)}")
            print(f"  If closed now you'd have   "
                  f"{'n/a (books too thin)' if kept is None else f'${kept:,.2f}'}"
                  f"{'' if kept is None else f'  ({money(kept - fc.PAPER_CAPITAL)} vs start)'}")
            print("  (Funding since the last run is credited at the next daily run.)")

    print("\nDaily runs:")
    print(f"  {'date (UTC)':<17} {'action':<8} {'funding':>9} {'equity':>10} {'return':>8}")
    for r in journal:
        print(f"  {r['time'][:16].replace('T', ' '):<17} {r['action'][:8]:<8} "
              f"{money(r.get('funding_credited', 0)):>9} {r['equity']:>10,.2f} "
              f"{r['return_pct']:>+7.2f}%")


# ----------------------------------------------------------- book costs
STAGE3_MEDIAN_ROUND_TRIP = 0.005    # FC3_FROZEN_SPEC.md, gate to stage 3, item 2
STAGE3_WORST_ROUND_TRIP = 0.015


def book_costs(db_path=fc.DB_PATH, since=fc.FORWARD_START):
    """Summary of the hourly order-book samples since the forward start:
    the cost of entering and leaving at the paper size, and the gap between
    the perp and spot prices. None if there are no samples."""
    db_path = Path(db_path)
    if not db_path.exists():
        return None
    since_ms = int(datetime.strptime(since, "%Y-%m-%d")
                   .replace(tzinfo=timezone.utc).timestamp() * 1000)
    conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    try:
        rows = conn.execute(
            "SELECT observed_at, basis, entry_cost, exit_cost FROM injective_carry_books "
            "WHERE observed_at >= ? ORDER BY observed_at", (since_ms,)).fetchall()
    except sqlite3.OperationalError:     # table not created yet
        return None
    finally:
        conn.close()
    if not rows:
        return None

    def spread(values):
        return {"median": statistics.median(values), "worst": max(values)}

    priced = [(e, x) for _, _, e, x in rows if e is not None and x is not None]
    basis = [b for _, b, _, _ in rows if b is not None]
    out = {
        "samples": len(rows),
        "first": rows[0][0], "last": rows[-1][0],
        # A sample with no cost means the book could not fill the paper size.
        "too_thin": len(rows) - len(priced),
        "basis": {"low": min(basis), "median": statistics.median(basis),
                  "high": max(basis)} if basis else None,
    }
    if priced:
        entry = [e for e, _ in priced]
        round_trip = [e + x for e, x in priced]
        out.update({
            "entry": spread(entry),
            "exit": spread([x for _, x in priced]),
            "round_trip": spread(round_trip),
            "entry_allowed_share": sum(e <= fc.MAX_ENTRY_COST for e in entry) / len(entry),
            "stage3_cost_ok": (out["too_thin"] == 0
                               and statistics.median(round_trip) < STAGE3_MEDIAN_ROUND_TRIP
                               and max(round_trip) <= STAGE3_WORST_ROUND_TRIP),
        })
    return out


def books_section(db_path=fc.DB_PATH):
    print()
    print("=" * 64)
    print("2. ORDER-BOOK COSTS  (hourly samples at the paper size)")
    print("=" * 64)
    s = book_costs(db_path)
    if s is None:
        print("  No book samples yet.")
        return

    def day(ms):
        return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M")

    print(f"  {s['samples']} samples, {day(s['first'])} to {day(s['last'])} UTC")
    if s["too_thin"]:
        print(f"  {s['too_thin']} samples where the book could not fill the size")
    if "entry" not in s:
        print("  No sample has a usable cost yet.")
        return
    print(f"  {'':<26} {'median':>8} {'worst':>8}")
    for label, key in (("Enter (buy spot, sell perp)", "entry"),
                       ("Leave (sell spot, buy perp)", "exit"),
                       ("Round trip", "round_trip")):
        print(f"  {label:<26} {s[key]['median']:>8.2%} {s[key]['worst']:>8.2%}")
    print(f"  Entry was under the {fc.MAX_ENTRY_COST:.2%} limit in "
          f"{s['entry_allowed_share']:.0%} of samples")
    if s["basis"]:
        b = s["basis"]
        print(f"  Perp price vs spot: lowest {b['low']:+.2%}, median {b['median']:+.2%}, "
              f"highest {b['high']:+.2%}")
    verdict = "MET so far" if s["stage3_cost_ok"] else "NOT MET so far"
    print(f"  Stage 3 cost condition (median round trip under "
          f"{STAGE3_MEDIAN_ROUND_TRIP:.1%}, none above {STAGE3_WORST_ROUND_TRIP:.1%}): {verdict}")


def variant_section(journal_path=None):
    """FC4 next to FC3, once FC4 has run."""
    import fc4_carry as f4
    journal = read_journal(journal_path or f4.JOURNAL_PATH)
    if not journal:
        return
    print()
    print("  FC4 variant (rebalances never skipped for cost), same start as FC3:")
    print(f"  {'date (UTC)':<17} {'action':<44} {'equity':>9} {'lev':>6}")
    for r in journal[-5:]:
        print(f"  {r['time'][:16].replace('T', ' '):<17} {r['action'][:44]:<44} "
              f"{r['equity']:>9,.2f} {r['leverage']:>6}")


# --------------------------------------------------------------- testnet
def testnet_summary(journal, ledger, balances, start=TESTNET_START):
    """Balance changes and activity counts from the testnet journal."""
    spot_trades, probes_ok, problems = 0, 0, []
    for r in journal:
        if not r.get("broadcast"):
            continue
        for leg in r["legs"]:
            if leg.get("error"):
                problems.append(f"{r['time'][:10]} {leg['leg']}: {short_error(leg['error'])}")
            elif leg["leg"] == "spot" and leg.get("tx_hash"):
                spot_trades += 1
            elif leg["leg"] == "perp probe" and leg.get("resting_on_book") \
                    and leg.get("still_open_after_cancel") is False:
                probes_ok += 1
    held = Decimal(str(ledger.spot_qty))
    gas = None
    if balances.get("INJ") is not None:
        gas = start["INJ"] + held - balances["INJ"]
    return {"runs": sum(1 for r in journal if r.get("broadcast")),
            "spot_trades": spot_trades, "probes_ok": probes_ok, "problems": problems,
            "held": held, "gas_inj": gas}


async def testnet_balances(address=ft.EXPECTED_WALLET):
    """Public bank balances of the testnet wallet (no keys involved)."""
    from pyinjective.async_client_v2 import AsyncClient
    from pyinjective.core.network import Network

    client = AsyncClient(Network.testnet())
    raw = (await client.fetch_bank_balances(address=address))["balances"]
    amounts = {x["denom"]: Decimal(x["amount"]) for x in raw}
    return {"INJ": amounts.get("inj", Decimal(0)) / Decimal(10) ** 18,
            "USDT": amounts.get(TESTNET_USDT, Decimal(0)) / Decimal(10) ** 6}


def testnet_section(live):
    print()
    print("=" * 64)
    print("3. TESTNET WALLET  (test tokens, fake prices: activity only, not profit)")
    print("=" * 64)
    balances = {"INJ": None, "USDT": None}
    if live:
        try:
            balances = asyncio.run(testnet_balances())
        except Exception as error:
            print(f"  Balances unavailable: {type(error).__name__}: {error}")
    s = testnet_summary(read_journal(ft.JOURNAL_PATH), ft.load_ledger(), balances)
    print(f"  Wallet  {ft.EXPECTED_WALLET}")
    print(f"  {'':<6} {'start':>8} {'now':>10} {'change':>10}")
    for coin in ("INJ", "USDT"):
        now = balances[coin]
        if now is None:
            print(f"  {coin:<6} {TESTNET_START[coin]:>8} {'?':>10}")
        else:
            print(f"  {coin:<6} {TESTNET_START[coin]:>8} {now:>10.4f} "
                  f"{now - TESTNET_START[coin]:>+10.4f}")
    print(f"  INJ held by the bot: {s['held'].normalize():f}"
          + ("" if s["gas_inj"] is None else f"   gas paid so far: {s['gas_inj']:.5f} INJ"))
    print(f"  Nightly runs {s['runs']}, spot trades {s['spot_trades']}, "
          f"perp checks passed {s['probes_ok']}")
    if s["problems"]:
        print("  Problems logged (see FC3_FROZEN_SPEC.md for explanations):")
        for p in s["problems"]:
            print(f"    - {p}")
    print(f"  Explorer: https://testnet.injscan.com/account/{ft.EXPECTED_WALLET}/transactions/")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--offline", action="store_true",
                        help="skip live prices and balances; use saved files only")
    args = parser.parse_args()
    paper_section(fc.STATE_PATH, fc.JOURNAL_PATH, live=not args.offline)
    variant_section()
    books_section()
    testnet_section(live=not args.offline)


if __name__ == "__main__":
    main()
