# SENTINEL PROJECT STATE

**Audit date:** 2026-10-12  
**Status:** Phase 1 audit accepted; local-first implementation approved  
**Repository:** `C:\Users\miche\inj-sentinel`  
**Operating rule:** Preserve active V1 processes, strategies, risk parameters, data, and testnet/mainnet execution settings unless explicitly authorized.

## Executive summary

Sentinel has an active local market-universe radar, scanner, and dashboard; production SQLite history; paper-trading components; historical trade collectors; exploratory Strategy Lab; and Injective testnet signed simulation. These are **not** one fully validated automated trading system. The immediate priority is a consistent, verified backup and restore test before further changes. Strategy and ML validation and testnet execution come **before** Azure migration.

## Verified active processes (2026-10-12 snapshot)

| Component | Virtual environment launcher PID | Python child PID | Invocation |
|---|---:|---:|---|
| Universe Radar | 17708 | 4792 | `universe_radar.py --continuous` |
| Scanner | 23324 | 28936 | `sentinel_scanner.py` |
| Dashboard | 21448 | 21256 | `dashboard.py` |

The pairs are consistent with Windows venv launcher/child behavior, not proof of six independent workers. No collector, shadow observer, testnet execution worker, or ML trainer was detected in this snapshot. A process listing does not prove application health or recent successful writes.

## Data stores and preservation

All five inventoried SQLite databases passed `PRAGMA integrity_check` at audit time.

### `sentinel_history.db` — production; preserve

Size: **266,301,440 bytes**.

| Table | Audit row count | Principal source ownership |
|---|---:|---|
| `universe_snapshots` | 992,954 | `universe_radar.py` |
| `market_price_observations` | 695,660 | **Exact writer unresolved** |
| `position_price_integrity_history` | 123,871 | `sentinel_scanner.py` |
| `market_windows` | 52,237 | `sentinel_scanner.py` |
| `paper_events` | 2,647 | `paper_engine.py` |
| `alerts` | 948 | `alert_engine.py` |
| `signal_episodes` | 693 | `anomaly_engine.py` |
| `paper_trades` | 457 | `paper_trading.py` |
| `market_promotions` | 143 | `promotion_engine.py` |
| `position_market_health` | 57 | `sentinel_scanner.py` |
| `position_price_integrity` | 54 | `sentinel_scanner.py` |
| `live_watchlist` | 23 | `sentinel_scanner.py` |
| `paper_settings` | 1 | `paper_trading.py` |
| `system_health` | 1 | `sentinel_scanner.py` |

Ownership is based on repository references; it is not an exhaustive verified write-path trace.

### `strategy_lab/data/inj_historical_trades.db` — research

Size: **376,832 bytes**; `trades` **500**, `checkpoints` **1**. Trade timestamps span 2026-10-08 22:06:36.678 UTC to 22:50:16.618 UTC. Checkpoint records market `0x790aee464fbbd02cf4476444554c71d1225f7edfe15e6dc7f874c455fd883d31`, offset **500**, last trade ID `186451693_11`, updated 2026-10-08 22:50:20.267918 UTC. Historical coverage and pagination completeness are **not proven**.

### Other databases

- `sentinel_history_backup.db`: **28,672 bytes**, only `market_windows` (49 rows). **Not a full backup**.
- `sentinel_history.before_position_pinning.db`: **18,333,696 bytes**, older nine-table snapshot. **Not current full backup**.
- `sentinel_history.lifecycle-test.db`: **18,403,328 bytes**, nine-table lifecycle test database. **Not current full backup**.

**Critical gap:** Integrity checks are not a verified recovery plan. No complete, current, consistently captured production backup and isolated restore test has been demonstrated. Never simply copy an actively written SQLite database and assume the result is consistent. Evaluate SQLite's online backup API and any WAL sidecars before choosing the procedure. Do not overwrite existing backups.

## Historical collector comparison

- `strategy_lab/collectors/historical_trades.py`: **provisional canonical**; untracked.
- `strategy_lab/collectors/historical_trades_before_resume.py`: byte-identical to preceding file (SHA-256 `B7DA1E07E75DEBDE91AEC6FFE7E253495FD5B7789AE895EBC46E7B5345F325A4`); archive candidate, preserve.
- `strategy_lab/collectors/historical_trades_v2.py`: experimental (SHA-256 `AAE333B41FECF7526D64E17000FD97F6BC53526FBF24F503D47E3CAEEAE1629E`); adds `trade_sequence` schema but no verified population or pagination algorithm change. Preserve.

Before resuming collection, test idempotence, pagination gaps, ordering, and checkpoint consistency against isolated data.

## Strategy Lab and ML

Existing: `strategy_lab/baseline_v1.py`, `strategy_lab/research/experiment_runner.py`, `strategy_lab/tests/test_experiment_runner.py`, historical collector utilities, shadow observer and observation artifacts.

**Frozen research input:** `strategy_lab/research_snapshots/trades_full_history_20261010T183233Z.csv`, **132,788 bytes**, SHA-256 `EA84191555672CC72AEF5BDEF1F51802AAF0907B11731BA7E68980F4EBECE272`.

Baseline computes descriptive win rate, gross P&L and profit factor, with chronological and direction splits. Experiment runner tests anomaly-score thresholds for LONG/SHORT using the earlier half of closed trades, with a simplified five-basis-point-per-side cost assumption; later trades are reserved but **not evaluated**. Three unit tests exist for `evaluate`, but their execution status is unverified. No trained predictive ML pipeline was identified. Point-in-time feature validity, missing values, label design, leakage prevention, slippage, and out-of-sample performance need verification before model training or deployment.

## Injective testnet execution

- Chain: `injective-888`; dedicated testnet wallet address checked by code.
- `safety.py`: validates chain, wallet, finite positive order values, maximum **1.50 USDT** notional, maximum **0.01 INJ** fee.
- `execution_guard.py`: validates expected testnet market, wallet, chain, quote debit, fee and explicit approval; **not called by the simulator**.
- `emergency_stop.py`: emergency-stop file support; currently **fails closed unconditionally** even when stop file is absent.
- `simulate_order.py`: constructs BUY LIMIT **1.1 USDC @ 1 USDT** on the configured USDC/USDT testnet market, checks encoding, signs in memory, calls `client.simulate()`, verifies simulated quote debit and gas. **No broadcast call**. SDK quantity round-trip discrepancy is explicitly noted in code and merits independent validation.
- `wallet_manager.py`: dedicated testnet key stored via Windows credential manager/keyring; no execution function.

A successful end-to-end on-chain testnet order has **not** been verified. Before broadcast: verify wallet funds and market constraints, integrate guards and stop checks, enforce idempotency, confirm exact signed payload and approval, verify transaction receipt and exchange order state, reconcile balances, test cancellation/timeouts/recovery, and save evidence. No mainnet execution is authorized.

## Git and source preservation

Branch `main` tracks `origin/main`. At audit: tracked modifications `strategy_lab/testnet/simulate_order.py`, `strategy_lab/testnet/test_order_encoding.py`; nine untracked items including collector variants, execution guards, emergency-stop module, backup source files and two source-audit ZIPs. Do not reset, clean, overwrite, or commit indiscriminately. Source ZIPs are **not** database backups.

## Checkpoints and unresolved ownership

Known checkpoints/artifacts: `inj_historical_trades.db` `checkpoints`, `execution_audit/observer_checkpoint.json`, `execution_audit/evidence_manifest.json`, recovery artifacts under `execution_audit/backup_before_recovery_20261009_201805/`, and `strategy_lab/shadow/checkpoint.json`. Not all contents and owner processes have been independently verified. The writer for `market_price_observations` is unresolved. Document these during controlled implementation, not by modifying live data.

## Local-first implementation plan — approved sequence

### Phase 1A — Recovery first

1. Inspect SQLite journal mode, WAL sidecars and available disk space **read-only**.
2. Select a consistent online backup procedure for the active database; preserve source and existing backups.
3. Create a timestamped backup in a distinct destination without interrupting active V1 processes.
4. Verify backup integrity, schema, row counts and source/backup capture metadata.
5. Test opening/restoring the backup in an isolated location. Record checksum and recovery instructions.
6. Resolve checkpoint ownership and remaining database writer mapping.

**Exit:** independently usable recovery copy and documented restoration test.

### Phase 2 — Strategy Lab validation

Run tests; verify frozen input and features; add deterministic experiment outputs, chronological holdout evaluation, realistic cost/slippage assumptions and leakage checks. Keep all research isolated from production V1.

**Exit:** reproducible out-of-sample research report, with no strategy deployment implied.

### Phase 3 — Injective testnet execution

Complete fail-closed approval/stop/limit integration, transaction idempotency and state reconciliation. After explicit separate approval, conduct one minimal testnet-only broadcast and verify receipt, order status, accounting, cancellation and failure recovery.

**Exit:** one fully documented and reconciled testnet order; no mainnet execution.

### Phase 4 — First local ML pipeline

Construct point-in-time dataset, labels and chronological splits; train simple baseline; compare to existing rules net of costs; run shadow-only inference and monitor drift.

**Exit:** reproducible ML experiment with genuinely unseen evaluation and no V1 impact.

### Phase 5 — Local automation and stability

Validate restart behavior, single-worker guarantees, stale-feed detection, missed-data monitoring, paper/testnet recovery and safe shutdown.

**Exit:** sustained, observable and recoverable local operation.

### Phase 6 — Azure only after local validation

Map authoritative stores, design PostgreSQL migration and historical reconciliation, deploy singleton workers, establish monitoring/backups and prove rollback. Do not migrate merely because the cloud can run 24/7.

## Immediate next action

**Read-only preflight** of `sentinel_history.db` journal mode and sidecar files. Then choose the safest consistent SQLite backup procedure. No running processes, production data, strategy settings or trading execution should be modified during preflight.
