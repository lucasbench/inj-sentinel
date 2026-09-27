import sqlite3
import statistics
from pathlib import Path

DB_FILE = Path("sentinel_history.db")

# Radar normally collects every 5 minutes.
# Observations closer than this are considered near-duplicates
# for baseline purposes.
MIN_SAMPLE_SPACING_SECONDS = 240

# Maximum historical observations used for a coin baseline.
BASELINE_LIMIT = 100

# We deliberately start conservatively.
# Until enough independent observations exist, the engine
# reports WARMING rather than making strong conclusions.
MIN_BASELINE_OBSERVATIONS = 12


def get_connection():

    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row

    return conn


def get_coin_ids(conn):

    rows = conn.execute("""
        SELECT DISTINCT coin_id
        FROM universe_snapshots
        ORDER BY coin_id
    """).fetchall()

    return [
        row["coin_id"]
        for row in rows
    ]


def load_coin_history(conn, coin_id):

    return conn.execute("""
        SELECT
            coin_id,
            symbol,
            name,
            snapshot_time,
            price,
            market_cap,
            volume_24h,
            move_1h,
            move_24h,
            move_7d,
            market_cap_rank

        FROM universe_snapshots

        WHERE coin_id = ?

        ORDER BY snapshot_time ASC
    """, (coin_id,)).fetchall()


def remove_near_duplicate_samples(rows):

    if not rows:
        return []

    cleaned = []

    for row in rows:

        if not cleaned:
            cleaned.append(row)
            continue

        previous_time = cleaned[-1]["snapshot_time"]
        current_time = row["snapshot_time"]

        spacing = (
            current_time
            - previous_time
        )

        if spacing < MIN_SAMPLE_SPACING_SECONDS:

            # Keep the newest observation from a cluster
            # of near-duplicate samples.
            cleaned[-1] = row

        else:
            cleaned.append(row)

    return cleaned


def median_or_none(values):

    values = [
        value
        for value in values
        if value is not None
    ]

    if not values:
        return None

    return statistics.median(values)


def safe_ratio(current, baseline):

    if current is None:
        return None

    if baseline is None:
        return None

    if baseline <= 0:
        return None

    return current / baseline


def analyze_coin(conn, coin_id):

    raw_rows = load_coin_history(
        conn,
        coin_id
    )

    rows = remove_near_duplicate_samples(
        raw_rows
    )

    if not rows:
        return None

    latest = rows[-1]

    # IMPORTANT:
    # Never include the current observation
    # in its own historical baseline.
    history = rows[:-1]

    baseline_history = history[
        -BASELINE_LIMIT:
    ]

    baseline_observations = len(
        baseline_history
    )

    ready = (
        baseline_observations
        >= MIN_BASELINE_OBSERVATIONS
    )

    historical_volume = [
        row["volume_24h"]
        for row in baseline_history
    ]

    historical_move_1h_abs = [
        abs(row["move_1h"])
        for row in baseline_history
        if row["move_1h"] is not None
    ]

    historical_move_24h_abs = [
        abs(row["move_24h"])
        for row in baseline_history
        if row["move_24h"] is not None
    ]

    historical_move_7d_abs = [
        abs(row["move_7d"])
        for row in baseline_history
        if row["move_7d"] is not None
    ]

    median_volume = median_or_none(
        historical_volume
    )

    median_move_1h_abs = median_or_none(
        historical_move_1h_abs
    )

    median_move_24h_abs = median_or_none(
        historical_move_24h_abs
    )

    median_move_7d_abs = median_or_none(
        historical_move_7d_abs
    )

    current_volume = latest["volume_24h"]
    current_move_1h = latest["move_1h"]
    current_move_24h = latest["move_24h"]
    current_move_7d = latest["move_7d"]

    volume_ratio = safe_ratio(
        current_volume,
        median_volume
    )

    move_1h_ratio = safe_ratio(
        abs(current_move_1h)
        if current_move_1h is not None
        else None,
        median_move_1h_abs
    )

    move_24h_ratio = safe_ratio(
        abs(current_move_24h)
        if current_move_24h is not None
        else None,
        median_move_24h_abs
    )

    move_7d_ratio = safe_ratio(
        abs(current_move_7d)
        if current_move_7d is not None
        else None,
        median_move_7d_abs
    )

    return {
        "coin_id": latest["coin_id"],
        "symbol": latest["symbol"],
        "name": latest["name"],

        "snapshot_time":
            latest["snapshot_time"],

        "raw_observations":
            len(raw_rows),

        "usable_observations":
            len(rows),

        "baseline_observations":
            baseline_observations,

        "ready": ready,

        "price":
            latest["price"],

        "market_cap":
            latest["market_cap"],

        "market_cap_rank":
            latest["market_cap_rank"],

        "volume_24h":
            current_volume,

        "move_1h":
            current_move_1h,

        "move_24h":
            current_move_24h,

        "move_7d":
            current_move_7d,

        "median_volume_24h":
            median_volume,

        "median_abs_move_1h":
            median_move_1h_abs,

        "median_abs_move_24h":
            median_move_24h_abs,

        "median_abs_move_7d":
            median_move_7d_abs,

        "volume_ratio":
            volume_ratio,

        "move_1h_ratio":
            move_1h_ratio,

        "move_24h_ratio":
            move_24h_ratio,

        "move_7d_ratio":
            move_7d_ratio,
    }


def analyze_universe():

    with get_connection() as conn:

        coin_ids = get_coin_ids(conn)

        results = []

        for coin_id in coin_ids:

            try:

                result = analyze_coin(
                    conn,
                    coin_id
                )

                if result:
                    results.append(result)

            except Exception as error:

                print(
                    f"WARNING: baseline analysis "
                    f"failed for {coin_id}: {error}"
                )

    return results


def format_ratio(value):

    if value is None:
        return "N/A"

    return f"{value:.2f}x"


def format_pct(value):

    if value is None:
        return "N/A"

    return f"{value:+.2f}%"


def display_results(results):

    print()
    print("=" * 110)
    print("SENTINEL UNIVERSE BASELINE ENGINE")
    print("=" * 110)

    print()
    print(
        f"Coins analyzed: {len(results)}"
    )

    ready_count = sum(
        1
        for result in results
        if result["ready"]
    )

    print(
        f"Baseline ready: {ready_count}"
    )

    print(
        f"Warming: "
        f"{len(results) - ready_count}"
    )

    print()
    print(
        f"{'SYM':<10}"
        f"{'STATE':<10}"
        f"{'RAW':>6}"
        f"{'USE':>6}"
        f"{'BASE':>7}"
        f"{'1H':>11}"
        f"{'1H RATIO':>11}"
        f"{'VOL RATIO':>12}"
    )

    print("-" * 110)

    # For now this is diagnostic only.
    # Sorting is simply useful for inspecting
    # markets with the largest measurable deviation.
    def inspection_key(result):

        if not result["ready"]:
            return 0

        ratios = [
            result["move_1h_ratio"],
            result["volume_ratio"],
        ]

        valid = [
            ratio
            for ratio in ratios
            if ratio is not None
        ]

        return max(valid) if valid else 0

    sorted_results = sorted(
        results,
        key=inspection_key,
        reverse=True
    )

    for result in sorted_results[:50]:

        state = (
            "READY"
            if result["ready"]
            else "WARMING"
        )
        move_ratio_display = (
            format_ratio(result["move_1h_ratio"])
            if result["ready"]
            else "N/A"
        )

        volume_ratio_display = (
            format_ratio(result["volume_ratio"])
            if result["ready"]
            else "N/A"
        )

        print(
            f"{result['symbol']:<10}"
            f"{state:<10}"
            f"{result['raw_observations']:>6}"
            f"{result['usable_observations']:>6}"
            f"{result['baseline_observations']:>7}"
            f"{format_pct(result['move_1h']):>11}"
            f"{move_ratio_display:>11}"
            f"{volume_ratio_display:>12}"
        )

    print()
    print("=" * 110)

    print(
        "Diagnostic only — no promotion, alert, "
        "trade, or anomaly-score changes are made."
    )

    print("=" * 110)


def main():

    results = analyze_universe()

    display_results(results)


if __name__ == "__main__":
    main()