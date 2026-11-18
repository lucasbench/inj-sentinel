"""
Collect Bitnomial perpetual funding into the research DB
(strategy_lab/data/market_history.db, table funding, venue 'BITNOMIAL').

Bitnomial is the CFTC-regulated exchange behind Kraken's US perpetuals: the
US-legal venue studied in EXP009. Funding is charged per 8-hour interval;
each row is stored at the interval's end time, symbol = coin (BTC, ETH, ...).

Several perp products can exist per coin (different contract sizes, older
listings). Rows from the most-traded active product are written first, so
they win; older or smaller products only fill times the main one lacks.

Public data only: no account, no keys, no orders, never touches
sentinel_history.db. Idempotent: rerun at any time.

    .venv\\Scripts\\python.exe strategy_lab\\collectors\\bitnomial_funding.py
"""

import argparse
import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from market_history import DB_PATH, connect  # noqa: E402

VENUE = "BITNOMIAL"
FUNDING_URL = "https://bitnomial.com/exchange/api/v1/funding-rates/"
PRODUCT_URL = "https://bitnomial.com/exchange/api/v1/prod/product"
PAGE = 500
FIRST_TIME = "2025-01-01T00:00:00Z"
OVERLAP = timedelta(days=2)       # refetch a little; INSERT OR IGNORE dedupes
USER_AGENT = "sentinel-research/1.0"


def get_json(url, params=None):
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.load(response)


def iso_ms(text):
    return int(datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp() * 1000)


def fetch_funding(begin_time, get=get_json):
    """All funding rows from begin_time on, oldest first."""
    rows, cursor = [], None
    for _ in range(1000):
        params = {"begin_time": begin_time, "order": "asc", "limit": PAGE}
        if cursor:
            params["cursor"] = cursor
        page = get(FUNDING_URL, params)
        data = page.get("data") or []
        rows += data
        # The API returns the cursor already URL-encoded.
        cursor = urllib.parse.unquote((page.get("pagination") or {}).get("cursor") or "")
        if len(data) < PAGE or not cursor:
            break
        time.sleep(0.2)
    return rows


def product_coins(product_ids, get=get_json):
    """{product_id: (coin, preference)}; lower preference is written first.
    Active perps rank by 24h notional volume; expired ones come last."""
    specs = {p["product_id"]: p for p in get(PRODUCT_URL + "/specs/", {"active": "true"})
             if p.get("type") == "perpetual"}
    volume = {d["product_id"]: d.get("notional_volume") or 0
              for d in get(PRODUCT_URL + "/data/", {"active": "true"})}
    for pid in set(product_ids) - set(specs):
        try:
            spec = get(f"{PRODUCT_URL}/spec/{pid}")
        except Exception:      # unknown product: its rows are skipped
            continue
        if spec.get("type") == "perpetual":
            specs[pid] = spec
    out = {}
    for pid, spec in specs.items():
        active = spec.get("product_status") == "active"
        out[pid] = (spec["contract_size_unit"], (0 if active else 1, -volume.get(pid, 0)))
    return out


def store(conn, rows, coins):
    """Insert rows, main product first per coin. Returns rows inserted."""
    ordered = sorted((r for r in rows if r["product_id"] in coins),
                     key=lambda r: coins[r["product_id"]][1])
    before = conn.total_changes
    conn.executemany(
        "INSERT OR IGNORE INTO funding VALUES (?, ?, ?, ?, ?)",
        [(VENUE, coins[r["product_id"]][0], iso_ms(r["interval_end"]), float(r["funding_rate"]),
          (r["mark_price"] / r["price_index"] - 1) if r.get("price_index") else None)
         for r in ordered])
    conn.commit()
    return conn.total_changes - before


def begin_time(conn):
    last = conn.execute("SELECT MAX(funding_time) FROM funding WHERE venue=?", (VENUE,)).fetchone()[0]
    if last is None:
        return FIRST_TIME
    start = datetime.fromtimestamp(last / 1000, timezone.utc) - OVERLAP
    return start.strftime("%Y-%m-%dT%H:%M:%SZ")


def run(db_path, get=get_json):
    conn = connect(Path(db_path))
    try:
        start = begin_time(conn)
        rows = fetch_funding(start, get)
        coins = product_coins({r["product_id"] for r in rows}, get)
        added = store(conn, rows, coins)
        summary = conn.execute(
            "SELECT symbol, COUNT(*), date(MIN(funding_time)/1000,'unixepoch'), "
            "date(MAX(funding_time)/1000,'unixepoch') FROM funding WHERE venue=? "
            "GROUP BY symbol ORDER BY symbol", (VENUE,)).fetchall()
    finally:
        conn.close()
    print(f"Bitnomial funding from {start}: {len(rows)} rows fetched, {added} new")
    for symbol, n, first, last in summary:
        print(f"  {symbol:6} {n:5} prints  {first} -> {last}")
    return added


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--db", default=str(DB_PATH))
    args = parser.parse_args()
    run(args.db)


if __name__ == "__main__":
    main()
