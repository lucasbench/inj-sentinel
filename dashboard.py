import sqlite3
import time
import sentinel_logging

sentinel_logging.LOG_FILE = sentinel_logging.LOG_DIR / "dashboard.log"

from alert_engine import directional_return, evaluate_outcome
from anomaly_engine import analyze_symbol
from decision_engine import generate_trade_decisions
from paper_trading import (
    get_paper_portfolio_status,
    get_open_paper_positions,
)

from pathlib import Path

from flask import Flask, render_template_string, jsonify


DB_FILE = Path("sentinel_history.db")

app = Flask(__name__)

import strategy_panels  # noqa: E402  (active strategies: FC3 carry, FC2 trend)

strategy_panels.register(app)

import about_page  # noqa: E402  (static /about page: description and marketing plan)

about_page.register(app)

import funding_panel  # noqa: E402  (read-only Injective vs Hyperliquid funding)

funding_panel.register(app)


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

        .journal-wrapper {
            overflow-x: auto;
            margin-bottom: 40px;
            border: 1px solid #303842;
            border-radius: 10px;
            background: #111820;
        }

        .journal-table {
            width: 100%;
            border-collapse: collapse;
            min-width: 1000px;
        }

        .journal-table th {
            padding: 12px 14px;
            text-align: left;
            font-size: 11px;
            letter-spacing: 0.8px;
            color: #8fa8c2;
            border-bottom: 1px solid #303842;
        }

        .journal-table td {
            padding: 13px 14px;
            border-bottom: 1px solid #202832;
            font-size: 13px;
            vertical-align: middle;
        }

        .journal-table tbody tr:last-child td {
            border-bottom: none;
        }

        .journal-symbol {
            font-weight: 700;
        }

        .journal-evidence {
            max-width: 300px;
            color: #aebdca;
        }

        .journal-empty {
            text-align: center;
            color: #718096;
            padding: 30px !important;
        }

        .journal-badge {
            display: inline-block;
            padding: 4px 8px;
            border-radius: 6px;
            font-size: 11px;
            font-weight: 700;
            letter-spacing: 0.4px;
        }

        .journal-win {
            background: rgba(46, 204, 113, 0.14);
            color: #45d483;
        }

        .journal-loss {
            background: rgba(255, 92, 92, 0.14);
            color: #ff6b6b;
        }

        .journal-pending {
            background: rgba(241, 196, 15, 0.14);
            color: #f1c40f;
        }

        .journal-no-data {
            background: rgba(127, 140, 141, 0.14);
            color: #9aa4ad;
        }

        .journal-na {
            color: #718096;
        }

        .journal-bullish {
            color: #45d483;
            font-weight: 700;
        }

        .journal-bearish {
            color: #ff6b6b;
            font-weight: 700;
        }

        .journal-mixed {
            color: #f1c40f;
            font-weight: 700;
        }

        /* ==========================================
           LIVE SENTINEL WATCHLIST
           ========================================== */

        .watchlist-description {
            color: #8b949e;
            font-size: 14px;
            margin-top: -8px;
            margin-bottom: 18px;
        }

        .watchlist-badge {
            display: inline-block;
            padding: 4px 9px;
            border-radius: 12px;
            font-size: 11px;
            font-weight: 700;
            letter-spacing: 0.4px;
            white-space: nowrap;
        }

        .source-core {
            background: rgba(88, 166, 255, 0.15);
            color: #58a6ff;
            border: 1px solid rgba(88, 166, 255, 0.35);
        }

        .source-promoted {
            background: rgba(188, 140, 255, 0.15);
            color: #bc8cff;
            border: 1px solid rgba(188, 140, 255, 0.35);
        }

        .source-activity {
            background: rgba(139, 148, 158, 0.15);
            color: #8b949e;
            border: 1px solid rgba(139, 148, 158, 0.35);
        }

        .readiness-ready {
            background: rgba(63, 185, 80, 0.15);
            color: #3fb950;
            border: 1px solid rgba(63, 185, 80, 0.35);
        }

        .readiness-warming {
            background: rgba(210, 153, 34, 0.15);
            color: #d29922;
            border: 1px solid rgba(210, 153, 34, 0.35);
        }

        .readiness-unknown {
            background: rgba(139, 148, 158, 0.15);
            color: #8b949e;
            border: 1px solid rgba(139, 148, 158, 0.35);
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
        /* ==========================================
        PAPER PORTFOLIO
        ========================================== */

        .portfolio-panel {
            margin-top: 28px;
            margin-bottom: 28px;
            padding: 24px;
            background: #111820;
            border: 1px solid #303842;
            border-radius: 12px;
        }

        .portfolio-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 20px;
            padding-bottom: 18px;
            margin-bottom: 20px;
            border-bottom: 1px solid #303842;
        }

        .portfolio-title {
            font-size: 13px;
            font-weight: bold;
            letter-spacing: 1.5px;
            color: #8fa8c2;
        }

        .portfolio-subtitle {
            margin-top: 6px;
            font-size: 12px;
            color: #8b949e;
        }

        .portfolio-status {
            padding: 8px 12px;
            border-radius: 8px;
            border: 1px solid #303842;
            font-size: 12px;
            font-weight: bold;
        }

        .portfolio-status.ready {
            color: #3fb950;
            border-color: #238636;
        }

        .portfolio-status.blocked {
            color: #f85149;
            border-color: #da3633;
        }

        .portfolio-metrics {
            display: grid;
            grid-template-columns:
                repeat(4, minmax(140px, 1fr));
            gap: 14px;
        }

        .portfolio-metric {
            padding: 16px;
            background: #0b0f14;
            border: 1px solid #303842;
            border-radius: 8px;
        }

        .portfolio-metric-label {
            font-size: 11px;
            color: #8fa8c2;
            text-transform: uppercase;
            letter-spacing: 0.8px;
        }

        .portfolio-metric-value {
            margin-top: 8px;
            font-size: 21px;
            font-weight: bold;
        }

        .portfolio-positive {
            color: #3fb950;
        }

        .portfolio-negative {
            color: #f85149;
        }

        .portfolio-warning {
            margin-top: 18px;
            padding: 12px 14px;
            border: 1px solid #da3633;
            border-radius: 8px;
            color: #f85149;
            font-size: 13px;
            display: none;
        }

        @media (max-width: 800px) {

            .portfolio-metrics {
                grid-template-columns:
                    repeat(2, minmax(120px, 1fr));
            }

            .portfolio-header {
                align-items: flex-start;
                flex-direction: column;
            }
        }
                /* ==========================================
        OPEN PAPER POSITIONS
        ========================================== */

        .open-positions-panel {
            margin-top: 28px;
            margin-bottom: 28px;
            padding: 24px;
            background: #111820;
            border: 1px solid #303842;
            border-radius: 12px;
        }

        .open-positions-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 20px;
            padding-bottom: 18px;
            margin-bottom: 18px;
            border-bottom: 1px solid #303842;
        }

        .open-positions-title {
            font-size: 13px;
            font-weight: bold;
            letter-spacing: 1.5px;
            color: #8fa8c2;
        }

        .open-positions-subtitle {
            margin-top: 6px;
            font-size: 12px;
            color: #8b949e;
        }

        .open-positions-count {
            padding: 8px 12px;
            border: 1px solid #303842;
            border-radius: 8px;
            font-size: 12px;
            font-weight: bold;
        }

        .open-positions-table-wrap {
            width: 100%;
            overflow-x: auto;
        }

        .open-positions-table {
            width: 100%;
            margin-bottom: 0;
            background: #0b0f14;
        }

        .open-positions-table th {
            white-space: nowrap;
        }

        .open-positions-table td {
            white-space: nowrap;
            font-size: 13px;
        }

        .open-position-symbol {
            font-weight: bold;
            color: #e6edf3;
        }

        .open-position-long {
            color: #3fb950;
            font-weight: bold;
        }

        .open-position-short {
            color: #f85149;
            font-weight: bold;
        }

        .open-position-risk {
            color: #d29922;
            font-weight: bold;
        }

        .open-position-age {
            color: #8b949e;
        }

        .open-positions-empty {
            padding: 28px;
            text-align: center;
            color: #8b949e;
        }

        @media (max-width: 800px) {

            .open-positions-header {
                align-items: flex-start;
                flex-direction: column;
            }

        }

        /* ==========================================
        SENTINEL TRADE DESK
        ========================================== */

        .trade-desk {
            margin-top: 28px;
            margin-bottom: 28px;
            padding: 24px;
            background: #111820;
            border: 1px solid #303842;
            border-radius: 12px;
        }

        .trade-desk-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 20px;
            padding-bottom: 18px;
            margin-bottom: 22px;
            border-bottom: 1px solid #303842;
        }

        .trade-desk-label {
            font-size: 13px;
            font-weight: bold;
            letter-spacing: 1.5px;
            color: #8fa8c2;
        }

        .trade-desk-scanner {
            margin-top: 6px;
            font-size: 12px;
            color: #8b949e;
        }

        .trade-desk-count {
            padding: 8px 12px;
            border: 1px solid #303842;
            border-radius: 8px;
            font-size: 12px;
            font-weight: bold;
        }

        .trade-desk-empty {
            padding: 34px 20px;
            text-align: center;
        }

        .trade-desk-empty-title {
            font-size: 26px;
            font-weight: bold;
            letter-spacing: 1px;
        }

        .trade-desk-empty-detail {
            margin-top: 10px;
            color: #8b949e;
            font-size: 14px;
        }

        .trade-opportunity {
            padding: 18px;
            margin-top: 14px;
            border: 1px solid #303842;
            border-radius: 10px;
            background: #0b0f14;
        }

        .trade-opportunity-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 18px;
        }

        .trade-symbol {
            font-size: 26px;
            font-weight: bold;
        }

        .trade-direction {
            font-size: 18px;
            font-weight: bold;
        }

        .trade-direction.long {
            color: #3fb950;
        }

        .trade-direction.short {
            color: #f85149;
        }

        .trade-metrics {
            display: grid;
            grid-template-columns:
                repeat(4, minmax(120px, 1fr));
            gap: 14px;
        }

        .trade-metric {
            padding: 14px;
            background: #111820;
            border-radius: 8px;
        }

        .trade-metric-label {
            font-size: 11px;
            color: #8fa8c2;
            text-transform: uppercase;
            letter-spacing: 0.8px;
        }

        .trade-metric-value {
            margin-top: 6px;
            font-size: 17px;
            font-weight: bold;
        }

        .trade-meta {
            margin-top: 16px;
            font-size: 12px;
            color: #8b949e;
        }
        .trade-secondary-metrics {
            display: grid;
            grid-template-columns:
                repeat(3, minmax(120px, 1fr));
            gap: 14px;
            margin-top: 14px;
        }

        .trade-checks {
            display: flex;
            flex-wrap: wrap;
            gap: 8px;
            margin-top: 16px;
        }

        .trade-check {
            padding: 6px 10px;
            border: 1px solid #303842;
            border-radius: 999px;
            background: #111820;
            color: #8fa8c2;
            font-size: 11px;
        }

        .trade-check::before {
            content: "✓ ";
            color: #3fb950;
            font-weight: bold;
        }

        .trade-age-fresh {
            color: #3fb950;
        }

        .trade-age-aging {
            color: #d29922;
        }

        .trade-age-expiring {
            color: #f85149;
        }
        @media (max-width: 800px) {

            .trade-metrics {
                grid-template-columns:
                    repeat(2, minmax(120px, 1fr));
            }

            .trade-desk-header {
                align-items: flex-start;
                flex-direction: column;
            }
            .trade-secondary-metrics {
                grid-template-columns:
                    repeat(2, minmax(120px, 1fr));
            }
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


        .open-position-profit {
            color: #3fb950;
            font-weight: bold;
        }

        .open-position-loss {
            color: #f85149;
            font-weight: bold;
        }

        .open-position-data-live {
            color: #3fb950;
            font-weight: bold;
        }

        .open-position-data-aging {
            color: #d29922;
            font-weight: bold;
        }

        .open-position-data-stale {
            color: #f85149;
            font-weight: bold;
        }

        .open-position-data-missing {
            color: #8b949e;
            font-weight: bold;
        }
    </style>
</head>

<body>

<div class="container">

 <h1>SENTINEL</h1>

<div class="subtitle">
    Market Intelligence & Paper Signal Engine
    &nbsp;&middot;&nbsp; <a href="/about" style="color: #5eead4;">About Sentinel</a>
</div>

{{ strategy_panels_html | safe }}

{{ funding_panel_html | safe }}

<details class="retired-strategy">
<summary>
    RETIRED 2026-11-12 &middot; OLD ALERT STRATEGY &middot; no new trades
    (no edge after costs, EXP002). The scanner still collects data, and open
    positions run to their stop or target. Click to show.
</summary>
<!-- ==========================================
     PAPER PORTFOLIO
     ========================================== -->

<div class="portfolio-panel">

    <div class="portfolio-header">

        <div>
            <div class="portfolio-title">
                PAPER PORTFOLIO
            </div>

            <div class="portfolio-subtitle">
                Equity-aware risk management
            </div>
        </div>

        <div
            class="portfolio-status"
            id="portfolio-status"
        >
            CHECKING
        </div>

    </div>


    <div class="portfolio-metrics">

        <div class="portfolio-metric">
            <div class="portfolio-metric-label">
                Current Equity
            </div>

            <div
                class="portfolio-metric-value"
                id="portfolio-equity"
            >
                —
            </div>
        </div>


        <div class="portfolio-metric">
            <div class="portfolio-metric-label">
                Realized P&L
            </div>

            <div
                class="portfolio-metric-value"
                id="portfolio-pnl"
            >
                —
            </div>
        </div>


        <div class="portfolio-metric">
            <div class="portfolio-metric-label">
                Open Risk
            </div>

            <div
                class="portfolio-metric-value"
                id="portfolio-risk"
            >
                —
            </div>
        </div>


        <div class="portfolio-metric">
            <div class="portfolio-metric-label">
                Open Positions
            </div>

            <div
                class="portfolio-metric-value"
                id="portfolio-positions"
            >
                —
            </div>
        </div>


        <div class="portfolio-metric">
            <div class="portfolio-metric-label">
                Risk / Trade
            </div>

            <div
                class="portfolio-metric-value"
                id="portfolio-risk-trade"
            >
                —
            </div>
        </div>


        <div class="portfolio-metric">
            <div class="portfolio-metric-label">
                Portfolio Limit
            </div>

            <div
                class="portfolio-metric-value"
                id="portfolio-limit"
            >
                —
            </div>
        </div>


        <div class="portfolio-metric">
            <div class="portfolio-metric-label">
                Available Risk
            </div>

            <div
                class="portfolio-metric-value"
                id="portfolio-available"
            >
                —
            </div>
        </div>


        <div class="portfolio-metric">
            <div class="portfolio-metric-label">
                Record
            </div>

            <div
                class="portfolio-metric-value"
                id="portfolio-record"
            >
                —
            </div>
        </div>

    </div>


    <div
        class="portfolio-warning"
        id="portfolio-warning"
    >
        New paper positions are blocked until the portfolio
        returns within the configured risk limits.
    </div>

</div>


<!-- ==========================================
     OPEN PAPER POSITIONS
     ========================================== -->

<div class="open-positions-panel">

    <div class="open-positions-header">

        <div>
            <div class="open-positions-title">
                OPEN PAPER POSITIONS
            </div>

            <div class="open-positions-subtitle">
                Active simulated positions managed by Sentinel
            </div>
        </div>

        <div
            class="open-positions-count"
            id="open-positions-count"
        >
            0 OPEN
        </div>

    </div>


    <div class="open-positions-table-wrap">

        <table class="open-positions-table">

            <thead>
                <tr>
                    <th>MARKET</th>
                    <th>SIDE</th>
                    <th>ENTRY</th>
                    <th>CURRENT</th>
                    <th>STOP</th>
                    <th>TARGET</th>
                    <th>P&L</th>
                    <th>P&L %</th>
                    <th>DATA</th>
                    <th>AGE</th>
                </tr>
            </thead>

            <tbody id="open-positions-body">

                <tr>
                    <td
                        colspan="10"
                        class="open-positions-empty"
                    >
                        Loading open positions...
                    </td>
                </tr>

            </tbody>

        </table>

    </div>

</div>


<!-- ==========================================
     SENTINEL TRADE DESK
     ========================================== -->

        <div class="trade-desk">

            <div class="trade-desk-header">

                <div>
                    <div class="trade-desk-label">
                        SENTINEL TRADE DESK
                    </div>

                    <div
                        class="trade-desk-scanner"
                        id="trade-desk-scanner"
                    >
                        Scanner status: checking...
                    </div>
                </div>

                <div
                    class="trade-desk-count"
                    id="trade-actionable-count"
                >
                    0 ACTIONABLE
                </div>

            </div>


            <div id="trade-desk-content">

                <div class="trade-desk-empty">

                    <div class="trade-desk-empty-title">
                        NO ACTIONABLE TRADES
                    </div>

                    <div class="trade-desk-empty-detail">
                        Sentinel is monitoring the live watchlist
                        for a qualified LONG or SHORT opportunity.
                    </div>

                </div>

            </div>

        </div>

</details>


        <!-- ==========================================
            SYSTEM STATUS
            ========================================== -->

        <div class="cards">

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


            <div class="card">

                <div class="card-label">
                    Database
                </div>

                <div class="card-value healthy">
                    ONLINE
                </div>

            </div>


            <div class="card">

                <div class="card-label">
                    Live Watchlist
                </div>

                <div
                    class="card-value"
                    id="market-count"
                >
                    {{ market_count }}
                </div>

            </div>


            <div class="card">

                <div class="card-label">
                    Paper Events
                </div>

                <div
                    class="card-value"
                    id="paper-event-count"
                >
                    {{ paper_count }}
                </div>

            </div>


            <div class="card">

                <div class="card-label">
                    Qualified Alerts
                </div>

                <div
                    class="card-value"
                    id="qualified-alert-count"
                >
                    {{ alert_count }}
                </div>

            </div>

        </div>



    <h2>Signal Performance</h2>
    <h2>Signal Journal</h2>

        <div class="journal-wrapper">

            <table class="journal-table">

                <thead>
                    <tr>
                        <th>TIME</th>
                        <th>MARKET</th>
                        <th>DIRECTION</th>
                        <th>SCORE</th>
                        <th>EVIDENCE</th>
                        <th>5M</th>
                        <th>15M</th>
                        <th>30M</th>
                        <th>60M</th>
                    </tr>
                </thead>

                <tbody id="signal-journal">

                    <tr>
                        <td colspan="9" class="journal-empty">
                            Waiting for signal history...
                        </td>
                    </tr>

                </tbody>

            </table>

        </div> 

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



    <h2>Early Movers ? Discovery Research</h2>
    <div class="watchlist-description">
        Experimental market discovery only ? not trading signals.
        WATCH +3% | STRONG +5% | EXTREME +10%.
        <span id="discovery-freshness">Loading discovery data...</span>
    </div>

    <div style="overflow-x:auto; margin-bottom:35px;">
        <table>
            <thead>
                <tr>
                    <th>Coin</th>
                    <th>Signal</th>
                    <th>Observed Move</th>
                    <th>Reported 1h</th>
                    <th>24h Volume</th>
                    <th>Market Rank</th>
                    <th>Interval</th>
                </tr>
            </thead>
            <tbody id="discovery-movers-body">
                <tr><td colspan="7">Loading...</td></tr>
            </tbody>
        </table>
    </div>

    <h2>Live Sentinel Watchlist</h2>

    <div class="watchlist-description">
        Current markets monitored by Sentinel.
        Promoted markets are added automatically by the Universe Radar.
    </div>

    <table>

        <thead>
            <tr>
                <th>Symbol</th>
                <th>Source</th>
                <th>Status</th>
                <th>Price</th>
                <th>Trades</th>
                <th>Buy %</th>
                <th>5m Move</th>
                <th>Range</th>
            </tr>
        </thead>

        <tbody id="live-market-body">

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

        // Market symbols come from on-chain listings, so treat them as
        // untrusted text before putting them into HTML.
        const esc = (value) => String(value).replace(
            /[&<>"']/g,
            (c) => "&#" + c.charCodeAt(0) + ";"
        );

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
                // ==========================================
                // PAPER PORTFOLIO
                // ==========================================

                const portfolio =
                    data.portfolio || {};

                const portfolioStatus =
                    document.getElementById(
                        "portfolio-status"
                    );

                const portfolioEquity =
                    document.getElementById(
                        "portfolio-equity"
                    );

                const portfolioPnl =
                    document.getElementById(
                        "portfolio-pnl"
                    );

                const portfolioRisk =
                    document.getElementById(
                        "portfolio-risk"
                    );

                const portfolioPositions =
                    document.getElementById(
                        "portfolio-positions"
                    );

                const portfolioRiskTrade =
                    document.getElementById(
                        "portfolio-risk-trade"
                    );

                const portfolioLimit =
                    document.getElementById(
                        "portfolio-limit"
                    );

                const portfolioAvailable =
                    document.getElementById(
                        "portfolio-available"
                    );

                const portfolioRecord =
                    document.getElementById(
                        "portfolio-record"
                    );

                const portfolioWarning =
                    document.getElementById(
                        "portfolio-warning"
                    );


                if (portfolioEquity) {
                    portfolioEquity.textContent =
                        `$${Number(
                            portfolio.current_equity || 0
                        ).toFixed(2)}`;
                }


                if (portfolioPnl) {

                    const pnl = Number(
                        portfolio.realized_pnl || 0
                    );

                    portfolioPnl.textContent =
                        `${pnl >= 0 ? "+" : ""}$${pnl.toFixed(2)}`;

                    portfolioPnl.classList.remove(
                        "portfolio-positive",
                        "portfolio-negative"
                    );

                    portfolioPnl.classList.add(
                        pnl >= 0
                            ? "portfolio-positive"
                            : "portfolio-negative"
                    );
                }


                if (portfolioRisk) {
                    portfolioRisk.textContent =
                        `$${Number(
                            portfolio.current_open_risk || 0
                        ).toFixed(2)}`;
                }


                if (portfolioPositions) {
                    portfolioPositions.textContent =
                        `${portfolio.open_positions || 0} / ` +
                        `${portfolio.max_open_positions || 0}`;
                }


                if (portfolioRiskTrade) {
                    portfolioRiskTrade.textContent =
                        `${Number(
                            portfolio.risk_per_trade_pct || 0
                        ).toFixed(2)}%`;
                }


                if (portfolioLimit) {
                    portfolioLimit.textContent =
                        `${Number(
                            portfolio.max_portfolio_risk_pct || 0
                        ).toFixed(2)}% / ` +
                        `$${Number(
                            portfolio.max_portfolio_risk_amount || 0
                        ).toFixed(2)}`;
                }


                if (portfolioAvailable) {
                    portfolioAvailable.textContent =
                        `$${Number(
                            portfolio.remaining_risk_capacity || 0
                        ).toFixed(2)}`;
                }


                if (portfolioRecord) {
                    portfolioRecord.textContent =
                        `${portfolio.wins || 0}W / ` +
                        `${portfolio.losses || 0}L`;
                }


                const riskBlocked =
                    portfolio.risk_blocked === true;


                if (portfolioStatus) {

                    portfolioStatus.textContent =
                        riskBlocked
                            ? "RISK BLOCKED"
                            : "READY";

                    portfolioStatus.classList.remove(
                        "ready",
                        "blocked"
                    );

                    portfolioStatus.classList.add(
                        riskBlocked
                            ? "blocked"
                            : "ready"
                    );
                }


                if (portfolioWarning) {
                    portfolioWarning.style.display =
                        riskBlocked
                            ? "block"
                            : "none";
                }
                

                                // ==========================================
                // OPEN PAPER POSITIONS
                // ==========================================

                const openPositionsBody =
                    document.getElementById(
                        "open-positions-body"
                    );

                const openPositionsCount =
                    document.getElementById(
                        "open-positions-count"
                    );

                const openPositions =
                    data.open_positions || [];


                const formatPositionPrice = value => {

                if (
                    value === null ||
                    value === undefined
                ) {
                    return "-";
                }

                const number = Number(value);

                if (!Number.isFinite(number)) {
                    return "-";
                }

                if (number >= 1000) {
                    return "$" + number.toFixed(2);
                }

                if (number >= 1) {
                    return "$" + number.toFixed(4);
                }

                return "$" + number.toFixed(6);
            };    

                const formatPositionAge = seconds => {

                    const totalSeconds =
                        Number(seconds || 0);

                    if (totalSeconds < 60) {
                        return `${totalSeconds}s`;
                    }

                    const minutes =
                        Math.floor(totalSeconds / 60);

                    if (minutes < 60) {
                        return `${minutes}m`;
                    }

                    const hours =
                        Math.floor(minutes / 60);

                    const remainingMinutes =
                        minutes % 60;

                    if (hours < 24) {
                        return `${hours}h ${remainingMinutes}m`;
                    }

                    const days =
                        Math.floor(hours / 24);

                    const remainingHours =
                        hours % 24;

                    return `${days}d ${remainingHours}h`;
                };


                if (openPositionsCount) {

                    openPositionsCount.textContent =
                        `${openPositions.length} OPEN`;
                }


                if (openPositionsBody) {

                    if (openPositions.length === 0) {

                        openPositionsBody.innerHTML = `
                            <tr>
                                <td
                                    colspan="10"
                                    class="open-positions-empty"
                                >
                                    No open paper positions.
                                </td>
                            </tr>
                        `;

                    } else {

                        openPositionsBody.innerHTML =
                            openPositions.map(position => {

                                const direction =
                                    position.direction ||
                                    "UNKNOWN";

                                const directionClass =
                                    direction === "LONG"
                                        ? "open-position-long"
                                        : "open-position-short";

                                const age =
                                    formatPositionAge(
                                        position.age_seconds
                                    );

                                const currentPrice =
                                    position.current_price;

                                const pnl =
                                    position.unrealized_pnl;

                                const pnlPct =
                                    position.unrealized_pnl_pct;

                                const priceAge =
                                    position.price_age_seconds;


                                // --------------------------------------
                                // P&L DISPLAY
                                // --------------------------------------

                                let pnlDisplay = "—";
                                let pnlPctDisplay = "—";
                                let pnlClass = "";

                                if (
                                    pnl !== null &&
                                    pnl !== undefined
                                ) {

                                    const pnlNumber =
                                        Number(pnl);

                                    pnlDisplay =
                                        `${pnlNumber >= 0 ? "+" : "-"}$` +
                                        `${Math.abs(pnlNumber).toFixed(2)}`;

                                    pnlClass =
                                        pnlNumber > 0
                                            ? "open-position-profit"
                                            : pnlNumber < 0
                                                ? "open-position-loss"
                                                : "";
                                }

                                if (
                                    pnlPct !== null &&
                                    pnlPct !== undefined
                                ) {

                                    const pnlPctNumber =
                                        Number(pnlPct);

                                    pnlPctDisplay =
                                        `${pnlPctNumber >= 0 ? "+" : ""}` +
                                        `${pnlPctNumber.toFixed(2)}%`;
                                }


                                // --------------------------------------
                                // MARKET DATA STATUS
                                // --------------------------------------

                                let dataStatus = "NO DATA";
                                let dataClass =
                                    "open-position-data-missing";

                                if (
                                    currentPrice !== null &&
                                    currentPrice !== undefined &&
                                    priceAge !== null &&
                                    priceAge !== undefined
                                ) {

                                    if (Number(priceAge) <= 60) {

                                        dataStatus = "LIVE";
                                        dataClass =
                                            "open-position-data-live";

                                    } else if (
                                        Number(priceAge) <= 300
                                    ) {

                                        dataStatus = "AGING";
                                        dataClass =
                                            "open-position-data-aging";

                                    } else {

                                        dataStatus = "STALE";
                                        dataClass =
                                            "open-position-data-stale";
                                    }
                                }


                                return `
                                    <tr>

                                        <td
                                            class="open-position-symbol"
                                        >
                                            ${esc(position.symbol)}
                                        </td>

                                        <td
                                            class="${directionClass}"
                                        >
                                            ${direction}
                                        </td>

                                        <td>
                                            ${
                                                formatPositionPrice(
                                                    position.entry_price
                                                )
                                            }
                                        </td>

                                        <td>
                                            ${
                                                formatPositionPrice(
                                                    currentPrice
                                                )
                                            }
                                        </td>

                                        <td>
                                            ${
                                                formatPositionPrice(
                                                    position.stop_price
                                                )
                                            }
                                        </td>

                                        <td>
                                            ${
                                                formatPositionPrice(
                                                    position.target_price
                                                )
                                            }
                                        </td>

                                        <td class="${pnlClass}">
                                            ${pnlDisplay}
                                        </td>

                                        <td class="${pnlClass}">
                                            ${pnlPctDisplay}
                                        </td>

                                        <td class="${dataClass}">
                                            ${dataStatus}
                                        </td>

                                        <td
                                            class="open-position-age"
                                        >
                                            ${age}
                                        </td>

                                    </tr>
                                `;

                            }).join("");
                    }
                }



                // ==========================================
                // SENTINEL TRADE DESK
                // ==========================================

                const tradeDeskContent =
                    document.getElementById(
                        "trade-desk-content"
                    );

                const tradeActionableCount =
                    document.getElementById(
                        "trade-actionable-count"
                    );

                const tradeDeskScanner =
                    document.getElementById(
                        "trade-desk-scanner"
                    );

                const tradeDecisions =
                    data.trade_decisions || {};

                const actionableTrades =
                    tradeDecisions.actionable || [];


                if (tradeActionableCount) {

                    tradeActionableCount.textContent =
                        `${actionableTrades.length} ACTIONABLE`;
                }


                if (tradeDeskScanner) {

                    const status =
                        data.scanner?.status || "UNKNOWN";

                    tradeDeskScanner.textContent =
                        `Scanner status: ${status}`;
                }


                const formatTradePrice = value => {

                    if (
                        value === null ||
                        value === undefined
                    ) {
                        return "-";
                    }

                    const number = Number(value);

                    if (!Number.isFinite(number)) {
                        return "-";
                    }

                    if (number >= 1000) {
                        return "$" + number.toFixed(2);
                    }

                    if (number >= 1) {
                        return "$" + number.toFixed(4);
                    }

                    if (number >= 0.01) {
                        return "$" + number.toFixed(6);
                    }

                    return "$" + number.toFixed(10);
                };


                if (tradeDeskContent) {

                    if (actionableTrades.length === 0) {

                        tradeDeskContent.innerHTML = `
                            <div class="trade-desk-empty">

                                <div class="trade-desk-empty-title">
                                    NO ACTIONABLE TRADES
                                </div>

                                <div class="trade-desk-empty-detail">
                                    Sentinel is monitoring the live
                                    watchlist for a qualified LONG
                                    or SHORT opportunity.
                                </div>

                            </div>
                        `;

                    } else {

                        tradeDeskContent.innerHTML =
                            actionableTrades.map(trade => {

                                const direction =
                                    trade.decision || "UNKNOWN";

                                const directionClass =
                                    direction === "LONG"
                                        ? "long"
                                        : "short";

                                const confidence =
                                    trade.confidence || "N/A";

                                const anomaly =
                                    trade.anomaly_score ?? "-";

                                const signalAge =
                                    trade.signal_age || 0;

                                const quantity =
                                    Number(
                                        trade.quantity || 0
                                    );

                                const positionNotional =
                                    Number(
                                        trade.position_notional || 0
                                    );

                                const riskAmount =
                                    Number(
                                        trade.risk_amount || 0
                                    );

                                const riskPct =
                                    Number(
                                        trade.risk_pct || 0
                                    );

                                const riskReward =
                                    Number(
                                        trade.risk_reward_ratio || 0
                                    );

                                const reasons =
                                    Array.isArray(trade.reasons)
                                        ? trade.reasons
                                        : [];

                                let ageClass =
                                    "trade-age-fresh";

                                if (signalAge >= 240) {
                                    ageClass =
                                        "trade-age-expiring";
                                } else if (signalAge >= 150) {
                                    ageClass =
                                        "trade-age-aging";
                                }

                                return `
                                    <div class="trade-opportunity">

                                        <div class="trade-opportunity-header">

                                            <div class="trade-symbol">
                                                ${esc(trade.symbol)}
                                            </div>

                                            <div class="trade-direction ${directionClass}">
                                                ${direction}
                                            </div>

                                        </div>


                                        <div class="trade-metrics">

                                            <div class="trade-metric">
                                                <div class="trade-metric-label">
                                                    Entry
                                                </div>

                                                <div class="trade-metric-value">
                                                    ${formatTradePrice(
                                                        trade.entry_price
                                                    )}
                                                </div>
                                            </div>


                                            <div class="trade-metric">
                                                <div class="trade-metric-label">
                                                    Stop
                                                </div>

                                                <div class="trade-metric-value">
                                                    ${formatTradePrice(
                                                        trade.stop_price
                                                    )}
                                                </div>
                                            </div>


                                            <div class="trade-metric">
                                                <div class="trade-metric-label">
                                                    Target
                                                </div>

                                                <div class="trade-metric-value">
                                                    ${formatTradePrice(
                                                        trade.target_price
                                                    )}
                                                </div>
                                            </div>


                                            <div class="trade-metric">
                                                <div class="trade-metric-label">
                                                    Position
                                                </div>

                                                <div class="trade-metric-value">
                                                    $${positionNotional.toFixed(2)}
                                                </div>
                                            </div>

                                        </div>


                                        <div class="trade-secondary-metrics">

                                            <div class="trade-metric">
                                                <div class="trade-metric-label">
                                                    Quantity
                                                </div>

                                                <div class="trade-metric-value">
                                                    ${quantity.toFixed(4)}
                                                    ${esc(trade.symbol)}
                                                </div>
                                            </div>


                                            <div class="trade-metric">
                                                <div class="trade-metric-label">
                                                    Paper Risk
                                                </div>

                                                <div class="trade-metric-value">
                                                    $${riskAmount.toFixed(2)}
                                                    / ${riskPct.toFixed(1)}%
                                                </div>
                                            </div>


                                            <div class="trade-metric">
                                                <div class="trade-metric-label">
                                                    Risk / Reward
                                                </div>

                                                <div class="trade-metric-value">
                                                    1 : ${riskReward.toFixed(1)}
                                                </div>
                                            </div>

                                        </div>


                                        <div class="trade-meta">

                                            Confidence:
                                            <strong>
                                                ${confidence}
                                            </strong>

                                            &nbsp;&nbsp;|&nbsp;&nbsp;

                                            Anomaly:
                                            <strong>
                                                ${anomaly}/100
                                            </strong>

                                            &nbsp;&nbsp;|&nbsp;&nbsp;

                                            Signal age:
                                            <strong class="${ageClass}">
                                                ${signalAge}s
                                            </strong>

                                        </div>


                                        <div class="trade-checks">

                                            ${reasons.map(
                                                reason => `
                                                    <span class="trade-check">
                                                        ${esc(reason)}
                                                    </span>
                                                `
                                            ).join("")}

                                        </div>

                                        </div>
                                `;
                

                            }).join("");
                    }
                }



                // ==========================================
                // SIGNAL JOURNAL
                // ==========================================
                const outcomeBadge = value => {

                    const classMap = {
                        "WIN": "journal-win",
                        "LOSS": "journal-loss",
                        "PENDING": "journal-pending",
                        "NO DATA": "journal-no-data",
                        "N/A": "journal-na"
                    };

                    const cssClass =
                        classMap[value] || "journal-na";

                    return `
                        <span class="journal-badge ${cssClass}">
                            ${value}
                        </span>
                    `;
                };


                const directionBadge = value => {

                    const classMap = {
                        "BULLISH": "journal-bullish",
                        "BEARISH": "journal-bearish",
                        "MIXED": "journal-mixed"
                    };

                    const cssClass =
                        classMap[value] || "journal-na";

                    return `
                        <span class="${cssClass}">
                            ${value}
                        </span>
                    `;
                };
                const journalBody =
                    document.getElementById("signal-journal");

                if (journalBody) {

                    const journal = data.journal || [];

                    if (journal.length === 0) {

                        journalBody.innerHTML = `
                            <tr>
                                <td colspan="9" class="journal-empty">
                                    No signal history yet.
                                </td>
                            </tr>
                        `;

                    } else {

                        journalBody.innerHTML = journal.map(entry => {

                            const detectedTime = entry.detected_at
                                ? new Date(
                                    entry.detected_at * 1000
                                ).toLocaleString()
                                : "—";

                            const direction =
                                entry.direction || "N/A";

                            const evidence =
                                entry.direction_reasons || "—";

                            return `
                                <tr>
                                    <td>${detectedTime}</td>

                                    <td class="journal-symbol">
                                        ${esc(entry.symbol)}
                                    </td>

                                    <td>
                                        ${directionBadge(direction)}
                                    </td>

                                    <td>
                                        ${entry.anomaly_score}
                                    </td>

                                    <td class="journal-evidence">
                                        ${evidence}
                                    </td>

                                    <td>${outcomeBadge(entry.outcome_5m)}</td>
                                    <td>${outcomeBadge(entry.outcome_15m)}</td>
                                    <td>${outcomeBadge(entry.outcome_30m)}</td>
                                    <td>${outcomeBadge(entry.outcome_60m)}</td>
                                </tr>
                            `;

                        }).join("");
                    }
                }

                const performance =
                    data.performance;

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

                const marketBody =
                    document.getElementById(
                        "live-market-body"
                    );

                if (marketBody) {

                    const markets = data.markets || [];

                    if (markets.length === 0) {

                        marketBody.innerHTML = `
                            <tr>
                                <td colspan="8">
                                    No live markets available.
                                </td>
                            </tr>
                        `;

                    } else {

                        marketBody.innerHTML = markets.map(
                            market => {

                                const price =
                                    market.price !== null
                                    && market.price !== undefined
                                        ? "$" + Number(
                                            market.price
                                        ).toFixed(6)
                                        : "-";

                                const trades =
                                    market.trades ?? 0;

                                const buyPct =
                                    market.buy_pct !== null
                                    && market.buy_pct !== undefined
                                        ? Number(
                                            market.buy_pct
                                        ).toFixed(1) + "%"
                                        : "-";

                                const move =
                                    market.price_change_pct !== null
                                    && market.price_change_pct !== undefined
                                        ? (
                                            Number(
                                                market.price_change_pct
                                            ) >= 0
                                                ? "+"
                                                : ""
                                        )
                                        + Number(
                                            market.price_change_pct
                                        ).toFixed(3)
                                        + "%"
                                        : "-";

                                const range =
                                    market.range_pct !== null
                                    && market.range_pct !== undefined
                                        ? Number(
                                            market.range_pct
                                        ).toFixed(3) + "%"
                                        : "-";

                                const source =
                                    market.source || "UNKNOWN";

                                const readiness =
                                    market.readiness || "UNKNOWN";

                                const sourceClass =
                                    source === "CORE"
                                        ? "source-core"
                                        : source === "PROMOTED"
                                            ? "source-promoted"
                                            : "source-activity";

                                const readinessClass =
                                    readiness === "LIVE READY"
                                        ? "readiness-ready"
                                        : readiness.startsWith("WARMING")
                                            ? "readiness-warming"
                                            : "readiness-unknown";
                                return `
                                    <tr id="market-${esc(market.symbol)}">

                                        <td>
                                            <strong>
                                                ${esc(market.symbol)}
                                            </strong>
                                        </td>

                                        <td>
                                            <span class="watchlist-badge ${sourceClass}">
                                                ${source}
                                            </span>
                                        </td>

                                        <td>
                                            <span class="watchlist-badge ${readinessClass}">
                                                ${readiness}
                                            </span>
                                        </td>

                                        <td class="market-price">
                                            ${price}
                                        </td>

                                        <td class="market-trades">
                                            ${trades}
                                        </td>

                                        <td class="market-buy">
                                            ${buyPct}
                                        </td>

                                        <td class="market-move">
                                            ${move}
                                        </td>

                                        <td class="market-range">
                                            ${range}
                                        </td>

                                    </tr>
                                `;
                            }
                        ).join("");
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



        async function refreshDiscovery() {
            const body = document.getElementById("discovery-movers-body");
            const freshness = document.getElementById("discovery-freshness");

            try {
                const response = await fetch("/api/discovery/movers", {
                    cache: "no-store"
                });

                if (!response.ok) {
                    throw new Error("Discovery API returned " + response.status);
                }

                const data = await response.json();

                if (!data.ok) {
                    throw new Error(data.error || "Discovery unavailable");
                }

                const ageMinutes = Math.round((data.age_seconds || 0) / 60);
                freshness.textContent = data.stale
                    ? " | STALE DATA ? last snapshot " + ageMinutes + " min ago"
                    : " | Last snapshot " + ageMinutes + " min ago";

                freshness.style.color = data.stale ? "#ff8a80" : "#8fa8c2";

                body.replaceChildren();

                if (data.stale) {
                    const row = body.insertRow();
                    const cell = row.insertCell();
                    cell.colSpan = 7;
                    cell.textContent = "Discovery data is stale. Current signals are hidden.";
                    return;
                }

                if (!data.movers.length) {
                    const row = body.insertRow();
                    const cell = row.insertCell();
                    cell.colSpan = 7;
                    cell.textContent = "No qualifying early movers in the latest comparison.";
                    return;
                }

                for (const mover of data.movers) {
                    const row = body.insertRow();

                    const fields = [
                        mover.symbol + " ? " + mover.name,
                        mover.level,
                        "+" + Number(mover.change_pct).toFixed(2) + "%",
                        mover.move_1h == null
                            ? "N/A"
                            : Number(mover.move_1h).toFixed(2) + "%",
                        "$" + Number(mover.volume_24h).toLocaleString(),
                        mover.market_cap_rank ?? "N/A",
                        mover.interval_minutes + " min"
                    ];

                    for (const field of fields) {
                        const cell = row.insertCell();
                        cell.textContent = String(field);
                    }
                }
            } catch (error) {
                console.error("Discovery refresh failed:", error);
                freshness.textContent = " | Discovery unavailable";
                freshness.style.color = "#ff8a80";
                body.replaceChildren();
                const row = body.insertRow();
                const cell = row.insertCell();
                cell.colSpan = 7;
                cell.textContent = "Unable to load Discovery data.";
            }
        }

        refreshDiscovery();
        setInterval(refreshDiscovery, 30000);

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

def evaluate_journal_outcome(
    direction,
    market_return,
    detected_at,
    horizon_seconds
):
    # Horizon has not happened yet.
    maturity_time = detected_at + horizon_seconds

    if int(time.time()) < maturity_time:
        return "PENDING"

    # Horizon passed, but no usable market price exists.
    if market_return is None:
        return "NO DATA"

    # We have market data, but this observation
    # did not produce a directional prediction.
    if direction not in ("BULLISH", "BEARISH"):
        return "N/A"

    # Directional signal can be evaluated normally.
    return evaluate_outcome(
        direction,
        market_return
    )


def get_signal_journal(conn, limit=50):

    rows = conn.execute("""
    SELECT
        p.id,
        p.symbol,
        p.detected_at,
        p.window_start,
        p.reference_price,
        p.anomaly_score,
        p.trade_ratio,
        p.notional_ratio,
        p.range_ratio,
        p.buy_pct,
        p.price_change_pct,
        p.direction,
        p.direction_score,
        p.direction_reasons,

        p.return_5m,
        p.return_15m,
        p.return_30m,
        p.return_60m,

        a.confidence,
        a.status AS alert_status

    FROM paper_events p

    LEFT JOIN alerts a
        ON a.symbol = p.symbol
        AND a.window_start = p.window_start

    ORDER BY p.detected_at DESC

    LIMIT ?
""", (limit,)).fetchall()
    journal = []

    for row in rows:

        journal.append({
            "id": row["id"],
            "symbol": row["symbol"],
            "detected_at": row["detected_at"],
            "window_start": row["window_start"],
            "reference_price": row["reference_price"],
            "anomaly_score": row["anomaly_score"],
            "trade_ratio": row["trade_ratio"],
            "notional_ratio": row["notional_ratio"],
            "range_ratio": row["range_ratio"],
            "buy_pct": row["buy_pct"],
            "price_change_pct": row["price_change_pct"],
            "direction": row["direction"],
            "direction_score": row["direction_score"],
            "direction_reasons": row["direction_reasons"],

            "return_5m": row["return_5m"],
            "return_15m": row["return_15m"],
            "return_30m": row["return_30m"],
            "return_60m": row["return_60m"],

            "directional_return_5m": directional_return(
                row["direction"],
                row["return_5m"]
            ),
            "directional_return_15m": directional_return(
                row["direction"],
                row["return_15m"]
            ),
            "directional_return_30m": directional_return(
                row["direction"],
                row["return_30m"]
            ),
            "directional_return_60m": directional_return(
                row["direction"],
                row["return_60m"]
            ),

            "outcome_5m": evaluate_journal_outcome(
                row["direction"],
                row["return_5m"],
                row["detected_at"],
                5 * 60
            ),

            "outcome_15m": evaluate_journal_outcome(
                row["direction"],
                row["return_15m"],
                row["detected_at"],
                15 * 60
            ),

            "outcome_30m": evaluate_journal_outcome(
                row["direction"],
                row["return_30m"],
                row["detected_at"],
                30 * 60
            ),

            "outcome_60m": evaluate_journal_outcome(
                row["direction"],
                row["return_60m"],
                row["detected_at"],
                60 * 60
            ),

            "confidence": row["confidence"],
            "alert_status": row["alert_status"],
            "qualified": row["confidence"] is not None
        })

    return journal

def get_dashboard_data():

    with get_connection() as conn:

        market_rows = conn.execute("""
            SELECT
                lw.symbol,
                lw.source,
                lw.mark_price,
                lw.updated_at,

                mw.close_price,
                mw.trade_count,
                mw.buy_pct,
                mw.price_change_pct,
                mw.price_range_pct,
                mw.window_start,

                COALESCE(
                    aw.active_windows,
                    0
                ) AS active_windows

            FROM live_watchlist lw

            LEFT JOIN market_windows mw
                ON mw.id = (
                    SELECT mw2.id
                    FROM market_windows mw2
                    WHERE mw2.symbol = lw.symbol
                    ORDER BY mw2.window_start DESC
                    LIMIT 1
                )

            LEFT JOIN (
                SELECT
                    symbol,
                    COUNT(*) AS active_windows
                FROM market_windows
                WHERE trade_count > 0
                GROUP BY symbol
            ) aw
                ON aw.symbol = lw.symbol

            ORDER BY
                CASE lw.source
                    WHEN 'CORE' THEN 1
                    WHEN 'PROMOTED' THEN 2
                    ELSE 3
                END,
                lw.symbol
        """).fetchall()

    markets = []

    for row in market_rows:

        analysis = analyze_symbol(
            conn,
            row["symbol"]
        )

        active_windows = (
            row["active_windows"] or 0
        )

        markets.append({
            "symbol": row["symbol"],
            "source": row["source"],

            "price": (
                row["close_price"]
                if row["close_price"] is not None
                else row["mark_price"]
            ),

            "mark_price": row["mark_price"],

            "trades": (
                row["trade_count"]
                if row["trade_count"] is not None
                else 0
            ),

            "buy_pct": row["buy_pct"],
            "price_change_pct":
                row["price_change_pct"],
            "range_pct":
                row["price_range_pct"],
            "window_start":
                row["window_start"],

            "active_windows":
                active_windows,

            "required_windows": 5,

            "live_ready":
                active_windows >= 5,

            "readiness": (
                "LIVE READY"
                if active_windows >= 5
                else
                f"WARMING {active_windows}/5"
            ),

            "market_quality": (
                analysis["market_quality"]
                if analysis
                else "UNKNOWN"
            ),

            "active_window_pct": (
                analysis["active_window_pct"]
                if analysis
                else None
            ),

            "avg_active_trades": (
                analysis["avg_active_trades"]
                if analysis
                else None
            ),

            "baseline_observations": (
                analysis["baseline_observations"]
                if analysis
                else 0
            )
        })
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


def get_current_trade_decisions():

    decisions = generate_trade_decisions()

    actionable = []

    no_trade = []

    for decision in decisions:

        if (
            decision.get("actionable") is True
            and decision.get("decision")
            in ("LONG", "SHORT")
        ):

            proposal = decision.get(
                "proposal"
            ) or {}

            actionable.append({
                "symbol":
                    decision.get("symbol"),

                "decision":
                    decision.get("decision"),

                "confidence":
                    decision.get("confidence"),

                "anomaly_score":
                    decision.get("anomaly_score"),

                "signal_age":
                    decision.get("signal_age"),

                "reference_price":
                    decision.get("reference_price"),

                "entry_price":
                    proposal.get("entry_price"),

                "stop_price":
                    proposal.get("stop_price"),

                "target_price":
                    proposal.get("target_price"),

                "quantity":
                    proposal.get("quantity"),

                "position_notional":
                    proposal.get("position_notional"),

                "risk_amount":
                    proposal.get("risk_amount"),

                "risk_pct":
                    proposal.get("risk_pct"),

                "risk_reward_ratio":
                    proposal.get("risk_reward_ratio"),

                "reasons":
                    decision.get("reasons", []),
            })
        else:

            no_trade.append({
                "symbol":
                    decision.get("symbol"),

                "reason":
                    decision.get(
                        "reason",
                        "not actionable"
                    ),
            })

    return {
        "actionable": actionable,
        "actionable_count": len(actionable),
        "no_trade_count": len(no_trade),
    }


@app.route("/api/discovery/movers")
def api_discovery_movers():
    from datetime import datetime, timezone
    from pathlib import Path

    db = (
        Path(__file__).resolve().parent
        / "strategy_lab"
        / "discovery"
        / "discovery_research.db"
    )

    try:
        if not db.is_file():
            return jsonify(ok=False, error="Discovery database unavailable"), 503

        with sqlite3.connect(
            db.resolve().as_uri() + "?mode=ro",
            uri=True,
            timeout=5
        ) as conn:
            conn.execute("PRAGMA query_only=ON")

            latest = conn.execute(
                "SELECT MAX(observed_at) FROM discovery_snapshots"
            ).fetchone()[0]

            if latest is None:
                return jsonify(ok=True, movers=[], stale=True, latest=None)

            rows = conn.execute("""
                SELECT
                    c.coin_id, c.symbol, c.name, c.price,
                    p.price, c.volume_24h, c.move_1h,
                    c.market_cap_rank, c.observed_at - p.observed_at
                FROM discovery_snapshots c
                JOIN discovery_snapshots p
                  ON p.coin_id = c.coin_id
                 AND p.observed_at = (
                     SELECT MAX(x.observed_at)
                     FROM discovery_snapshots x
                     WHERE x.coin_id = c.coin_id
                       AND x.observed_at <= c.observed_at - 600
                       AND x.observed_at >= c.observed_at - 1800
                 )
                WHERE c.observed_at = ?
                  AND c.price > 0
                  AND p.price > 0
                  AND c.volume_24h >= 100000
            """, (latest,)).fetchall()

        now = datetime.now(timezone.utc).timestamp()
        age_seconds = max(0, int(now - latest))
        stale = age_seconds > 1800

        movers = []
        for coin_id, symbol, name, price, previous_price, volume, move_1h, rank, seconds in rows:
            change = (price / previous_price - 1) * 100
            if change < 3:
                continue

            level = (
                "EXTREME" if change >= 10
                else "STRONG" if change >= 5
                else "WATCH"
            )

            movers.append({
                "coin_id": coin_id,
                "symbol": symbol,
                "name": name,
                "change_pct": round(change, 2),
                "level": level,
                "move_1h": move_1h,
                "volume_24h": volume,
                "market_cap_rank": rank,
                "interval_minutes": round(seconds / 60, 1),
            })

        movers.sort(key=lambda item: item["change_pct"], reverse=True)

        return jsonify(
            ok=True,
            movers=movers[:25],
            latest=datetime.fromtimestamp(
                latest, timezone.utc
            ).isoformat(),
            age_seconds=age_seconds,
            stale=stale,
            comparable_assets=len(rows),
        )

    except (sqlite3.Error, OSError, ValueError) as error:
        app.logger.exception("Discovery API failed")
        return jsonify(ok=False, error="Discovery data unavailable"), 503


@app.route("/api/status")

def api_status():

    try:
        with sqlite3.connect(DB_FILE, timeout=5) as conn:
            conn.row_factory = sqlite3.Row

            rows = conn.execute("""
                SELECT
                    lw.symbol,
                    lw.source,
                    lw.mark_price,
                    lw.updated_at,

                    mw.close_price,
                    mw.trade_count,
                    mw.buy_pct,
                    mw.price_change_pct,
                    mw.price_range_pct,
                    mw.window_start,

                    COALESCE(
                        aw.active_windows,
                        0
                    ) AS active_windows

                FROM live_watchlist lw

                LEFT JOIN market_windows mw
                    ON mw.id = (
                        SELECT mw2.id
                        FROM market_windows mw2
                        WHERE mw2.symbol = lw.symbol
                        ORDER BY mw2.window_start DESC
                        LIMIT 1
                    )

                LEFT JOIN (
                    SELECT
                        symbol,
                        COUNT(*) AS active_windows
                    FROM market_windows
                    WHERE trade_count > 0
                    GROUP BY symbol
                ) aw
                    ON aw.symbol = lw.symbol

                ORDER BY
                    CASE lw.source
                        WHEN 'CORE' THEN 1
                        WHEN 'PROMOTED' THEN 2
                        ELSE 3
                    END,
                    lw.symbol
            """).fetchall()

            markets = []

            for row in rows:

                analysis = analyze_symbol(
                    conn,
                    row["symbol"]
                )

                active_windows = (
                    row["active_windows"] or 0
                )

                markets.append({
                    "symbol": row["symbol"],
                    "source": row["source"],

                    "price": (
                        row["close_price"]
                        if row["close_price"] is not None
                        else row["mark_price"]
                    ),

                    "mark_price": row["mark_price"],

                    "trades": (
                        row["trade_count"]
                        if row["trade_count"] is not None
                        else 0
                    ),

                    "buy_pct": row["buy_pct"],

                    "price_change_pct":
                        row["price_change_pct"],

                    "range_pct":
                        row["price_range_pct"],

                    "window_start":
                        row["window_start"],

                    "active_windows":
                        active_windows,

                    "required_windows": 5,

                    "live_ready":
                        active_windows >= 5,

                    "readiness": (
                        "LIVE READY"
                        if active_windows >= 5
                        else
                        f"WARMING {active_windows}/5"
                    ),

                    "market_quality": (
                        analysis["market_quality"]
                        if analysis
                        else "UNKNOWN"
                    ),

                    "active_window_pct": (
                        analysis["active_window_pct"]
                        if analysis
                        else None
                    ),

                    "avg_active_trades": (
                        analysis["avg_active_trades"]
                        if analysis
                        else None
                    ),

                    "baseline_observations": (
                        analysis["baseline_observations"]
                        if analysis
                        else 0
                    )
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

            journal = get_signal_journal(
                conn,
                limit=50
            )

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
        # ==========================================
        # PAPER PORTFOLIO STATUS
        # ==========================================

        try:
            portfolio = get_paper_portfolio_status()

            portfolio["risk_blocked"] = (
                portfolio["open_positions"]
                >= portfolio["max_open_positions"]
                or
                portfolio["current_open_risk"]
                >= portfolio["max_portfolio_risk_amount"]
            )

        except Exception as error:

            app.logger.exception(
                "Portfolio status read failed"
            )

            portfolio = {
                "error": str(error),
                "risk_blocked": True,
            }

        # ==========================================
        # OPEN PAPER POSITIONS
        # ==========================================

        try:
            open_positions = (
                get_open_paper_positions()
            )

        except Exception as error:

            app.logger.exception(
                "Open paper positions read failed"
            )

            open_positions = []
        
        try:
            trade_decisions = (
                get_current_trade_decisions()
            )

        except Exception as error:

            app.logger.exception(
                "Trade decision read failed"
            )

            trade_decisions = {
                "actionable": [],
                "actionable_count": 0,
                "no_trade_count": 0,
                "error": str(error),
            }
            
    return jsonify({
        "ok": True,
        "portfolio": portfolio,
        "open_positions": open_positions,
        "trade_decisions": trade_decisions,
        "alerts": alert_data,
        "market_count": len(markets),
        "paper_events": paper_events,
        "qualified_alerts": qualified_alerts,
        "markets": markets,
        "performance": performance,
        "journal": journal,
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
            strategy_panels_html=strategy_panels.PANEL_HTML,
            funding_panel_html=funding_panel.PANEL_HTML,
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