import asyncio
import time
import sqlite3
from pathlib import Path
from collections import defaultdict, deque
from injective_quants import ChainStreamClient, chain_stream_pb
from pyinjective.core.network import Network
from pyinjective.async_client_v2 import AsyncClient
from injective_quants.chain_stream import ChainStreamClient



# ==========================================
# SENTINEL CONFIGURATION
# ==========================================

WINDOW_SECONDS = 300  # 5 minutes

# Sentinel will populate these automatically at startup
MARKETS = {}
MARKET_BY_ID = {}

# Start conservatively.
# We can increase this after validating the scanner.
MAX_MARKETS = 20

DB_FILE = Path("sentinel_history.db")

CRYPTO_SYMBOLS = {
    "BTC", "ETH", "INJ", "SOL",
    "BNB", "TIA", "OP", "LTC",
    "APT", "GRAM", "ZRO", "AVAX",
    "TAO", "WIF", "SEI", "LINK",
    "DOGE", "TRUMP", "ARB", "XMR",
    "ATOM", "HYPE", "AAVE", "XRP",
    "SUI", "PUMP", "ZEC",
}
#Add the database configuration
def initialize_database():

    with sqlite3.connect(DB_FILE) as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS market_windows (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                market_id TEXT NOT NULL,
                symbol TEXT NOT NULL,
                window_start INTEGER NOT NULL,
                window_end INTEGER NOT NULL,

                open_price REAL NOT NULL,
                close_price REAL NOT NULL,
                high_price REAL NOT NULL,
                low_price REAL NOT NULL,

                price_change_pct REAL NOT NULL,
                price_range_pct REAL NOT NULL,

                trade_count INTEGER NOT NULL,
                quantity REAL NOT NULL,
                notional REAL NOT NULL,

                liquidations INTEGER NOT NULL,

                UNIQUE(market_id, window_start)
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_market_windows_symbol_time
            ON market_windows(symbol, window_start)
        """)

        conn.commit()

    print(f"History database ready: {DB_FILE}")
#Create a completed-window writer

def save_market_window(symbol, window_trades):

    if not window_trades:
        return

    market_id = MARKETS.get(symbol)

    if not market_id:
        return

    prices = [
        trade["price"]
        for trade in window_trades
    ]

    quantities = [
        trade["quantity"]
        for trade in window_trades
    ]

    first_price = prices[0]
    last_price = prices[-1]

    high_price = max(prices)
    low_price = min(prices)

    price_change = (
        ((last_price - first_price) / first_price) * 100
        if first_price
        else 0
    )

    price_range = (
        ((high_price - low_price) / low_price) * 100
        if low_price
        else 0
    )

    quantity = sum(quantities)

    # Approximate traded USDC notional from
    # execution price × execution quantity.
    notional = sum(
        trade["price"] * trade["quantity"]
        for trade in window_trades
    )

    liquidations = sum(
        1
        for trade in window_trades
        if trade["liquidation"]
    )

    first_timestamp = window_trades[0]["timestamp"]

    window_start = (
        int(first_timestamp)
        // WINDOW_SECONDS
        * WINDOW_SECONDS
    )

    window_end = (
        window_start
        + WINDOW_SECONDS
    )

    with sqlite3.connect(DB_FILE) as conn:

        conn.execute("""
            INSERT OR IGNORE INTO market_windows (
                market_id,
                symbol,
                window_start,
                window_end,
                open_price,
                close_price,
                high_price,
                low_price,
                price_change_pct,
                price_range_pct,
                trade_count,
                quantity,
                notional,
                liquidations
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            market_id,
            symbol,
            window_start,
            window_end,
            first_price,
            last_price,
            high_price,
            low_price,
            price_change,
            price_range,
            len(window_trades),
            quantity,
            notional,
            liquidations
        ))

        conn.commit()

# Each market gets its own rolling trade history
trades = defaultdict(deque)
seen_trade_ids = defaultdict(set)
database_windows = defaultdict(list)
current_window_start = {}

async def discover_markets(network):

    global MARKETS
    global MARKET_BY_ID

    print("Discovering Injective markets...")

    client = AsyncClient(network)

    response = await client.fetch_chain_derivative_markets()

    candidates = []

    for item in response["markets"]:

        market = item["market"]

        if not market.get("isPerpetual"):
            continue

        if market.get("status") != "Active":
            continue

        ticker = market.get("ticker", "")
        market_id = market.get("marketId", "")

        if not ticker.endswith("/USDC PERP"):
            continue

        symbol = ticker.split("/")[0]

        # Crypto scanner only
        if symbol not in CRYPTO_SYMBOLS:
            continue

        mark_price_raw = item.get("markPrice", "0")

        try:
            mark_price = int(mark_price_raw) / 10**18
        except (ValueError, TypeError):
            continue

        if mark_price <= 0:
            continue

        candidates.append({
            "symbol": symbol,
            "ticker": ticker,
            "market_id": market_id,
            "mark_price": mark_price,
            "activity": 0,
        })

    # ------------------------------------------
    # FETCH AGGREGATE ACTIVITY
    # ------------------------------------------

    market_ids = [
        market["market_id"]
        for market in candidates
    ]

    volume_response = (
        await client.fetch_aggregate_market_volumes(
            market_ids=market_ids
        )
    )

    activity_by_id = {}

    for item in volume_response["volumes"]:

        market_id = item["marketId"]
        volume = item["volume"]

        try:
            maker = int(
                volume.get("makerVolume", "0")
            )

            taker = int(
                volume.get("takerVolume", "0")
            )

            activity = maker + taker

        except (ValueError, TypeError):
            activity = 0

        activity_by_id[market_id] = activity

    # Attach activity to each market
    for market in candidates:

        market["activity"] = activity_by_id.get(
            market["market_id"],
            0
        )

    # Highest activity first
    candidates.sort(
        key=lambda x: x["activity"],
        reverse=True
    )

    # ------------------------------------------
    # CORE + DYNAMIC WATCHLIST
    # ------------------------------------------

    core_symbols = [
        "BTC",
        "ETH",
        "INJ",
        "SOL",
    ]

    selected = []

    # Always include core markets
    for symbol in core_symbols:

        match = next(
            (
                market
                for market in candidates
                if market["symbol"] == symbol
            ),
            None
        )

        if match:
            selected.append(match)

    # Fill remaining slots using activity ranking
    for market in candidates:

        if len(selected) >= MAX_MARKETS:
            break

        already_selected = any(
            existing["market_id"]
            == market["market_id"]
            for existing in selected
        )

        if not already_selected:
            selected.append(market)

    MARKETS = {
        market["symbol"]: market["market_id"]
        for market in selected
    }

    MARKET_BY_ID = {
        market_id: symbol
        for symbol, market_id in MARKETS.items()
    }

    print(
        f"Eligible crypto perpetuals: "
        f"{len(candidates)}"
    )

    print(
        f"Markets selected: "
        f"{len(selected)}"
    )

    print("\n===== SENTINEL WATCHLIST =====")

    for number, market in enumerate(
        selected,
        start=1
    ):

        core = (
            "CORE"
            if market["symbol"] in core_symbols
            else "DYNAMIC"
        )

        print(
            f"{number:>2}. "
            f"{market['symbol']:<8} "
            f"${market['mark_price']:>12,.4f} "
            f"{core}"
        )

    print()

    # ------------------------------------------
    # Temporary selection
    #
    # We don't yet have liquidity ranking here.
    # Make sure our four known markets are included,
    # then fill the remaining slots.
    # ------------------------------------------

    priority = ["BTC", "ETH", "INJ", "SOL"]

    selected = []

    for symbol in priority:

        match = next(
            (
                market
                for market in candidates
                if market["symbol"] == symbol
            ),
            None
        )

        if match:
            selected.append(match)

    for market in candidates:

        if len(selected) >= MAX_MARKETS:
            break

        already_selected = any(
            existing["market_id"] == market["market_id"]
            for existing in selected
        )

        if not already_selected:
            selected.append(market)

    MARKETS = {
        market["symbol"]: market["market_id"]
        for market in selected
    }

    MARKET_BY_ID = {
        market_id: symbol
        for symbol, market_id in MARKETS.items()
    }

    print(
        
        f"{len(candidates)}"
    )

    print(
        f"Markets selected for monitoring: "
        f"{len(MARKETS)}"
    )

    

    for market in selected:

        print(
            f"{market['symbol']:<12} "
            f"${market['mark_price']:,.4f}"
        )

    print()
#Process DB window

def process_database_window(symbol, trade):

    trade_timestamp = int(trade["timestamp"])

    window_start = (
        trade_timestamp
        // WINDOW_SECONDS
        * WINDOW_SECONDS
    )

    # First trade we've seen for this market
    if symbol not in current_window_start:

        current_window_start[symbol] = window_start
        database_windows[symbol].append(trade)

        return

    active_window = current_window_start[symbol]

    # Still inside the same 5-minute bucket
    if window_start == active_window:

        database_windows[symbol].append(trade)
        return

    # We've entered a new bucket.
    # Save the completed previous one.
    if window_start > active_window:

        completed_trades = database_windows[symbol]

        if completed_trades:
            save_market_window(
                symbol,
                completed_trades
            )

        database_windows[symbol] = [trade]
        current_window_start[symbol] = window_start

# ==========================================
# TRADE PROCESSING
# ==========================================

def process_trade(trade):

    market_id = trade.get("marketId")

    if market_id not in MARKET_BY_ID:
        return

    symbol = MARKET_BY_ID[market_id]

    trade_id = trade.get("tradeId", "")

    if not trade_id:
        return

    base_trade_id = trade_id.rsplit("_", 1)[0]

    # Ignore the second side of the same matched trade
    if base_trade_id in seen_trade_ids[symbol]:
        return

    seen_trade_ids[symbol].add(base_trade_id)

    delta = trade.get("positionDelta", {})

    try:
        price = int(delta.get("executionPrice", 0)) / 10**18
        quantity = int(delta.get("executionQuantity", 0)) / 10**18
    except (ValueError, TypeError):
        return

    if price <= 0 or quantity <= 0:
        return

    now = time.time()

    trade_record = {
        "timestamp": now,
        "base_trade_id": base_trade_id,
        "price": price,
        "quantity": quantity,
        "is_buy": trade.get("isBuy", False),
        "liquidation": trade.get("isLiquidation", False),
    }

    # Add trade to live rolling window
    trades[symbol].append(trade_record)

    # Add trade to persistent 5-minute database window
    process_database_window(
        symbol,
        trade_record
    )

    # Remove trades older than the rolling window
    clean_old_trades(symbol)
    
def clean_old_trades(symbol):

        cutoff = time.time() - WINDOW_SECONDS

        while (
            trades[symbol]
            and trades[symbol][0]["timestamp"] < cutoff
        ):
            old_trade = trades[symbol].popleft()

            seen_trade_ids[symbol].discard(
                old_trade["base_trade_id"]
            )


def clean_old_trades(symbol):

    cutoff = time.time() - WINDOW_SECONDS

    while (
        trades[symbol]
        and trades[symbol][0]["timestamp"] < cutoff
    ):
        trades[symbol].popleft()


# ==========================================
# MARKET STATISTICS
# ==========================================

def calculate_stats(symbol):

    clean_old_trades(symbol)

    data = trades[symbol]

    if not data:
        return None

    prices = [t["price"] for t in data]
    quantities = [t["quantity"] for t in data]

    first_price = prices[0]
    last_price = prices[-1]

    price_change = (
        ((last_price - first_price) / first_price) * 100
        if first_price
        else 0
    )

    high = max(prices)
    low = min(prices)

    price_range = (
        ((high - low) / low) * 100
        if low
        else 0
    )

    total_volume = sum(quantities)

    buy_volume = sum(
        t["quantity"]
        for t in data
        if t["is_buy"]
    )

    sell_volume = total_volume - buy_volume

    buy_pressure = (
        (buy_volume / total_volume) * 100
        if total_volume
        else 0
    )

    liquidations = sum(
        1
        for t in data
        if t["liquidation"]
    )

    return {
        "symbol": symbol,
        "price": last_price,
        "change": price_change,
        "range": price_range,
        "volume": total_volume,
        "trades": len(data),
        "buy_pressure": buy_pressure,
        "buy_volume": buy_volume,
        "sell_volume": sell_volume,
        "liquidations": liquidations,
    }


# ==========================================
# SENTINEL ACTIVITY SCORE
# ==========================================

def calculate_score(stats):

    score = 0
    triggers = []

    change = abs(stats["change"])
    price_range = stats["range"]
    buy_pressure = stats["buy_pressure"]

    # Strong short-term movement
    if change >= 0.5:
        score += 20
        triggers.append("price movement")

    if change >= 1:
        score += 20

    # High intrawindow volatility
    if price_range >= 1:
        score += 20
        triggers.append("volatility")

    # Strong directional trade imbalance
# Only consider trade imbalance when we have
# enough observations to make it meaningful
    if stats["trades"] >= 10:

        if buy_pressure >= 70:
            score += 20
            triggers.append("buy pressure")

        elif buy_pressure <= 30:
            score += 20
            triggers.append("sell pressure")

    # Liquidations
    if stats["liquidations"] > 0:
        score += 20
        triggers.append("liquidations")

    return min(score, 100), triggers


# ==========================================
# DASHBOARD
# ==========================================

def print_dashboard():

    results = []

    for symbol in MARKETS:

        stats = calculate_stats(symbol)

        if stats is None:
            continue

        score, triggers = calculate_score(stats)

        stats["score"] = score
        stats["triggers"] = triggers

        results.append(stats)

    # Most unusual markets first
    results.sort(
        key=lambda x: x["score"],
        reverse=True
    )

    print("\n")
    print("=" * 94)
    print("                         SENTINEL MULTI-MARKET SCANNER")
    print("=" * 94)

    print(
        f"{'MARKET':<8}"
        f"{'PRICE':>14}"
        f"{'5M %':>10}"
        f"{'RANGE':>10}"
        f"{'TRADES':>10}"
        f"{'BUY %':>10}"
        f"{'SCORE':>10}"
    )

    print("-" * 94)

    for stats in results:

        print(
            f"{stats['symbol']:<8}"
            f"${stats['price']:>13,.4f}"
            f"{stats['change']:>+9.2f}%"
            f"{stats['range']:>9.2f}%"
            f"{stats['trades']:>10}"
            f"{stats['buy_pressure']:>9.1f}%"
            f"{stats['score']:>10}"
        )

    print("-" * 94)

    if results:

        leader = results[0]

        print(
            f"\nMost unusual market: "
            f"{leader['symbol']} "
            f"(score {leader['score']}/100)"
        )

        if leader["triggers"]:
            print(
                "Triggers: "
                + ", ".join(leader["triggers"])
            )

    print("=" * 94)
    print("Listening for Injective events...")


# ==========================================
# MAIN
# ==========================================

async def main():

    network = Network.mainnet()

    initialize_database()

    await discover_markets(network)

    print("Sentinel Multi-Market Scanner")
    print(
    "Markets: "
    + " | ".join(MARKETS.keys())
    )
    print("Rolling window: 5 minutes")
    print("Press CTRL+C to stop.\n")

    last_dashboard = 0

    async def callback(event):

        nonlocal last_dashboard

        for trade in event["derivativeTrades"]:
            process_trade(trade)

        now = time.time()

        if (
            event["derivativeTrades"]
            and now - last_dashboard >= 15
        ):
            print_dashboard()
            last_dashboard = now

    while True:

        client = ChainStreamClient(network)

        try:

            print("Connecting to Injective stream...")

            await client.listen(
                callback=callback,

                derivative_trades_filter=chain_stream_pb.TradesFilter(
                    market_ids=list(MARKETS.values())
                ),
            )

        except asyncio.CancelledError:
            raise

        except Exception as error:

            print("\n⚠ Injective stream disconnected.")
            print(f"Reason: {error}")
            print("Reconnecting in 5 seconds...\n")

            await asyncio.sleep(5)

        finally:

            try:
                await client.close()
            except Exception:
                pass

if __name__ == "__main__":

    try:
        asyncio.run(main())

    except KeyboardInterrupt:
        print("\nSentinel stopped.")