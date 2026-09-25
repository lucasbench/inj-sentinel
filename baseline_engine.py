import sqlite3
import statistics


DB_FILE = "sentinel_history.db"

MIN_WINDOWS = 12


def get_market_history(symbol):

    with sqlite3.connect(DB_FILE) as conn:

        rows = conn.execute("""
            SELECT
                trade_count,
                notional,
                price_range_pct
            FROM market_windows
            WHERE symbol = ?
            ORDER BY window_start DESC
        """, (symbol,)).fetchall()

    return rows


def calculate_baseline(symbol):

    rows = get_market_history(symbol)

    observation_count = len(rows)

    if observation_count == 0:
        return None

    trades = [
    row[0]
    for row in rows
    ]

    notionals = [
        row[1]
        for row in rows
    ]

    # Zero-trade windows have no observed price range.
    # Keep them for activity statistics, but exclude
    # them from volatility statistics.
    ranges = [
        row[2]
        for row in rows
        if row[2] is not None
    ]

    baseline = {
        "symbol": symbol,
        "observations": observation_count,

        "median_trades": statistics.median(
            trades
        ),

        "median_notional": statistics.median(
            notionals
        ),

        "median_range": (
            statistics.median(ranges)
            if ranges
            else None
        ),
    }

    if observation_count < MIN_WINDOWS:
        baseline["status"] = "WARMING UP"

    elif observation_count < 72:
        baseline["status"] = "LIMITED"

    elif observation_count < 288:
        baseline["status"] = "DEVELOPING"

    else:
        baseline["status"] = "BASELINE READY"

    return baseline


def get_symbols():

    with sqlite3.connect(DB_FILE) as conn:

        rows = conn.execute("""
            SELECT DISTINCT symbol
            FROM market_windows
            ORDER BY symbol
        """).fetchall()

    return [
        row[0]
        for row in rows
    ]


def main():

    print("\n" + "=" * 72)
    print("SENTINEL BASELINE ENGINE")
    print("=" * 72)

    symbols = get_symbols()

    if not symbols:

        print("No historical observations available.")
        return

    for symbol in symbols:

        baseline = calculate_baseline(symbol)

        if baseline is None:
            continue

        print(f"\n{symbol}")

        print(
            f"Observations:       "
            f"{baseline['observations']}"
        )

        print(
            f"Status:             "
            f"{baseline['status']}"
        )

        print(
            f"Median trades:      "
            f"{baseline['median_trades']:.2f}"
        )

        print(
            f"Median notional:    "
            f"${baseline['median_notional']:,.2f}"
        )

        median_range = baseline["median_range"]

        if median_range is None:
            range_display = "N/A"
        else:
            range_display = f"{median_range:.3f}%"

        print(
            f"Median range:       "
            f"{range_display}"
        )

    print("\n" + "=" * 72)


if __name__ == "__main__":
    main()