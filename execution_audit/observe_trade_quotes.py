import asyncio
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

from injective_adapter import DB, fetch_quote
from quote_evidence_store import save_observation


def latest_trade():
    with closing(sqlite3.connect(
        f"{DB.as_uri()}?mode=ro", uri=True
    )) as conn:
        row = conn.execute("""
            SELECT id, symbol, direction, opened_at,
                   entry_price, quantity, status
            FROM paper_trades
            ORDER BY id DESC
            LIMIT 1
        """).fetchone()

    if row is None:
        raise RuntimeError("No paper trades found")

    return row


async def main():
    trade_id, symbol, direction, opened_at, entry_price, quantity, status = (
        latest_trade()
    )

    quote = await fetch_quote(symbol)

    opened = datetime.fromtimestamp(opened_at, timezone.utc)
    observed = datetime.fromisoformat(quote.observed_at_utc)

    delay = (observed - opened).total_seconds()

    if delay < 0:
        raise RuntimeError("Quote observation predates trade entry")

    result = {
        "mode": "READ_ONLY_POST_ENTRY_OBSERVATION",
        "trade_id": trade_id,
        "symbol": symbol,
        "direction": direction,
        "entry_price": entry_price,
        "quantity": quantity,
        "status_at_query": status,
        "opened_at_utc": opened.isoformat(),
        "observation_delay_seconds": round(delay, 3),
        "quote": quote.to_dict(),
        "warning": (
            "Post-entry quote only; not an executable "
            "entry-time fill or proof of available depth"
        ),
    }

    if quote.quote_integrity != "VALID_QUOTE":
        raise RuntimeError(
            "Quote failed integrity checks; evidence not saved"
        )

    saved_path = save_observation(result)

    print(json.dumps(result, indent=2))
    print(f"Evidence saved: {saved_path}")


if __name__ == "__main__":
    asyncio.run(main())
