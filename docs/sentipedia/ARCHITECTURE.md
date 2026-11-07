# Sentinel Architecture ? Source Inventory

Automatically generated navigation map.
Component membership is based on file paths, not verified runtime calls.

For function locations, see [FUNCTION_INDEX.md](FUNCTION_INDEX.md).
For imports, see [DEPENDENCY_MAP.md](DEPENDENCY_MAP.md).
For SQLite objects, see [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md).

## Scanner and market monitoring

- `discover_markets.py` ? 1 functions, 0 classes
- `market_discovery_audit.py` ? 1 functions, 0 classes
- `sentinel_scanner.py` ? 41 functions, 0 classes
- `stream_price_validator.py` ? 4 functions, 0 classes

## Trading and decisions

- `alert_engine.py` ? 5 functions, 0 classes
- `anomaly_engine.py` ? 18 functions, 0 classes
- `decision_engine.py` ? 9 functions, 0 classes
- `paper_engine.py` ? 10 functions, 0 classes
- `paper_trading.py` ? 13 functions, 0 classes
- `promotion_engine.py` ? 10 functions, 0 classes

## Universe Radar

- `universe_baseline.py` ? 13 functions, 0 classes
- `universe_candidates.py` ? 7 functions, 0 classes
- `universe_radar.py` ? 12 functions, 0 classes

## Dashboard and analytics

- `app.py` ? 5 functions, 0 classes
- `dashboard.py` ? 9 functions, 0 classes
- `signal_analytics.py` ? 10 functions, 0 classes

## Execution auditing

- `execution_audit/collect_evidence.py` ? 5 functions, 0 classes
- `execution_audit/entry_audit.py` ? 1 functions, 0 classes
- `execution_audit/execution_model.py` ? 1 functions, 1 classes
- `execution_audit/initialize_observer.py` ? 0 functions, 0 classes
- `execution_audit/inj_snapshot.py` ? 3 functions, 0 classes
- `execution_audit/injective_adapter.py` ? 3 functions, 0 classes
- `execution_audit/market_data_model.py` ? 1 functions, 1 classes
- `execution_audit/market_snapshot.py` ? 5 functions, 0 classes
- `execution_audit/observe_entries.py` ? 6 functions, 0 classes
- `execution_audit/observe_trade_quotes.py` ? 2 functions, 0 classes
- `execution_audit/price_source_report.py` ? 2 functions, 0 classes
- `execution_audit/quote_evidence_store.py` ? 1 functions, 0 classes
- `execution_audit/recovery_diagnostic.py` ? 1 functions, 0 classes

## Strategy Lab and research

- `strategy_lab/baseline_v1.py` ? 1 functions, 0 classes
- `strategy_lab/collectors/historical_trades.py` ? 4 functions, 0 classes
- `strategy_lab/collectors/historical_trades_v2.py` ? 4 functions, 0 classes
- `strategy_lab/collectors/inj_trades.py` ? 1 functions, 0 classes
- `strategy_lab/collectors/normalize_executions.py` ? 3 functions, 0 classes
- `strategy_lab/collectors/validate_candles.py` ? 1 functions, 0 classes
- `strategy_lab/discovery/collect_discovery.py` ? 6 functions, 0 classes
- `strategy_lab/discovery/early_mover_detector.py` ? 1 functions, 0 classes
- `strategy_lab/ml/build_features_v3.py` ? 2 functions, 0 classes
- `strategy_lab/ml/build_features_v4.py` ? 2 functions, 0 classes
- `strategy_lab/ml/dataset_builder.py` ? 1 functions, 0 classes
- `strategy_lab/ml/dataset_builder_v2.py` ? 1 functions, 0 classes
- `strategy_lab/ml/h1_forward_evaluator.py` ? 1 functions, 0 classes
- `strategy_lab/ml/run_h1_forward.py` ? 0 functions, 0 classes
- `strategy_lab/ml/shadow/evaluator.py` ? 3 functions, 0 classes
- `strategy_lab/ml/shadow/predictor.py` ? 7 functions, 0 classes
- `strategy_lab/ml/train_baseline_v1.py` ? 1 functions, 0 classes
- `strategy_lab/ml/train_baseline_v2.py` ? 1 functions, 0 classes
- `strategy_lab/ml/train_baseline_v3.py` ? 1 functions, 0 classes
- `strategy_lab/ml/train_classifier_v1.py` ? 1 functions, 0 classes
- `strategy_lab/ml/train_shadow_v1.py` ? 3 functions, 0 classes
- `strategy_lab/research/experiment_runner.py` ? 3 functions, 0 classes
- `strategy_lab/shadow/automatic_observer.py` ? 14 functions, 1 classes
- `strategy_lab/shadow/run_observer.py` ? 1 functions, 0 classes
- `strategy_lab/testnet/__init__.py` ? 0 functions, 0 classes
- `strategy_lab/testnet/emergency_stop.py` ? 2 functions, 0 classes
- `strategy_lab/testnet/execution_guard.py` ? 1 functions, 0 classes
- `strategy_lab/testnet/safety.py` ? 1 functions, 0 classes
- `strategy_lab/testnet/simulate_order.py` ? 1 functions, 0 classes
- `strategy_lab/testnet/test_order_encoding.py` ? 3 functions, 1 classes
- `strategy_lab/testnet/wallet_manager.py` ? 3 functions, 0 classes
- `strategy_lab/tests/test_experiment_runner.py` ? 3 functions, 1 classes
- `strategy_lab/tests/test_pagination_safety.py` ? 5 functions, 1 classes
- `strategy_lab/tests/test_shadow_runner.py` ? 3 functions, 0 classes

## Regression tests

- `tests/test_market_id_consistency.py` ? 2 functions, 0 classes
- `tests/test_stream_price_integrity.py` ? 3 functions, 0 classes
- `tests/test_stream_price_validator.py` ? 5 functions, 0 classes

## Other files

- `baseline_engine.py`
- `baseline_test.py`
- `check_database.py`
- `injective_candidate_matcher.py`
- `injective_stream_test.py`
- `injective_test.py`
- `market_rank_test.py`
- `sentinel_logging.py`
- `tools/sentipedia_crawler.py`
- `volume_test.py`

## Historical or backup files

- `anomaly_engine_before_readonly_fix.py`
- `dashboard_before_early_movers.py`
- `dashboard_before_log_isolation.py`
- `execution_audit/backup_before_recovery_20261009_201805/observe_entries.py`
- `execution_audit/backup_before_recovery_20261009_201805/recovery_diagnostic.py`
- `sentinel_logging_before_process_isolation.py`
- `sentinel_logging_before_shared_handler_fix.py`
- `sentinel_scanner_backup.py`
- `sentinel_scanner_before_db.py`
- `sentinel_scanner_before_preentry_monitor.py`
- `sentinel_scanner_before_zero_windows.py`
- `strategy_lab/collectors/historical_trades_before_resume.py`
- `strategy_lab/discovery/collect_discovery_v1_backup.py`
- `universe_radar_backup.py`

## Sentinel V2 — research-only (verified remote source)

- `strategy_lab/v2/strategy_v2.py` — 1 functions
- `strategy_lab/v2/position_sizing.py` — 1 functions
- `strategy_lab/v2/exit_evaluator.py` — 1 functions
- `strategy_lab/v2/observer.py` — 4 functions

See [V2_ARCHITECTURE.md](V2_ARCHITECTURE.md) and [V2_INTEGRATION_CHECKLIST.md](V2_INTEGRATION_CHECKLIST.md).
