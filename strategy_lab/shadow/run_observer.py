"""Single-run entry point for Sentinel Shadow Mode observations."""

import argparse
import json
import logging
import sys

from strategy_lab.shadow.automatic_observer import collect_shadow_batch


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Collect one read-only Sentinel Shadow Mode batch"
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=10,
        help="Number of alerts to process (1-100)",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stderr,
    )

    try:
        result = collect_shadow_batch(batch_size=args.batch_size)
    except Exception:
        logging.exception("Shadow Mode collection failed")
        return 1

    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
