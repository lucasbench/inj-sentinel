"""Dashboard panel: funding rates on Injective compared with Hyperliquid.

Read-only. It reads the funding table of the research database
(strategy_lab/data/market_history.db) and nothing else. It places nothing,
loads no keys and never touches sentinel_history.db. dashboard.py registers
/api/funding and inserts PANEL_HTML below the strategy panels.

A funding rate is what perpetual longs pay shorts each hour (negative: shorts
pay longs). Rates here are annualized the same way as the FC3 signal: the mean
daily funding over complete UTC days, times 365.

This is a comparison, not a trading signal. A gap between venues is not
profit: collecting it needs a hedge on both venues, and costs, margin and
price differences between venues are not included (see EXP007).
"""
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "strategy_lab" / "data" / "market_history.db"

VENUES = ("INJECTIVE", "HYPERLIQUID")
SHORT_DAYS = 7
LONG_DAYS = 30
MIN_LONG_DAYS = 20            # complete days needed for the 30-day figure
MIN_HOURS_PER_DAY = 23        # a day counts when it has at least this many hourly prints
STALE_HOURS = 30              # funding is collected once a night; older means a run was missed
CACHE_SECONDS = 600
HOUR_MS = 3_600_000
_cache = {"at": 0.0, "data": None}


def load_rows(db_path, since_ms):
    """{(venue, symbol): [(funding_time_ms, rate), ...]} for both venues."""
    conn = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)
    try:
        rows = conn.execute(
            "SELECT venue, symbol, funding_time, rate FROM funding "
            "WHERE venue IN (?, ?) AND funding_time >= ? ORDER BY funding_time",
            (*VENUES, since_ms)).fetchall()
    finally:
        conn.close()
    grouped = {}
    for venue, symbol, ms, rate in rows:
        grouped.setdefault((venue, symbol), []).append((ms, rate))
    return grouped


def venue_stats(rows, now):
    """Annualized funding for one venue and coin from (ms, rate) rows."""
    sums, counts = {}, {}
    for ms, rate in rows:
        day = datetime.fromtimestamp(ms / 1000, timezone.utc).date()
        sums[day] = sums.get(day, 0.0) + rate
        counts[day] = counts.get(day, 0) + 1
    complete = {d: s for d, s in sums.items() if counts[d] >= MIN_HOURS_PER_DAY}
    today = now.date()

    def window(days):
        wanted = [today - timedelta(days=k) for k in range(1, days + 1)]
        return [complete[d] for d in wanted if d in complete]

    short, long = window(SHORT_DAYS), window(LONG_DAYS)
    newest_ms = max((ms for ms, _ in rows), default=None)
    age_hours = None if newest_ms is None else (now.timestamp() * 1000 - newest_ms) / HOUR_MS
    return {
        # All seven days must be present, as in the FC3 signal.
        "apr_7d": sum(short) / SHORT_DAYS * 365 if len(short) == SHORT_DAYS else None,
        "apr_30d": sum(long) / len(long) * 365 if len(long) >= MIN_LONG_DAYS else None,
        "days_30d": len(long),
        "last_print": None if newest_ms is None else datetime.fromtimestamp(
            newest_ms / 1000, timezone.utc).isoformat(timespec="minutes"),
        "age_hours": None if age_hours is None else round(age_hours, 1),
        "stale": age_hours is None or age_hours > STALE_HOURS,
    }


def funding_comparison(db_path=None, now=None):
    now = now or datetime.now(timezone.utc)
    db_path = Path(db_path or DB_PATH)
    if not db_path.exists():
        return {"ok": False, "message": "research database not found"}
    since_ms = int((now - timedelta(days=LONG_DAYS + 2)).timestamp() * 1000)
    grouped = load_rows(db_path, since_ms)
    symbols = sorted({symbol for _, symbol in grouped})
    coins = []
    for symbol in symbols:
        injective = venue_stats(grouped.get(("INJECTIVE", symbol), []), now)
        hyperliquid = venue_stats(grouped.get(("HYPERLIQUID", symbol), []), now)
        if injective["apr_7d"] is None and hyperliquid["apr_7d"] is None:
            continue    # no longer collected on either venue: nothing current to show
        both = injective["apr_7d"] is not None and hyperliquid["apr_7d"] is not None
        coins.append({
            "symbol": symbol,
            "injective": injective,
            "hyperliquid": hyperliquid,
            # Positive: Injective longs pay more than Hyperliquid longs.
            "gap_7d": injective["apr_7d"] - hyperliquid["apr_7d"] if both else None,
        })
    if not coins:
        return {"ok": False, "message": "no coin has seven complete days of recent funding"}
    # Coins with both venues first, largest gap on top.
    coins.sort(key=lambda c: (c["gap_7d"] is None, -abs(c["gap_7d"] or 0.0), c["symbol"]))
    return {
        "ok": True,
        "as_of": now.isoformat(timespec="minutes"),
        "stale_hours": STALE_HOURS,
        "coins": coins,
    }


def cached_comparison():
    now = time.time()
    if _cache["data"] and now - _cache["at"] < CACHE_SECONDS:
        return _cache["data"]
    data = funding_comparison()
    _cache.update(at=now, data=data)
    return data


def register(app):
    from flask import jsonify

    @app.route("/api/funding")
    def api_funding():
        try:
            return jsonify(cached_comparison())
        except Exception as error:   # a broken panel must not break the page
            return jsonify({"ok": False, "message": f"{type(error).__name__}: {error}"})


PANEL_HTML = r"""
<style>
    .funding-table { width: 100%; border-collapse: collapse; margin-top: 14px; font-size: 14px; }
    .funding-table th { text-align: right; padding: 8px 10px; color: #8b949e; font-size: 11px;
        letter-spacing: 1px; text-transform: uppercase; font-weight: 600;
        border-bottom: 1px solid #303842; }
    .funding-table td { text-align: right; padding: 9px 10px; border-bottom: 1px solid #21262d;
        font-variant-numeric: tabular-nums; }
    .funding-table th:first-child, .funding-table td:first-child { text-align: left; }
    .funding-table td:first-child { font-weight: bold; }
    .funding-table tr:last-child td { border-bottom: none; }
    .funding-muted { color: #8b949e; }
    .funding-stale { color: #f0b429; }
    .funding-scroll { overflow-x: auto; }
</style>

<div class="portfolio-panel" id="funding-panel">
    <div class="portfolio-header">
        <div>
            <div class="portfolio-title">FUNDING &middot; INJECTIVE vs HYPERLIQUID</div>
            <div class="portfolio-subtitle">
                What perpetual longs pay shorts, as a yearly rate. Read-only comparison of
                collected data. Not a trading signal.
            </div>
        </div>
        <div class="portfolio-status" id="funding-status">CHECKING</div>
    </div>
    <div class="funding-scroll">
        <table class="funding-table">
            <thead>
                <tr>
                    <th>Coin</th>
                    <th>Injective 7d</th>
                    <th>Hyperliquid 7d</th>
                    <th>Gap 7d</th>
                    <th>Injective 30d</th>
                    <th>Hyperliquid 30d</th>
                    <th>Newest data</th>
                </tr>
            </thead>
            <tbody id="funding-body"></tbody>
        </table>
    </div>
    <div class="strategy-note" id="funding-note"></div>
</div>

<script>
(function () {
    const $ = (id) => document.getElementById(id);
    const pct = (x) => (x > 0 ? "+" : x < 0 ? "−" : "") + Math.abs(x * 100).toFixed(1) + "%";

    function cell(row, text, className) {
        const td = document.createElement("td");
        td.textContent = text;
        if (className) td.className = className;
        row.appendChild(td);
        return td;
    }

    function rate(row, value) {
        if (value === null) return cell(row, "n/a", "funding-muted");
        return cell(row, pct(value),
            value > 0.0005 ? "portfolio-positive" : value < -0.0005 ? "portfolio-negative" : "");
    }

    function age(v) {
        if (v.age_hours === null) return "none";
        return v.age_hours < 48 ? Math.round(v.age_hours) + "h" : Math.round(v.age_hours / 24) + "d";
    }

    function render(d) {
        const status = $("funding-status");
        status.classList.remove("ready", "blocked");
        const body = $("funding-body");
        body.replaceChildren();
        if (!d.ok) {
            status.textContent = "NO DATA";
            status.classList.add("blocked");
            $("funding-note").textContent = d.message;
            return;
        }
        let stale = 0;
        for (const coin of d.coins) {
            const row = document.createElement("tr");
            cell(row, coin.symbol);
            rate(row, coin.injective.apr_7d);
            rate(row, coin.hyperliquid.apr_7d);
            rate(row, coin.gap_7d);
            rate(row, coin.injective.apr_30d);
            rate(row, coin.hyperliquid.apr_30d);
            const old = coin.injective.stale || coin.hyperliquid.stale;
            if (old) stale += 1;
            cell(row, "Injective " + age(coin.injective) + " · Hyperliquid " + age(coin.hyperliquid),
                old ? "funding-stale" : "funding-muted");
            body.appendChild(row);
        }
        status.textContent = stale ? "PARTLY STALE" : "UP TO DATE";
        status.classList.add(stale ? "blocked" : "ready");
        $("funding-note").textContent =
            "Positive: longs pay shorts. Gap = Injective minus Hyperliquid. " +
            "7d needs seven complete UTC days; 30d needs at least 20. " +
            "\"Newest data\" is the age of the latest collected rate on each venue; " +
            "it is collected once a night, and amber means older than " + d.stale_hours +
            " hours, so a nightly run was missed. " +
            "A gap is not profit: costs, margin and price differences between venues are not included.";
    }

    async function refresh() {
        try {
            render(await (await fetch("/api/funding")).json());
        } catch (e) {
            $("funding-status").textContent = "OFFLINE";
            $("funding-status").classList.add("blocked");
        }
    }
    refresh();
    setInterval(refresh, 300000);
})();
</script>
"""
