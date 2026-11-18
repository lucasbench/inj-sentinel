import ast
import urllib.parse
import sqlite3
import sys
from pathlib import Path

import pytest

LAB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAB / "collectors"))
sys.path.insert(0, str(LAB / "carry"))

import bitnomial_funding as bf  # noqa: E402
import us_carry_sampler as us  # noqa: E402
from market_history import connect  # noqa: E402


def row(pid, end, rate=1e-4):
    return {"product_id": pid, "price_index": 100, "mark_price": 101, "interest_rate": 1e-4,
            "funding_rate": rate, "interval_start": end, "interval_end": end}


def fake_api(rows, page=2):
    calls = []

    def get(url, params=None):
        calls.append((url, dict(params or {})))
        if url == bf.FUNDING_URL:
            cursor = (params or {}).get("cursor")
            start = int(cursor.strip("c/+")) if cursor else 0
            chunk = rows[start:start + page]
            # Real cursors arrive URL-encoded; the collector must unquote them.
            return {"data": chunk,
                    "pagination": {"cursor": urllib.parse.quote(f"c/{start + page}+", safe="")}}
        if url.endswith("/specs/"):
            return [{"product_id": 1, "type": "perpetual", "contract_size_unit": "BTC",
                     "product_status": "active"},
                    {"product_id": 2, "type": "perpetual", "contract_size_unit": "BTC",
                     "product_status": "active"},
                    {"product_id": 9, "type": "spot", "contract_size_unit": "BTC"}]
        if url.endswith("/data/"):
            return [{"product_id": 1, "notional_volume": 10}, {"product_id": 2, "notional_volume": 99}]
        if url.endswith("/spec/3"):
            return {"product_id": 3, "type": "perpetual", "contract_size_unit": "ETH",
                    "product_status": "expired"}
        raise AssertionError(url)
    return get, calls


def test_collector_pages_prefers_main_product_and_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.setattr(bf, "PAGE", 2)
    monkeypatch.setattr(bf.time, "sleep", lambda s: None)
    rows = [row(1, "2026-11-01T08:00:00Z", 0.0005),      # smaller BTC product
            row(2, "2026-11-01T08:00:00Z", 1e-4),        # most-traded BTC product wins
            row(1, "2026-11-01T16:00:00Z", 0.0002),      # only the small one has this time
            row(3, "2026-11-01T08:00:00Z", -1e-4),       # expired ETH product, looked up by id
            row(7, "2026-11-01T08:00:00Z")]              # unknown product: skipped
    get, calls = fake_api(rows)
    db = tmp_path / "m.db"
    connect(db).close()
    assert bf.run(db, get) == 3
    conn = sqlite3.connect(db)
    stored = conn.execute("SELECT symbol, funding_time, rate FROM funding ORDER BY symbol, funding_time").fetchall()
    conn.close()
    assert [(s, r) for s, _, r in stored] == [("BTC", 1e-4), ("BTC", 0.0002), ("ETH", -1e-4)]
    assert sum(1 for url, _ in calls if url == bf.FUNDING_URL) == 3
    assert bf.run(db, get) == 0
    # The second run starts two days before the newest stored print.
    begin = [p["begin_time"] for url, p in calls if url == bf.FUNDING_URL]
    assert begin[0] == bf.FIRST_TIME and begin[-1] == "2026-10-30T16:00:00Z"


def test_vwap_and_book_costs():
    assert us.vwap([(10, 1), (12, 1)], 1.5) == pytest.approx(32 / 3)
    assert us.vwap([(10, 1)], 2) is None
    spot_bids, spot_asks = [(99.9, 10)], [(100.1, 10)]
    perp_bids, perp_asks = [(99.8, 10)], [(100.2, 10)]
    entry, exit_ = us.book_costs(spot_bids, spot_asks, perp_bids, perp_asks, 500)
    assert entry == pytest.approx((100.1 - 99.8) / 100)
    assert exit_ == pytest.approx((100.2 - 99.9) / 100)
    assert us.book_costs(spot_bids, spot_asks, perp_bids, perp_asks, 5000) == (None, None)


def test_bitnomial_book_is_scaled_from_ticks_and_contracts():
    message = {"bids": [[12551, 1050]], "asks": [[12552, 7565]]}
    bids, asks = us.scale_book(message, 5, 0.0001)
    assert bids == [(62755, pytest.approx(0.105))]
    assert asks == [(62760, pytest.approx(0.7565))]


def test_kraken_book_parses_whatever_pair_key_is_returned():
    def get(url):
        return {"error": [], "result": {"XXBTZUSD": {
            "bids": [["62755.2", "0.4", 1]], "asks": [["62755.3", "0.8", 1]]}}}
    assert us.kraken_book("XBTUSD", get) == ([(62755.2, 0.4)], [(62755.3, 0.8)])


def test_research_code_places_no_orders_and_skips_production_db():
    for path in (LAB / "collectors" / "bitnomial_funding.py", LAB / "carry" / "us_carry_sampler.py"):
        text = path.read_text(encoding="utf-8")
        names = {n.attr for n in ast.walk(ast.parse(text)) if isinstance(n, ast.Attribute)}
        names |= {n.id for n in ast.walk(ast.parse(text)) if isinstance(n, ast.Name)}
        assert not [n for n in names if any(b in n.lower() for b in ("keyring", "broadcast", "place_order", "create_order", "msg_"))]
        assert "sentinel_history.db" not in text.replace("never touches sentinel_history.db", "") \
            .replace("never touches\nsentinel_history.db", "")
