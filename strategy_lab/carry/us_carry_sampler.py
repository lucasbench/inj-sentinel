"""
EXP009 research: what would a US-legal carry cost to enter and exit?

The trade studied: buy a coin on Kraken spot, short the same amount of its
Kraken US perpetual (listed on Bitnomial), and collect the funding shorts
receive (about 0.01% per 8 hours, ~11% a year; see EXP009_us_carry.md).

--sample (hourly): reads the public Kraken spot book and the public Bitnomial
perp book, and stores what entering (buy spot, sell perp) and exiting (sell
spot, buy perp) would cost from the books alone, at two sizes.
--report: funding per coin from the research DB, plus cost statistics with
the assumed fees added.

Research only: public data, no account, no keys, no orders. Writes only to
strategy_lab/data/market_history.db (table us_carry_books); never touches
sentinel_history.db.

    .venv\\Scripts\\python.exe strategy_lab\\carry\\us_carry_sampler.py --sample
    .venv\\Scripts\\python.exe strategy_lab\\carry\\us_carry_sampler.py --report
"""

import argparse
import asyncio
import json
import sqlite3
import statistics
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).resolve().parents[1] / "data" / "market_history.db"
KRAKEN_DEPTH = "https://api.kraken.com/0/public/Depth?pair={pair}&count=100"
BITNOMIAL_SPECS = "https://bitnomial.com/exchange/api/v1/prod/product/specs/?active=true"
BITNOMIAL_WS = "wss://bitnomial.com/exchange/ws"
USER_AGENT = "sentinel-research/1.0"

# coin: (Kraken spot pair, Bitnomial perp symbol), the most-traded perp per coin
MARKETS = {
    "BTC": ("XBTUSD", "PBTCURZ50"),
    "ETH": ("ETHUSD", "PETHULZ50"),
    "SOL": ("SOLUSD", "PSOLUIZ50"),
    "XRP": ("XRPUSD", "PXRPUSZ50"),
}
SIZES_USD = (300, 5000)

# Fee ASSUMPTIONS, not verified: Kraken Pro's lowest-volume spot taker fee,
# and the 0.5 bp per side Kraken's US futures fee page quotes. Book costs are
# stored without fees so these can be corrected later.
SPOT_TAKER_FEE = 0.0040
PERP_FEE = 0.00005

SCHEMA = """
CREATE TABLE IF NOT EXISTS us_carry_books (
    sample_time INTEGER NOT NULL,   -- ms epoch
    coin TEXT NOT NULL,
    size_usd REAL NOT NULL,
    spot_bid REAL, spot_ask REAL, perp_bid REAL, perp_ask REAL,
    entry_book REAL,                -- buy spot + sell perp vs spot mid, no fees
    exit_book REAL,                 -- sell spot + buy perp vs spot mid, no fees
    PRIMARY KEY (sample_time, coin, size_usd)
);
"""


def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.load(response)


def vwap(levels, qty):
    """Average fill price for qty (coin units) walking (price, size) levels;
    None if the book is not deep enough."""
    left, cost = qty, 0.0
    for price, size in levels:
        take = min(left, size)
        cost += take * price
        left -= take
        if left <= 1e-12:
            return cost / qty
    return None


def book_costs(spot_bids, spot_asks, perp_bids, perp_asks, size_usd):
    """(entry, exit) cost as a fraction of notional, from books alone."""
    mid = (spot_bids[0][0] + spot_asks[0][0]) / 2
    qty = size_usd / mid
    buy_spot, sell_perp = vwap(spot_asks, qty), vwap(perp_bids, qty)
    sell_spot, buy_perp = vwap(spot_bids, qty), vwap(perp_asks, qty)
    entry = (buy_spot - sell_perp) / mid if None not in (buy_spot, sell_perp) else None
    exit_ = (buy_perp - sell_spot) / mid if None not in (buy_perp, sell_spot) else None
    return entry, exit_


def kraken_book(pair, get=get_json):
    result = get(KRAKEN_DEPTH.format(pair=pair))
    if result.get("error"):
        raise RuntimeError(f"Kraken {pair}: {result['error']}")
    book = next(iter(result["result"].values()))
    side = lambda rows: [(float(p), float(q)) for p, q, *_ in rows]
    return side(book["bids"]), side(book["asks"])


def perp_specs(get=get_json):
    """{symbol: (price_increment, contract_size)} for the perps sampled."""
    wanted = {perp for _, perp in MARKETS.values()}
    return {p["symbol"]: (float(p["price_increment"]), float(p["contract_size"]))
            for p in get(BITNOMIAL_SPECS) if p["symbol"] in wanted}


def scale_book(message, increment, contract):
    """Bitnomial book snapshot -> (bids, asks) in USD and coin units."""
    side = lambda rows: [(p * increment, q * contract) for p, q in rows]
    return side(message["bids"]), side(message["asks"])


async def bitnomial_books(symbols, timeout=20):
    """First book snapshot for each symbol from the public feed."""
    import websockets

    books = {}
    async with websockets.connect(BITNOMIAL_WS, open_timeout=15) as ws:
        await ws.send(json.dumps({"type": "subscribe", "product_codes": [],
                                  "channels": [{"name": "book", "product_codes": list(symbols)}]}))
        deadline = time.monotonic() + timeout
        while len(books) < len(symbols) and time.monotonic() < deadline:
            message = json.loads(await asyncio.wait_for(ws.recv(), deadline - time.monotonic()))
            if message.get("type") == "book" and message.get("symbol") in symbols:
                books.setdefault(message["symbol"], message)
    return books


def sample(db_path=DB_PATH, now=None):
    now = now or datetime.now(timezone.utc)
    specs = perp_specs()
    perps = asyncio.run(bitnomial_books(set(specs)))
    rows, notes = [], []
    for coin, (pair, perp) in MARKETS.items():
        if perp not in perps or perp not in specs:
            notes.append(f"{coin}: no perp book")
            continue
        try:
            spot_bids, spot_asks = kraken_book(pair)
        except Exception as error:
            notes.append(f"{coin}: {error}")
            continue
        perp_bids, perp_asks = scale_book(perps[perp], *specs[perp])
        if not (spot_bids and spot_asks and perp_bids and perp_asks):
            notes.append(f"{coin}: empty book")
            continue
        for size in SIZES_USD:
            entry, exit_ = book_costs(spot_bids, spot_asks, perp_bids, perp_asks, size)
            rows.append((int(now.timestamp() * 1000), coin, size, spot_bids[0][0],
                         spot_asks[0][0], perp_bids[0][0], perp_asks[0][0], entry, exit_))
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(SCHEMA)
        conn.executemany("INSERT OR IGNORE INTO us_carry_books VALUES (?,?,?,?,?,?,?,?,?)", rows)
        conn.commit()
    finally:
        conn.close()
    print(f"{now:%Y-%m-%d %H:%M} US carry sample: {len(rows)} rows" +
          (f" ({'; '.join(notes)})" if notes else ""))
    for r in rows:
        entry = "n/a" if r[7] is None else f"{r[7]:+.3%}"
        exit_ = "n/a" if r[8] is None else f"{r[8]:+.3%}"
        print(f"  {r[1]} ${r[2]:,.0f}: entry {entry}, exit {exit_} (books only)")
    return rows


def funding_summary(conn):
    now_ms = int(time.time() * 1000)
    out = []
    for coin in MARKETS:
        rows = conn.execute("SELECT funding_time, rate FROM funding WHERE venue='BITNOMIAL' "
                            "AND symbol=? ORDER BY funding_time", (coin,)).fetchall()
        if not rows:
            continue
        def apr(days):
            r = [rate for t, rate in rows if t >= now_ms - days * 86_400_000] if days else \
                [rate for _, rate in rows]
            return statistics.mean(r) * 3 * 365 if r else None
        out.append((coin, len(rows), apr(7), apr(30), apr(None),
                    sum(1 for _, r in rows if abs(r - 1e-4) < 1e-9) / len(rows),
                    sum(1 for _, r in rows if r < 0)))
    return out


def report(db_path=DB_PATH):
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        funding = funding_summary(conn)
        has_books = conn.execute("SELECT name FROM sqlite_master WHERE name='us_carry_books'").fetchone()
        books = conn.execute("SELECT coin, size_usd, entry_book, exit_book, sample_time "
                             "FROM us_carry_books").fetchall() if has_books else []
    finally:
        conn.close()
    print("EXP009  US-legal carry: Kraken spot long + Kraken US (Bitnomial) perp short")
    print("Research only. No account, no orders.\n")
    print("Funding paid to shorts (per year, on notional):")
    print("  coin  prints    7d     30d    all   at 0.01%/8h  negative")
    for coin, n, d7, d30, all_, at_floor, neg in funding:
        fmt = lambda x: "  n/a " if x is None else f"{x:6.1%}"
        print(f"  {coin:4} {n:6} {fmt(d7)} {fmt(d30)} {fmt(all_)}   {at_floor:8.0%}   {neg:6}")
    fee_round_trip = 2 * (SPOT_TAKER_FEE + PERP_FEE)
    print(f"\nCosts (books + ASSUMED fees: spot taker {SPOT_TAKER_FEE:.2%}, perp {PERP_FEE:.3%} "
          f"per side, {fee_round_trip:.2%} a round trip)")
    if not books:
        print("  no book samples yet: run with --sample (hourly task)")
        return
    first = datetime.fromtimestamp(min(b[4] for b in books) / 1000, timezone.utc)
    print(f"  samples since {first:%Y-%m-%d %H:%M} UTC")
    print("  coin    size   n  entry(med)  exit(med)  round trip(med)  round trip(worst)")
    for coin in MARKETS:
        for size in SIZES_USD:
            sel = [(e, x) for c, s, e, x, _ in books if c == coin and s == size
                   and e is not None and x is not None]
            if not sel:
                continue
            entry = statistics.median(e for e, _ in sel) + SPOT_TAKER_FEE + PERP_FEE
            exit_ = statistics.median(x for _, x in sel) + SPOT_TAKER_FEE + PERP_FEE
            trips = [e + x + fee_round_trip for e, x in sel]
            print(f"  {coin:4} ${size:>6,} {len(sel):3}  {entry:9.3%}  {exit_:9.3%}  "
                  f"{statistics.median(trips):12.3%}  {max(trips):14.3%}")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sample", action="store_true")
    parser.add_argument("--report", action="store_true")
    parser.add_argument("--db", default=str(DB_PATH))
    args = parser.parse_args()
    if args.sample:
        sample(args.db)
    if args.report or not args.sample:
        report(args.db)


if __name__ == "__main__":
    sys.exit(main())
