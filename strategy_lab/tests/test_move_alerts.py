"""Big-move alerts: detection, cooldown, message and token safety."""
import ast
import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "discovery"))

import move_alerts as ma  # noqa: E402

TOKEN = "123456:SECRET-TOKEN"


def coin(coin_id, change, volume=5_000_000, price=2.5, rank=40):
    return {"id": coin_id, "symbol": coin_id[:3], "name": coin_id.title(),
            "price_change_percentage_1h_in_currency": change,
            "total_volume": volume, "current_price": price, "market_cap_rank": rank}


class Reply:
    def __init__(self, status=200, body=None):
        self.status_code, self._body = status, body

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


def test_finds_moves_in_both_directions_and_ignores_the_rest():
    assets = [coin("alpha", 12.4), coin("beta", -15.0), coin("gamma", 9.99),
              coin("delta", -9.5), coin("thin", 40.0, volume=50_000),
              coin("nochange", None), coin("alpha", 30.0),          # duplicate id
              coin("exact", 10.0), coin("noprice", 20.0, price=None)]
    movers = ma.find_movers(assets)
    assert [m["id"] for m in movers] == ["beta", "alpha", "exact"]   # biggest first
    assert movers[0]["symbol"] == "BET" and movers[0]["change"] == -15.0


def test_cooldown_blocks_repeats_but_not_reversals():
    state, now = {}, 1_000_000
    up = ma.find_movers([coin("alpha", 12.0)])
    assert ma.new_movers(up, state, now) == up
    ma.remember(up, state, now)
    assert ma.new_movers(up, state, now + 3600) == []                 # same direction, 1h later
    down = ma.find_movers([coin("alpha", -11.0)])
    assert ma.new_movers(down, state, now + 3600) == down             # reversal goes out
    assert ma.new_movers(up, state, now + ma.COOLDOWN_SECONDS) == up  # cooldown over
    ma.remember([], state, now + ma.COOLDOWN_SECONDS)
    assert state == {}                                                # old entries dropped


def test_message_lists_biggest_first_and_caps_length():
    movers = ma.find_movers([coin(f"coin{i:02d}", 10 + i) for i in range(20)]
                            + [coin("tiny", -55.0, price=0.00001234)])
    text = ma.format_message(movers)
    lines = text.splitlines()
    assert lines[0].startswith("Sentinel: 21 coins moved 10% or more")
    assert lines[1].startswith("\u25bc TIN -55.0%") and "$0.00001234" in lines[1]
    assert lines[2].startswith("\u25b2 COI +29.0%")
    assert "...and 6 more" in text and "not a trading signal" in lines[-1]
    assert len(lines) == 1 + ma.MAX_LINES + 2
    assert ma.format_message(movers[:1]).startswith("Sentinel: 1 coin moved")


def fake_get(pages):
    def get(url, **kwargs):
        return pages[kwargs["params"]["page"]]
    return get


def test_run_sends_once_then_stays_quiet_and_retries_a_failed_send(tmp_path):
    pages = {1: Reply(body=[coin("alpha", 12.0)]), 2: Reply(body=[coin("beta", -20.0)]),
             3: Reply(body=[]), 4: Reply(body=[coin("gamma", 3.0)])}
    sent = []

    def post(url, json, timeout):
        sent.append((url, json))
        return Reply(body={"ok": True, "result": {}})

    kwargs = dict(state_path=tmp_path / "s.json", get=fake_get(pages), pause=lambda s: None,
                  creds=lambda: (TOKEN, "42"))
    assert ma.run(now=1000, post=post, **kwargs) == 2
    assert len(sent) == 1 and sent[0][1]["chat_id"] == "42"
    assert "BET -20.0%" in sent[0][1]["text"] and "ALP +12.0%" in sent[0][1]["text"]
    assert ma.run(now=2000, post=post, **kwargs) == 0 and len(sent) == 1   # no repeat

    def failing_post(url, json, timeout):
        return Reply(status=500, body={"ok": False, "description": "server error"})

    pages[3] = Reply(body=[coin("delta", 14.0)])
    with pytest.raises(ma.AlertError):
        ma.run(now=3000, post=failing_post, **kwargs)
    assert ma.run(now=4000, post=post, **kwargs) == 1                      # delta is retried
    assert "DEL +14.0%" in sent[-1][1]["text"]


def test_dry_run_needs_no_credentials_and_sends_nothing(tmp_path, capsys):
    def no_creds():
        raise AssertionError("credentials must not be read in a dry run")

    def no_post(*args, **kwargs):
        raise AssertionError("nothing may be sent in a dry run")

    pages = {p: Reply(body=[coin("alpha", 12.0)] if p == 1 else []) for p in ma.PAGES}
    assert ma.run(dry_run=True, state_path=tmp_path / "s.json", now=1000,
                  get=fake_get(pages), post=no_post, pause=lambda s: None, creds=no_creds) == 1
    assert "ALP +12.0%" in capsys.readouterr().out
    assert not (tmp_path / "s.json").exists()


def test_coingecko_errors_are_reported_cleanly():
    with pytest.raises(ma.AlertError, match="rate limit"):
        ma.fetch_markets(lambda url, **k: Reply(status=429), lambda s: None)
    with pytest.raises(ma.AlertError, match="HTTP 503"):
        ma.fetch_markets(lambda url, **k: Reply(status=503), lambda s: None)
    with pytest.raises(ma.AlertError, match="unexpected"):
        ma.fetch_markets(lambda url, **k: Reply(body={"error": "x"}), lambda s: None)


def test_the_bot_token_never_appears_in_an_error():
    def unreachable(url, json, timeout):
        raise requests.ConnectionError(f"failed to connect to {url}")

    with pytest.raises(ma.AlertError) as caught:
        ma.send_message(TOKEN, "42", "hi", unreachable)
    assert TOKEN not in str(caught.value) and caught.value.__cause__ is None

    def refused(url, json, timeout):
        return Reply(status=401, body={"ok": False, "description": f"bad token {TOKEN}"})

    with pytest.raises(ma.AlertError) as caught:
        ma.send_message(TOKEN, "42", "hi", refused)
    assert TOKEN not in str(caught.value)


def test_chat_id_comes_from_the_newest_message():
    def post(url, json, timeout):
        return Reply(body={"ok": True, "result": [
            {"message": {"chat": {"id": 111}}}, {"edited_message": {}},
            {"message": {"chat": {"id": 222}}}]})

    assert ma.latest_chat_id(TOKEN, post) == "222"
    assert ma.latest_chat_id(TOKEN, lambda u, json, timeout: Reply(
        body={"ok": True, "result": []})) is None


def test_alerts_cannot_trade_or_touch_the_databases():
    source = Path(ma.__file__).read_text()
    tree = ast.parse(source)
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
    assert not imported & {"sqlite3", "pyinjective", "paper_trading", "fc3_testnet"}
    for banned in ("sentinel_history", "PrivateKey", "broadcast", "dedicated-testnet-wallet"):
        assert banned not in source
