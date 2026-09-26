import sqlite3
from pathlib import Path

from alert_engine import directional_return

DB_FILE = Path("sentinel_history.db")

HORIZONS = {
    "5m": "return_5m",
    "15m": "return_15m",
    "30m": "return_30m",
    "60m": "return_60m",
}


def get_connection():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn


def load_qualified_signals(conn):
    return conn.execute("""
        SELECT
            a.id,
            a.symbol,
            a.window_start,
            a.direction,
            a.confidence,
            a.anomaly_score,
            a.reference_price,

            p.return_5m,
            p.return_15m,
            p.return_30m,
            p.return_60m

        FROM alerts a

        LEFT JOIN paper_events p
            ON p.symbol = a.symbol
            AND p.window_start = a.window_start

        WHERE a.status = 'PAPER'

        ORDER BY a.window_start ASC
    """).fetchall()


def calculate_horizon_stats(signals, column):
    wins = 0
    losses = 0
    flat = 0

    directional_returns = []

    for signal in signals:

        adjusted = directional_return(
            signal["direction"],
            signal[column]
        )

        if adjusted is None:
            continue

        directional_returns.append(adjusted)

        if adjusted > 0:
            wins += 1

        elif adjusted < 0:
            losses += 1

        else:
            flat += 1

    completed = wins + losses + flat

    win_rate = (
        (wins / completed) * 100
        if completed
        else None
    )

    average_return = (
        sum(directional_returns)
        / len(directional_returns)
        if directional_returns
        else None
    )

    return {
        "completed": completed,
        "wins": wins,
        "losses": losses,
        "flat": flat,
        "win_rate": win_rate,
        "average_return": average_return,
    }


def calculate_group_stats(signals, field):

    groups = {}

    group_values = sorted({
        signal[field]
        for signal in signals
        if signal[field] is not None
    })

    for value in group_values:

        group_signals = [
            signal
            for signal in signals
            if signal[field] == value
        ]

        horizon_stats = {}

        for horizon, column in HORIZONS.items():

            horizon_stats[horizon] = (
                calculate_horizon_stats(
                    group_signals,
                    column
                )
            )

        groups[value] = {
            "signal_count": len(group_signals),
            "horizons": horizon_stats,
        }

    return groups

def get_anomaly_bucket(score):

    if score is None:
        return None

    if score >= 90:
        return "90-100"

    if score >= 80:
        return "80-89"

    if score >= 70:
        return "70-79"

    if score >= 60:
        return "60-69"

    if score >= 50:
        return "50-59"

    return "BELOW-50"


def calculate_anomaly_bucket_stats(signals):

    buckets = {}

    bucket_order = [
        "50-59",
        "60-69",
        "70-79",
        "80-89",
        "90-100",
    ]

    for bucket in bucket_order:

        bucket_signals = [
            signal
            for signal in signals
            if get_anomaly_bucket(
                signal["anomaly_score"]
            ) == bucket
        ]

        if not bucket_signals:
            continue

        horizon_stats = {}

        for horizon, column in HORIZONS.items():

            horizon_stats[horizon] = (
                calculate_horizon_stats(
                    bucket_signals,
                    column
                )
            )

        buckets[bucket] = {
            "signal_count": len(bucket_signals),
            "horizons": horizon_stats,
        }

    return buckets

def analyze_signals():

    with get_connection() as conn:
        signals = load_qualified_signals(conn)

    results = {}

    for horizon, column in HORIZONS.items():

        results[horizon] = calculate_horizon_stats(
            signals,
            column
        )

    direction_results = calculate_group_stats(
        signals,
        "direction"
    )

    confidence_results = calculate_group_stats(
        signals,
        "confidence"
    )
    anomaly_results = calculate_anomaly_bucket_stats(
        signals
    )
    market_results = calculate_group_stats(
        signals,
        "symbol"
    )
    return (
        signals,
        results,
        direction_results,
        confidence_results,
        anomaly_results,
        market_results
    )

def display_results(signals, results):

    print()
    print("=" * 72)
    print("SENTINEL SIGNAL ANALYTICS")
    print("=" * 72)

    print()
    print(f"Qualified signals: {len(signals)}")

    for horizon in HORIZONS:

        stats = results[horizon]

        print()
        print(f"{horizon.upper()} PERFORMANCE")
        print("-" * 32)

        print(
            f"Completed:       "
            f"{stats['completed']}"
        )

        print(
            f"Wins:            "
            f"{stats['wins']}"
        )

        print(
            f"Losses:          "
            f"{stats['losses']}"
        )

        print(
            f"Flat:            "
            f"{stats['flat']}"
        )

        if stats["win_rate"] is None:
            print("Win rate:        N/A")
        else:
            print(
                f"Win rate:        "
                f"{stats['win_rate']:.1f}%"
            )

        if stats["average_return"] is None:
            print("Average return:  N/A")
        else:
            print(
                f"Average return:  "
                f"{stats['average_return']:+.3f}%"
            )

    print()
    print("=" * 72)


def display_group_results(title, groups):

    print()
    print("=" * 72)
    print(title)
    print("=" * 72)

    if not groups:
        print("No signals available.")
        return

    for group_name, group_data in groups.items():

        print()
        print(
            f"{group_name} "
            f"({group_data['signal_count']} signals)"
        )

        print("-" * 72)

        for horizon in HORIZONS:

            stats = group_data["horizons"][horizon]

            if stats["win_rate"] is None:
                win_rate = "N/A"
            else:
                win_rate = (
                    f"{stats['win_rate']:.1f}%"
                )

            if stats["average_return"] is None:
                average_return = "N/A"
            else:
                average_return = (
                    f"{stats['average_return']:+.3f}%"
                )

            print(
                f"{horizon.upper():>4} | "
                f"Completed {stats['completed']:>3} | "
                f"W {stats['wins']:>3} | "
                f"L {stats['losses']:>3} | "
                f"Flat {stats['flat']:>3} | "
                f"Win {win_rate:>6} | "
                f"Avg {average_return:>8}"
            )

def main():

    (
        signals,
        results,
        direction_results,
        confidence_results,
        anomaly_results,
        market_results
    ) = analyze_signals()

    display_results(
        signals,
        results
    )

    display_group_results(
        "PERFORMANCE BY DIRECTION",
        direction_results
    )

    display_group_results(
        "PERFORMANCE BY CONFIDENCE",
        confidence_results
    )

    display_group_results(
        "PERFORMANCE BY ANOMALY SCORE",
        anomaly_results
    )

    display_group_results(
        "PERFORMANCE BY MARKET",
        market_results
    )

if __name__ == "__main__":
    main()