# Sentinel V2 — verified architecture and audit

Source: GitHub branch `fix/stream-price-integrity`, tree `36af2e555b5f8d39fecaefdb9ef3d13a79237b0b`. Reviewed 2026-11-07. This document describes committed remote code only, not uncommitted local files or runtime behavior.

## Isolation contract

V1 remains in `sentinel_scanner.py`, `paper_trading.py`, `paper_engine.py`, with production SQLite `sentinel_history.db`. V2 resides in `strategy_lab/v2/` and is labeled research-only. No V2 module inspected contains order submission or production database write statements. This is a static-source observation, not a runtime guarantee.

## Module inventory

| File | Function | Imports | Side effects |
| --- | --- | --- | --- |
| `strategy_lab/v2/strategy_v2.py` | `evaluate_signal(signal)` | none | Pure evaluation, no SQL or order calls |
| `strategy_lab/v2/position_sizing.py` | `calculate_v2_position(direction, entry_price, equity, risk_pct=1.0, stop_pct=1.0, reward_ratio=2.0)` | `math` | Pure hypothetical sizing, no SQL |
| `strategy_lab/v2/exit_evaluator.py` | `evaluate_v2_exit(position, current_price, price_source, price_updated_at, market_id, symbol=None)` | `math` | Pure hypothetical exit/P&L, no SQL |
| `strategy_lab/v2/observer.py` | `load_checkpoint()` | `json`, `pathlib`, `datetime` | Reads local `checkpoint.json`; validates mode and IDs |
| `strategy_lab/v2/observer.py` | `connect_production_read_only()` | `sqlite3` | Opens `sentinel_history.db` with SQLite URI `mode=ro` and `PRAGMA query_only=ON` |
| `strategy_lab/v2/observer.py` | `inspect_pending_alerts()` | `sqlite3` | `SELECT COUNT(*)`, `SELECT MAX(id)` from `alerts`, filtered by checkpoint and forward start; prints counts |
| `strategy_lab/v2/observer.py` | `preview_v2_signals()` | `strategy_v2.evaluate_signal` | `SELECT id, symbol, direction, anomaly_score, reference_price FROM alerts`; evaluates and prints preview, no writes |

## V2 strategy rules (committed code)

- Accepts only numeric anomaly scores 60 through 79 inclusive, excluding booleans.
- Maps `BULLISH` to `LONG` and `BEARISH` to `SHORT`.
- Requires positive finite reference price.
- Returns `research_only: True` for eligible signals.

## Hypothetical sizing and exits

- Default sizing: 1% equity risk, 1% stop distance, reward/risk 2:1. Quantity = risk amount / stop distance.
- Sizing rejects invalid/nonfinite inputs and unsupported directions.
- Exit evaluator requires matching `market_id` and `symbol`, a `TRADE` or `MARK` price source, and an update timestamp not earlier than position opening.
- Stop-loss or take-profit thresholds trigger hypothetical exit. Estimated transaction cost uses `ROUND_TRIP_COST_BPS = 10.0` with entry/exit notional. No real or paper order is submitted.

## Observer and SQL inventory

- Production DB path: project root `sentinel_history.db`.
- Only table queried directly by V2 observer: `alerts`.
- Queries: pending count, pending maximum alert ID, and ordered alert rows. Predicates: `id > last_processed_alert_id` and `created_at >= forward_start_utc` (converted to epoch seconds).
- SQLite write statements in inspected V2 Python files: **none**.
- Checkpoint file is **read**, not advanced, by the committed observer.
- `observer.py` imports `strategy_v2` by unqualified name; its launch context should be documented and tested.
- `position_sizing.py` and `exit_evaluator.py` are not invoked by the committed observer; a full position lifecycle is **not yet integrated**.

## Known documentation gaps and safeguards

1. Existing generated `FUNCTION_INDEX.md`, `DEPENDENCY_MAP.md`, and `index.json` were generated at `2026-10-20T02:03:49Z` or similar and do **not** include the newly committed `strategy_lab/v2/` modules. Regenerate from a fresh checkout when safe.
2. `checkpoint.json` exists locally per the user's `git status`, but was not in the remote Git tree. Its contents and exact forward baseline are not verified.
3. Local uncommitted changes to V1, dashboard, logging, testnet and ML are not represented in this remote audit.
4. No runtime execution, tests, profitability evaluation, production SQLite inspection, or process inspection performed.
5. Keep V2 research-only and isolated; do not import it into the production scanner or enable live trading without separate review.
