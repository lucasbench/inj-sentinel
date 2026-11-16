"""Dashboard panels for the active strategies (FC3 carry with its FC4 variant,
FC2 trend).

Read-only. It reads the FC3 bot's state and journal files and computes the FC2
position from the research database. It places nothing, loads no keys and
never touches sentinel_history.db. dashboard.py registers /api/strategies and
inserts PANEL_HTML at the top of the page.
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CARRY = ROOT / "strategy_lab" / "carry"
RESEARCH = ROOT / "strategy_lab" / "research"
for folder in (CARRY, RESEARCH):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

FC2_CACHE_SECONDS = 600
_fc2_cache = {"at": 0.0, "data": None}


def _journal(path):
    path = Path(path)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def fc3_status(state_path=None, journal_path=None, testnet_journal_path=None):
    import fc3_carry as fc
    import fc3_report as fr
    import fc3_testnet as ft

    journal = _journal(journal_path or fc.JOURNAL_PATH)
    if not journal:
        return {"ok": False, "message": "no daily runs yet"}
    state = fc.load_state(state_path or fc.STATE_PATH)
    last = journal[-1]
    b = fr.paper_breakdown(state, last["equity"])
    mid = (last["spot_bid"] + last["spot_ask"]) / 2
    held = state.perp_qty > 0
    # The signal is missing when a funding day is incomplete.
    signal = last.get("signal_apr")
    testnet = _journal(testnet_journal_path or ft.JOURNAL_PATH)
    tn_last = next((r for r in reversed(testnet) if r.get("broadcast")), None)
    tn_problem = None
    if tn_last:
        errors = [leg["error"] for leg in tn_last["legs"] if leg.get("error")]
        tn_problem = fr.short_error(errors[0], 80) if errors else None
    return {
        "ok": True,
        "status": "KILLED" if state.killed else ("HOLDING" if held else "FLAT"),
        "last_run": last["time"],
        "action": last["action"],
        "equity": b["equity"],
        "return_pct": last["return_pct"],
        "funding": b["funding"],
        "costs": b["trading_cost"] + b["fees"],
        "income": b["income"],
        "price_gap": b["price_gap"],
        "signal_apr": signal,
        "position_usd": state.spot_qty * mid if held else 0.0,
        "per_day": state.perp_qty * mid * signal / 365 if held and signal is not None else 0.0,
        "leverage": last["leverage"],
        "liquidation_price": last["liquidation_price"] if held else None,
        "days": len(journal),
        "review_date": fc.REVIEW_DATE,
        "testnet_last_run": tn_last["time"] if tn_last else None,
        "testnet_ok": tn_last is not None and tn_problem is None,
        "testnet_problem": tn_problem,
    }


def fc2_status(now=None):
    now = time.time() if now is None else now
    if _fc2_cache["data"] and now - _fc2_cache["at"] < FC2_CACHE_SECONDS:
        return _fc2_cache["data"]
    import fc2_trend as f2

    close, funding = f2.load_daily()
    held, daily = f2.ledger(close, funding)
    forward = daily[daily.index >= f2.FORWARD_START]
    summary = f2.summarize(forward)
    total = float((1 + forward).prod() - 1) * 100 if len(forward) else 0.0
    data = {
        "ok": True,
        "data_through": str(close.index.max().date()),
        "positions": {s: float(held.iloc[-1][s]) for s in f2.SYMBOLS},
        "forward_days": len(forward),
        "forward_pct": round(total, 2),
        "max_dd_pct": summary.get("max_dd_pct"),
        "verdict": f2.verdict(forward),
        "review_days": f2.REVIEW_AFTER_DAYS,
    }
    _fc2_cache.update(at=now, data=data)
    return data


def fc4_status(journal_path=None, fc3_journal_path=None):
    """FC4 (FC3 with rebalances never skipped for cost), from its journal only.

    Reads the journal and never loads FC4's state: fc4_carry.load_state creates
    the state file on first use, and a dashboard must not write anything."""
    import fc3_carry as fc
    import fc4_carry as f4

    journal = _journal(journal_path or f4.JOURNAL_PATH)
    if not journal:
        return {"ok": False, "message": f"no runs yet (forward start {f4.FORWARD_START})"}
    last = journal[-1]
    fc3 = _journal(fc3_journal_path or fc.JOURNAL_PATH)
    vs_fc3 = last["equity"] - fc3[-1]["equity"] if fc3 else None
    return {
        "ok": True,
        "last_run": last["time"],
        "action": last["action"],
        "equity": last["equity"],
        "return_pct": last["return_pct"],
        "leverage": last["leverage"],
        "days": len(journal),
        "forward_start": f4.FORWARD_START,
        "vs_fc3": vs_fc3,
    }


def strategies_status():
    out = {}
    for name, fn in (("fc3", fc3_status), ("fc4", fc4_status), ("fc2", fc2_status)):
        try:
            out[name] = fn()
        except Exception as error:   # one broken panel must not break the page
            out[name] = {"ok": False, "message": f"{type(error).__name__}: {error}"}
    return out


def register(app):
    from flask import jsonify

    @app.route("/api/strategies")
    def api_strategies():
        return jsonify(strategies_status())


PANEL_HTML = r"""
<style>
    .strategy-note { margin-top: 14px; font-size: 12px; color: #8b949e; }
    .strategy-note b { color: #c9d1d9; }
    .fc4-row { margin-top: 12px; padding-top: 12px; border-top: 1px solid #303842;
        font-size: 13px; color: #c9d1d9; }
    .fc4-row .fc4-label { color: #8b949e; letter-spacing: 1px; font-size: 11px;
        font-weight: bold; margin-right: 8px; }
    .retired-strategy { margin: 28px 0; border: 1px solid #303842; border-radius: 12px;
        background: #0d1117; padding: 14px 20px; }
    .retired-strategy > summary { cursor: pointer; color: #8b949e; font-size: 12px;
        letter-spacing: 1px; font-weight: bold; }
    .retired-strategy[open] > summary { margin-bottom: 8px; }
</style>

<div class="portfolio-panel" id="fc3-panel">
    <div class="portfolio-header">
        <div>
            <div class="portfolio-title">FC3 CARRY &middot; INJ FUNDING</div>
            <div class="portfolio-subtitle">
                Long INJ spot + short INJ perp, collects funding. Dry run on real
                mainnet prices, $500 paper. No real money.
            </div>
        </div>
        <div class="portfolio-status" id="fc3-status">CHECKING</div>
    </div>
    <div class="portfolio-metrics">
        <div class="portfolio-metric"><div class="portfolio-metric-label">Equity</div>
            <div class="portfolio-metric-value" id="fc3-equity">&mdash;</div></div>
        <div class="portfolio-metric"><div class="portfolio-metric-label">Funding earned</div>
            <div class="portfolio-metric-value" id="fc3-funding">&mdash;</div></div>
        <div class="portfolio-metric"><div class="portfolio-metric-label">Trading costs</div>
            <div class="portfolio-metric-value" id="fc3-costs">&mdash;</div></div>
        <div class="portfolio-metric"><div class="portfolio-metric-label">Net income</div>
            <div class="portfolio-metric-value" id="fc3-income">&mdash;</div></div>
        <div class="portfolio-metric"><div class="portfolio-metric-label">Funding rate (7d)</div>
            <div class="portfolio-metric-value" id="fc3-signal">&mdash;</div></div>
        <div class="portfolio-metric"><div class="portfolio-metric-label">Position each side</div>
            <div class="portfolio-metric-value" id="fc3-position">&mdash;</div></div>
        <div class="portfolio-metric"><div class="portfolio-metric-label">Expected per day</div>
            <div class="portfolio-metric-value" id="fc3-perday">&mdash;</div></div>
        <div class="portfolio-metric"><div class="portfolio-metric-label">Testnet mirror</div>
            <div class="portfolio-metric-value" id="fc3-testnet">&mdash;</div></div>
    </div>
    <div class="strategy-note" id="fc3-note"></div>
    <div class="fc4-row"><span class="fc4-label">FC4 VARIANT</span><span id="fc4-text">&mdash;</span></div>
</div>

<div class="portfolio-panel" id="fc2-panel">
    <div class="portfolio-header">
        <div>
            <div class="portfolio-title">FC2 TREND &middot; BTC / ETH</div>
            <div class="portfolio-subtitle">
                60-day trend, volatility-sized, rebalanced daily. Forward paper test.
                No real money.
            </div>
        </div>
        <div class="portfolio-status" id="fc2-status">CHECKING</div>
    </div>
    <div class="portfolio-metrics">
        <div class="portfolio-metric"><div class="portfolio-metric-label">BTC position</div>
            <div class="portfolio-metric-value" id="fc2-btc">&mdash;</div></div>
        <div class="portfolio-metric"><div class="portfolio-metric-label">ETH position</div>
            <div class="portfolio-metric-value" id="fc2-eth">&mdash;</div></div>
        <div class="portfolio-metric"><div class="portfolio-metric-label">Forward return</div>
            <div class="portfolio-metric-value" id="fc2-return">&mdash;</div></div>
        <div class="portfolio-metric"><div class="portfolio-metric-label">Forward days</div>
            <div class="portfolio-metric-value" id="fc2-days">&mdash;</div></div>
    </div>
    <div class="strategy-note" id="fc2-note"></div>
</div>

<script>
(function () {
    const $ = (id) => document.getElementById(id);
    const esc = (s) => String(s).replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
    const usd = (x) => (x < 0 ? "-$" : "+$") + Math.abs(x).toFixed(2);
    const tone = (el, x) => {
        el.classList.remove("portfolio-positive", "portfolio-negative");
        if (x > 0.005) el.classList.add("portfolio-positive");
        if (x < -0.005) el.classList.add("portfolio-negative");
    };
    const pill = (el, text, good) => {
        el.textContent = text;
        el.classList.remove("ready", "blocked");
        el.classList.add(good ? "ready" : "blocked");
    };
    const side = (x) => x > 0.001 ? "LONG " + (x * 100).toFixed(0) + "%"
        : x < -0.001 ? "SHORT " + (-x * 100).toFixed(0) + "%" : "FLAT";

    function renderFc3(d) {
        if (!d.ok) { pill($("fc3-status"), "NO DATA", false);
            $("fc3-note").textContent = d.message; return; }
        pill($("fc3-status"), d.status, d.status !== "KILLED");
        $("fc3-equity").textContent = "$" + d.equity.toFixed(2) + " (" +
            (d.return_pct >= 0 ? "+" : "") + d.return_pct.toFixed(2) + "%)";
        tone($("fc3-equity"), d.return_pct);
        $("fc3-funding").textContent = usd(d.funding); tone($("fc3-funding"), d.funding);
        $("fc3-costs").textContent = usd(d.costs); tone($("fc3-costs"), d.costs);
        $("fc3-income").textContent = usd(d.income); tone($("fc3-income"), d.income);
        $("fc3-signal").textContent = d.signal_apr === null ? "n/a"
            : (d.signal_apr * 100).toFixed(1) + "% / yr";
        $("fc3-position").textContent = d.position_usd ? "$" + d.position_usd.toFixed(0) : "none";
        $("fc3-perday").textContent = d.per_day ? "~$" + d.per_day.toFixed(2) : "$0.00";
        $("fc3-testnet").textContent = d.testnet_last_run ? (d.testnet_ok ? "OK" : "ISSUE") : "not run";
        tone($("fc3-testnet"), d.testnet_ok ? 1 : -1);
        let note = "Last daily run <b>" + esc(d.last_run.slice(0, 16).replace("T", " ")) +
            " UTC</b> (" + esc(d.action) + "), day " + d.days + ". Price gap between the legs " +
            usd(d.price_gap) + " (not income, not locked in).";
        if (d.liquidation_price) note += " Perp leverage " + esc(d.leverage) +
            "x, liquidation at $" + d.liquidation_price.toFixed(2) + ".";
        note += " Review <b>" + esc(d.review_date) + "</b>.";
        if (d.testnet_problem) note += " Testnet: " + esc(d.testnet_problem);
        $("fc3-note").innerHTML = note;
    }

    function renderFc4(d) {
        const label = "Same as FC3, but rebalances are never skipped for cost. ";
        if (!d.ok) { $("fc4-text").textContent = label + d.message + "."; return; }
        let text = label + "Equity <b>$" + d.equity.toFixed(2) + " (" +
            (d.return_pct >= 0 ? "+" : "") + d.return_pct.toFixed(2) + "%)</b>, day " + d.days +
            ", last run " + esc(d.last_run.slice(0, 10)) + " (" + esc(d.action) + "), leverage " +
            esc(d.leverage) + "x.";
        if (d.vs_fc3 !== null) text += " " + (Math.abs(d.vs_fc3) < 0.005 ? "Level with FC3."
            : "$" + Math.abs(d.vs_fc3).toFixed(2) + (d.vs_fc3 > 0 ? " ahead of" : " behind") + " FC3.");
        $("fc4-text").innerHTML = text;
    }

    function renderFc2(d) {
        if (!d.ok) { pill($("fc2-status"), "NO DATA", false);
            $("fc2-note").textContent = d.message; return; }
        pill($("fc2-status"), d.verdict.split(" ")[0], !d.verdict.startsWith("STOP"));
        $("fc2-btc").textContent = side(d.positions.BTC);
        $("fc2-eth").textContent = side(d.positions.ETH);
        $("fc2-return").textContent = (d.forward_pct >= 0 ? "+" : "") + d.forward_pct.toFixed(2) + "%";
        tone($("fc2-return"), d.forward_pct);
        $("fc2-days").textContent = d.forward_days + " / " + d.review_days;
        $("fc2-note").innerHTML = "Data through <b>" + esc(d.data_through) + "</b>. " + esc(d.verdict) +
            ". Positions are a fraction of equity.";
    }

    async function refresh() {
        try {
            const d = await (await fetch("/api/strategies")).json();
            renderFc3(d.fc3); renderFc4(d.fc4); renderFc2(d.fc2);
        } catch (e) { pill($("fc3-status"), "OFFLINE", false); pill($("fc2-status"), "OFFLINE", false); }
    }
    refresh();
    setInterval(refresh, 60000);
})();
</script>
"""
