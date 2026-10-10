import asyncio
import csv
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

from pyinjective.core.network import Network
from pyinjective.async_client_v2 import AsyncClient

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "sentinel_history.db"
OUTPUT = Path(__file__).resolve().parent / "execution_evidence.csv"

SYMBOLS = ("INJ", "TIA", "SUI", "KAS", "AR", "FIL")
ROUNDS = 10
INTERVAL_SECONDS = 60

FIELDS = (
    "round", "symbol", "market_id",
    "market_request_started_utc",
    "market_response_received_utc",
    "book_request_started_utc",
    "book_response_received_utc",
    "mark_price", "best_bid", "best_ask",
    "spread_pct", "mark_mid_divergence_pct",
    "market_latency_seconds",
    "book_latency_seconds",
    "status", "error"
)


def utc(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat()


def decode(value):
    return None if value is None else int(value) / 10**18


def load_markets():
    markets = {}

    with sqlite3.connect(f"{DB.as_uri()}?mode=ro", uri=True) as conn:
        for symbol in SYMBOLS:
            rows = conn.execute("""
                SELECT DISTINCT market_id
                FROM market_windows
                WHERE symbol = ?
                  AND market_id IS NOT NULL
                  AND market_id != ''
            """, (symbol,)).fetchall()

            if len(rows) != 1:
                raise ValueError(
                    f"{symbol}: expected one market ID, found {len(rows)}"
                )

            market_id = rows[0][0]

            if (
                len(market_id) != 66
                or not market_id.startswith("0x")
                or any(
                    c not in "0123456789abcdefABCDEF"
                    for c in market_id[2:]
                )
            ):
                raise ValueError(f"{symbol}: invalid market ID")

            markets[symbol] = market_id

    return markets


async def observe(client, round_number, symbol, market_id):
    row = {field: "" for field in FIELDS}
    row.update({
        "round": round_number,
        "symbol": symbol,
        "market_id": market_id,
        "status": "ERROR",
    })

    try:
        market_started = time.time()
        row["market_request_started_utc"] = utc(market_started)

        market_response = await asyncio.wait_for(
            client.fetch_chain_derivative_market(market_id=market_id),
            timeout=15
        )

        market_received = time.time()
        row["market_response_received_utc"] = utc(market_received)
        row["market_latency_seconds"] = round(
            market_received - market_started, 3
        )

        book_started = time.time()
        row["book_request_started_utc"] = utc(book_started)

        book_response = await asyncio.wait_for(
            client.fetch_derivative_mid_price_and_tob(
                market_id=market_id
            ),
            timeout=15
        )

        book_received = time.time()
        row["book_response_received_utc"] = utc(book_received)
        row["book_latency_seconds"] = round(
            book_received - book_started, 3
        )

        market = market_response.get("market") or {}

        mark = decode(market.get("markPrice"))
        bid = decode(book_response.get("bestBuyPrice"))
        ask = decode(book_response.get("bestSellPrice"))

        row["mark_price"] = mark
        row["best_bid"] = bid
        row["best_ask"] = ask

        if (
            mark is None or mark <= 0
            or bid is None or bid <= 0
            or ask is None or ask < bid
        ):
            row["status"] = "INVALID_QUOTE"
            return row

        mid = (bid + ask) / 2

        row["spread_pct"] = (ask - bid) / mid * 100
        row["mark_mid_divergence_pct"] = (
            abs(mark - mid) / mid * 100
        )
        row["status"] = "VALID_QUOTE"

    except Exception as exc:
        row["error"] = f"{type(exc).__name__}: {exc}"

    return row


async def main():
    markets = load_markets()
    client = AsyncClient(Network.mainnet())

    print("SENTINEL EXECUTION EVIDENCE V1")
    print("Mode: observation only")
    print(f"Markets: {', '.join(SYMBOLS)}")
    print(f"Rounds: {ROUNDS}")
    print(f"Interval: {INTERVAL_SECONDS} seconds")
    print(f"Output: {OUTPUT}")
    print()

    try:
        with OUTPUT.open("x", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=FIELDS)
            writer.writeheader()
            file.flush()

            for round_number in range(1, ROUNDS + 1):
                round_started = time.monotonic()

                for symbol, market_id in markets.items():
                    row = await observe(
                        client, round_number, symbol, market_id
                    )

                    writer.writerow(row)
                    file.flush()

                    print(
                        f"Round {round_number}/{ROUNDS} "
                        f"{symbol}: {row['status']} "
                        f"spread={row['spread_pct']} "
                        f"error={row['error']}"
                    )

                if round_number < ROUNDS:
                    elapsed = time.monotonic() - round_started
                    await asyncio.sleep(
                        max(0, INTERVAL_SECONDS - elapsed)
                    )

    finally:
        close = getattr(client, "close", None)
        if callable(close):
            result = close()
            if asyncio.iscoroutine(result):
                await result

    print("\nCollection complete.")


if __name__ == "__main__":
    asyncio.run(main())
