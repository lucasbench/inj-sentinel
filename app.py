import requests
from openai import OpenAI


# -----------------------------------------
# 1. GET CURRENT INJ MARKET DATA
# -----------------------------------------

def get_inj_market_data():
    url = "https://api.coingecko.com/api/v3/simple/price"

    params = {
        "ids": "injective-protocol",
        "vs_currencies": "usd",
        "include_24hr_change": "true",
        "include_24hr_vol": "true"
    }

    response = requests.get(url, params=params, timeout=10)
    response.raise_for_status()

    data = response.json()
    inj = data["injective-protocol"]

    return {
        "price": inj["usd"],
        "change_24h": inj["usd_24h_change"],
        "volume_24h": inj["usd_24h_vol"]
    }


# -----------------------------------------
# 2. GET INJ 7-DAY HISTORY
# -----------------------------------------

def get_inj_history():
    url = "https://api.coingecko.com/api/v3/coins/injective-protocol/market_chart"

    params = {
        "vs_currency": "usd",
        "days": "7"
    }

    response = requests.get(url, params=params, timeout=10)
    response.raise_for_status()

    return response.json()


# -----------------------------------------
# 3. CALCULATE INJ METRICS
# -----------------------------------------

def calculate_inj_metrics(history, current_volume):
    prices = history["prices"]
    volumes = history["total_volumes"]

    price_7d_ago = prices[0][1]
    latest_price = prices[-1][1]

    change_7d = (
        (latest_price - price_7d_ago)
        / price_7d_ago
    ) * 100

    volume_values = [item[1] for item in volumes]

    avg_volume_7d = sum(volume_values) / len(volume_values)

    volume_vs_avg = (
        (current_volume - avg_volume_7d)
        / avg_volume_7d
    ) * 100

    return {
        "change_7d": change_7d,
        "avg_volume_7d": avg_volume_7d,
        "volume_vs_avg": volume_vs_avg
    }


# -----------------------------------------
# 4. GET BTC MARKET CONTEXT
# -----------------------------------------

def get_btc_market_data():
    url = "https://api.coingecko.com/api/v3/simple/price"

    params = {
        "ids": "bitcoin",
        "vs_currencies": "usd",
        "include_24hr_change": "true"
    }

    response = requests.get(url, params=params, timeout=10)
    response.raise_for_status()

    data = response.json()

    return {
        "price": data["bitcoin"]["usd"],
        "change_24h": data["bitcoin"]["usd_24h_change"]
    }


# -----------------------------------------
# 5. AI MARKET ANALYSIS
# -----------------------------------------

def analyze_market(inj, metrics, btc):
    client = OpenAI()

    prompt = f"""
You are the market analysis engine for INJ Sentinel.

Analyze the following market data.

INJECTIVE (INJ)
Current price: ${inj["price"]:.2f}
24-hour change: {inj["change_24h"]:.2f}%
7-day change: {metrics["change_7d"]:.2f}%
24-hour volume: ${inj["volume_24h"]:,.2f}
7-day average volume: ${metrics["avg_volume_7d"]:,.2f}
Current volume vs 7-day average: {metrics["volume_vs_avg"]:+.2f}%

BITCOIN (BTC)
Current price: ${btc["price"]:,.2f}
24-hour change: {btc["change_24h"]:.2f}%

Analyze:

1. INJ's short-term price behavior.
2. INJ's 7-day trend.
3. Whether current trading volume is above or below its recent average.
4. How INJ is performing relative to Bitcoin today.
5. Important risks or unusual conditions.
6. What additional data would improve the analysis.

Do not predict future prices.
Do not provide investment advice.
Do not invent missing data.
Keep the analysis concise and easy to understand.
"""

    response = client.responses.create(
        model="gpt-5.6-luna",
        input=prompt
    )

    return response.output_text


# -----------------------------------------
# MAIN PROGRAM
# -----------------------------------------

try:

    inj = get_inj_market_data()

    history = get_inj_history()

    metrics = calculate_inj_metrics(
        history,
        inj["volume_24h"]
    )

    btc = get_btc_market_data()

    print("\n========== INJ SENTINEL ==========")

    print("\nINJECTIVE")
    print(f"Price:               ${inj['price']:.2f}")
    print(f"24h Change:           {inj['change_24h']:+.2f}%")
    print(f"7d Change:            {metrics['change_7d']:+.2f}%")

    print("\nVOLUME")
    print(f"24h Volume:           ${inj['volume_24h']:,.2f}")
    print(f"7d Average:           ${metrics['avg_volume_7d']:,.2f}")
    print(f"vs Average:           {metrics['volume_vs_avg']:+.2f}%")

    print("\nBITCOIN")
    print(f"BTC Price:            ${btc['price']:,.2f}")
    print(f"BTC 24h Change:       {btc['change_24h']:+.2f}%")

    print("\n========== AI ANALYSIS ==========")

    analysis = analyze_market(
        inj,
        metrics,
        btc
    )

    print(analysis)

except requests.RequestException as error:
    print("\nMarket data unavailable.")
    print(f"Error: {error}")

except (KeyError, ValueError, ZeroDivisionError) as error:
    print("\nUnexpected market data.")
    print(f"Error: {error}")

except Exception as error:
    print("\nINJ Sentinel encountered an error.")
    print(f"Error: {error}")