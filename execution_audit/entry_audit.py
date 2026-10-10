import sqlite3
from pathlib import Path

DB = Path(__file__).resolve().parent.parent / "sentinel_history.db"

def main():
    if not DB.is_file():
        raise SystemExit(f"Database not found: {DB}")

    uri = f"{DB.as_uri()}?mode=ro"

    with sqlite3.connect(uri, uri=True) as conn:
        conn.row_factory = sqlite3.Row

        trades = conn.execute("""
            SELECT id, symbol, opened_at, entry_price
            FROM paper_trades
            ORDER BY id
        """).fetchall()

        exact = 0
        different = 0
        missing = 0
        differences = []

        for trade in trades:
            observations = conn.execute("""
                SELECT observed_at, price
                FROM market_price_observations
                WHERE symbol = ?
                  AND price_source = 'TRADE'
                  AND observed_at BETWEEN ? AND ?
                ORDER BY observed_at DESC, id DESC
            """, (
                trade["symbol"],
                trade["opened_at"] - 30,
                trade["opened_at"],
            )).fetchall()

            if not observations:
                missing += 1
                continue

            matched = any(
                abs(float(row["price"]) - float(trade["entry_price"]))
                <= max(abs(float(trade["entry_price"])) * 1e-9, 1e-12)
                for row in observations
            )

            if matched:
                exact += 1
            else:
                different += 1
                latest = observations[0]
                differences.append((
                    trade["id"],
                    trade["symbol"],
                    trade["opened_at"] - latest["observed_at"],
                    trade["entry_price"],
                    latest["price"],
                ))

        print("SENTINEL EXECUTION AUDIT V1")
        print("=" * 48)
        print(f"Historical paper trades:       {len(trades)}")
        print(f"Matching prior TRADE price:    {exact}")
        print(f"Prior TRADE prices, no match:  {different}")
        print(f"No prior TRADE within 30 sec:  {missing}")

        print("\nSAMPLE UNMATCHED ENTRIES")
        for trade_id, symbol, age, entry, observed in differences[:15]:
            print(
                f"#{trade_id} {symbol}: "
                f"entry={entry}, latest_trade={observed}, "
                f"observation_age={age}s"
            )

        print("\nREAD-ONLY AUDIT COMPLETE")

if __name__ == "__main__":
    main()
