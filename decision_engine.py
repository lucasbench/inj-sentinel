import sqlite3
import time
from pathlib import Path
from paper_trading import (
    get_paper_settings,
    get_paper_portfolio_status,
)


DB_FILE = Path("sentinel_history.db")
WINDOW_SECONDS = 300
ACTIONABLE_SECONDS = 300
MIN_ACTIVE_WINDOWS = 5

# ==========================================
# PAPER PORTFOLIO DEFAULTS
# ==========================================

DEFAULT_PAPER_SETTINGS = {
    "account_balance": 100.00,
    "risk_per_trade_pct": 1.0,
    "max_portfolio_risk_pct": 5.0,
    "max_open_positions": 5,
    "stop_loss_pct": 1.0,
    "risk_reward_ratio": 2.0,
}


def get_connection():

    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row

    return conn

def get_live_readiness(symbol):

    with get_connection() as conn:

        row = conn.execute("""
            SELECT
                COUNT(*) AS active_windows

            FROM market_windows

            WHERE symbol = ?
              AND trade_count > 0
        """, (symbol,)).fetchone()

    active_windows = (
        row["active_windows"]
        if row
        else 0
    )

    return {
        "ready":
            active_windows
            >= MIN_ACTIVE_WINDOWS,

        "active_windows":
            active_windows,

        "required_windows":
            MIN_ACTIVE_WINDOWS,
    }

def load_latest_qualified_signals(conn):

    now = int(time.time())

    oldest_actionable_window = (
        now
        - WINDOW_SECONDS
        - ACTIONABLE_SECONDS
    )

    return conn.execute("""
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
            a.status

        FROM alerts a

        WHERE a.status = 'PAPER'
          AND a.window_start >= ?

        ORDER BY a.window_start DESC
    """, (
        oldest_actionable_window,
    )).fetchall()

def get_signal_age(signal):

    now = int(time.time())

    window_end = (
        signal["window_start"]
        + WINDOW_SECONDS
    )

    return max(
        0,
        now - window_end
    )


def calculate_trade_proposal(
    decision,
    entry_price,
    settings=None
):

    # ==========================================
    # LOAD RISK SETTINGS
    # ==========================================

    if settings is None:

        try:
            settings = get_paper_settings()

            portfolio = get_paper_portfolio_status()

            account_balance = float(
                portfolio["current_equity"]
            )

        except Exception:

            settings = DEFAULT_PAPER_SETTINGS

            account_balance = float(
                settings["account_balance"]
            )

    else:

        account_balance = float(
            settings["account_balance"]
        )

    # These values are required regardless of
    # whether settings came from SQLite,
    # defaults, or were supplied explicitly.

    risk_per_trade_pct = float(
        settings["risk_per_trade_pct"]
    )

    stop_loss_pct = float(
        settings["stop_loss_pct"]
    )

    risk_reward_ratio = float(
        settings["risk_reward_ratio"]
    )

    # ==========================================
    # BASIC VALIDATION
    # ==========================================

    if decision not in ("LONG", "SHORT"):
        return None

    if entry_price is None or entry_price <= 0:
        return None

    if account_balance <= 0:
        return None

    # ==========================================
    # RISK CALCULATION
    # ==========================================

    risk_amount = (
        account_balance
        * (risk_per_trade_pct / 100)
    )

    stop_distance = (
        entry_price
        * (stop_loss_pct / 100)
    )

    if stop_distance <= 0:
        return None

    quantity = (
        risk_amount
        / stop_distance
    )

    target_distance = (
        stop_distance
        * risk_reward_ratio
    )

    # ==========================================
    # PRICE LEVELS
    # ==========================================

    if decision == "LONG":

        stop_price = (
            entry_price
            - stop_distance
        )

        target_price = (
            entry_price
            + target_distance
        )

    else:

        stop_price = (
            entry_price
            + stop_distance
        )

        target_price = (
            entry_price
            - target_distance
        )

    position_notional = (
        quantity
        * entry_price
    )

    # ==========================================
    # TRADE PROPOSAL
    # ==========================================

    return {
        "entry_price": entry_price,
        "stop_price": stop_price,
        "target_price": target_price,

        "risk_amount": risk_amount,
        "risk_pct": risk_per_trade_pct,

        "quantity": quantity,
        "position_notional": position_notional,

        "risk_reward_ratio":
            risk_reward_ratio,
    }
def make_trade_decision(signal):

    reasons = []

    symbol = signal["symbol"]
    direction = signal["direction"]
    reference_price = signal["reference_price"]
    signal_age = get_signal_age(signal)

    live_readiness = get_live_readiness(
        symbol
    )

    # ------------------------------------------
    # BASIC SAFETY / DATA VALIDATION
    # ------------------------------------------
    if not live_readiness["ready"]:

        return {
            "alert_id": signal["id"],
            "symbol": symbol,
            "decision": "NO_TRADE",
            "actionable": False,
            "reason": (
                "live market warm-up "
                f"{live_readiness['active_windows']}/"
                f"{live_readiness['required_windows']} "
                "active windows"
            ),
            "live_active_windows":
                live_readiness["active_windows"],
        }


    if signal_age > ACTIONABLE_SECONDS:

        return {
            "alert_id": signal["id"],
            "symbol": symbol,
            "decision": "NO_TRADE",
            "reason": "signal expired",
            "signal_age": signal_age,
        }
    if reference_price is None or reference_price <= 0:

        return {
            "symbol": symbol,
            "decision": "NO_TRADE",
            "reason": "invalid reference price",
        }

    if direction not in ("BULLISH", "BEARISH"):

        return {
            "symbol": symbol,
            "decision": "NO_TRADE",
            "reason": "direction is not tradeable",
        }

    # ------------------------------------------
    # SIGNAL -> TRADE DIRECTION
    # ------------------------------------------

    if direction == "BULLISH":
        decision = "LONG"

    else:
        decision = "SHORT"

    proposal = calculate_trade_proposal(
    decision,
    reference_price
    )

    if proposal is None:

        return {
            "alert_id": signal["id"],
            "symbol": symbol,
            "decision": "NO_TRADE",
            "reason": "trade proposal calculation failed",
        }

    reasons.append("qualified signal")
    reasons.append("valid reference price")
    reasons.append("tradeable direction")

    return {
        "alert_id": signal["id"],
        "symbol": symbol,
        "window_start": signal["window_start"],

        "decision": decision,
        "actionable": True,
        "signal_age": signal_age,
        "proposal": proposal,

        "reference_price": reference_price,

        "direction": direction,
        "confidence": signal["confidence"],
        "anomaly_score": signal["anomaly_score"],

        "trade_ratio": signal["trade_ratio"],
        "notional_ratio": signal["notional_ratio"],
        "range_ratio": signal["range_ratio"],

        "reasons": reasons,
    }


def generate_trade_decisions():

    with get_connection() as conn:

        signals = load_latest_qualified_signals(conn)

    decisions = [
        make_trade_decision(signal)
        for signal in signals
    ]

    return decisions


def display_decisions(decisions):

    print()
    print("=" * 72)
    print("SENTINEL DECISION ENGINE")
    print("=" * 72)

    if not decisions:

        print()
        print("No qualified signals available.")
        return

    for decision in decisions:

        print()

        print(
            f"{decision['symbol']} | "
            f"{decision['decision']}"
        )

        print("-" * 40)

        if decision["decision"] == "NO_TRADE":

            print(
                f"Reason: "
                f"{decision['reason']}"
            )

            continue

        print(
            f"Reference:   "
            f"${decision['reference_price']:.6f}"
        )

        print(
            f"Direction:   "
            f"{decision['direction']}"
        )

        print(
            f"Confidence:  "
            f"{decision['confidence']}"
        )

        print(
            f"Anomaly:     "
            f"{decision['anomaly_score']}/100"
        )

        print(
            "Checks:      "
            + ", ".join(decision["reasons"])
        )
        proposal = decision["proposal"]

        print()
        print("TRADE PROPOSAL")
        print(
            f"Entry:       "
            f"${proposal['entry_price']:.6f}"
        )

        print(
            f"Stop:        "
            f"${proposal['stop_price']:.6f}"
        )

        print(
            f"Target:      "
            f"${proposal['target_price']:.6f}"
        )

        print(
            f"Quantity:    "
            f"{proposal['quantity']:.6f}"
        )

        print(
            f"Notional:    "
            f"${proposal['position_notional']:.2f}"
        )

        print(
            f"Risk:        "
            f"${proposal['risk_amount']:.2f} "
            f"({proposal['risk_pct']:.1f}%)"
        )

        print(
            f"Risk/Reward: "
            f"1:{proposal['risk_reward_ratio']:.1f}"
        )

    print()
    print("=" * 72)


def main():

    decisions = generate_trade_decisions()

    display_decisions(decisions)


if __name__ == "__main__":
    main()