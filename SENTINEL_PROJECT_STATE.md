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

---

## Progress update — 2026-10-12

### Current operating status

- Local-first development remains the approved approach.
- Universe Radar, Scanner, and Dashboard were verified running during the October 12 process inventory.
- Production strategies, risk parameters, and trading settings remain unchanged.
- No Azure migration or mainnet trading deployment is authorized.

### H1 Forward Research

- Frozen research specification: `strategy_lab/ml/H1_FROZEN_SPEC.md`.
- Research-only forward evaluator: `strategy_lab/ml/h1_forward_evaluator.py`.
- Scheduled runner: `strategy_lab/ml/run_h1_forward.py`.
- Windows scheduled task: `Sentinel-H1-Forward-Research`, every five minutes.
- Forward research uses a separate SQLite ledger and does not modify production trading decisions.
- H1 remains a hypothesis under forward observation, not an approved strategy.
- Forward observation begins from the frozen October 13 UTC boundary; no qualifying forward results had been established as of this update.

### ML research findings

- V4 historical dataset: 28,378 rows.
- Chronological training set: 22,385 rows.
- Purged boundary: 63 rows.
- Historical test set: 5,930 rows.
- Regression MAE: approximately 0.345 versus 0.343 for the zero-prediction baseline.
- Classification accuracy: approximately 48.82% versus 49.02% majority-class baseline.
- Classification ROC-AUC: approximately 0.496.
- Initial predictive models did not demonstrate an advantage over their baselines.
- No ML model has been approved for production trading.

### Shadow Observer

- Implementation: `strategy_lab/shadow/automatic_observer.py`.
- Runner: `strategy_lab/shadow/run_observer.py`.
- Scheduled task: `Sentinel-Shadow-Observer`, every five minutes.
- Production SQLite access is read-only.
- Evidence is stored as individual alert JSON files with checkpoint validation.
- Observer was verified caught up through alert ID 1034.
- Shadow observations preserve V1 evidence; they are not independent ML predictions.
- Trading remains disabled in Shadow Mode.

### Execution Audit

- Separate from Shadow Observer: tracks paper-trade entries rather than V1 alerts.
- Implementation: `execution_audit/observe_entries.py`.
- Uses read-only production SQLite access, evidence validation, checksum manifest, and Windows file locking.
- Checkpoint: paper trade ID 371.
- Latest observed database trade ID during investigation: 466.
- Potential backlog: 95 trade IDs; actual record count beyond checkpoint remains unverified.
- Existing evidence: five CSV entry records and one quote observation JSON file.
- Historical catch-up observations would reflect observation time and current trade status, not original entry-time market conditions.
- No automatic Execution Audit schedule was identified.
- Backlog recovery remains pending; preserve existing evidence before resuming.

### Component ownership and duplication review

- `paper_engine.py` manages paper-event and market-price-observation functions.
- `paper_trading.py` manages paper-trade positions, settings, and portfolio calculations.
- These modules have complementary responsibilities and should not be merged solely because of similar names.
- Shadow Observer and Execution Audit Observer are separate evidence systems.
- Identical backup/recovery source copies were identified, but no files were deleted.
- Repository inventory found 74 Python files outside the virtual environment, including research, production candidates, tests, and backups.

### Git and scheduled-task status

- Verified Git commit and push: `53949fd` on private repository `lucasbench/inj-sentinel`.
- Commit includes H1 forward research source and specification changes.
- Both research scheduled tasks were restored to their original visible `python.exe` configurations.
- No silent launcher or hidden execution configuration is intended.

### Outstanding work

1. Complete and verify a consistent production SQLite backup and isolated restore.
2. Preserve and assess the Execution Audit backlog before any catch-up.
3. Establish independent, timestamped forward ML predictions and compare them against frozen baselines.
4. Keep ML research and execution testing isolated from active V1 trading.
5. Complete controlled testnet execution validation before considering real trading.
6. Consider Azure migration only after local stability, data ownership, recovery, and reconciliation are proven.

### Phase naming clarification

The original audit roadmap remains preserved below this update. Future work should use descriptive milestone names such as **Forward ML Shadow Evaluation** and **Injective Testnet Execution Validation** rather than relying on potentially conflicting phase numbers.

## Progress update — 2026-10-12 evening

### H1 automatic scheduling
- Windows task: Sentinel-H1-Forward-Research.
- Disabled the task's restrictions on starting or continuing while on battery.
- Verified automatic executions at 2026-10-13 01:37 and 01:42 UTC, both with exit code 0.
- Task Scheduler reported LastTaskResult 0 and zero missed runs.
- Four qualifying signals were recorded as LATE_DETECTION; none represents a validated timely forward trade.
- Full forward entry/exit evaluation remains pending.

### Early Movers discovery
- Discovery collector and detector operate separately from production trading.
- Dashboard includes an Early Movers research panel and read-only discovery API.
- WATCH, STRONG and EXTREME thresholds are 3%, 5% and 10%.
- Signals are hidden when discovery snapshots exceed 30 minutes in age.
- Dashboard refreshes discovery information every 30 seconds.
- Discovery signals are experimental observations, not authorized trading signals.

### Git checkpoint preparation
- Dashboard and three discovery source files reviewed and staged.
- Production databases, research ledgers, logs, backups and unfinished testnet changes remain outside this intended commit.
- Next milestone: independent forward ML shadow predictions, with no changes to active V1 trading.


## Progress update - 2026-10-14: TRADE-price integrity

### Objective
Prevent anomalous streamed TRADE prices from contaminating the live
watchlist or triggering incorrect paper-position exits.

### Investigation
- KAS exhibited repeated streamed TRADE observations around $0.048
  while other observed prices were substantially lower.
- Paper-position management previously consumed streamed TRADE prices
  without checking them against independent market references.
- Paper stop/target accounting may record threshold-price fills even
  when observed prices have moved beyond those thresholds.
- Historical paper P&L must not be treated as executable performance.

### Implementation
Branch: fix/stream-price-integrity

Files:
- sentinel_scanner.py
- stream_price_validator.py
- tests/test_stream_price_integrity.py
- tests/test_stream_price_validator.py

The TRADE validation gate:
- Reads position_price_integrity and position_market_health from
  sentinel_history.db using read-only SQLite access.
- Requires matching symbol and market ID.
- Requires healthy market data and VALID reference integrity.
- Rejects stale, inconsistent, missing, or malformed references.
- Requires sufficiently synchronized health and integrity timestamps.
- Uses a maximum TRADE-to-bid/ask-midpoint deviation of 5%.
- Allows validated prices to update the live watchlist and manage
  paper positions.
- Prevents rejected prices from performing those two operations.
- Preserves raw TRADE observations and historical trade processing.
- Logs blocked execution-price observations.
- Does not change the independent MARK position monitor.

### Validation
- 11 automated regression and validator tests passed on 2026-10-14.
- Rejection-path tests verify that blocked prices cannot update the
  watchlist or manage paper positions.
- Rejection-path tests also verify that observation recording and
  historical processing continue.
- Temporary SQLite tests passed for normal, anomalous, stale,
  missing, and timestamp-inconsistent references.
- Read-only validation using production SQLite records and the
  scanner's actual health classifier succeeded for AAVE, SEI,
  and TAO with synthetic midpoint prices.
- No production database records or strategy risk settings were
  intentionally changed during this work.

### Deployment status
- Source code modified on disk.
- Running scanner has not been intentionally restarted to activate
  the new gate.
- Actual streamed TRADE-price compatibility remains unverified.
- The 5% threshold is approved for this gate but has not yet been
  calibrated against historical execution-price distributions.
- Production activation remains pending.

### Remaining safety work
1. Verify actual streamed TRADE-price acceptance/rejection rates.
2. Check market-ID ambiguity and duplicate-symbol mapping risks.
3. Verify the running scanner uses the intended working directory
   and database.
4. Confirm no duplicate scanner workers or paper-position managers.
5. Validate safe restart and rollback procedures.
6. Review position exit-price accounting separately.
7. Preserve existing MARK monitoring and research pipelines.

### Process inventory observed on 2026-10-14
- Universe Radar: universe_radar.py --continuous
- Scanner: sentinel_scanner.py
- Dashboard: dashboard.py
- Scanner and dashboard each showed parent/child Python processes.
  Do not assume these represent duplicate workers without checking.
- No separately launched paper trader was identified in that
  process snapshot.

### Git preservation
- Intended branch: fix/stream-price-integrity.
- Do not stage unrelated modified testnet files.
- Preserve ML experiments, historical collectors, databases,
  backups, logs, research ledgers, and existing evidence.
- Use explicit Git staging paths; never git add -A or git add .
- Commit/push status for this update: PENDING.

### Next-chat instructions
Read SENTINEL_PROJECT_STATE.md and SENTINEL_RESTART.md first.
Work ONE PowerShell command at a time and wait for output.
Do not alter production strategy, risk parameters, database records,
frozen H1 research, or independent MARK monitoring without approval.
Do not enable live trading or deploy to Azure.
Finish restart verification and outstanding safety checks before
activating the patched scanner.

## Progress update - 2026-11-13: repository audit and fixes

This file's earlier sections stop at 2026-10-14. Since then the branch
`fix/stream-price-integrity` added the V2 observer, the ML shadow
pipeline, EXP002-EXP007, the frozen candidates FC1, FC2 and FC3, the FC3
testnet mirror, and retired the alert strategy (2026-11-12). See
`README.md` for the current component list.

### Fixed in this audit
- Scanner: `clean_old_trades` was defined twice, and the copy that
  pruned seen trade ids never ran. Seen ids are now capped at 50,000 per
  market (`RecentTradeIds`), so memory no longer grows without limit.
  Duplicate-trade filtering is unchanged.
- Dashboard: market symbols and FC3/FC2 panel text are escaped before
  being inserted into the page.
- FC3 panel and report no longer fail when the last run has no funding
  signal or no liquidation price.
- FC3 testnet mirror: looks for the spot fill up to five times (the
  indexer can lag) and records an error if none is found, so the ledger
  cannot drift from the wallet without it being reported.
- H1 evaluator creates its ledger table on a new machine.
- `anomaly_engine.py`: missing `import time`.
- Tests: 107 pass. `pytest.ini` limits collection to the two test
  folders. Pagination tests skip when their local sample is absent.
- Added `requirements.txt`; rewrote `README.md`.

### Done later the same day, with the user's approval
- Merged `fix/core-integrity` (2026-11-09) into this branch: supervised
  background tasks and a `window_clock` heartbeat, candle exits on
  gate-validated prices only, a truthful MARK execution gate,
  `market_id` on paper trades, corrected forward-evaluation horizons.
  Where both branches had rewritten the same loader, this branch's
  version (keyed by market_id) was kept. Adds columns to
  `market_windows` and an index on `paper_trades` at the next scanner
  start (additive; closed history is not modified). Not yet run against
  the production database: back it up before the first restart.
- H1: every eligible signal is now evaluated, and signals previously
  marked `LATE_DETECTION` are re-queued on the next run. See the
  implementation note in `strategy_lab/ml/H1_FROZEN_SPEC.md`.

### Found, not changed (need a decision)
- FC3 accounting: funding prints dated before an entry can be credited
  if the funding collector was behind at entry (at most 6 hours, once
  per entry).
- Scanner timestamps trades with the local clock, not the exchange
  time.
- Collectors can leave a permanent gap if a first backfill is
  interrupted. FC2 drops incomplete days and then treats the remaining
  days as consecutive.
- The nightly job runs hidden and broadcasts testnet orders. This
  differs from the 2026-10-12 note that no hidden launcher is intended.
- Three old scanner copies are still tracked.
- `docs/sentipedia/` was generated before these changes and has not been
  regenerated.

### Also added on 2026-11-13
- Dashboard `/about` page (`about_page.py`): short description and
  marketing plan. Logo in `assets/logo/`.
- Dashboard funding comparison (`funding_panel.py`, `/api/funding`):
  read-only yearly funding rates on Injective and Hyperliquid from
  `market_history.db`. First step toward more than one venue; data only,
  no execution.
- The nightly job (`run_fc2_hidden.vbs`) now also collects Hyperliquid
  funding for INJ, BNB and SUI (`market_history.py --no-candles`),
  before FC3, logging to `logs/funding_compare.log`. BTC and ETH were
  already collected by the FC2 step.

## Progress update - 2026-11-15: FC3 cost report and FC4

- FC3's 2026-11-15 rebalance was skipped by its entry-cost gate: adding
  would have cost 0.55% against a 0.40% limit (spreads 0.29%, perp 0.24%
  below spot). Leverage stayed at 1.17x. This is the spec working as
  written.
- `fc3_report.py` has a new section summarising the hourly book samples
  (median and worst entry, exit and round-trip cost, perp-vs-spot range)
  against the stage 3 cost condition.
- New candidate FC4 (`strategy_lab/carry/fc4_carry.py`,
  `FC4_FROZEN_SPEC.md`): FC3 with rebalances never skipped for cost. Dry
  run, own state and journal, starts as a copy of FC3's state. Added to
  the nightly job before FC3. FC3 is not modified.
- Requested and not built: an agent that bets on big moves. EXP002
  (1,012 paper trades of that kind, no edge after costs, in either
  direction) and FC1 already cover it; see the conversation of this date.
- Big-move alerts (`strategy_lab/discovery/move_alerts.py`): Telegram
  message when a top-1,000 coin (CoinGecko) moves 10% or more in an hour,
  either direction; $100k minimum 24h volume; 6-hour cooldown per coin and
  direction. Token and chat id in Windows Credential Manager. Alerts only.
  Runner `run_move_alerts_hidden.vbs`; the scheduled task has to be
  created on the machine (not done from the repository).

## Progress update - 2026-11-18: US-legal carry research (EXP009)

- The user is in the US. Hyperliquid's terms restrict US persons, and
  Helix (Injective's main front end) restricts US persons from perps. FC3
  stage 3 (a real Injective perp short) and a Hyperliquid cross-venue carry
  are therefore treated as blocked; FC3/FC4 paper runs and the testnet
  mirror continue unchanged.
- EXP009 (`strategy_lab/research/EXP009_us_carry.md`): CFTC-regulated US
  perps. Coinbase US publishes no funding history and pays ~0 now. Kraken
  US perps (listed on Bitnomial) pay shorts a nearly fixed 0.01% per 8h,
  ~11% a year, on BTC, ETH, SOL and XRP since 2026-05.
- New read-only collectors: `strategy_lab/collectors/bitnomial_funding.py`
  (venue `BITNOMIAL` in `market_history.db`) and
  `strategy_lab/carry/us_carry_sampler.py` (table `us_carry_books`; Kraken
  spot + Bitnomial perp books at $300 and $5,000). Hourly launcher
  `strategy_lab/carry/run_us_carry_sample_hidden.vbs`, log
  `logs/us_carry.log`. First samples: books cost 0.01-0.06% per side;
  assumed fees (0.40% spot taker) dominate, ~0.8% a round trip.
- No candidate yet. If costs hold over ~2 weeks, a frozen FC5 spec would
  come next; real money only with the user's explicit approval.
