import sqlite3
from datetime import datetime, timezone


DB_FILE = "sentinel_history.db"

conn = sqlite3.connect(DB_FILE)

rows = conn.execute("""
    SELECT
        symbol,
        window_start,
        trade_count,
        quantity,
        notional,
        price_range_pct
    FROM market_windows
    ORDER BY window_start DESC
    LIMIT 20
""").fetchall()

conn.close()

print("\n===== SENTINEL HISTORY =====\n")

if not rows:
    print("No completed market windows yet.")

else:
    for row in rows:

        (
            symbol,
            timestamp,
            trade_count,
            quantity,
            notional,
            price_range
        ) = row

        time_text = datetime.fromtimestamp(
            timestamp,
            tz=timezone.utc
        ).strftime("%Y-%m-%d %H:%M:%S UTC")

        range_display = (
            f"{price_range:.3f}%"
            if price_range is not None
            else "N/A"
        )

        print(
            f"{symbol:<8} "
            f"{time_text} | "
            f"Trades: {trade_count:<4} | "
            f"Qty: {quantity:>10.4f} | "
            f"Notional: ${notional:>12,.2f} | "
            f"Range: {range_display}"
        )