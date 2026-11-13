import ast
import sqlite3
from pathlib import Path
from types import SimpleNamespace


def load_actual_scanner_function(database_path):
    """Load the real scanner function without starting the scanner."""
    source = Path("sentinel_scanner.py").read_text(encoding="utf-8")
    tree = ast.parse(source)

    function = next(
        node for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "load_open_position_markets"
    )

    module = ast.Module(body=[function], type_ignores=[])
    ast.fix_missing_locations(module)

    namespace = {
        "DB_FILE": database_path,
        "sqlite3": sqlite3,
        "db_logger": SimpleNamespace(
            warning=lambda *args: None, error=lambda *args: None),
    }

    exec(compile(module, "sentinel_scanner.py", "exec"), namespace)
    return namespace["load_open_position_markets"]


def test_open_position_market_mapping_must_be_unambiguous(tmp_path):
    db = tmp_path / "sentinel_test.db"

    with sqlite3.connect(db) as conn:
        conn.executescript("""
            CREATE TABLE paper_trades (
                symbol TEXT,
                market_id TEXT,
                status TEXT
            );

            CREATE TABLE market_promotions (
                symbol TEXT,
                market_id TEXT,
                injective_ticker TEXT
            );

            CREATE TABLE live_watchlist (
                symbol TEXT,
                market_id TEXT,
                ticker TEXT
            );

            INSERT INTO paper_trades VALUES
                ('KAS', 'market-A', 'OPEN'),
                ('INJ', NULL, 'OPEN');

            INSERT INTO market_promotions VALUES
                ('KAS', 'market-A', 'KAS/USDC PERP'),
                ('KAS', 'market-B', 'KAS/USDC PERP'),
                ('INJ', 'market-C', 'INJ/USDC PERP');

            INSERT INTO live_watchlist VALUES
                ('KAS', 'market-A', 'KAS/USDC PERP'),
                ('KAS', 'market-B', 'KAS/USDC PERP'),
                ('INJ', 'market-C', 'INJ/USDC PERP');
        """)

    load_markets = load_actual_scanner_function(db)
    markets = load_markets()

    assert len(markets) == 1, markets
    assert markets[0]["symbol"] == "KAS"
    assert markets[0]["market_id"] == "market-A"

    assert not any(
        market["market_id"] == "market-B"
        for market in markets
    )

    assert not any(
        market["symbol"] == "INJ"
        for market in markets
    )
