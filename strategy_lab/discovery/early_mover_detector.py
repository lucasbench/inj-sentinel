import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DB = Path(__file__).resolve().parent / "discovery_research.db"

MIN_VOLUME = 100_000
MIN_INTERVAL = 600
MAX_INTERVAL = 1800

def detect():
    uri = DB.resolve().as_uri() + "?mode=ro"

    with sqlite3.connect(uri, uri=True) as conn:
        latest = conn.execute("""
            SELECT MAX(observed_at)
            FROM discovery_snapshots
        """).fetchone()[0]

        if latest is None:
            print("No discovery data available.")
            return

        rows = conn.execute("""
            SELECT
                current.coin_id,
                current.symbol,
                current.name,
                current.price,
                previous.price,
                current.volume_24h,
                current.move_1h,
                current.market_cap_rank,
                current.observed_at - previous.observed_at
            FROM discovery_snapshots AS current
            JOIN discovery_snapshots AS previous
              ON previous.coin_id = current.coin_id
             AND previous.observed_at = (
                 SELECT MAX(p.observed_at)
                 FROM discovery_snapshots AS p
                 WHERE p.coin_id = current.coin_id
                   AND p.observed_at <= current.observed_at - ?
                   AND p.observed_at >= current.observed_at - ?
             )
            WHERE current.observed_at = ?
              AND current.price > 0
              AND previous.price > 0
              AND current.volume_24h >= ?
        """, (
            MIN_INTERVAL,
            MAX_INTERVAL,
            latest,
            MIN_VOLUME
        )).fetchall()

    alerts = []

    for coin_id, symbol, name, price, old_price, volume, move_1h, rank, seconds in rows:
        change = (price / old_price - 1) * 100

        if change < 3:
            continue

        if change >= 10:
            level = "EXTREME"
        elif change >= 5:
            level = "STRONG"
        else:
            level = "WATCH"

        alerts.append((
            change, level, symbol, name,
            volume, move_1h, rank, seconds, coin_id
        ))

    alerts.sort(reverse=True)

    print("SENTINEL EARLY-MOVER DETECTOR")
    print("Read-only research | No trading")
    print("Snapshot:", datetime.fromtimestamp(
        latest, timezone.utc
    ).isoformat())
    print("Comparable assets:", len(rows))
    print("Movers detected:", len(alerts))

    for change, level, symbol, name, volume, move_1h, rank, seconds, coin_id in alerts[:25]:
        print(
            f"{level:8} {symbol:10} "
            f"+{change:6.2f}% / {seconds // 60}m "
            f"| 1h={move_1h} "
            f"| volume=${volume:,.0f} "
            f"| rank={rank} "
            f"| {name} ({coin_id})"
        )

if __name__ == "__main__":
    detect()
