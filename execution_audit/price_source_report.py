import sqlite3
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

DB = Path(__file__).resolve().parent.parent / "sentinel_history.db"
WINDOW_SECONDS = 30

def price_matches(a, b):
    a, b = float(a), float(b)
    return abs(a - b) <= max(abs(a) * 1e-9, 1e-12)

def main():
    if not DB.is_file():
        raise SystemExit(f"Database not found: {DB}")

    with sqlite3.connect(f"{DB.as_uri()}?mode=ro", uri=True) as conn:
        conn.row_factory = sqlite3.Row

        trades = conn.execute("""
            SELECT id, symbol, opened_at, entry_price
            FROM paper_trades
            ORDER BY id
        """).fetchall()

        cutoff = max((t["opened_at"] for t in trades), default=None)
        counts = Counter()
        examples = {}

        for trade in trades:
            observations = conn.execute("""
                SELECT price_source, price, observed_at
                FROM market_price_observations
                WHERE symbol = ?
                  AND price_source IN ('MARK', 'TRADE')
                  AND observed_at BETWEEN ? AND ?
                ORDER BY observed_at DESC, id DESC
            """, (
                trade["symbol"],
                trade["opened_at"] - WINDOW_SECONDS,
                trade["opened_at"]
            )).fetchall()

            sources = {
                row["price_source"]
                for row in observations
                if price_matches(trade["entry_price"], row["price"])
            }

            if sources == {"MARK", "TRADE"}:
                category = "BOTH_MATCH"
            elif sources == {"MARK"}:
                category = "MARK_MATCH"
            elif sources == {"TRADE"}:
                category = "TRADE_MATCH"
            elif observations:
                category = "OBSERVATIONS_NO_MATCH"
            else:
                category = "NO_PRIOR_OBSERVATIONS"

            counts[category] += 1
            examples.setdefault(category, [])
            if len(examples[category]) < 5:
                examples[category].append(
                    (trade["id"], trade["symbol"])
                )

        print("SENTINEL EXECUTION AUDIT V1 - PRICE SOURCES")
        print("=" * 56)
        print(f"Historical trades analyzed: {len(trades)}")

        if cutoff is not None:
            print(
                "Latest entry analyzed:   "
                + datetime.fromtimestamp(
                    cutoff, timezone.utc
                ).isoformat()
            )

        for category in (
            "MARK_MATCH",
            "TRADE_MATCH",
            "BOTH_MATCH",
            "OBSERVATIONS_NO_MATCH",
            "NO_PRIOR_OBSERVATIONS",
        ):
            print(f"\n{category}: {counts[category]}")
            print(f"  Examples: {examples.get(category, [])}")

        print("\nINTERPRETATION")
        print("Matches support price-source attribution, not fills.")
        print("No match does not establish an execution error.")
        print("Same-second ordering cannot be independently verified.")
        print("No database records were modified.")

if __name__ == "__main__":
    main()
