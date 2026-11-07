# Sentinel V2 — integration and validation checklist

Status: **NOT READY FOR ACTIVATION**. Source reviewed on `fix/stream-price-integrity` as of 2026-11-07. Research-only, no live trading. Do not modify V1 scanner, risk settings, production SQLite, or active processes as part of this checklist.

## Phase 0 — repository and data protection

- [ ] Confirm current branch and cleanly identify local uncommitted work before any checkout/merge.
- [ ] Keep `sentinel_history.db`, `strategy_lab/v2/checkpoint.json`, logs, lock files, credentials and generated data out of commits. Check tracked/ignored status explicitly.
- [ ] Confirm a verified, restorable backup of production SQLite exists before any later integration work. This checklist does not perform one.
- [ ] Record exact commit SHA for any tested V2 baseline.
- [ ] Run only one V1 scanner; do not start a second production scanner.

## Phase 1 — static source and configuration checks

- [x] `strategy_v2.py` exposes `evaluate_signal`: score 60–79 inclusive; bullish/long and bearish/short.
- [x] `position_sizing.py` exposes `calculate_v2_position`: hypothetical 1% equity risk, 1% stop, 2:1 reward/risk defaults.
- [x] `exit_evaluator.py` exposes `evaluate_v2_exit`: validates market ID, symbol, TRADE/MARK source, timestamps; computes hypothetical P&L.
- [x] `observer.py` uses SQLite `mode=ro` plus `PRAGMA query_only=ON`.
- [x] `observer.py` queries `alerts` only and does not advance the checkpoint.
- [ ] Confirm local checkpoint schema, `forward_start_utc`, baseline and last processed ID against local database **read-only**.
- [ ] Verify `alerts.created_at` uses seconds, not milliseconds, and that `reference_price` and `direction` have expected values.
- [ ] Verify launching observer from intended working directory resolves `from strategy_v2 import evaluate_signal`.
- [ ] Add explicit documentation for the observer's read-only behavior and its limitations.

## Phase 2 — isolated unit tests (no production DB)

- [ ] Test signal score boundaries: 59, 60, 79, 80; invalid types, NaN, infinity, zero/negative price.
- [ ] Test both directions, unknown direction, missing IDs/symbols.
- [ ] Test sizing with invalid equity, stop, reward ratio and extreme quantities.
- [ ] Test exit with long/short stop and target, source/market/symbol mismatch, stale timestamps and nonfinite values.
- [ ] Validate estimated fees and slippage assumptions separately; a hypothetical stop trigger does not guarantee fill at stop price.
- [ ] Use a temporary synthetic SQLite fixture for observer tests; never use production DB for destructive tests.
- [ ] Confirm no test or imported module places orders, opens paper trades or modifies production tables.

## Phase 3 — forward-observer integration (design only)

- [ ] Define V2 observation schema: alert ID, strategy version, symbol, market ID, side, entry reference, observation time, source and decision.
- [ ] Decide where independent V2 results live (dedicated research DB or JSON/CSV) and ensure no writes to V1 production DB.
- [ ] Connect `evaluate_signal` to `calculate_v2_position` in an isolated, explicitly invoked research runner.
- [ ] Connect hypothetical positions to `evaluate_v2_exit` using independently verified price observations.
- [ ] Define market-ID resolution, duplicate-alert handling, restart/idempotency and checkpoint advancement with atomic writes.
- [ ] Decide whether `checkpoint.json` is runtime state only; do not commit it without a deliberate policy.
- [ ] Require explicit approval before any V2 code changes or observer activation.

## Phase 4 — comparison and promotion gates

- [ ] Capture sufficient out-of-sample forward observations and report sample size, win rate, net P&L after realistic fees/slippage, drawdown and failure modes.
- [ ] Compare V1 and V2 on equivalent markets and timestamps; account for selection bias.
- [ ] Verify independent restarts, single-instance behavior, error recovery and data integrity.
- [ ] Keep live trading disabled. Any later execution capability needs separate design, security and explicit authorization.

## Sentipedia index maintenance

- [x] `FUNCTION_INDEX.md`, `DEPENDENCY_MAP.md`, `ARCHITECTURE.md` and `index.json` include the four currently committed V2 Python modules (incremental GitHub update).
- [ ] Run `tools/sentipedia_crawler.py` in a **safe, clean, isolated checkout** after verifying it will not overwrite the previously generated database schema with an unavailable local DB.
- [ ] Refresh all repository files, not just V2, and reconcile historical/local-only modules. The current index still retains earlier V1 crawl records.
- [ ] Improve crawler's dependency resolution for local-directory imports such as `strategy_v2` and add V2 as its own architecture section.
