"""
FC3-CARRY dry-run bot: INJ spot-perp funding carry on Injective.

Stage 1 of the go-live plan. DRY RUN ONLY: reads public mainnet data,
decides what it would hold, writes the exact orders it would place, and
tracks paper P&L. It has no wallet, no keys and no code path that signs
or broadcasts a transaction (enforced by tests/test_fc3_carry.py).

Frozen spec: strategy_lab/carry/FC3_FROZEN_SPEC.md. Do not change the
constants below based on forward results; a change is a new candidate.

Reads funding from strategy_lab/data/market_history.db (collected by
collectors/injective_funding.py) and live books from the public indexer.
Never touches sentinel_history.db.

    .venv\\Scripts\\python.exe strategy_lab\\carry\\fc3_carry.py           # daily step
    .venv\\Scripts\\python.exe strategy_lab\\carry\\fc3_carry.py --sample  # books only
    .venv\\Scripts\\python.exe strategy_lab\\carry\\fc3_carry.py --status
"""

import argparse
import asyncio
import json
import math
import sqlite3
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "strategy_lab" / "data"
DB_PATH = DATA / "market_history.db"
STATE_PATH = DATA / "fc3_state.json"
JOURNAL_PATH = DATA / "fc3_journal.jsonl"

DRY_RUN = True   # stage 1: there is no execution path at all

# ---- Frozen spec (2026-11-10) ----
SYMBOL = "INJ"
SPOT_TICKER = "INJ/USDC"
PERP_TICKER = "INJ/USDC PERP"
INJ_DECIMALS = 18
USDC_DECIMALS = 6
PAPER_CAPITAL = 500.0
LOOKBACK_DAYS = 7
MIN_HOURS_PER_DAY = 23
HURDLE_APR = 0.05
TARGET_LEVERAGE = 2.0
NOTIONAL_FRACTION = 0.98          # keep 2% of equity as free cash
REBALANCE_LEVERAGE_HIGH = 3.0
REBALANCE_LEVERAGE_LOW = 1.25
MAX_ENTRY_COST = 0.004            # of notional, spot buy + perp sell vs mid
MAX_SLIPPAGE = 0.01               # order limit past top of book
MAX_FUNDING_AGE_HOURS = 6
KILL_DRAWDOWN = -0.10
QTY_STEP = 0.01                   # coarser of spot (0.001) and perp (0.01) ticks
FORWARD_START = "2026-11-11"
REVIEW_DATE = "2026-11-25"

BOOK_SCHEMA = """
CREATE TABLE IF NOT EXISTS injective_carry_books (
    observed_at INTEGER PRIMARY KEY,
    spot_bid REAL, spot_ask REAL, perp_bid REAL, perp_ask REAL,
    basis REAL, entry_cost REAL, exit_cost REAL, sample_qty REAL
);
"""


# ------------------------------------------------------------------ books
@dataclass
class Book:
    bids: list   # [(price, qty)] best first
    asks: list
    taker_fee: float = 0.0

    @property
    def bid(self):
        return self.bids[0][0]

    @property
    def ask(self):
        return self.asks[0][0]

    @property
    def mid(self):
        return (self.bid + self.ask) / 2


def vwap(levels, qty):
    """Average fill price for qty walking levels; None if depth is short."""
    if qty <= 0:
        return None
    left, cost = qty, 0.0
    for price, size in levels:
        take = min(left, size)
        cost += take * price
        left -= take
        if left <= 1e-12:
            return cost / qty
    return None


def round_qty(qty):
    return math.floor(qty / QTY_STEP + 1e-9) * QTY_STEP


def entry_cost(spot, perp, qty):
    """Cost of buying qty spot and selling qty perp, as a fraction of notional."""
    buy, sell = vwap(spot.asks, qty), vwap(perp.bids, qty)
    if buy is None or sell is None:
        return None
    return (buy - sell) / spot.mid + spot.taker_fee + perp.taker_fee


def exit_cost(spot, perp, qty):
    sell, buy = vwap(spot.bids, qty), vwap(perp.asks, qty)
    if sell is None or buy is None:
        return None
    return (buy - sell) / spot.mid + spot.taker_fee + perp.taker_fee


# ---------------------------------------------------------------- signal
def daily_funding(rows):
    """{utc_date: summed rate} for complete days from (ms, rate) rows."""
    sums, counts = {}, {}
    for ms, rate in rows:
        day = datetime.fromtimestamp(ms / 1000, timezone.utc).date()
        sums[day] = sums.get(day, 0.0) + rate
        counts[day] = counts.get(day, 0) + 1
    return {d: s for d, s in sums.items() if counts[d] >= MIN_HOURS_PER_DAY}


def carry_signal(rows, now):
    """Annualized mean of the last LOOKBACK_DAYS complete days before today.
    None unless all of those days are present."""
    days = daily_funding(rows)
    today = now.date()
    wanted = [today.fromordinal(today.toordinal() - k)
              for k in range(LOOKBACK_DAYS, 0, -1)]
    if any(d not in days for d in wanted):
        return None
    return sum(days[d] for d in wanted) / LOOKBACK_DAYS * 365


# ----------------------------------------------------------------- state
@dataclass
class State:
    cash: float = PAPER_CAPITAL     # all USDC in the subaccount, margin included
    spot_qty: float = 0.0
    perp_qty: float = 0.0           # size of the short
    perp_entry: float = 0.0
    margin: float = 0.0             # USDC posted as perp position margin
    last_funding_ms: int = 0
    funding_earned: float = 0.0
    fees_paid: float = 0.0
    trading_cost: float = 0.0       # spread/slippage vs mid, for reporting
    peak_equity: float = PAPER_CAPITAL
    killed: bool = False
    runs: int = 0


def unrealized(state, perp_mid):
    return state.perp_qty * (state.perp_entry - perp_mid)


def equity(state, spot_mid, perp_mid):
    return state.cash + state.spot_qty * spot_mid + unrealized(state, perp_mid)


def leverage(state, perp_mid):
    if state.perp_qty <= 0:
        return 0.0
    position_equity = state.margin + unrealized(state, perp_mid)
    if position_equity <= 0:
        return math.inf
    return state.perp_qty * perp_mid / position_equity


def liquidation_price(state, maintenance_ratio):
    """Perp price at which the short's equity hits maintenance margin."""
    if state.perp_qty <= 0:
        return None
    q = state.perp_qty
    return (state.margin + q * state.perp_entry) / (q * (1 + maintenance_ratio))


def accrue_funding(state, rows, perp_mid):
    """Credit hourly funding newer than the last credited print.
    Positive rate: longs pay shorts, so the short receives it."""
    earned = 0.0
    newest = state.last_funding_ms
    for ms, rate in rows:
        if ms > state.last_funding_ms:
            earned += state.perp_qty * perp_mid * rate
            newest = max(newest, ms)
    state.cash += earned
    state.margin += earned
    state.funding_earned += earned
    state.last_funding_ms = newest
    return earned


# ---------------------------------------------------------------- orders
def plan_orders(state, target_qty, spot, perp):
    """Orders moving both legs to target_qty. None if a book can't fill the
    size within MAX_SLIPPAGE of its top."""
    dq = round(target_qty - state.spot_qty, 8)
    if abs(dq) < QTY_STEP / 2:
        return []
    qty = abs(dq)
    legs = (("spot", "buy", spot, spot.asks), ("perp", "sell", perp, perp.bids)) if dq > 0 \
        else (("spot", "sell", spot, spot.bids), ("perp", "buy", perp, perp.asks))
    orders = []
    for market, side, book, levels in legs:
        top = levels[0][0]
        limit = top * (1 + MAX_SLIPPAGE) if side == "buy" else top * (1 - MAX_SLIPPAGE)
        price = vwap(levels, qty)
        if price is None or (price > limit if side == "buy" else price < limit):
            return None
        orders.append({
            "market": SPOT_TICKER if market == "spot" else PERP_TICKER,
            "leg": market, "side": side, "type": "market (taker)",
            "quantity": round(qty, 8), "expected_price": round(price, 6),
            "limit_price": round(limit, 3),
            "fee": qty * price * book.taker_fee,
        })
    return orders


def apply_orders(state, orders, spot, perp):
    if not orders:
        return
    for o in orders:
        q, px, fee = o["quantity"], o["expected_price"], o["fee"]
        mid = spot.mid if o["leg"] == "spot" else perp.mid
        state.cash -= fee
        state.fees_paid += fee
        state.trading_cost += abs(px - mid) * q
        if o["leg"] == "spot":
            sign = 1 if o["side"] == "buy" else -1
            state.cash -= sign * q * px
            state.spot_qty = round(state.spot_qty + sign * q, 8)
        elif o["side"] == "sell":          # grow the short
            total = state.perp_qty + q
            state.perp_entry = (state.perp_qty * state.perp_entry + q * px) / total
            state.perp_qty = round(total, 8)
        else:                              # reduce the short, realize P&L
            state.cash += q * (state.perp_entry - px)
            state.perp_qty = round(state.perp_qty - q, 8)
            if state.perp_qty <= 0:
                state.perp_qty, state.perp_entry = 0.0, 0.0
    # Reset posted margin so the short sits at TARGET_LEVERAGE.
    if state.perp_qty > 0:
        state.margin = (state.perp_qty * perp.mid / TARGET_LEVERAGE
                        - unrealized(state, perp.mid))
    else:
        state.margin = 0.0


def target_quantity(eq, spot_mid):
    notional = eq * NOTIONAL_FRACTION / (1 + 1 / TARGET_LEVERAGE)
    return round_qty(notional / spot_mid)


# ------------------------------------------------------------------ step
def step(state, rows, spot, perp, maintenance_ratio, now):
    """One daily decision. Mutates state; returns a journal record."""
    record = {"time": now.isoformat(timespec="seconds"), "dry_run": DRY_RUN}
    funding = accrue_funding(state, rows, perp.mid)
    eq = equity(state, spot.mid, perp.mid)
    state.peak_equity = max(state.peak_equity, eq)
    drawdown = eq / state.peak_equity - 1
    signal = carry_signal(rows, now)
    newest_ms = max((ms for ms, _ in rows), default=0)
    age_hours = (now.timestamp() * 1000 - newest_ms) / 3.6e6
    lev = leverage(state, perp.mid)
    held = state.perp_qty > 0

    target, action = state.spot_qty, "hold" if held else "flat"
    if drawdown <= KILL_DRAWDOWN and not state.killed:
        state.killed = True
        target, action = 0.0, "KILL: drawdown limit, close all"
    elif state.killed:
        target, action = 0.0, "killed"
    elif age_hours > MAX_FUNDING_AGE_HOURS:
        action = f"no trade: funding data {age_hours:.1f}h old"
    elif signal is None:
        target, action = (0.0, "exit: signal unavailable") if held \
            else (0.0, "flat: signal unavailable")
    elif signal <= HURDLE_APR:
        target, action = 0.0, "exit: funding below hurdle" if held else "flat: funding below hurdle"
    elif not held:
        target, action = target_quantity(eq, spot.mid), "enter"
    elif not REBALANCE_LEVERAGE_LOW <= lev <= REBALANCE_LEVERAGE_HIGH:
        target, action = target_quantity(eq, spot.mid), f"rebalance: leverage {lev:.2f}x"

    if target > state.spot_qty + QTY_STEP / 2:
        cost = entry_cost(spot, perp, target - state.spot_qty)
        record["entry_cost"] = cost
        if cost is None or cost > MAX_ENTRY_COST:
            target = state.spot_qty
            action += " -> skipped: entry cost too high or book too thin"

    orders = plan_orders(state, target, spot, perp)
    if orders is None:
        action += " -> skipped: book cannot fill within slippage limit"
        orders = []
    apply_orders(state, orders, spot, perp)
    state.runs += 1

    eq_after = equity(state, spot.mid, perp.mid)
    state.peak_equity = max(state.peak_equity, eq_after)
    record.update({
        "action": action,
        "signal_apr": None if signal is None else round(signal, 4),
        "funding_age_hours": round(age_hours, 2),
        "funding_credited": round(funding, 6),
        "spot_bid": spot.bid, "spot_ask": spot.ask,
        "perp_bid": perp.bid, "perp_ask": perp.ask,
        "basis": round(perp.mid / spot.mid - 1, 6),
        "orders": orders,
        "equity": round(eq_after, 4),
        "return_pct": round((eq_after / PAPER_CAPITAL - 1) * 100, 3),
        "drawdown_pct": round((eq_after / state.peak_equity - 1) * 100, 3),
        "spot_qty": state.spot_qty, "perp_short_qty": state.perp_qty,
        "leverage": round(leverage(state, perp.mid), 3),
        "liquidation_price": liquidation_price(state, maintenance_ratio),
    })
    return record


# --------------------------------------------------------------- storage
def load_state(path=STATE_PATH):
    if Path(path).exists():
        return State(**json.loads(Path(path).read_text()))
    return State()


def save_state(state, path=STATE_PATH):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(path).with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(state), indent=2))
    tmp.replace(path)


def load_funding(db_path=DB_PATH):
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        return conn.execute(
            "SELECT funding_time, rate FROM funding "
            "WHERE venue='INJECTIVE' AND symbol=? ORDER BY funding_time",
            (SYMBOL,)).fetchall()
    finally:
        conn.close()


def store_book_sample(spot, perp, now, db_path=DB_PATH):
    qty = target_quantity(PAPER_CAPITAL, spot.mid)
    conn = sqlite3.connect(db_path, timeout=30)
    try:
        conn.executescript(BOOK_SCHEMA)
        conn.execute(
            "INSERT OR REPLACE INTO injective_carry_books VALUES (?,?,?,?,?,?,?,?,?)",
            (int(now.timestamp() * 1000), spot.bid, spot.ask, perp.bid, perp.ask,
             perp.mid / spot.mid - 1, entry_cost(spot, perp, qty),
             exit_cost(spot, perp, qty), qty))
        conn.commit()
    finally:
        conn.close()


# ------------------------------------------------------------- live data
async def fetch_books(depth=30):
    """Public indexer order books for INJ/USDC spot and perp."""
    from pyinjective.async_client_v2 import AsyncClient
    from pyinjective.core.network import Network
    from pyinjective.indexer_client import IndexerClient

    network = Network.mainnet()
    client = AsyncClient(network)
    spot_m = next(m for m in (await client.all_spot_markets()).values()
                  if m.ticker == SPOT_TICKER)
    perp_m = next(m for m in (await client.all_derivative_markets()).values()
                  if m.ticker == PERP_TICKER)
    indexer = IndexerClient(network)
    raw_s = (await indexer.fetch_spot_orderbook_v2(market_id=spot_m.id, depth=depth))["orderbook"]
    raw_p = (await indexer.fetch_derivative_orderbook_v2(market_id=perp_m.id, depth=depth))["orderbook"]

    # Indexer chain formats, with fixed decimals (INJ 18, USDC 6) so the
    # bot does not depend on the token list download.
    spot_price = Decimal(10) ** (INJ_DECIMALS - USDC_DECIMALS)
    spot_qty = Decimal(10) ** -INJ_DECIMALS
    perp_price = Decimal(10) ** -USDC_DECIMALS

    def levels(rows, price_scale, qty_scale):
        return [(float(Decimal(r["price"]) * price_scale),
                 float(Decimal(r["quantity"]) * qty_scale)) for r in rows]

    spot = Book(levels(raw_s["buys"], spot_price, spot_qty),
                levels(raw_s["sells"], spot_price, spot_qty),
                float(spot_m.taker_fee_rate))
    perp = Book(levels(raw_p["buys"], perp_price, 1),
                levels(raw_p["sells"], perp_price, 1),
                float(perp_m.taker_fee_rate))
    for book in (spot, perp):
        book.bids.sort(key=lambda x: -x[0])
        book.asks.sort(key=lambda x: x[0])
        if not book.bids or not book.asks or book.bid >= book.ask:
            raise RuntimeError("empty or crossed order book")
    if abs(perp.mid / spot.mid - 1) > 0.05:
        raise RuntimeError(f"spot {spot.mid} and perp {perp.mid} disagree: "
                           "decimal conversion or market problem")
    return spot, perp, float(perp_m.maintenance_margin_ratio)


# ------------------------------------------------------------------- cli
def status(state_path, journal_path):
    state = load_state(state_path)
    print(f"FC3-CARRY dry run (forward start {FORWARD_START}, review {REVIEW_DATE})")
    print(json.dumps(asdict(state), indent=2))
    if Path(journal_path).exists():
        lines = Path(journal_path).read_text().strip().splitlines()[-5:]
        for line in lines:
            r = json.loads(line)
            print(f"{r['time']}  {r['action']:<45} equity {r['equity']:.2f} "
                  f"({r['return_pct']:+.2f}%)  signal {r['signal_apr']}  "
                  f"lev {r['leverage']}  orders {len(r['orders'])}")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sample", action="store_true", help="record books only")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--state", default=str(STATE_PATH))
    parser.add_argument("--journal", default=str(JOURNAL_PATH))
    parser.add_argument("--db", default=str(DB_PATH))
    args = parser.parse_args()
    assert DRY_RUN, "FC3 stage 1 is dry-run only"

    if args.status:
        status(args.state, args.journal)
        return
    now = datetime.now(timezone.utc)
    spot, perp, maintenance = asyncio.run(fetch_books())
    store_book_sample(spot, perp, now, args.db)
    if args.sample:
        print(f"{now:%Y-%m-%d %H:%M} sample: spot {spot.bid}/{spot.ask} "
              f"perp {perp.bid}/{perp.ask}")
        return
    state = load_state(args.state)
    record = step(state, load_funding(args.db), spot, perp, maintenance, now)
    save_state(state, args.state)
    with open(args.journal, "a") as fh:
        fh.write(json.dumps(record) + "\n")
    print(f"{record['time']} FC3 {record['action']} | signal "
          f"{record['signal_apr']} | equity {record['equity']:.2f} "
          f"({record['return_pct']:+.2f}%) | lev {record['leverage']}")
    for o in record["orders"]:
        print(f"  WOULD {o['side'].upper()} {o['quantity']} {o['market']} "
              f"~{o['expected_price']} (limit {o['limit_price']})")


if __name__ == "__main__":
    main()
