"""Dedicated Injective testnet wallet management. No transaction execution."""

import argparse
import sys

import keyring
from pyinjective.wallet import PrivateKey

SERVICE = "inj-sentinel-injective-testnet"
ACCOUNT = "dedicated-testnet-wallet"


def get_saved_key():
    return keyring.get_password(SERVICE, ACCOUNT)


def wallet_address(key):
    return key.to_public_key().to_address().to_acc_bech32()


def main():
    parser = argparse.ArgumentParser(description="Sentinel testnet wallet manager")
    parser.add_argument("action", choices=["create", "address", "status"])
    args = parser.parse_args()

    if args.action == "status":
        print("Wallet configured:", get_saved_key() is not None)
        return 0

    if args.action == "create":
        if get_saved_key() is not None:
            print("Wallet already exists. Refusing to overwrite.")
            return 1

        _, key = PrivateKey.generate()
        keyring.set_password(SERVICE, ACCOUNT, key.to_hex())

        print("Testnet wallet created.")
        print("Public address:", wallet_address(key))
        return 0

    saved = get_saved_key()
    if saved is None:
        print("No wallet configured. Run create first.")
        return 1

    key = PrivateKey.from_hex(saved)
    print("Public address:", wallet_address(key))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print("Wallet operation failed:", type(exc).__name__, file=sys.stderr)
        sys.exit(1)
