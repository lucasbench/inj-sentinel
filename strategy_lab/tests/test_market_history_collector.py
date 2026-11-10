import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "collectors"))

import market_history as mh  # noqa: E402

H = mh.HOUR_MS


class FakeOkx:
    """Serves confirmed 1h bars for [first, last] newest-first,
    with an unconfirmed bar at last + 1h."""

    def __init__(self, first, last):
        self.first, self.last = first, last
        self.calls = 0

    def __call__(self, params):
        self.calls += 1
        before = params["after"]
        times = [
            t for t in range(self.last + H, self.first - 1, -H)
            if t < before
        ][: params["limit"]]
        return [
            [str(t), "1", "2", "0.5", "1.5", "10", "10", "15",
             "0" if t > self.last else "1"]
            for t in times
        ]


def count(conn):
    return conn.execute("SELECT COUNT(*), MIN(open_time), MAX(open_time) "
                        "FROM candles").fetchone()


def test_okx_full_collection_stops_at_since_and_skips_unconfirmed(tmp_path):
    conn = mh.connect(tmp_path / "h.db")
    first, last = 1000 * H, 1349 * H
    fake = FakeOkx(first, last)

    mh.collect_okx_candles(conn, "BTC", since_ms=1100 * H, fetch=fake,
                           now_ms=last + H)

    n, lo, hi = count(conn)
    assert hi == last                      # unconfirmed bar excluded
    assert lo <= 1100 * H                  # reached --since
    assert n == (hi - lo) // H + 1         # contiguous, no duplicates


def test_okx_resume_fills_new_bars_and_backfills_old(tmp_path):
    conn = mh.connect(tmp_path / "h.db")
    # First run only reached part of the history.
    mh.collect_okx_candles(conn, "BTC", since_ms=1300 * H,
                           fetch=FakeOkx(1000 * H, 1349 * H),
                           now_ms=1350 * H)
    # Later: 20 new hours exist, and we ask for older history.
    fake = FakeOkx(1000 * H, 1369 * H)
    mh.collect_okx_candles(conn, "BTC", since_ms=1000 * H, fetch=fake,
                           now_ms=1370 * H)

    n, lo, hi = count(conn)
    assert (lo, hi) == (1000 * H, 1369 * H)
    assert n == 370


def test_hl_funding_paginates_and_resumes(tmp_path):
    conn = mh.connect(tmp_path / "h.db")
    times = list(range(0, 1200 * H, H))

    def fetch(body):
        rows = [t for t in times if t >= body["startTime"]][: mh.HL_PAGE]
        return [{"time": t, "fundingRate": "0.0001", "premium": "0"}
                for t in rows]

    assert mh.collect_hl_funding(conn, "BTC", 0, fetch, now_ms=1200 * H) == 1200
    times.extend(range(1200 * H, 1210 * H, H))
    assert mh.collect_hl_funding(conn, "BTC", 0, fetch, now_ms=1210 * H) == 10
    assert conn.execute("SELECT COUNT(*) FROM funding").fetchone()[0] == 1210


def test_okx_minute_interval_stored_separately(tmp_path):
    conn = mh.connect(tmp_path / "h.db")
    bars_seen = []
    fake = FakeOkx(1000 * H, 1009 * H)

    def fetch(params):
        bars_seen.append(params["bar"])
        return fake(params)

    mh.collect_okx_candles(conn, "BTC", since_ms=1000 * H, fetch=fetch,
                           now_ms=1010 * H, interval="1m")
    assert set(bars_seen) == {"1m"}
    assert conn.execute("SELECT DISTINCT interval FROM candles").fetchall() == [("1m",)]
    # Hourly collection for the same symbol starts from scratch.
    mh.collect_okx_candles(conn, "BTC", since_ms=1000 * H, fetch=fake,
                           now_ms=1010 * H)
    assert conn.execute(
        "SELECT COUNT(*) FROM candles WHERE interval='1h'").fetchone()[0] == 10
