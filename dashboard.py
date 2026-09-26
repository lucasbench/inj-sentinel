import sqlite3
import time
from alert_engine import directional_return, evaluate_outcome

from pathlib import Path

from flask import Flask, render_template_string, jsonify


DB_FILE = Path("sentinel_history.db")

app = Flask(__name__)


PAGE = """
<!doctype html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <meta
        name="viewport"
        content="width=device-width, initial-scale=1"
    >

    <title>Sentinel</title>

    <style>
        body {
            margin: 0;
            padding: 30px;
            background: #0b0f14;
            color: #e6edf3;
            font-family: Arial, sans-serif;
        }

        .container {
            max-width: 1400px;
            margin: auto;
        }

        .alert-performance {
            margin-top: 20px;
            padding-top: 16px;
            border-top: 1px solid #303842;
        }

        .performance-summary {
            display: grid;
            grid-template-columns: repeat(5, 1fr);
            gap: 18px;
            margin-bottom: 40px;
        }

        .scanner-detail {
            margin-top: 6px;
            font-size: 12px;
            color: #8fa8c2;
        }

        .performance-stat-card {
            background: #151b21;
            border: 1px solid #303842;
            border-radius: 12px;
            padding: 22px;
        }

        .performance-stat-value {
            font-size: 30px;
            font-weight: 700;
            margin-top: 10px;
        }

        .performance-stat-detail {
            margin-top: 8px;
            color: #8fa8c2;
            font-size: 13px;
        }

        @media (max-width: 900px) {
            .performance-summary {
                grid-template-columns: repeat(2, 1fr);
            }
        }

        .performance-title {
            font-size: 13px;
            color: #8fa8c2;
            margin-bottom: 12px;
            letter-spacing: 1px;
        }

        .performance-grid {
            display: grid;
            grid-template-columns: repeat(4, 1fr);
            gap: 12px;
        }

        .performance-outcome {
            margin-top: 4px;
            font-size: 12px;
            font-weight: 700;
            letter-spacing: 0.8px;
        }

        .outcome-win {
            color: #35d06f;
        }

        .outcome-loss {
            color: #ff5c5c;
        }

        .outcome-flat {
            color: #d6d6d6;
        }

        .outcome-pending {
            color: #8fa8c2;
        }

        .performance-grid div {
            display: flex;
            flex-direction: column;
            gap: 5px;
        }

        .performance-grid span {
            color: #8fa8c2;
            font-size: 13px;
        }

        .performance-grid strong {
            font-size: 18px;
        }

        @media (max-width: 700px) {
            .performance-grid {
                grid-template-columns: repeat(2, 1fr);
            }
        }

        #live-alerts {
        display: grid;
        grid-template-columns: repeat(
            auto-fit,
            minmax(280px, 1fr)
        );
        gap: 16px;
        margin-bottom: 40px;
        }

        .alert-card {
            padding: 20px;
        }

        .alert-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 12px;
        }

        .alert-symbol {
            font-size: 22px;
            font-weight: bold;
        }

        .alert-direction {
            font-weight: bold;
        }

        .alert-price {
            font-size: 26px;
            font-weight: bold;
            margin-bottom: 15px;
        }

        .alert-detail {
            margin-top: 6px;
        }

        h1 {
            margin-bottom: 5px;
        }

        .subtitle {
            color: #8b949e;
            margin-bottom: 30px;
        }

        .cards {
            display: grid;
            grid-template-columns:
                repeat(auto-fit, minmax(200px, 1fr));
            gap: 15px;
            margin-bottom: 30px;
        }

        .card {
            background: #161b22;
            border: 1px solid #30363d;
            border-radius: 10px;
            padding: 20px;
        }

        .card-label {
            color: #8b949e;
            font-size: 13px;
            text-transform: uppercase;
        }

        .card-value {
            margin-top: 8px;
            font-size: 26px;
            font-weight: bold;
        }

        .healthy {
            color: #3fb950;
        }

        table {
            width: 100%;
            border-collapse: collapse;
            background: #161b22;
            border: 1px solid #30363d;
            margin-bottom: 30px;
        }

        th, td {
            padding: 12px;
            text-align: left;
            border-bottom: 1px solid #30363d;
        }

        th {
            color: #8b949e;
            font-size: 12px;
            text-transform: uppercase;
        }

        .bullish {
            color: #3fb950;
        }

        .bearish {
            color: #f85149;
        }

        .mixed {
            color: #d29922;
        }

        .empty {
            color: #8b949e;
            padding: 20px;
        }
    </style>
</head>

<body>

<div class="container">

    <h1>SENTINEL</h1>

    <div class="subtitle">
        Market Intelligence & Paper Signal Engine
    </div>

    <div class="cards">

        <div class="card">
            <div class="card-label">
                Database
            </div>

            <div class="card">
        <div class="card-label">
            Scanner
        </div>

        <div
            class="card-value healthy"
            id="scanner-status"
        >
            CHECKING
        </div>

        <div
            class="scanner-detail"
            id="scanner-detail"
            >
                Waiting for heartbeat...
            </div>
        </div>

            <div class="card-value healthy">
                ONLINE
            </div>
        </div>


        <div class="card">
            <div class="card-label">
                Markets With Data
            </div>

            <div class="card-value" id="market-count">
                {{ market_count }}
            </div>
        </div>


        <div class="card">
            <div class="card-label">
                Paper Events
            </div>

            <div class="card-value" id="paper-event-count">
                {{ paper_count }}
            </div>
        </div>


        <div class="card">
            <div class="card-label">
                Qualified Alerts
            </div>

            <div class="card-value" id="qualified-alert-count">
                {{ alert_count }}
            </div>
        </div>

    </div>

    <h2>Signal Performance</h2>

    <div class="performance-summary">

        <div class="performance-stat-card">
            <div class="card-label">
                QUALIFIED SIGNALS
            </div>
            <div
                class="performance-stat-value"
                id="perf-total-alerts"
            >
                0
            </div>
        </div>

        <div class="performance-stat-card">
            <div class="card-label">5M</div>
            <div class="performance-stat-value" id="perf-5m">
                —
            </div>
            <div class="performance-stat-detail" id="perf-5m-detail">
                No completed signals
            </div>
        </div>

        <div class="performance-stat-card">
            <div class="card-label">15M</div>
            <div class="performance-stat-value" id="perf-15m">
                —
            </div>
            <div class="performance-stat-detail" id="perf-15m-detail">
                No completed signals
            </div>
        </div>

        <div class="performance-stat-card">
            <div class="card-label">30M</div>
            <div class="performance-stat-value" id="perf-30m">
                —
            </div>
            <div class="performance-stat-detail" id="perf-30m-detail">
                No completed signals
            </div>
        </div>

        <div class="performance-stat-card">
            <div class="card-label">60M</div>
            <div class="performance-stat-value" id="perf-60m">
                —
            </div>
            <div class="performance-stat-detail" id="perf-60m-detail">
                No completed signals
            </div>
        </div>

    </div>


    <h2>Latest Market Windows</h2>

    <h2>Live Qualified Alerts</h2>

    <div id="live-alerts">
        <div class="card empty">
            No qualified alerts detected.
        </div>
    </div>

    <table>

        <thead>
            <tr>
                <th>Symbol</th>
                <th>Price</th>
                <th>Trades</th>
                <th>Buy %</th>
                <th>5m Move</th>
                <th>Range</th>
            </tr>
        </thead>

        <tbody>

        {% for market in markets %}

            <tr id="market-{{ market.symbol }}">

                <td>
                    <strong>{{ market.symbol }}</strong>
                </td>

                <td class="market-price">
                    {% if market.close_price is not none %}
                        ${{ "%.6f"|format(market.close_price) }}
                    {% else %}
                        -
                    {% endif %}
                </td>

                <td class="market-trades">
                    {{ market.trade_count }}
                </td>

                <td class="market-buy">
                    {% if market.buy_pct is not none %}
                        {{ "%.1f"|format(market.buy_pct) }}%
                    {% else %}
                        -
                    {% endif %}
                </td>

                <td class="market-move">
                    {% if market.price_change_pct is not none %}
                        {{ "%+.3f"|format(
                            market.price_change_pct
                        ) }}%
                    {% else %}
                        -
                    {% endif %}
                </td>

                <td class="market-range">
                    {% if market.price_range_pct is not none %}
                        {{ "%.3f"|format(
                            market.price_range_pct
                        ) }}%
                    {% else %}
                        -
                    {% endif %}
                </td>

            </tr>

        {% endfor %}

        </tbody>

    </table>


    <h2>Recent Qualified Alerts</h2>

    {% if alerts %}

    <table>

        <thead>
            <tr>
                <th>Symbol</th>
                <th>Direction</th>
                <th>Confidence</th>
                <th>Score</th>
                <th>Reference Price</th>
                <th>Status</th>
            </tr>
        </thead>

        <tbody>

        {% for alert in alerts %}

            <tr>

                <td>
                    <strong>{{ alert.symbol }}</strong>
                </td>

                <td class="{{ alert.direction|lower }}">
                    {{ alert.direction }}
                </td>

                <td>
                    {{ alert.confidence }}
                </td>

                <td>
                    {{ alert.anomaly_score }}/100
                </td>

                <td>
                    ${{ "%.6f"|format(
                        alert.reference_price
                    ) }}
                </td>

                <td>
                    {{ alert.status }}
                </td>

            </tr>

        {% endfor %}

        </tbody>

    </table>

    {% else %}

        <div class="card empty">
            No qualified alerts yet.
            Sentinel is watching.
        </div>

    {% endif %}


    <h2>Recent Paper Observations</h2>

    {% if paper_events %}

    <table>

        <thead>
            <tr>
                <th>Symbol</th>
                <th>Score</th>
                <th>Direction</th>
                <th>5m</th>
                <th>15m</th>
                <th>30m</th>
                <th>60m</th>
            </tr>
        </thead>

        <tbody>

        {% for event in paper_events %}

            <tr>

                <td>
                    <strong>{{ event.symbol }}</strong>
                </td>

                <td>
                    {{ event.anomaly_score }}/100
                </td>

                <td class="{{ (event.direction or 'mixed')|lower }}">
                    {{ event.direction or "-" }}
                </td>

                <td>{{ event.return_5m }}</td>
                <td>{{ event.return_15m }}</td>
                <td>{{ event.return_30m }}</td>
                <td>{{ event.return_60m }}</td>

            </tr>

        {% endfor %}

        </tbody>

    </table>

    {% else %}

        <div class="card empty">
            No paper observations recorded.
        </div>

    {% endif %}

</div>

        <script>
        async function refreshSentinel() {
            try {
                const response = await fetch("/api/status");

                if (!response.ok) {
                    throw new Error(
                        "API returned " + response.status
                    );
                }

                const data = await response.json();

                if (!data.ok) {
                    throw new Error(
                        data.error || "Sentinel API unavailable"
                    );
                }

                console.log(
                    "Sentinel live update:",
                    data
                );


                // ==========================================
                // DASHBOARD COUNTERS
                // ==========================================

                const marketCount =
                    document.getElementById(
                        "market-count"
                    );

                const paperEventCount =
                    document.getElementById(
                        "paper-event-count"
                    );

                const qualifiedAlertCount =
                    document.getElementById(
                        "qualified-alert-count"
                    );
                const scannerStatus =
                    document.getElementById("scanner-status");

                const scannerDetail =
                    document.getElementById("scanner-detail");

                if (marketCount) {
                    marketCount.textContent =
                        data.market_count;
                }

                if (paperEventCount) {
                    paperEventCount.textContent =
                        data.paper_events;
                }

                if (qualifiedAlertCount) {
                    qualifiedAlertCount.textContent =
                        data.qualified_alerts;
                }
                const performance =
                    data.signal_performance;

                if (performance) {

                    const total =
                        document.getElementById(
                            "perf-total-alerts"
                        );

                    if (total) {
                        total.textContent =
                            performance.total_alerts;
                    }

                    const horizons = [
                        "5m",
                        "15m",
                        "30m",
                        "60m"
                    ];

                    horizons.forEach(horizon => {

                        const stats =
                            performance.horizons[horizon];

                        if (!stats) {
                            return;
                        }

                        const value =
                            document.getElementById(
                                "perf-" + horizon
                            );

                        const detail =
                            document.getElementById(
                                "perf-" + horizon + "-detail"
                            );

                        if (value) {

                            if (stats.win_rate === null) {
                                value.textContent = "—";
                            } else {
                                value.textContent =
                                    Number(
                                        stats.win_rate
                                    ).toFixed(1) + "%";
                            }
                        }

                        if (detail) {

                            if (stats.completed === 0) {

                                detail.textContent =
                                    "No completed signals";

                            } else {

                                const avg =
                                    Number(
                                        stats.avg_directional_return
                                    );

                                detail.textContent =
                                    stats.wins +
                                    "W / " +
                                    stats.losses +
                                    "L • Avg " +
                                    (avg >= 0 ? "+" : "") +
                                    avg.toFixed(3) +
                                    "%";
                            }
                        }
                    });
                }
                if (data.scanner) {

                    if (scannerStatus) {
                        scannerStatus.textContent =
                            data.scanner.status;
                    }

                    if (scannerDetail) {

                        if (
                            data.scanner.heartbeat_age !== null
                        ) {
                            scannerDetail.textContent =
                                "Last trade heartbeat " +
                                data.scanner.heartbeat_age +
                                "s ago";
                        } else {
                            scannerDetail.textContent =
                                "No heartbeat received";
                        }
                    }
                }
                // ==========================================
                // LIVE MARKET TABLE
                // ==========================================

                for (const market of data.markets || []) {

                    const row =
                        document.getElementById(
                            "market-" + market.symbol
                        );

                    if (!row) {
                        continue;
                    }

                    const priceCell =
                        row.querySelector(
                            ".market-price"
                        );

                    const tradesCell =
                        row.querySelector(
                            ".market-trades"
                        );

                    const buyCell =
                        row.querySelector(
                            ".market-buy"
                        );

                    const moveCell =
                        row.querySelector(
                            ".market-move"
                        );

                    const rangeCell =
                        row.querySelector(
                            ".market-range"
                        );


                    if (priceCell) {
                        priceCell.textContent =
                            market.price !== null
                                ? "$" +
                                Number(
                                    market.price
                                ).toFixed(6)
                                : "-";
                    }

                    if (tradesCell) {
                        tradesCell.textContent =
                            market.trades ?? 0;
                    }

                    if (buyCell) {
                        buyCell.textContent =
                            market.buy_pct !== null
                                ? Number(
                                    market.buy_pct
                                ).toFixed(1) + "%"
                                : "-";
                    }

                    if (moveCell) {

                        if (
                            market.price_change_pct
                            !== null
                        ) {
                            const move =
                                Number(
                                    market.price_change_pct
                                );

                            moveCell.textContent =
                                (move >= 0 ? "+" : "") +
                                move.toFixed(3) +
                                "%";

                        } else {
                            moveCell.textContent = "-";
                        }
                    }

                    if (rangeCell) {
                        rangeCell.textContent =
                            market.range_pct !== null
                                ? Number(
                                    market.range_pct
                                ).toFixed(3) + "%"
                                : "-";
                    }
                }


                // ==========================================
                // LIVE QUALIFIED ALERTS
                // ==========================================

                const alertsContainer =
                    document.getElementById(
                        "live-alerts"
                    );

                if (alertsContainer) {

                    alertsContainer.replaceChildren();

                    if (
                        !data.alerts ||
                        data.alerts.length === 0
                    ) {

                        const emptyCard =
                            document.createElement(
                                "div"
                            );

                        emptyCard.className =
                            "card empty";

                        emptyCard.textContent =
                            "No qualified alerts detected.";

                        alertsContainer.appendChild(
                            emptyCard
                        );

                    } else {

                        for (const alert of data.alerts) {

                            const card =
                                document.createElement(
                                    "div"
                                );

                            card.className =
                                "card alert-card";


                            const header =
                                document.createElement(
                                    "div"
                                );

                            header.className =
                                "alert-header";


                            const symbol =
                                document.createElement(
                                    "span"
                                );

                            symbol.className =
                                "alert-symbol";

                            symbol.textContent =
                                alert.symbol ?? "-";


                            const direction =
                                document.createElement(
                                    "span"
                                );

                            direction.className =
                                "alert-direction";

                            direction.textContent =
                                alert.direction ?? "-";


                            header.append(
                                symbol,
                                direction
                            );


                            const price =
                                document.createElement(
                                    "div"
                                );

                            price.className =
                                "alert-price";

                            price.textContent =
                                alert.reference_price !== null
                                    ? "$" +
                                    Number(
                                        alert.reference_price
                                    ).toFixed(6)
                                    : "-";


                            function addDetail(
                                label,
                                value
                            ) {

                                const detail =
                                    document.createElement(
                                        "div"
                                    );

                                detail.className =
                                    "alert-detail";

                                detail.textContent =
                                    label + ": " + value;

                                card.appendChild(
                                    detail
                                );
                            }


                            card.appendChild(header);
                            card.appendChild(price);


                            addDetail(
                                "Confidence",
                                alert.confidence ?? "-"
                            );

                            addDetail(
                                "Anomaly",
                                (alert.anomaly_score ?? 0)
                                + "/100"
                            );

                            addDetail(
                                "Buy Pressure",
                                alert.buy_pct !== null
                                    ? Number(
                                        alert.buy_pct
                                    ).toFixed(1) + "%"
                                    : "-"
                            );


                            let moveText = "-";

                            if (
                                alert.price_change_pct
                                !== null
                            ) {

                                const move =
                                    Number(
                                        alert.price_change_pct
                                    );

                                moveText =
                                    (move >= 0 ? "+" : "") +
                                    move.toFixed(3) +
                                    "%";
                            }

                            addDetail(
                                "5m Move",
                                moveText
                            );

                            addDetail(
                                "Status",
                                alert.status ?? "-"
                            );
                            // ---------------------------------
                            // ALERT PERFORMANCE
                            // ---------------------------------

                            const performance = document.createElement("div");
                            performance.className = "alert-performance";

                            const performanceTitle =
                                document.createElement("div");

                            performanceTitle.className =
                                "performance-title";

                            performanceTitle.textContent =
                                "PERFORMANCE";

                            performance.appendChild(
                                performanceTitle
                            );

                            const performanceGrid =
                                document.createElement("div");

                            performanceGrid.className =
                                "performance-grid";


                            function addPerformance(label, value, outcome) {

                                const item =
                                    document.createElement("div");

                                const labelElement =
                                    document.createElement("span");

                                labelElement.textContent = label;

                                const valueElement =
                                    document.createElement("strong");

                                if (
                                    value === null ||
                                    value === undefined
                                ) {
                                    valueElement.textContent = "PENDING";
                                } else {
                                    const number = Number(value);

                                    valueElement.textContent =
                                        (number >= 0 ? "+" : "") +
                                        number.toFixed(3) +
                                        "%";
                                }

                                const outcomeElement =
                                    document.createElement("span");

                                outcomeElement.className =
                                    "performance-outcome";

                                outcomeElement.textContent =
                                    outcome ?? "PENDING";

                                if (outcome === "WIN") {
                                    outcomeElement.classList.add("outcome-win");
                                } else if (outcome === "LOSS") {
                                    outcomeElement.classList.add("outcome-loss");
                                } else if (outcome === "FLAT") {
                                    outcomeElement.classList.add("outcome-flat");
                                } else {
                                    outcomeElement.classList.add("outcome-pending");
                                }

                                item.appendChild(labelElement);
                                item.appendChild(valueElement);
                                item.appendChild(outcomeElement);

                                performanceGrid.appendChild(item);
                            }


                            addPerformance(
                                "5m",
                                alert.directional_return_5m,
                                alert.outcome_5m
                            );

                            addPerformance(
                                "15m",
                                alert.directional_return_15m,
                                alert.outcome_15m
                            );

                            addPerformance(
                                "30m",
                                alert.directional_return_30m,
                                alert.outcome_30m
                            );

                            addPerformance(
                                "60m",
                                alert.directional_return_60m,
                                alert.outcome_60m
                            );
                            performance.appendChild(
                                performanceGrid
                            );

                            card.appendChild(
                                performance
                            );


                            alertsContainer.appendChild(
                                card
                            );
                        }
                    }
                }

            } catch (error) {

                console.error(
                    "Sentinel refresh failed:",
                    error
                );
            }
        }


        refreshSentinel();

        setInterval(
            refreshSentinel,
            5000
        );
    </script>

</body>
</html>

"""


def get_connection():

    if not DB_FILE.exists():
        raise FileNotFoundError(
            f"Sentinel database not found: {DB_FILE}"
        )

    conn = sqlite3.connect(
        DB_FILE,
        timeout=5
    )

    conn.row_factory = sqlite3.Row

    # Dashboard is a reader.
    conn.execute("PRAGMA query_only = ON")

    return conn

def get_signal_performance(conn):

    horizons = [
        ("5m", "return_5m"),
        ("15m", "return_15m"),
        ("30m", "return_30m"),
        ("60m", "return_60m"),
    ]

    stats = {}

    for label, return_column in horizons:

        rows = conn.execute(
            f"""
            SELECT
                a.direction,
                p.{return_column}
            FROM alerts a
            JOIN paper_events p
                ON p.symbol = a.symbol
               AND p.window_start = a.window_start
            WHERE p.{return_column} IS NOT NULL
              AND a.direction IN ('BULLISH', 'BEARISH')
            """
        ).fetchall()

        directional_returns = []

        for row in rows:

            adjusted = directional_return(
                row["direction"],
                row[return_column]
            )

            if adjusted is not None:
                directional_returns.append(adjusted)

        completed = len(directional_returns)

        wins = sum(
            1
            for value in directional_returns
            if value > 0
        )

        losses = sum(
            1
            for value in directional_returns
            if value < 0
        )

        flats = sum(
            1
            for value in directional_returns
            if value == 0
        )

        win_rate = (
            (wins / completed) * 100
            if completed > 0
            else None
        )

        average_return = (
            sum(directional_returns) / completed
            if completed > 0
            else None
        )

        stats[label] = {
            "completed": completed,
            "wins": wins,
            "losses": losses,
            "flats": flats,
            "win_rate": win_rate,
            "avg_directional_return": average_return,
        }

    total_alerts = conn.execute("""
        SELECT COUNT(*)
        FROM alerts
        WHERE direction IN ('BULLISH', 'BEARISH')
    """).fetchone()[0]

    return {
        "total_alerts": total_alerts,
        "horizons": stats,
    }

def get_dashboard_data():

    with get_connection() as conn:

        markets = conn.execute("""
            SELECT
                symbol,
                close_price,
                trade_count,
                buy_pct,
                price_change_pct,
                price_range_pct,
                window_start
            FROM market_windows mw
            WHERE window_start = (
                SELECT MAX(mw2.window_start)
                FROM market_windows mw2
                WHERE mw2.symbol = mw.symbol
            )
            ORDER BY symbol
        """).fetchall()

        paper_events = conn.execute("""
            SELECT
                symbol,
                anomaly_score,
                direction,
                return_5m,
                return_15m,
                return_30m,
                return_60m,
                window_start
            FROM paper_events
            ORDER BY window_start DESC
            LIMIT 20
        """).fetchall()

        paper_count = conn.execute("""
            SELECT COUNT(*)
            FROM paper_events
        """).fetchone()[0]

        alert_count = conn.execute("""
            SELECT COUNT(*)
            FROM alerts
        """).fetchone()[0]

    return {
        "markets": markets,
        #"alerts": alerts,
        "paper_events": paper_events,
        "market_count": len(markets),
        "paper_count": paper_count,
        "alert_count": alert_count,
    }


@app.route("/api/status")

def api_status():

    try:
        with sqlite3.connect(DB_FILE, timeout=5) as conn:
            conn.row_factory = sqlite3.Row

            rows = conn.execute("""
                SELECT mw.*
                FROM market_windows mw
                INNER JOIN (
                    SELECT symbol, MAX(window_start) AS latest_window
                    FROM market_windows
                    GROUP BY symbol
                ) latest
                    ON mw.symbol = latest.symbol
                    AND mw.window_start = latest.latest_window
                ORDER BY mw.symbol
            """).fetchall()

            markets = []

            for row in rows:
                markets.append({
                    "symbol": row["symbol"],
                    "price": row["close_price"],
                    "trades": row["trade_count"],
                    "buy_pct": row["buy_pct"],
                    "price_change_pct": row["price_change_pct"],
                    "range_pct": row["price_range_pct"],
                    "window_start": row["window_start"]
                })

            paper_events = conn.execute("""
                SELECT COUNT(*)
                FROM paper_events
            """).fetchone()[0]

            qualified_alerts = conn.execute("""
                SELECT COUNT(*)
                FROM alerts
            """).fetchone()[0]

            scanner_health = conn.execute("""
                SELECT
                    last_heartbeat,
                    status,
                    details
                FROM system_health
                WHERE component = 'scanner'
            """).fetchone()

            alerts = conn.execute("""
                SELECT
                    a.id,
                    a.symbol,
                    a.window_start,
                    a.created_at,
                    a.direction,
                    a.confidence,
                    a.anomaly_score,
                    a.reference_price,
                    a.trade_ratio,
                    a.notional_ratio,
                    a.range_ratio,
                    a.buy_pct,
                    a.price_change_pct,
                    a.status,

                    p.return_5m,
                    p.return_15m,
                    p.return_30m,
                    p.return_60m

                FROM alerts a

                LEFT JOIN paper_events p
                    ON p.symbol = a.symbol
                    AND p.window_start = a.window_start

                ORDER BY a.created_at DESC

                LIMIT 10
            """).fetchall()

            performance = get_signal_performance(conn)


        scanner_status = "OFFLINE"
        scanner_heartbeat_age = None
        scanner_details = None

        if scanner_health:

            scanner_heartbeat_age = max(
                0,
                int(time.time()) -
                scanner_health["last_heartbeat"]
            )

            scanner_details = scanner_health["details"]

            if scanner_heartbeat_age <= 30:
                scanner_status = "ONLINE"

            elif scanner_heartbeat_age <= 90:
                scanner_status = "STALE"

            else:
                scanner_status = "OFFLINE"

    except sqlite3.Error:

            app.logger.exception(
                "Dashboard database read failed"
            )

            return jsonify({
                "ok": False,
                "error": "Database temporarily unavailable"
            }), 503


    alert_data = []

    for alert in alerts:
        alert_data.append({
            "id": alert["id"],
            "symbol": alert["symbol"],
            "window_start": alert["window_start"],
            "created_at": alert["created_at"],
            "direction": alert["direction"],
            "confidence": alert["confidence"],
            "anomaly_score": alert["anomaly_score"],
            "reference_price": alert["reference_price"],
            "trade_ratio": alert["trade_ratio"],
            "notional_ratio": alert["notional_ratio"],
            "range_ratio": alert["range_ratio"],
            "buy_pct": alert["buy_pct"],
            "price_change_pct": alert["price_change_pct"],
            "status": alert["status"],

            "return_5m": alert["return_5m"],
            "return_15m": alert["return_15m"],
            "return_30m": alert["return_30m"],
            "return_60m": alert["return_60m"],

            "directional_return_5m": directional_return(
                alert["direction"],
                alert["return_5m"]
            ),
            "directional_return_15m": directional_return(
                alert["direction"],
                alert["return_15m"]
            ),
            "directional_return_30m": directional_return(
                alert["direction"],
                alert["return_30m"]
            ),
            "directional_return_60m": directional_return(
                alert["direction"],
                alert["return_60m"]
            ),
            "outcome_5m": evaluate_outcome(
                alert["direction"],
                alert["return_5m"]
            ),
            "outcome_15m": evaluate_outcome(
                alert["direction"],
                alert["return_15m"]
            ),
            "outcome_30m": evaluate_outcome(
                alert["direction"],
                alert["return_30m"]
            ),
            "outcome_60m": evaluate_outcome(
                alert["direction"],
                alert["return_60m"]
            )
        })
            
    return jsonify({
        "ok": True,
        "alerts": alert_data,
        "market_count": len(markets),
        "paper_events": paper_events,
        "qualified_alerts": qualified_alerts,
        "markets": markets,
        "performance": performance,

        "scanner": {
            "status": scanner_status,
            "heartbeat_age": scanner_heartbeat_age,
            "details": scanner_details
        }
    })

@app.route("/")
def dashboard():

    try:

        data = get_dashboard_data()

        return render_template_string(
            PAGE,
            **data
        )

    except Exception as error:

        app.logger.exception(
            "Dashboard failed"
        )

        return (
            "<h1>Sentinel Dashboard Error</h1>"
            "<p>The dashboard could not load.</p>",
            500
        )


if __name__ == "__main__":

    # Localhost only.
    # Do NOT expose the development server publicly.
    app.run(
        host="127.0.0.1",
        port=5000,
        debug=False
    )