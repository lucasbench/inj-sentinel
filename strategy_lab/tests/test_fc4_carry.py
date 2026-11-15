"""FC4: FC3 with rebalances never skipped for cost. FC3 itself is untouched."""
import ast
import io
import json
import sqlite3
import sys
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "carry"))

import fc3_carry as fc  # noqa: E402
import fc3_report as fr  # noqa: E402
import fc4_carry as f4  # noqa: E402

NOW = datetime(2026, 11, 20, 1, 30, tzinfo=timezone.utc)


def hourly(days, rate, end=NOW):
    start = datetime(end.year, end.month, end.day, tzinfo=timezone.utc) - timedelta(days=days)
    rows, t = [], start
    while t < end.replace(minute=0):
        rows.append((int(t.timestamp() * 1000), rate))
        t += timedelta(hours=1)
    return rows


def book(mid, half, size=10_000, fee=0.000001):
    bids = [(mid - half - i * 0.001, size) for i in range(5)]
    asks = [(mid + half + i * 0.001, size) for i in range(5)]
    return fc.Book(bids, asks, fee)


def held_state():
    """A carry entered at 8.18 whose short has gained, so leverage is low."""
    return fc.State(cash=174.67, spot_qty=40.07, perp_qty=40.07, perp_entry=8.175843,
                    margin=166.14, last_funding_ms=int(NOW.timestamp() * 1000),
                    funding_earned=1.48, peak_equity=502.9)


ROWS = hourly(8, 0.00005)                     # about 44% a year, far above the hurdle
WIDE_SPOT, WIDE_PERP = book(6.66, 0.02), book(6.65, 0.02)   # entry costs about 0.75%


def test_fc3_skips_the_expensive_rebalance_and_fc4_trades_it():
    fc3_state, fc4_state = held_state(), held_state()
    assert fc.leverage(fc3_state, WIDE_PERP.mid) < fc.REBALANCE_LEVERAGE_LOW

    r3 = fc.step(fc3_state, ROWS, WIDE_SPOT, WIDE_PERP, 0.02, NOW)
    assert "skipped" in r3["action"] and r3["orders"] == []
    assert fc3_state.spot_qty == 40.07

    r4 = f4.step(fc4_state, ROWS, WIDE_SPOT, WIDE_PERP, 0.02, NOW)
    assert r4["action"].startswith("rebalance") and "skipped" not in r4["action"]
    assert len(r4["orders"]) == 2 and r4["candidate"] == "FC4"
    assert fc4_state.spot_qty > 40.07 and fc4_state.spot_qty == fc4_state.perp_qty
    assert abs(r4["leverage"] - 2.0) < 0.01          # back at the target
    assert r4["entry_cost"] > fc.MAX_ENTRY_COST      # it paid above FC3's limit


def test_fc4_still_skips_an_expensive_first_entry():
    state = fc.State()
    record = f4.step(state, ROWS, WIDE_SPOT, WIDE_PERP, 0.02, NOW)
    assert "skipped" in record["action"] and state.perp_qty == 0


def test_fc4_still_respects_the_slippage_limit():
    thin = fc.Book([(6.63, 1.0), (6.0, 10_000)], [(6.67, 1.0), (7.4, 10_000)], 0.000001)
    state = held_state()
    record = f4.step(state, ROWS, thin, thin, 0.02, NOW)
    assert "cannot fill within slippage limit" in record["action"]
    assert state.spot_qty == 40.07


def test_fc3_limit_is_restored_even_if_the_step_fails(monkeypatch):
    limit = fc.MAX_ENTRY_COST
    f4.step(held_state(), ROWS, WIDE_SPOT, WIDE_PERP, 0.02, NOW)
    assert fc.MAX_ENTRY_COST == limit
    monkeypatch.setattr(fc, "step", lambda *a: 1 / 0)
    try:
        f4.step(held_state(), ROWS, WIDE_SPOT, WIDE_PERP, 0.02, NOW)
    except ZeroDivisionError:
        pass
    assert fc.MAX_ENTRY_COST == limit


def test_first_run_copies_fc3_state_and_then_stays_separate(tmp_path):
    fc3_path, fc4_path = tmp_path / "fc3.json", tmp_path / "fc4.json"
    fc.save_state(held_state(), fc3_path)
    state = f4.load_state(fc4_path, fork_from=fc3_path)
    assert state.spot_qty == 40.07 and fc4_path.exists()
    state.spot_qty = 49.0
    fc.save_state(state, fc4_path)
    fc.save_state(fc.State(), fc3_path)                      # FC3 moves on
    assert f4.load_state(fc4_path, fork_from=fc3_path).spot_qty == 49.0
    assert f4.load_state(tmp_path / "new.json", fork_from=tmp_path / "none.json").perp_qty == 0


def test_fc4_has_no_execution_path_and_its_own_files():
    tree = ast.parse(Path(f4.__file__).read_text())
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | \
        {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    for name in names:
        assert not any(w in name.lower() for w in (
            "broadcast", "sign_", "privatekey", "keyring", "msg_", "simulate", "testnet")), name
    assert f4.STATE_PATH != fc.STATE_PATH and f4.JOURNAL_PATH != fc.JOURNAL_PATH


# ------------------------------------------------------ report: book costs
def make_books(path, rows):
    conn = sqlite3.connect(path)
    conn.executescript(fc.BOOK_SCHEMA)
    conn.executemany("INSERT INTO injective_carry_books VALUES (?,?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    conn.close()


def sample(day, hour, basis, entry, exit_):
    ms = int(datetime(2026, 11, day, hour, tzinfo=timezone.utc).timestamp() * 1000)
    return (ms, 6.65, 6.67, 6.63, 6.66, basis, entry, exit_, 49.0)


def test_book_costs_summary_and_stage3_condition(tmp_path):
    db = tmp_path / "m.db"
    make_books(db, [
        sample(10, 5, 0.01, 0.09, 0.09),         # before the forward start: ignored
        sample(12, 1, 0.004, 0.001, 0.003),
        sample(13, 1, 0.000, 0.002, 0.002),
        sample(15, 1, -0.0024, 0.0055, 0.0005),
    ])
    s = fr.book_costs(db)
    assert s["samples"] == 3 and s["too_thin"] == 0
    assert s["entry"] == {"median": 0.002, "worst": 0.0055}
    assert abs(s["round_trip"]["median"] - 0.004) < 1e-12
    assert abs(s["round_trip"]["worst"] - 0.006) < 1e-12
    assert s["basis"] == {"low": -0.0024, "median": 0.0, "high": 0.004}
    assert abs(s["entry_allowed_share"] - 2 / 3) < 1e-12
    assert s["stage3_cost_ok"] is True


def test_stage3_condition_fails_on_cost_or_thin_books(tmp_path):
    costly = tmp_path / "a.db"
    make_books(costly, [sample(12, h, 0.0, 0.004, 0.003) for h in range(3)])
    assert fr.book_costs(costly)["stage3_cost_ok"] is False      # median 0.7%
    thin = tmp_path / "b.db"
    make_books(thin, [sample(12, 1, 0.0, 0.001, 0.001), sample(12, 2, 0.0, None, None)])
    s = fr.book_costs(thin)
    assert s["too_thin"] == 1 and s["stage3_cost_ok"] is False


def test_book_section_prints_without_data_and_with_it(tmp_path):
    out = io.StringIO()
    with redirect_stdout(out):
        fr.books_section(tmp_path / "none.db")
    assert "No book samples yet" in out.getvalue()
    db = tmp_path / "m.db"
    make_books(db, [sample(12, 1, 0.004, 0.001, 0.003)])
    out = io.StringIO()
    with redirect_stdout(out):
        fr.books_section(db)
    text = out.getvalue()
    assert "Round trip" in text and "MET so far" in text


def test_variant_section_shows_fc4_runs(tmp_path):
    journal = tmp_path / "fc4.jsonl"
    out = io.StringIO()
    with redirect_stdout(out):
        fr.variant_section(journal)
    assert out.getvalue() == ""
    journal.write_text(json.dumps({"time": "2026-11-16T01:30:07+00:00",
                                   "action": "rebalance: leverage 1.17x",
                                   "equity": 502.5, "leverage": 2.0}) + "\n")
    out = io.StringIO()
    with redirect_stdout(out):
        fr.variant_section(journal)
    assert "rebalance: leverage 1.17x" in out.getvalue()
