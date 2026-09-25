import asyncio
import time
from collections import defaultdict, deque
from injective_quants import ChainStreamClient, chain_stream_pb
from pyinjective.core.network import Network
from injective_quants.chain_stream import ChainStreamClient



# ==========================================
# SENTINEL CONFIGURATION
# ==========================================

WINDOW_SECONDS = 300  # 5 minutes

MARKETS = {
    "BTC": "0x0ee7ca44147bab6ec81ac293b5fe7915488e612af59964b2d663d6008d861dee",
    "ETH": "0xe9c90a90ec75194ba9693f12b58a88a06937599e00c2adbc565a7b1a6ffbe4ed",
    "INJ": "0x790aee464fbbd02cf4476444554c71d1225f7edfe15e6dc7f874c455fd883d31",
    "SOL": "0x291f404810c663e5fdd68b50454c1014760227842d420a2315f88311efe6ec41",
}

MARKET_BY_ID = {
    market_id: symbol
    for symbol, market_id in MARKETS.items()
}


# Each market gets its own rolling trade history
trades = defaultdict(deque)

seen_trade_ids = defaultdict(set)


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

    trades[symbol].append({
    "timestamp": now,
    "base_trade_id": base_trade_id,
    "price": price,
    "quantity": quantity,
    "is_buy": trade.get("isBuy", False),
    "liquidation": trade.get("isLiquidation", False),
    })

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

    print("Sentinel Multi-Market Scanner")
    print("Markets: BTC | ETH | INJ | SOL")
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