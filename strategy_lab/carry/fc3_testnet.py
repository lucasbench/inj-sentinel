"""
FC3-CARRY stage 2: mirror the dry-run bot's decisions on Injective TESTNET.

Reads the latest mainnet dry-run decision (fc3_journal.jsonl) and makes the
testnet wallet hold the same carry at a tiny size:
  - spot leg: real market orders on testnet INJ/USDT (fills against the
    testnet book)
  - perp leg: a post-only limit SELL that rests on the book, then cancel it.
    Testnet can't fill a realistic INJ short: its INJ perp book trades far
    from the mark price (the oracle follows real INJ), and it is margined in
    a USDC the faucet doesn't give out. So the probe runs on TIA/USDT PERP,
    margined in the wallet's test USDT, and checks derivative order
    encoding, margin, placement, querying and cancelling. The INJ perp
    order itself passes simulation up to the funds check.

TESTNET ONLY. Hard limits (checked before signing and again on the
simulated transaction): chain injective-888, the dedicated testnet wallet,
two whitelisted markets, <= 1.50 USD per order, <= 0.01 INJ gas, and the
emergency stop file. Nothing is broadcast without --broadcast.

    .venv\\Scripts\\python.exe strategy_lab\\carry\\fc3_testnet.py              # simulate only
    .venv\\Scripts\\python.exe strategy_lab\\carry\\fc3_testnet.py --broadcast  # send to testnet
"""

import argparse
import asyncio
import json
import math
import sys
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from strategy_lab.testnet.safety import (  # noqa: E402
    EXPECTED_WALLET, MAX_FEE_INJ, MAX_ORDER_USDT)

DATA = ROOT / "strategy_lab" / "data"
DRY_RUN_JOURNAL = DATA / "fc3_journal.jsonl"
STATE_PATH = DATA / "fc3_testnet_state.json"
JOURNAL_PATH = DATA / "fc3_testnet_journal.jsonl"
STOP_FILE = ROOT / "strategy_lab" / "testnet" / "secrets" / "TRADING_STOPPED"

CHAIN_ID = "injective-888"
SPOT_MARKET = "0x0611780ba69656949525013d947713300f56c37b6175e02f26bffa495c3208fe"  # INJ/USDT
PERP_MARKET = "0xc90e8ea048b8fe5c3174d4d0386191765db699d2bf83d0cbaf07e15462115a15"  # TIA/USDT PERP
ALLOWED_MARKETS = {SPOT_MARKET: "INJ/USDT", PERP_MARKET: "TIA/USDT PERP"}
SPOT_QTY = Decimal("0.25")        # ~1.2 USDT at testnet prices; spot tick 0.001
PERP_PROBE_QTY = Decimal("0.1")   # TIA perp minimum quantity
LIMIT_BUFFER = Decimal("0.02")    # market-order worst price past top of book
SPOT_PRICE_TICK = Decimal("0.001")
PERP_PRICE_TICK = Decimal("0.001")
TARGET_LEVERAGE = Decimal("2")
GAS_MULTIPLIER = Decimal("1.3")
MARGIN_BUFFER = Decimal("1.05")    # probe margin headroom over the chain's mark check
FILL_CHECKS = 5                    # looks for the spot fill, 6 s apart
FILL_CHECK_SECONDS = 6
INJ_DECIMALS = 18
QUOTE_DECIMALS = 6


# ------------------------------------------------------------------ guard
class Blocked(RuntimeError):
    pass


def check_order(chain_id, wallet, market_id, quantity, price, margin=Decimal(0),
                fee_inj=Decimal(0), stop_file=STOP_FILE):
    """Raise Blocked unless the order is inside every stage-2 limit.
    Returns the order notional."""
    if Path(stop_file).exists():
        raise Blocked("emergency stop is active")
    if chain_id != CHAIN_ID:
        raise Blocked(f"wrong network {chain_id}: testnet only")
    if wallet != EXPECTED_WALLET:
        raise Blocked("unexpected wallet")
    if market_id not in ALLOWED_MARKETS:
        raise Blocked("market not whitelisted")
    values = [Decimal(str(v)) for v in (quantity, price, margin, fee_inj)]
    if not all(v.is_finite() for v in values):
        raise Blocked("non-finite value")
    quantity, price, margin, fee_inj = values
    if quantity <= 0 or price <= 0 or margin < 0:
        raise Blocked("quantity and price must be positive")
    notional = quantity * price
    if notional > MAX_ORDER_USDT:
        raise Blocked(f"notional {notional} above {MAX_ORDER_USDT} cap")
    if margin > notional:
        raise Blocked("margin above notional")
    if fee_inj > MAX_FEE_INJ:
        raise Blocked(f"gas fee {fee_inj} INJ above cap")
    return notional


def simulated_quote_spent(result, wallet=EXPECTED_WALLET):
    """Quote-token amount (any non-inj denom) the wallet spends in a simulation."""
    spent = Decimal(0)
    for event in result.get("result", {}).get("events", []):
        if event.get("type") != "coin_spent":
            continue
        attrs = {a.get("key"): a.get("value") for a in event.get("attributes", [])}
        amount = attrs.get("amount", "")
        if attrs.get("spender") != wallet or amount.endswith("inj"):
            continue
        digits = len(amount) - len(amount.lstrip("0123456789"))
        spent += Decimal(amount[:digits]) / Decimal(10) ** QUOTE_DECIMALS
    return spent


# --------------------------------------------------------------- planning
@dataclass
class Ledger:
    spot_qty: str = "0"           # INJ bought by this bot on testnet
    runs: int = 0
    last_probe_day: str = ""


def mainnet_decision(journal=DRY_RUN_JOURNAL):
    """(held, record) from the latest dry-run decision."""
    lines = Path(journal).read_text().strip().splitlines() if Path(journal).exists() else []
    if not lines:
        raise Blocked("no dry-run decision yet")
    record = json.loads(lines[-1])
    return record.get("perp_short_qty", 0) > 0, record


def spot_order_plan(held, ledger_qty, best_bid, best_ask):
    """(side, qty, limit price) to make the testnet spot leg match, or None."""
    target = SPOT_QTY if held else Decimal(0)
    dq = target - ledger_qty
    if dq == 0:
        return None
    if dq > 0:
        price = (Decimal(str(best_ask)) * (1 + LIMIT_BUFFER)).quantize(SPOT_PRICE_TICK, rounding="ROUND_UP")
        return "BUY", dq, price
    price = (Decimal(str(best_bid)) * (1 - LIMIT_BUFFER)).quantize(SPOT_PRICE_TICK, rounding="ROUND_DOWN")
    return "SELL", -dq, price


def probe_price(best_bid, best_ask, quantity=PERP_PROBE_QTY):
    """Post-only SELL price that rests inside the spread: as high as possible
    (one tick under the ask) but under 95% of the notional cap. A higher price
    sits further from the bid and needs less margin against the mark price.
    None if that would not be above the best bid (it would cross)."""
    bid, ask = Decimal(str(best_bid)), Decimal(str(best_ask))
    price = min(ask - PERP_PRICE_TICK, MAX_ORDER_USDT * Decimal("0.95") / quantity)
    price = price.quantize(PERP_PRICE_TICK, rounding="ROUND_DOWN")
    return price if price > bid else None


def probe_margin(price, mark, initial_margin_ratio, quantity=PERP_PROBE_QTY):
    """Margin for the resting SELL. At least half the notional (2x), and enough
    to pass the chain's sell check: margin >= qty * ((1 + IMR) * mark - price),
    with a 5% buffer. The guard still refuses margin above the notional."""
    price, mark, imr = Decimal(str(price)), Decimal(str(mark)), Decimal(str(initial_margin_ratio))
    by_leverage = quantity * price / TARGET_LEVERAGE
    by_mark = quantity * ((1 + imr) * mark - price) * MARGIN_BUFFER
    return max(by_leverage, by_mark).quantize(Decimal("0.000001"), rounding="ROUND_UP")


def load_ledger(path=STATE_PATH):
    return Ledger(**json.loads(Path(path).read_text())) if Path(path).exists() else Ledger()


def save_ledger(ledger, path=STATE_PATH):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(asdict(ledger), indent=2))


# --------------------------------------------------------------- chain io
class Testnet:
    def __init__(self):
        import keyring
        from pyinjective.async_client_v2 import AsyncClient
        from pyinjective.composer_v2 import Composer
        from pyinjective.core.network import Network
        from pyinjective.indexer_client import IndexerClient
        from pyinjective.wallet import Address, PrivateKey

        self.network = Network.testnet()
        if self.network.chain_id != CHAIN_ID:
            raise Blocked("SDK testnet network is not injective-888")
        self.client = AsyncClient(self.network)
        self.indexer = IndexerClient(self.network)
        self.composer = Composer(network="testnet")
        secret = keyring.get_password("inj-sentinel-injective-testnet",
                                      "dedicated-testnet-wallet")
        if not secret:
            raise Blocked("testnet wallet key not found in keyring")
        self.key = PrivateKey.from_hex(secret)
        self.pub = self.key.to_public_key()
        if self.pub.to_address().to_acc_bech32() != EXPECTED_WALLET:
            raise Blocked("keyring key does not match the expected testnet wallet")
        self.subaccount = Address.from_acc_bech32(EXPECTED_WALLET).get_subaccount_id(0)
        self.sequence = None
        self.account_number = None

    async def top_of_book(self, market_id, derivative):
        if derivative:
            ob = (await self.indexer.fetch_derivative_orderbook_v2(market_id=market_id, depth=1))["orderbook"]
            scale = Decimal(10) ** -QUOTE_DECIMALS
        else:
            ob = (await self.indexer.fetch_spot_orderbook_v2(market_id=market_id, depth=1))["orderbook"]
            scale = Decimal(10) ** (INJ_DECIMALS - QUOTE_DECIMALS)
        bid = Decimal(ob["buys"][0]["price"]) * scale if ob["buys"] else None
        ask = Decimal(ob["sells"][0]["price"]) * scale if ob["sells"] else None
        return bid, ask

    async def perp_mark(self, market_id):
        """Chain mark price and initial margin ratio (chain values are x1e18)."""
        market = (await self.client.fetch_chain_derivative_market(market_id=market_id))["market"]
        one = Decimal(10) ** 18
        return (Decimal(market["markPrice"]) / one,
                Decimal(market["market"]["initialMarginRatio"]) / one)

    async def _signed(self, message, gas, fee_amount):
        from pyinjective.transaction import Transaction
        if self.sequence is None:
            account = await self.client.fetch_account(EXPECTED_WALLET)
            self.account_number = account.base_account.account_number
            self.sequence = account.base_account.sequence
        tx = Transaction(msgs=(message,), account_num=self.account_number,
                         sequence=self.sequence, chain_id=CHAIN_ID,
                         fee=[self.composer.coin(amount=fee_amount, denom="inj")], gas=gas)
        doc = tx.get_sign_doc(public_key=self.pub)
        if doc.chain_id != CHAIN_ID:
            raise Blocked("sign doc has the wrong chain id")
        return tx.get_tx_data(self.key.sign(doc.SerializeToString()), public_key=self.pub)

    async def send(self, message, market_id, quantity, price, margin, broadcast):
        """Simulate, re-check limits with the real gas and quote spend, and
        broadcast only if asked. Returns a result dict."""
        gas_price = await self.client.current_chain_gas_price()
        sim = await self.client.simulate(await self._signed(message, 2_000_000, 2_000_000 * gas_price))
        gas = math.ceil(Decimal(str(sim["gasInfo"]["gasUsed"])) * GAS_MULTIPLIER)
        fee_inj = Decimal(gas * gas_price) / Decimal(10) ** INJ_DECIMALS
        spent = simulated_quote_spent(sim)
        check_order(CHAIN_ID, EXPECTED_WALLET, market_id, quantity, price, margin, fee_inj)
        if spent > MAX_ORDER_USDT:
            raise Blocked(f"simulation spends {spent} quote, above cap")
        result = {"simulated": True, "gas": gas, "fee_inj": str(fee_inj),
                  "simulated_quote_spent": str(spent), "broadcast": False}
        if not broadcast:
            return result
        response = await self.client.broadcast_tx_sync_mode(
            await self._signed(message, gas, gas * gas_price))
        tx = response.get("txResponse", {})
        result.update({"broadcast": True, "tx_hash": tx.get("txhash"),
                       "code": tx.get("code", 0), "raw_log": tx.get("rawLog", "")[:300]})
        if tx.get("code", 0) == 0:
            self.sequence += 1
        else:
            self.sequence = None   # resync next time
        return result

    async def spot_fill(self, cid):
        trades = (await self.indexer.fetch_spot_trades(
            market_ids=[SPOT_MARKET], subaccount_ids=[self.subaccount], cid=cid)).get("trades", [])
        scale_p = Decimal(10) ** (INJ_DECIMALS - QUOTE_DECIMALS)
        scale_q = Decimal(10) ** -INJ_DECIMALS
        qty = sum(Decimal(t["price"]["quantity"]) * scale_q for t in trades)
        cost = sum(Decimal(t["price"]["quantity"]) * scale_q * Decimal(t["price"]["price"]) * scale_p
                   for t in trades)
        return qty, (cost / qty if qty else None)

    async def open_perp_orders(self):
        orders = await self.client.fetch_chain_trader_derivative_orders(
            market_id=PERP_MARKET, subaccount_id=self.subaccount)
        return orders.get("orders", [])


# -------------------------------------------------------------------- run
async def run(broadcast, journal=DRY_RUN_JOURNAL, state_path=STATE_PATH):
    now = datetime.now(timezone.utc)
    held, decision = mainnet_decision(journal)
    record = {"time": now.isoformat(timespec="seconds"), "broadcast": broadcast,
              "mainnet_decision_time": decision["time"],
              "mainnet_action": decision["action"], "mainnet_held": held, "legs": []}
    ledger = load_ledger(state_path)
    net = Testnet()

    # Spot leg: real market order on the testnet book.
    bid, ask = await net.top_of_book(SPOT_MARKET, derivative=False)
    plan = spot_order_plan(held, Decimal(ledger.spot_qty), bid, ask)
    leg = {"leg": "spot", "market": ALLOWED_MARKETS[SPOT_MARKET],
           "testnet_bid": str(bid), "testnet_ask": str(ask)}
    if plan is None:
        leg["action"] = "no change"
    else:
        side, qty, price = plan
        cid = uuid.uuid4().hex[:32]
        leg.update({"action": side, "quantity": str(qty), "limit_price": str(price), "cid": cid})
        try:
            check_order(CHAIN_ID, EXPECTED_WALLET, SPOT_MARKET, qty, price)
            message = net.composer.msg_create_spot_market_order(
                market_id=SPOT_MARKET, sender=EXPECTED_WALLET, subaccount_id=net.subaccount,
                fee_recipient=EXPECTED_WALLET, price=price, quantity=qty,
                order_type=side, cid=cid)
            leg.update(await net.send(message, SPOT_MARKET, qty, price, Decimal(0), broadcast))
            if leg.get("broadcast") and leg.get("code") == 0:
                # The indexer can lag the chain. A fill read too early
                # looks like zero, and the ledger would then drift from
                # the wallet and repeat the order the next night.
                filled, avg = Decimal(0), None
                for _ in range(FILL_CHECKS):
                    await asyncio.sleep(FILL_CHECK_SECONDS)
                    filled, avg = await net.spot_fill(cid)
                    if filled > 0:
                        break
                leg.update({"filled_qty": str(filled), "avg_price": str(avg)})
                sign = 1 if side == "BUY" else -1
                ledger.spot_qty = str(Decimal(ledger.spot_qty) + sign * filled)
                if filled == 0:
                    leg["error"] = ("no fill found for the broadcast spot order: "
                                    "check the wallet against the ledger")
        except Exception as error:
            leg["error"] = f"{type(error).__name__}: {str(error)[:300]}"
    record["legs"].append(leg)

    # Perp leg: rest a post-only limit SELL inside the spread, then cancel it.
    today = now.date().isoformat()
    leg = {"leg": "perp probe", "market": ALLOWED_MARKETS[PERP_MARKET]}
    perp_bid, perp_ask = (None, None)
    if held and ledger.last_probe_day != today:
        perp_bid, perp_ask = await net.top_of_book(PERP_MARKET, derivative=True)
    price = probe_price(perp_bid, perp_ask) if perp_bid and perp_ask else None
    if not held:
        leg["action"] = "none (mainnet flat)"
    elif ledger.last_probe_day == today:
        leg["action"] = "already probed today"
    elif price is None:
        leg["action"] = f"skipped: no room inside the testnet spread {perp_bid}/{perp_ask}"
    else:
        cid = uuid.uuid4().hex[:32]
        leg.update({"action": "limit SELL then cancel", "quantity": str(PERP_PROBE_QTY),
                    "price": str(price), "cid": cid})
        try:
            mark, imr = await net.perp_mark(PERP_MARKET)
            margin = probe_margin(price, mark, imr)
            leg.update({"mark_price": str(mark), "margin": str(margin)})
            if margin > PERP_PROBE_QTY * price:
                raise Blocked(f"margin {margin} needed at mark {mark} is above the order notional")
            check_order(CHAIN_ID, EXPECTED_WALLET, PERP_MARKET, PERP_PROBE_QTY, price, margin)
            message = net.composer.msg_create_derivative_limit_order(
                market_id=PERP_MARKET, sender=EXPECTED_WALLET, subaccount_id=net.subaccount,
                fee_recipient=EXPECTED_WALLET, price=price, quantity=PERP_PROBE_QTY,
                margin=margin, order_type="SELL_PO", cid=cid)
            leg["place"] = await net.send(message, PERP_MARKET, PERP_PROBE_QTY, price, margin, broadcast)
            if leg["place"].get("broadcast") and leg["place"].get("code") == 0:
                await asyncio.sleep(6)
                resting = [o for o in await net.open_perp_orders() if o.get("cid") == cid]
                leg["resting_on_book"] = bool(resting)
                cancel = net.composer.msg_cancel_derivative_order(
                    market_id=PERP_MARKET, sender=EXPECTED_WALLET, subaccount_id=net.subaccount,
                    is_buy=False, is_market_order=False, is_conditional=False, cid=cid)
                leg["cancel"] = await net.send(cancel, PERP_MARKET, PERP_PROBE_QTY, price, margin, True)
                await asyncio.sleep(6)
                leg["still_open_after_cancel"] = any(
                    o.get("cid") == cid for o in await net.open_perp_orders())
                ledger.last_probe_day = today
        except Exception as error:
            leg["error"] = f"{type(error).__name__}: {str(error)[:300]}"
    record["legs"].append(leg)

    ledger.runs += 1
    record["ledger_spot_qty"] = ledger.spot_qty
    if broadcast:
        save_ledger(ledger, state_path)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--broadcast", action="store_true",
                        help="send transactions to testnet (default: simulate only)")
    args = parser.parse_args()
    record = asyncio.run(run(args.broadcast))
    if args.broadcast:
        with open(JOURNAL_PATH, "a") as fh:
            fh.write(json.dumps(record) + "\n")
    print(json.dumps(record, indent=2))


if __name__ == "__main__":
    main()
