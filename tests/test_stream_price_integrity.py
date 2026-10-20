import ast
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "sentinel_scanner.py"


def test_trade_execution_requires_validation():
    """TRADE prices must be validated before managing paper positions."""
    tree = ast.parse(SOURCE.read_text(encoding="utf-8-sig"))

    process_trade = next(
        node for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "process_trade"
    )

    calls = [
        node.func.id
        for node in ast.walk(process_trade)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
    ]

    assert "update_live_paper_position" in calls

    assert "validate_streamed_trade_price" in calls, (
        "TRADE prices can currently reach paper-position management "
        "without an explicit validation call."
    )
import ast
from collections import defaultdict, deque
from pathlib import Path
from unittest.mock import Mock

SOURCE = Path(__file__).resolve().parents[1] / "sentinel_scanner.py"


def test_suspicious_kas_trade_cannot_manage_position():
    tree = ast.parse(SOURCE.read_text(encoding="utf-8-sig"))
    function = next(
        node for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "process_trade"
    )

    namespace = {
        "MARKET_BY_ID": {"kas-market": "KAS"},
        "seen_trade_ids": defaultdict(set),
        "trades": defaultdict(deque),
        "time": Mock(time=lambda: 1000),
        "record_market_price_observation": Mock(),
        "update_live_market_price": Mock(),
        "update_live_paper_position": Mock(return_value={"closed": False}),
        "process_database_window": Mock(),
        "clean_old_trades": Mock(),
        "validate_streamed_trade_price": Mock(
            return_value={"allowed": False, "reason": "SUSPICIOUS_PRICE"}
        ),
        "db_logger": Mock(),
    }

    isolated = ast.Module(body=[function], type_ignores=[])
    exec(compile(isolated, str(SOURCE), "exec"), namespace)

    namespace["process_trade"]({
        "marketId": "kas-market",
        "tradeId": "kas-test-1_0",
        "positionDelta": {
            "executionPrice": str(48 * 10**15),
            "executionQuantity": str(10**18),
        },
    })

    namespace["record_market_price_observation"].assert_called_once()
    namespace["update_live_paper_position"].assert_not_called()
    namespace["update_live_market_price"].assert_not_called()
    namespace["record_market_price_observation"].assert_called_once()
    namespace["process_database_window"].assert_called_once()
    namespace["clean_old_trades"].assert_called_once()
    namespace["process_database_window"].assert_called_once()
def test_validated_trade_can_manage_position():
    tree = ast.parse(SOURCE.read_text(encoding="utf-8-sig"))
    function = next(
        node for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "process_trade"
    )

    namespace = {
        "MARKET_BY_ID": {"kas-market": "KAS"},
        "seen_trade_ids": defaultdict(set),
        "trades": defaultdict(deque),
        "time": Mock(time=lambda: 1000),
        "record_market_price_observation": Mock(),
        "update_live_market_price": Mock(),
        "update_live_paper_position": Mock(return_value={"closed": False}),
        "process_database_window": Mock(),
        "clean_old_trades": Mock(),
        "validate_streamed_trade_price": Mock(
            return_value={"allowed": True, "reason": "VALIDATED"}
        ),
        "db_logger": Mock(),
    }

    isolated = ast.Module(body=[function], type_ignores=[])
    exec(compile(isolated, str(SOURCE), "exec"), namespace)

    namespace["process_trade"]({
        "marketId": "kas-market",
        "tradeId": "kas-valid-1_0",
        "positionDelta": {
            "executionPrice": str(39 * 10**15),
            "executionQuantity": str(10**18),
        },
    })

    namespace["validate_streamed_trade_price"].assert_called_once()
    namespace["update_live_paper_position"].assert_called_once_with(
        symbol="KAS",
        current_price=0.039,
        price_updated_at=1000,
        market_id="kas-market",
    )
