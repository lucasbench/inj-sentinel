import sqlite3
import statistics

from paper_engine import initialize_paper_tables, record_event
from alert_engine import initialize_alert_tables, record_alert

DB_FILE = "sentinel_history.db"

# Number of active windows required before
# anomaly detection is considered ready.
MIN_ACTIVE_BASELINE_WINDOWS = 12

# Maximum number of recent ACTIVE 5-minute
# windows used to calculate a market baseline.
BASELINE_WINDOW_LIMIT = 100

MIN_ACTIVE_WINDOW_PCT = 25.0
MIN_AVG_ACTIVE_TRADES = 3.0

PAPER_EVENT_THRESHOLD = 50

def safe_ratio(current, baseline):

    if baseline is None:
        return None

    if baseline <= 0:
        return None

    return current / baseline

def calculate_anomaly_score(
    trade_ratio,
    notional_ratio,
    range_ratio,
    ready
):

    if not ready:
        return 0, []

    score = 0
    triggers = []

    # -------------------------
    # TRADE ACTIVITY
    # -------------------------

    if trade_ratio is not None:

        if trade_ratio >= 5:
            score += 25
            triggers.append("extreme trade activity")

        elif trade_ratio >= 3:
            score += 20
            triggers.append("high trade activity")

        elif trade_ratio >= 2:
            score += 10
            triggers.append("elevated trade activity")

    # -------------------------
    # NOTIONAL ACTIVITY
    # -------------------------

    if notional_ratio is not None:

        if notional_ratio >= 5:
            score += 35
            triggers.append("extreme notional activity")

        elif notional_ratio >= 3:
            score += 25
            triggers.append("high notional activity")

        elif notional_ratio >= 2:
            score += 15
            triggers.append("elevated notional activity")

    # -------------------------
    # PRICE RANGE / VOLATILITY
    # -------------------------

    if range_ratio is not None:

        if range_ratio >= 5:
            score += 40
            triggers.append("extreme volatility")

        elif range_ratio >= 3:
            score += 30
            triggers.append("high volatility")

        elif range_ratio >= 2:
            score += 20
            triggers.append("elevated volatility")

    return min(score, 100), triggers

def qualify_signal(
    anomaly_score,
    direction,
    direction_score,
    trade_count,
    trade_ratio,
    notional_ratio,
    market_quality
):

    reasons = []

    # Only markets with sufficient historical
    # data quality may produce qualified alerts.
    if market_quality != "READY":
        return False, "LOW", [
            f"market quality is {market_quality.lower()}"
        ]

    # Anomaly must be meaningful.
    if anomaly_score < 50:
        return False, "LOW", ["anomaly score below 50"]

    # Avoid directional conclusions from tiny samples.
    if trade_count < 5:
        return False, "LOW", ["insufficient trade sample"]

    # Direction must be reasonably strong.
    if abs(direction_score) < 2:
        return False, "LOW", ["direction not strong enough"]

    # Require abnormal market activity.
    activity_confirmed = (
        (trade_ratio is not None and trade_ratio >= 2)
        or
        (notional_ratio is not None and notional_ratio >= 2)
    )

    if not activity_confirmed:
        return False, "LOW", ["activity not sufficiently elevated"]

    reasons.append("anomaly confirmed")
    reasons.append("sufficient trade sample")
    reasons.append("direction confirmed")
    reasons.append("elevated market activity")

    if (
        anomaly_score >= 70
        and abs(direction_score) >= 3
    ):
        confidence = "HIGH"

    else:
        confidence = "MEDIUM"

    return True, confidence, reasons

def calculate_direction(
    buy_pct,
    price_change_pct,
    long_liquidations,
    short_liquidations
):

    score = 0
    reasons = []

    # -------------------------
    # BUY / SELL PRESSURE
    # -------------------------

    if buy_pct is not None:

        if buy_pct >= 70:
            score += 2
            reasons.append("strong buy pressure")

        elif buy_pct >= 60:
            score += 1
            reasons.append("buy pressure")

        elif buy_pct <= 30:
            score -= 2
            reasons.append("strong sell pressure")

        elif buy_pct <= 40:
            score -= 1
            reasons.append("sell pressure")

    # -------------------------
    # PRICE DIRECTION
    # -------------------------

    if price_change_pct is not None:

        if price_change_pct >= 0.50:
            score += 2
            reasons.append("strong positive price move")

        elif price_change_pct >= 0.10:
            score += 1
            reasons.append("positive price move")

        elif price_change_pct <= -0.50:
            score -= 2
            reasons.append("strong negative price move")

        elif price_change_pct <= -0.10:
            score -= 1
            reasons.append("negative price move")

    # -------------------------
    # LIQUIDATIONS
    # -------------------------

    long_liquidations = long_liquidations or 0
    short_liquidations = short_liquidations or 0

    if short_liquidations > long_liquidations:
        score += 1
        reasons.append("short liquidations")

    elif long_liquidations > short_liquidations:
        score -= 1
        reasons.append("long liquidations")

    # -------------------------
    # CLASSIFICATION
    # -------------------------

    if score >= 2:
        direction = "BULLISH"

    elif score <= -2:
        direction = "BEARISH"

    else:
        direction = "MIXED"

    return direction, score, reasons

def get_symbols(conn):

    rows = conn.execute("""
        SELECT DISTINCT symbol
        FROM market_windows
        ORDER BY symbol
    """).fetchall()

    return [row[0] for row in rows]


def analyze_symbol(
    conn,
    symbol,
    as_of_window_start=None
):

    if as_of_window_start is None:

        rows = conn.execute("""
            SELECT
                window_start,
                trade_count,
                notional,
                price_range_pct,
                buy_pct,
                price_change_pct,
                long_liquidations,
                short_liquidations
            FROM market_windows
            WHERE symbol = ?
            ORDER BY window_start ASC
        """, (
            symbol,
        )).fetchall()

    else:

        rows = conn.execute("""
            SELECT
                window_start,
                trade_count,
                notional,
                price_range_pct,
                buy_pct,
                price_change_pct,
                long_liquidations,
                short_liquidations
            FROM market_windows
            WHERE symbol = ?
              AND window_start <= ?
            ORDER BY window_start ASC
        """, (
            symbol,
            as_of_window_start,
        )).fetchall()

    if len(rows) < 2:
        return None

    # Latest completed window = what we're evaluating
    latest = rows[-1]

    latest_time = latest[0]
    current_trades = latest[1]
    current_notional = latest[2]
    current_range = latest[3]

    current_buy_pct = latest[4]
    current_price_change = latest[5]
    current_long_liquidations = latest[6]
    current_short_liquidations = latest[7]

    # IMPORTANT:
    # Do not include the current window in its own baseline.
    history = rows[:-1]

    active_history = [
        row
        for row in history
        if row[1] > 0
    ]

    # Total number of active historical windows available.
    active_observations = len(active_history)

    observations = len(history)

    active_window_pct = (
        (active_observations / observations) * 100
        if observations > 0
        else 0.0
    )

    avg_active_trades = (
        sum(row[1] for row in active_history)
        / active_observations
        if active_observations > 0
        else 0.0
    )

    # Use only the most recent active windows
    # when calculating the baseline.
    baseline_history = active_history[
        -BASELINE_WINDOW_LIMIT:
    ]
    baseline_observations = len(baseline_history)

    if not active_history:
        return {
            "symbol": symbol,
            "latest_time": latest_time,

            "observations": len(history),
            "active_observations": 0,
            "baseline_observations": 0,
            "ready": False,

            "active_window_pct": 0.0,
            "avg_active_trades": 0.0,
            "market_quality": "WARMING",

            "anomaly_score": 0,
            "triggers": [],

            "current_trades": current_trades,
            "current_notional": current_notional,
            "current_range": current_range,

            "median_trades": 0,
            "median_notional": 0,
            "median_range": None,

            "trade_ratio": None,
            "notional_ratio": None,
            "range_ratio": None,

            "buy_pct": current_buy_pct,
            "price_change_pct": current_price_change,
            "long_liquidations": current_long_liquidations,
            "short_liquidations": current_short_liquidations,

            "direction": "MIXED",
            "direction_score": 0,
            "direction_reasons": [],

            "signal_qualified": False,
            "signal_confidence": "LOW",
            "signal_reasons": ["no active baseline history"],
        }

    historical_trades = [
    row[1]
    for row in baseline_history
    ]

    historical_notional = [
        row[2]
        for row in baseline_history
    ]

    historical_ranges = [
        row[3]
        for row in baseline_history
        if row[3] is not None
    ]


    median_trades = statistics.median(
        historical_trades
    )

    median_notional = statistics.median(
        historical_notional
    )

    median_range = (
        statistics.median(historical_ranges)
        if historical_ranges
        else None
    )

    trade_ratio = safe_ratio(
        current_trades,
        median_trades
    )

    notional_ratio = safe_ratio(
        current_notional,
        median_notional
    )

    range_ratio = (
        safe_ratio(
            current_range,
            median_range
        )
        if current_range is not None
        else None
    )

    baseline_ready = (
        active_observations
        >= MIN_ACTIVE_BASELINE_WINDOWS
    )

    market_quality = (
        "READY"
        if (
            baseline_ready
            and active_window_pct >= MIN_ACTIVE_WINDOW_PCT
            and avg_active_trades >= MIN_AVG_ACTIVE_TRADES
        )
        else (
            "THIN"
            if baseline_ready
            else "WARMING"
        )
    )

    ready = (
        market_quality == "READY"
    )
    
    anomaly_score, triggers = (
        calculate_anomaly_score(
            trade_ratio,
            notional_ratio,
            range_ratio,
            ready
        )
    )


    direction, direction_score, direction_reasons = (
        calculate_direction(
            current_buy_pct,
            current_price_change,
            current_long_liquidations,
            current_short_liquidations
        )
    )


    signal_qualified, signal_confidence, signal_reasons = (
        qualify_signal(
            anomaly_score=anomaly_score,
            direction=direction,
            direction_score=direction_score,
            trade_count=current_trades,
            trade_ratio=trade_ratio,
            notional_ratio=notional_ratio,
            market_quality=market_quality
        )
    )

    return {
        "symbol": symbol,
        "latest_time": latest_time,

        "observations": observations,
        "active_observations": active_observations,
        "baseline_observations": baseline_observations,
        "ready": ready,

        "active_window_pct": active_window_pct,
        "avg_active_trades": avg_active_trades,
        "market_quality": market_quality,

        "anomaly_score": anomaly_score,
        "triggers": triggers,

        "current_trades": current_trades,
        "current_notional": current_notional,
        "current_range": current_range,

        "median_trades": median_trades,
        "median_notional": median_notional,
        "median_range": median_range,

        "trade_ratio": trade_ratio,
        "notional_ratio": notional_ratio,
        "range_ratio": range_ratio,

        "buy_pct": current_buy_pct,
        "price_change_pct": current_price_change,
        "long_liquidations": current_long_liquidations,
        "short_liquidations": current_short_liquidations,

        "direction": direction,
        "direction_score": direction_score,
        "direction_reasons": direction_reasons,

        "signal_qualified": signal_qualified,
        "signal_confidence": signal_confidence,
        "signal_reasons": signal_reasons,
    }


def ratio_display(value):

    if value is None:
        return "N/A"

    return f"{value:.2f}x"


def range_display(value):

    if value is None:
        return "N/A"

    return f"{value:.3f}%"

def percent_display(value):

    if value is None:
        return "N/A"

    return f"{value:.1f}%"


def signed_percent_display(value):

    if value is None:
        return "N/A"

    return f"{value:+.3f}%"

def record_anomaly_event(result):

    if not result["ready"]:
        return False

    if result["anomaly_score"] < PAPER_EVENT_THRESHOLD:
        return False

    # We need an actual traded price for the event.
    with sqlite3.connect(DB_FILE) as conn:

        row = conn.execute("""
            SELECT close_price
            FROM market_windows
            WHERE symbol = ?
              AND window_start = ?
        """, (
            result["symbol"],
            result["latest_time"]
        )).fetchone()

    if not row:
        return False

    reference_price = row[0]

    if reference_price is None:
        return False

    return record_event(
        symbol=result["symbol"],
        window_start=result["latest_time"],
        reference_price=reference_price,
        anomaly_score=result["anomaly_score"],
        trade_ratio=result["trade_ratio"],
        notional_ratio=result["notional_ratio"],
        range_ratio=result["range_ratio"],

        buy_pct=result["buy_pct"],
        price_change_pct=result["price_change_pct"],

        long_liquidations=result["long_liquidations"],
        short_liquidations=result["short_liquidations"],

        direction=result["direction"],
        direction_score=result["direction_score"],
        direction_reasons=result["direction_reasons"]
    )

def record_qualified_alert(result):

    if not result["signal_qualified"]:
        return False

    with sqlite3.connect(DB_FILE) as conn:

        row = conn.execute("""
            SELECT close_price
            FROM market_windows
            WHERE symbol = ?
              AND window_start = ?
        """, (
            result["symbol"],
            result["latest_time"]
        )).fetchone()

    if not row:
        return False

    reference_price = row[0]

    if reference_price is None:
        return False

    return record_alert(
        symbol=result["symbol"],
        window_start=result["latest_time"],
        direction=result["direction"],
        confidence=result["signal_confidence"],
        anomaly_score=result["anomaly_score"],
        reference_price=reference_price,
        trade_ratio=result["trade_ratio"],
        notional_ratio=result["notional_ratio"],
        range_ratio=result["range_ratio"],
        buy_pct=result["buy_pct"],
        price_change_pct=result["price_change_pct"]
    )

def money_display(value):

    return f"${value:,.2f}"

def initialize_signal_episode_table():

    with sqlite3.connect(DB_FILE) as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS signal_episodes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                symbol TEXT NOT NULL,
                direction TEXT NOT NULL,

                started_window INTEGER NOT NULL,
                last_qualified_window INTEGER NOT NULL,
                closed_window INTEGER,

                status TEXT NOT NULL DEFAULT 'OPEN',

                opening_alert_id INTEGER,

                UNIQUE(
                    symbol,
                    started_window,
                    direction
                )
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_signal_episodes_symbol_status
            ON signal_episodes(
                symbol,
                status
            )
        """)

        conn.commit()

def process_signal_episode(result):
    """
    Determine whether the current qualified signal
    represents:

        NEW       - a new actionable episode
        CONTINUE  - continuation of the same episode
        CLOSED    - previous episode has resolved
        NONE      - no episode activity
    """

    symbol = result["symbol"]
    direction = result["direction"]
    window_start = result["latest_time"]
    qualified = result["signal_qualified"]

    with sqlite3.connect(DB_FILE) as conn:

        conn.row_factory = sqlite3.Row

        current = conn.execute("""
            SELECT
                id,
                symbol,
                direction,
                started_window,
                last_qualified_window,
                status
            FROM signal_episodes
            WHERE symbol = ?
              AND status = 'OPEN'
            ORDER BY started_window DESC
            LIMIT 1
        """, (
            symbol,
        )).fetchone()

        # ------------------------------------------
        # NO CURRENT EPISODE
        # ------------------------------------------

        if current is None:

            if not qualified:
                return "NONE"

            conn.execute("""
                INSERT INTO signal_episodes (
                    symbol,
                    direction,
                    started_window,
                    last_qualified_window,
                    status
                )
                VALUES (?, ?, ?, ?, 'OPEN')
            """, (
                symbol,
                direction,
                window_start,
                window_start,
            ))

            conn.commit()

            return "NEW"

        # ------------------------------------------
        # CURRENT EPISODE NO LONGER QUALIFIES
        # ------------------------------------------

        if not qualified:

            conn.execute("""
                UPDATE signal_episodes
                SET
                    status = 'CLOSED',
                    closed_window = ?
                WHERE id = ?
                  AND status = 'OPEN'
            """, (
                window_start,
                current["id"],
            ))

            conn.commit()

            return "CLOSED"

        # ------------------------------------------
        # SAME DIRECTION = CONTINUATION
        # ------------------------------------------

        if current["direction"] == direction:

            conn.execute("""
                UPDATE signal_episodes
                SET last_qualified_window = ?
                WHERE id = ?
                  AND status = 'OPEN'
            """, (
                window_start,
                current["id"],
            ))

            conn.commit()

            return "CONTINUE"

        # ------------------------------------------
        # DIRECTION FLIP
        # ------------------------------------------

        conn.execute("""
            UPDATE signal_episodes
            SET
                status = 'CLOSED',
                closed_window = ?
            WHERE id = ?
              AND status = 'OPEN'
        """, (
            window_start,
            current["id"],
        ))

        conn.execute("""
            INSERT INTO signal_episodes (
                symbol,
                direction,
                started_window,
                last_qualified_window,
                status
            )
            VALUES (?, ?, ?, ?, 'OPEN')
        """, (
            symbol,
            direction,
            window_start,
            window_start,
        ))

        conn.commit()

        return "NEW"


def process_latest_windows(
    expected_window_start=None
):

    initialize_paper_tables()
    initialize_alert_tables()
    initialize_signal_episode_table()

    processed = 0
    paper_events_recorded = 0
    alerts_recorded = 0

    with sqlite3.connect(DB_FILE) as conn:

        symbols = get_symbols(conn)

        for symbol in symbols:

            result = analyze_symbol(
                conn,
                symbol,
                as_of_window_start=expected_window_start
            )

            if not result:
                continue

            # Live processing must only consume the exact
            # completed window requested by the scanner.
            #
            # Without this gate, a symbol with a data gap can
            # resurrect an older active window and create a
            # brand-new episode / alert from stale data.
            if (
                expected_window_start is not None
                and result["latest_time"]
                != expected_window_start
            ):
                continue

            processed += 1

            if record_anomaly_event(result):
                paper_events_recorded += 1

            episode_state = process_signal_episode(result)

            if (
                episode_state == "NEW"
                and result["signal_qualified"]
            ):
                if record_qualified_alert(result):
                    alerts_recorded += 1

    return {
        "processed": processed,
        "paper_events_recorded": paper_events_recorded,
        "alerts_recorded": alerts_recorded
    }

def main():

    initialize_paper_tables()
    initialize_alert_tables()
    initialize_signal_episode_table()

    with sqlite3.connect(DB_FILE) as conn:

        symbols = get_symbols(conn)

        results = []

        for symbol in symbols:

            result = analyze_symbol(
                conn,
                symbol
            )

            if result:
                results.append(result)

    print("\n" + "=" * 92)
    print("SENTINEL HISTORICAL ANOMALY ENGINE")
    print("=" * 92)

    for r in results:

        status = r["market_quality"]

        
        event_recorded = record_anomaly_event(r)

        episode_state = process_signal_episode(r)

        alert_recorded = False

        if (
            episode_state == "NEW"
            and r["signal_qualified"]
        ):
            alert_recorded = record_qualified_alert(r)

        print(
            f"\n{r['symbol']} "
            f"[{status} - "
            f"{r['baseline_observations']} rolling baseline windows]"
        )
        if event_recorded:
            print("Paper event: RECORDED")
        if alert_recorded:
            print("Qualified alert: RECORDED")

        print(
            f"Trades:     "
            f"{r['current_trades']:>10} | "
            f"Median: {r['median_trades']:>10.2f} | "
            f"Ratio: {ratio_display(r['trade_ratio'])}"
        )

        print(
            f"Notional:   "
            f"{money_display(r['current_notional']):>10} | "
            f"Median: {money_display(r['median_notional']):>10} | "
            f"Ratio: {ratio_display(r['notional_ratio'])}"
        )

        print(
            f"Range:      "
            f"{range_display(r['current_range']):>10} | "
            f"Median: {range_display(r['median_range']):>10} | "
            f"Ratio: {ratio_display(r['range_ratio'])}"
        )
        print(
            f"Anomaly:    "
            f"{r['anomaly_score']:>10}/100"
        )

        if r["triggers"]:

            print(
                "Triggers:   "
                + ", ".join(r["triggers"])
            )
            print(
            f"Buy pressure: "
            f"{percent_display(r['buy_pct']):>8}"
        )

        print(
            f"Price move:   "
            f"{signed_percent_display(r['price_change_pct']):>8}"
        )

        print(
            f"Liquidations: "
            f"Long={r['long_liquidations'] or 0} | "
            f"Short={r['short_liquidations'] or 0}"
        )

        print(
            f"Direction:    "
            f"{r['direction']} "
            f"({r['direction_score']:+d})"
        )

        if r["signal_qualified"]:
            print(
                f"Signal:       QUALIFIED"
            )
        else:
            print(
                f"Signal:       NONE"
            )

        print(
            f"Confidence:   "
            f"{r['signal_confidence']}"
        )

        if r["signal_reasons"]:
            print(
                "Signal reason: "
                + ", ".join(r["signal_reasons"])
            )

        if r["direction_reasons"]:

            print(
                "Direction evidence: "
                + ", ".join(
                    r["direction_reasons"]
                )
            )
    print("\n" + "=" * 92)

    
def test_alert_recording():

    test_result = {
        "symbol": "TEST",
        "latest_time": int(time.time()),

        "anomaly_score": 85,

        "direction": "BULLISH",
        "direction_score": 4,

        "signal_qualified": True,
        "signal_confidence": "HIGH",

        "current_trades": 25,
        "current_notional": 5000.0,
        "current_range": 2.5,

        "trade_ratio": 5.0,
        "notional_ratio": 8.0,
        "range_ratio": 4.0,

        "buy_pct": 82.0,
        "price_change_pct": 1.5,

        "long_liquidations": 0,
        "short_liquidations": 3,

        "signal_reasons": [
            "high anomaly score",
            "strong bullish direction",
            "sufficient trade sample"
        ],
    }

    print("Testing alert recording...")

    result = record_alert(test_result)

    print("Alert recorded:", result)

if __name__ == "__main__":
    main()