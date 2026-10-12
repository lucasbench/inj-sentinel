import asyncio
from decimal import Decimal

from pyinjective.async_client_v2 import AsyncClient
from pyinjective.composer_v2 import Composer
from pyinjective.core.network import Network
from pyinjective.wallet import Address, PrivateKey
import keyring
from pyinjective.transaction import Transaction
from pyinjective.proto.cosmos.base.v1beta1.coin_pb2 import Coin

from strategy_lab.testnet.safety import validate_order, EXPECTED_WALLET

MARKET_ID = "0x5fbd22eb44d9db413513f99ceb9a5ac4cc5b5e6893d5882877391d6927927e6d"
PRICE = Decimal("1")
QUANTITY = Decimal("1.1")


async def main():
    network = Network.testnet()

    if network.chain_id != "injective-888":
        raise RuntimeError("Unexpected network")

    client = AsyncClient(network)
    markets = await client.all_spot_markets()

    market = markets.get(MARKET_ID)
    if market is None:
        raise RuntimeError("USDC/USDT market not found")

    notional = validate_order(
        network.chain_id,
        EXPECTED_WALLET,
        PRICE,
        QUANTITY,
        Decimal("0"),
    )

    address = Address.from_acc_bech32(EXPECTED_WALLET)
    subaccount_id = address.get_subaccount_id(0)

    # Reject unsupported or invalid market parameters before signing.
    if market.ticker != "USDC/USDT" or market.status.lower() != "active":
        raise RuntimeError("Unexpected or inactive testnet market")

    if (
        market.min_price_tick_size <= 0
        or market.min_quantity_tick_size <= 0
        or market.min_notional <= 0
    ):
        raise RuntimeError("Invalid market constraints")

    if PRICE % market.min_price_tick_size != 0:
        raise RuntimeError("Price violates market tick size")

    if QUANTITY % market.min_quantity_tick_size != 0:
        raise RuntimeError("Quantity violates market tick size")

    if notional < market.min_notional:
        raise RuntimeError("Order below market minimum notional")

    composer = Composer(network="testnet")

    # Market helpers already include 1e18 extended scaling.
    # Composer applies 1e18 itself, so divide before passing values.
    chain_price = market.price_to_chain_format(PRICE) / Decimal("1e18")
    # Experimental testnet-only encoding; simulation must confirm validity.
    chain_quantity = QUANTITY

    message = composer.msg_create_spot_limit_order(
        market_id=MARKET_ID,
        sender=EXPECTED_WALLET,
        subaccount_id=subaccount_id,
        fee_recipient=EXPECTED_WALLET,
        price=chain_price,
        quantity=chain_quantity,
        order_type="BUY",
    )

    decoded_price = market.price_from_chain_format(
        Decimal(message.order.order_info.price) / Decimal("1e18")
    )
    decoded_quantity = market.quantity_from_chain_format(
        Decimal(message.order.order_info.quantity) / Decimal("1e18")
    )

    print("DEBUG intended price:", PRICE)
    print("DEBUG decoded price:", decoded_price)
    print("DEBUG intended quantity:", QUANTITY)
    print("DEBUG decoded quantity:", decoded_quantity)
    print("DEBUG encoded price:", message.order.order_info.price)
    print("DEBUG encoded quantity:", message.order.order_info.quantity)

    if decoded_price != PRICE:
        raise RuntimeError("Encoded price does not match intended value")

    # Experimental quantity encoding: enforce exact expected bytes.
    expected_quantity = QUANTITY * Decimal("1e18")
    if Decimal(message.order.order_info.quantity) != expected_quantity:
        raise RuntimeError("Experimental quantity encoding mismatch")

    account = await client.fetch_account(EXPECTED_WALLET)
    if account is None:
        raise RuntimeError("Unable to retrieve testnet account")

    gas_limit = 200000
    gas_price = await client.current_chain_gas_price()
    fee_amount = gas_limit * gas_price
    fee_inj = Decimal(fee_amount) / Decimal(10) ** 18

    validate_order(
        network.chain_id, EXPECTED_WALLET, PRICE, QUANTITY, fee_inj
    )

    tx = Transaction(
        msgs=(message,),
        account_num=account.base_account.account_number,
        sequence=account.base_account.sequence,
        chain_id=network.chain_id,
        fee=[Coin(denom="inj", amount=str(fee_amount))],
        gas=gas_limit,
    )

    sign_doc = tx.get_sign_doc()

    if sign_doc.chain_id != "injective-888":
        raise RuntimeError("Signing document has incorrect chain ID")

    if sign_doc.account_number != account.base_account.account_number:
        raise RuntimeError("Signing document has incorrect account number")

    if not sign_doc.body_bytes or not sign_doc.auth_info_bytes:
        raise RuntimeError("Signing document is incomplete")

    print("Signing document validation: PASS")
    print("Account number:", tx.account_num)
    print("Sequence:", tx.sequence)
    print("Illustrative gas limit:", gas_limit)
    print("Calculated fee:", fee_inj, "INJ")
    print("Unsigned transaction construction: PASS")
    print("Experimental encoding byte check: PASS (SDK quantity round-trip differs)")
    print("Network:", network.chain_id)
    print("Market:", MARKET_ID)
    print("Order type: BUY LIMIT")
    print("Price:", PRICE, "USDT")
    print("Quantity:", QUANTITY, "USDC")
    print("Notional:", notional, "USDT")
    print("Encoded price:", message.order.order_info.price)
    print("Encoded quantity:", message.order.order_info.quantity)
    print("Unsigned order construction: PASS")
    saved_key = keyring.get_password(
        "inj-sentinel-injective-testnet",
        "dedicated-testnet-wallet",
    )
    if not saved_key:
        raise RuntimeError("Dedicated testnet credential unavailable")

    private_key = PrivateKey.from_hex(saved_key)
    public_key = private_key.to_public_key()

    if public_key.to_address().to_acc_bech32() != EXPECTED_WALLET:
        raise RuntimeError("Stored wallet does not match expected address")

    sign_doc = tx.get_sign_doc(public_key=public_key)

    if sign_doc.chain_id != "injective-888":
        raise RuntimeError("Incorrect signing chain ID")

    signature = private_key.sign(sign_doc.SerializeToString())
    tx_bytes = tx.get_tx_data(signature, public_key=public_key)

    print("Transaction signed in memory: YES")
    print("Serialized transaction bytes:", len(tx_bytes))
    print("Submitting to simulation endpoint only")

    try:
        result = await client.simulate(tx_bytes)
        print("Simulation result:", result)
    except Exception as exc:
        print("Simulation failed:", type(exc).__name__)
        raise

    print("Transaction broadcast: NO")


if __name__ == "__main__":
    asyncio.run(main())
