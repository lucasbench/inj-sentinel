from decimal import Decimal

CHAIN_ID = "injective-888"
MAX_ORDER_USDT = Decimal("1.50")
MAX_FEE_INJ = Decimal("0.01")
EXPECTED_WALLET = "inj1pdt3p884nytruq2l7ph4rxn9hh7ve4wxj6vvhl"


def validate_order(chain_id, wallet, price, quantity, fee_inj):
    price = Decimal(str(price))
    quantity = Decimal(str(quantity))
    fee_inj = Decimal(str(fee_inj))

    if chain_id != CHAIN_ID:
        raise ValueError("Wrong network: testnet only")

    if wallet != EXPECTED_WALLET:
        raise ValueError("Unexpected wallet")

    if not price.is_finite() or not quantity.is_finite() or not fee_inj.is_finite():
        raise ValueError("Non-finite transaction value")

    if price <= 0 or quantity <= 0:
        raise ValueError("Price and quantity must be positive")

    if fee_inj < 0 or fee_inj > MAX_FEE_INJ:
        raise ValueError("Network fee exceeds safety limit")

    notional = price * quantity

    if notional > MAX_ORDER_USDT:
        raise ValueError("Order exceeds testnet budget")

    return notional
