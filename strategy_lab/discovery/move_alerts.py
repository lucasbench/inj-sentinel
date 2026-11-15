"""
Big-move alerts: a Telegram message when a coin moves 10% or more, up or
down, within the last hour.

Checks the top 1,000 coins by market cap (CoinGecko public data, no API
key). Alerts only: it places no orders, loads no wallet key and never
touches the Sentinel databases. An alert is information, not a trading
signal.

Rules:
  - Move: CoinGecko's 1-hour price change, at or beyond +/-10%.
  - Coins with under $100,000 of 24-hour volume are ignored (thin coins
    jump on a single trade).
  - A coin is not repeated in the same direction for 6 hours. A reversal
    (up alert, then down 10%) is sent straight away.
  - One message per check, listing the biggest moves first.

The Telegram bot token and chat id are kept in Windows Credential Manager,
never in a file. First-time setup (two minutes):

    .venv\\Scripts\\python.exe strategy_lab\\discovery\\move_alerts.py --setup

Then:

    .venv\\Scripts\\python.exe strategy_lab\\discovery\\move_alerts.py            # check and alert
    .venv\\Scripts\\python.exe strategy_lab\\discovery\\move_alerts.py --dry-run  # print, send nothing
    .venv\\Scripts\\python.exe strategy_lab\\discovery\\move_alerts.py --test     # send a test message
"""

import argparse
import json
import math
import sys
import time
from pathlib import Path

import requests

BASE_DIR = Path(__file__).resolve().parent
STATE_PATH = BASE_DIR / "move_alerts_state.json"

MARKETS_URL = "https://api.coingecko.com/api/v3/coins/markets"
TELEGRAM_URL = "https://api.telegram.org/bot{token}/{method}"
HEADERS = {"User-Agent": "research-collector/1.0"}
PAGES = (1, 2, 3, 4)              # 4 x 250 = top 1,000 by market cap
PAGE_SIZE = 250
PAGE_PAUSE_SECONDS = 3
TIMEOUT = 25

THRESHOLD_PCT = 10.0
MIN_VOLUME_USD = 100_000
COOLDOWN_SECONDS = 6 * 3600
MAX_LINES = 15                    # coins listed in one message

KEYRING_SERVICE = "inj-sentinel-alerts"
TOKEN_ACCOUNT = "telegram-bot-token"
CHAT_ACCOUNT = "telegram-chat-id"


class AlertError(RuntimeError):
    """A failure that is safe to print: it never contains the bot token."""


# ------------------------------------------------------------------ data
def fetch_markets(get=requests.get, pause=time.sleep):
    assets = []
    for index, page in enumerate(PAGES):
        if index:
            pause(PAGE_PAUSE_SECONDS)
        response = get(MARKETS_URL, headers=HEADERS, timeout=TIMEOUT, params={
            "vs_currency": "usd", "order": "market_cap_desc",
            "per_page": PAGE_SIZE, "page": page, "sparkline": "false",
            "price_change_percentage": "1h",
        })
        if response.status_code == 429:
            raise AlertError("CoinGecko rate limit reached; will try again next run")
        if response.status_code != 200:
            raise AlertError(f"CoinGecko answered HTTP {response.status_code} on page {page}")
        rows = response.json()
        if not isinstance(rows, list):
            raise AlertError(f"CoinGecko page {page}: unexpected response")
        assets.extend(rows)
    return assets


def find_movers(assets, threshold=THRESHOLD_PCT, min_volume=MIN_VOLUME_USD):
    """Coins whose 1-hour change is at or beyond +/-threshold, biggest first."""
    movers, seen = [], set()
    for asset in assets:
        coin_id = asset.get("id")
        change = asset.get("price_change_percentage_1h_in_currency")
        volume = asset.get("total_volume") or 0
        price = asset.get("current_price")
        if not coin_id or coin_id in seen or change is None or not price:
            continue
        if abs(change) < threshold or volume < min_volume:
            continue
        seen.add(coin_id)
        movers.append({
            "id": coin_id,
            "symbol": str(asset.get("symbol") or "?").upper(),
            "name": asset.get("name") or coin_id,
            "change": float(change),
            "price": float(price),
            "volume": float(volume),
            "rank": asset.get("market_cap_rank"),
        })
    movers.sort(key=lambda m: -abs(m["change"]))
    return movers


def new_movers(movers, state, now):
    """Movers not already alerted in the same direction within the cooldown."""
    fresh = []
    for mover in movers:
        direction = "up" if mover["change"] > 0 else "down"
        last = state.get(mover["id"])
        if last and last["direction"] == direction and now - last["at"] < COOLDOWN_SECONDS:
            continue
        fresh.append(mover)
    return fresh


def remember(movers, state, now):
    for mover in movers:
        state[mover["id"]] = {"direction": "up" if mover["change"] > 0 else "down", "at": now}
    for coin_id in [c for c, last in state.items() if now - last["at"] >= COOLDOWN_SECONDS]:
        del state[coin_id]


# --------------------------------------------------------------- message
def money(value):
    if value >= 1:
        return f"${value:,.2f}"
    # Four significant digits, so a $0.00001234 coin is not shown as $0.00001.
    decimals = min(12, 3 - math.floor(math.log10(value)))
    return f"${value:.{decimals}f}"


def volume_text(value):
    for size, unit in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if value >= size:
            return f"${value / size:.1f}{unit}"
    return f"${value:.0f}"


def format_message(movers):
    lines = [f"Sentinel: {len(movers)} coin{'s' if len(movers) != 1 else ''} "
             f"moved {THRESHOLD_PCT:g}% or more in the last hour"]
    for mover in movers[:MAX_LINES]:
        arrow = "▲" if mover["change"] > 0 else "▼"
        rank = f"#{mover['rank']}" if mover["rank"] else "unranked"
        lines.append(f"{arrow} {mover['symbol']} {mover['change']:+.1f}%  "
                     f"{money(mover['price'])}  vol {volume_text(mover['volume'])}  "
                     f"{rank}  {mover['name']}")
    if len(movers) > MAX_LINES:
        lines.append(f"...and {len(movers) - MAX_LINES} more")
    lines.append("Price data: CoinGecko. Information only, not a trading signal.")
    return "\n".join(lines)


# -------------------------------------------------------------- telegram
def telegram_call(token, method, payload, post=requests.post):
    """Call the Telegram Bot API. Errors are re-raised without the request
    URL, because the URL contains the bot token."""
    try:
        response = post(TELEGRAM_URL.format(token=token, method=method),
                        json=payload, timeout=TIMEOUT)
    except requests.RequestException as error:
        raise AlertError(f"could not reach Telegram ({type(error).__name__})") from None
    try:
        body = response.json()
    except ValueError:
        body = {}
    if response.status_code != 200 or not body.get("ok"):
        reason = str(body.get("description") or f"HTTP {response.status_code}")
        raise AlertError(f"Telegram refused the request: {reason.replace(token, '***')}")
    return body.get("result")


def send_message(token, chat_id, text, post=requests.post):
    telegram_call(token, "sendMessage",
                  {"chat_id": chat_id, "text": text, "disable_web_page_preview": True}, post)


def latest_chat_id(token, post=requests.post):
    """Chat id of the newest message sent to the bot, or None."""
    updates = telegram_call(token, "getUpdates", {"timeout": 0}, post) or []
    for update in reversed(updates):
        chat = (update.get("message") or {}).get("chat") or {}
        if chat.get("id") is not None:
            return str(chat["id"])
    return None


def credentials():
    import keyring
    token = keyring.get_password(KEYRING_SERVICE, TOKEN_ACCOUNT)
    chat_id = keyring.get_password(KEYRING_SERVICE, CHAT_ACCOUNT)
    if not token or not chat_id:
        raise AlertError("Telegram is not set up yet. Run this script with --setup")
    return token, chat_id


def setup():
    import getpass

    import keyring
    print("Telegram setup for Sentinel alerts")
    print("1. In Telegram, open a chat with @BotFather and send /newbot.")
    print("   Follow its two questions. It replies with a bot token.")
    token = getpass.getpass("2. Paste the bot token here (it stays hidden): ").strip()
    if not token:
        raise AlertError("no token entered")
    bot = telegram_call(token, "getMe", {})
    print(f"   Token works: the bot is @{bot.get('username')}.")
    input("3. Open a chat with that bot in Telegram, send it any message, then press Enter here. ")
    chat_id = latest_chat_id(token)
    if chat_id is None:
        raise AlertError("the bot has received no message yet; send it one and run --setup again")
    keyring.set_password(KEYRING_SERVICE, TOKEN_ACCOUNT, token)
    keyring.set_password(KEYRING_SERVICE, CHAT_ACCOUNT, chat_id)
    send_message(token, chat_id, "Sentinel alerts are set up. You will get a message here "
                                 f"when a coin moves {THRESHOLD_PCT:g}% or more in an hour.")
    print("Done. A confirmation message was sent to your Telegram.")


# ----------------------------------------------------------------- state
def load_state(path=STATE_PATH):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {}


def save_state(state, path=STATE_PATH):
    tmp = Path(path).with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2))
    tmp.replace(path)


# ------------------------------------------------------------------- run
def run(dry_run=False, state_path=STATE_PATH, now=None, get=requests.get,
        post=requests.post, pause=time.sleep, creds=credentials):
    now = int(time.time()) if now is None else now
    token, chat_id = (None, None) if dry_run else creds()
    movers = find_movers(fetch_markets(get, pause))
    state = load_state(state_path)
    fresh = new_movers(movers, state, now)
    print(f"{len(movers)} coins at or beyond {THRESHOLD_PCT:g}% in the last hour, "
          f"{len(fresh)} not yet alerted")
    if not fresh:
        return 0
    text = format_message(fresh)
    if dry_run:
        print(text)
        return len(fresh)
    send_message(token, chat_id, text, post)
    # Saved only after the message went out, so a failed send is retried.
    remember(fresh, state, now)
    save_state(state, state_path)
    print("Alert sent.")
    return len(fresh)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--setup", action="store_true", help="store the Telegram bot token and chat")
    parser.add_argument("--test", action="store_true", help="send a test message")
    parser.add_argument("--dry-run", action="store_true", help="print the alert, send nothing")
    args = parser.parse_args()
    try:
        if args.setup:
            setup()
        elif args.test:
            token, chat_id = credentials()
            send_message(token, chat_id, "Sentinel alerts: test message.")
            print("Test message sent.")
        else:
            run(dry_run=args.dry_run)
    except AlertError as error:
        print(f"ALERT CHECK FAILED: {error}", file=sys.stderr)
        return 1
    except requests.RequestException as error:
        # Never print the exception text: a request URL can hold the token.
        print(f"ALERT CHECK FAILED: network error ({type(error).__name__})", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
