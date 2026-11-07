# Sentinel Dependency Map

Generated from static Python imports. Dynamic imports and runtime
dependencies are not resolved.

## `alert_engine.py`

**Internal imports:** `sentinel_logging.py`

**Other imports:** `sqlite3`, `time`

## `anomaly_engine.py`

**Internal imports:** `alert_engine.py`, `paper_engine.py`

**Other imports:** `sqlite3`, `statistics`

## `anomaly_engine_before_readonly_fix.py`

**Internal imports:** `alert_engine.py`, `paper_engine.py`

**Other imports:** `sqlite3`, `statistics`

## `app.py`

**Internal imports:** None detected

**Other imports:** `openai`, `requests`

## `baseline_engine.py`

**Internal imports:** None detected

**Other imports:** `sqlite3`, `statistics`

## `baseline_test.py`

**Internal imports:** None detected

**Other imports:** `asyncio`, `collections`, `datetime`, `pyinjective.async_client_v2`, `pyinjective.core.network`

## `check_database.py`

**Internal imports:** None detected

**Other imports:** `datetime`, `sqlite3`

## `dashboard.py`

**Internal imports:** `alert_engine.py`, `anomaly_engine.py`, `decision_engine.py`, `paper_trading.py`, `sentinel_logging.py`

**Other imports:** `datetime`, `flask`, `pathlib`, `sqlite3`, `time`

## `dashboard_before_early_movers.py`

**Internal imports:** `alert_engine.py`, `anomaly_engine.py`, `decision_engine.py`, `paper_trading.py`

**Other imports:** `flask`, `pathlib`, `sqlite3`, `time`

## `dashboard_before_log_isolation.py`

**Internal imports:** `alert_engine.py`, `anomaly_engine.py`, `decision_engine.py`, `paper_trading.py`

**Other imports:** `datetime`, `flask`, `pathlib`, `sqlite3`, `time`

## `decision_engine.py`

**Internal imports:** `paper_trading.py`

**Other imports:** `pathlib`, `sqlite3`, `time`

## `discover_markets.py`

**Internal imports:** None detected

**Other imports:** `asyncio`, `pyinjective.async_client_v2`, `pyinjective.core.network`

## `execution_audit/backup_before_recovery_20261009_201805/observe_entries.py`

**Internal imports:** None detected

**Other imports:** `contextlib`, `csv`, `datetime`, `hashlib`, `json`, `msvcrt`, `os`, `pathlib`, `sqlite3`, `tempfile`

## `execution_audit/backup_before_recovery_20261009_201805/recovery_diagnostic.py`

**Internal imports:** None detected

**Other imports:** `contextlib`, `csv`, `datetime`, `json`, `pathlib`, `sqlite3`

## `execution_audit/collect_evidence.py`

**Internal imports:** None detected

**Other imports:** `asyncio`, `csv`, `datetime`, `pathlib`, `pyinjective.async_client_v2`, `pyinjective.core.network`, `sqlite3`, `time`

## `execution_audit/entry_audit.py`

**Internal imports:** None detected

**Other imports:** `pathlib`, `sqlite3`

## `execution_audit/execution_model.py`

**Internal imports:** None detected

**Other imports:** `dataclasses`, `math`

## `execution_audit/initialize_observer.py`

**Internal imports:** None detected

**Other imports:** `datetime`, `json`, `pathlib`, `sqlite3`

## `execution_audit/inj_snapshot.py`

**Internal imports:** None detected

**Other imports:** `asyncio`, `datetime`, `json`, `pyinjective.async_client_v2`, `pyinjective.core.network`, `time`

## `execution_audit/injective_adapter.py`

**Internal imports:** None detected

**Other imports:** `asyncio`, `contextlib`, `datetime`, `json`, `market_data_model`, `math`, `pathlib`, `pyinjective.async_client_v2`, `pyinjective.core.network`, `sqlite3`, `sys`

## `execution_audit/market_data_model.py`

**Internal imports:** None detected

**Other imports:** `dataclasses`, `typing`

## `execution_audit/market_snapshot.py`

**Internal imports:** None detected

**Other imports:** `argparse`, `asyncio`, `datetime`, `json`, `pathlib`, `pyinjective.async_client_v2`, `pyinjective.core.network`, `sqlite3`, `time`

## `execution_audit/observe_entries.py`

**Internal imports:** None detected

**Other imports:** `contextlib`, `csv`, `datetime`, `hashlib`, `json`, `msvcrt`, `os`, `pathlib`, `sqlite3`, `tempfile`

## `execution_audit/observe_trade_quotes.py`

**Internal imports:** None detected

**Other imports:** `asyncio`, `contextlib`, `datetime`, `injective_adapter`, `json`, `quote_evidence_store`, `sqlite3`

## `execution_audit/price_source_report.py`

**Internal imports:** None detected

**Other imports:** `collections`, `datetime`, `pathlib`, `sqlite3`

## `execution_audit/quote_evidence_store.py`

**Internal imports:** None detected

**Other imports:** `datetime`, `hashlib`, `json`, `os`, `pathlib`, `tempfile`, `uuid`

## `execution_audit/recovery_diagnostic.py`

**Internal imports:** None detected

**Other imports:** `contextlib`, `csv`, `datetime`, `hashlib`, `json`, `pathlib`, `sqlite3`

## `injective_candidate_matcher.py`

**Internal imports:** `universe_candidates.py`

**Other imports:** `asyncio`, `pyinjective.async_client_v2`, `pyinjective.core.network`

## `injective_stream_test.py`

**Internal imports:** None detected

**Other imports:** `asyncio`, `injective_quants`, `pyinjective.core.network`, `time`

## `injective_test.py`

**Internal imports:** None detected

**Other imports:** `asyncio`, `pyinjective.async_client_v2`, `pyinjective.core.network`

## `market_discovery_audit.py`

**Internal imports:** None detected

**Other imports:** `asyncio`, `collections`, `pyinjective.async_client_v2`, `pyinjective.core.network`

## `market_rank_test.py`

**Internal imports:** None detected

**Other imports:** `asyncio`, `pyinjective.async_client_v2`, `pyinjective.core.network`

## `paper_engine.py`

**Internal imports:** None detected

**Other imports:** `sqlite3`, `time`

## `paper_trading.py`

**Internal imports:** None detected

**Other imports:** `pathlib`, `sqlite3`, `time`

## `promotion_engine.py`

**Internal imports:** `injective_candidate_matcher.py`, `universe_candidates.py`

**Other imports:** `asyncio`, `pathlib`, `sqlite3`, `time`

## `sentinel_logging.py`

**Internal imports:** None detected

**Other imports:** `logging`, `logging.handlers`, `pathlib`

## `sentinel_logging_before_process_isolation.py`

**Internal imports:** None detected

**Other imports:** `logging`, `logging.handlers`, `pathlib`

## `sentinel_logging_before_shared_handler_fix.py`

**Internal imports:** None detected

**Other imports:** `logging`, `logging.handlers`, `pathlib`

## `sentinel_scanner.py`

**Internal imports:** `anomaly_engine.py`, `decision_engine.py`, `paper_engine.py`, `paper_trading.py`, `sentinel_logging.py`, `stream_price_validator.py`

**Other imports:** `asyncio`, `collections`, `injective_quants`, `injective_quants.chain_stream`, `msvcrt`, `pathlib`, `pyinjective.async_client_v2`, `pyinjective.core.network`, `sqlite3`, `sys`, `time`

## `sentinel_scanner_backup.py`

**Internal imports:** None detected

**Other imports:** `asyncio`, `collections`, `injective_quants`, `injective_quants.chain_stream`, `pyinjective.core.network`, `time`

## `sentinel_scanner_before_db.py`

**Internal imports:** None detected

**Other imports:** `asyncio`, `collections`, `injective_quants`, `injective_quants.chain_stream`, `pyinjective.async_client_v2`, `pyinjective.core.network`, `time`

## `sentinel_scanner_before_preentry_monitor.py`

**Internal imports:** `anomaly_engine.py`, `decision_engine.py`, `paper_engine.py`, `paper_trading.py`, `sentinel_logging.py`, `stream_price_validator.py`

**Other imports:** `asyncio`, `collections`, `injective_quants`, `injective_quants.chain_stream`, `msvcrt`, `pathlib`, `pyinjective.async_client_v2`, `pyinjective.core.network`, `sqlite3`, `sys`, `time`

## `sentinel_scanner_before_zero_windows.py`

**Internal imports:** None detected

**Other imports:** `asyncio`, `collections`, `injective_quants`, `injective_quants.chain_stream`, `pathlib`, `pyinjective.async_client_v2`, `pyinjective.core.network`, `sqlite3`, `time`

## `signal_analytics.py`

**Internal imports:** `alert_engine.py`

**Other imports:** `pathlib`, `sqlite3`

## `strategy_lab/baseline_v1.py`

**Internal imports:** None detected

**Other imports:** `collections`, `csv`, `pathlib`

## `strategy_lab/collectors/historical_trades.py`

**Internal imports:** None detected

**Other imports:** `asyncio`, `datetime`, `json`, `pathlib`, `pyinjective.client.model.pagination`, `pyinjective.core.network`, `pyinjective.indexer_client`, `sqlite3`

## `strategy_lab/collectors/historical_trades_before_resume.py`

**Internal imports:** None detected

**Other imports:** `asyncio`, `datetime`, `json`, `pathlib`, `pyinjective.client.model.pagination`, `pyinjective.core.network`, `pyinjective.indexer_client`, `sqlite3`

## `strategy_lab/collectors/historical_trades_v2.py`

**Internal imports:** None detected

**Other imports:** `asyncio`, `datetime`, `json`, `pathlib`, `pyinjective.client.model.pagination`, `pyinjective.core.network`, `pyinjective.indexer_client`, `sqlite3`

## `strategy_lab/collectors/inj_trades.py`

**Internal imports:** None detected

**Other imports:** `asyncio`, `datetime`, `json`, `pathlib`, `pyinjective.client.model.pagination`, `pyinjective.core.network`, `pyinjective.indexer_client`

## `strategy_lab/collectors/normalize_executions.py`

**Internal imports:** None detected

**Other imports:** `collections`, `decimal`, `json`, `pathlib`

## `strategy_lab/collectors/validate_candles.py`

**Internal imports:** None detected

**Other imports:** `collections`, `datetime`, `decimal`, `json`, `pathlib`

## `strategy_lab/discovery/collect_discovery.py`

**Internal imports:** None detected

**Other imports:** `datetime`, `json`, `msvcrt`, `os`, `pathlib`, `requests`, `sqlite3`, `sys`, `time`

## `strategy_lab/discovery/collect_discovery_v1_backup.py`

**Internal imports:** None detected

**Other imports:** `datetime`, `pathlib`, `requests`, `sqlite3`, `time`

## `strategy_lab/discovery/early_mover_detector.py`

**Internal imports:** None detected

**Other imports:** `datetime`, `pathlib`, `sqlite3`

## `strategy_lab/ml/build_features_v3.py`

**Internal imports:** None detected

**Other imports:** `collections`, `csv`, `math`, `pathlib`

## `strategy_lab/ml/build_features_v4.py`

**Internal imports:** None detected

**Other imports:** `collections`, `csv`, `math`, `pathlib`, `sqlite3`

## `strategy_lab/ml/dataset_builder.py`

**Internal imports:** None detected

**Other imports:** `bisect`, `collections`, `csv`, `pathlib`, `sqlite3`

## `strategy_lab/ml/dataset_builder_v2.py`

**Internal imports:** None detected

**Other imports:** `bisect`, `collections`, `csv`, `pathlib`, `sqlite3`

## `strategy_lab/ml/h1_forward_evaluator.py`

**Internal imports:** None detected

**Other imports:** `bisect`, `collections`, `pathlib`, `sqlite3`, `time`

## `strategy_lab/ml/run_h1_forward.py`

**Internal imports:** None detected

**Other imports:** `datetime`, `pathlib`, `subprocess`, `sys`

## `strategy_lab/ml/shadow/evaluator.py`

**Internal imports:** None detected

**Other imports:** `pathlib`, `sqlite3`, `time`

## `strategy_lab/ml/shadow/predictor.py`

**Internal imports:** None detected

**Other imports:** `collections`, `joblib`, `json`, `math`, `numpy`, `pathlib`, `sqlite3`, `time`

## `strategy_lab/ml/train_baseline_v1.py`

**Internal imports:** None detected

**Other imports:** `csv`, `json`, `math`, `numpy`, `pathlib`, `sklearn.ensemble`, `sklearn.metrics`

## `strategy_lab/ml/train_baseline_v2.py`

**Internal imports:** None detected

**Other imports:** `csv`, `json`, `math`, `numpy`, `pathlib`, `sklearn.ensemble`, `sklearn.impute`, `sklearn.metrics`, `sklearn.pipeline`

## `strategy_lab/ml/train_baseline_v3.py`

**Internal imports:** None detected

**Other imports:** `csv`, `json`, `math`, `numpy`, `pathlib`, `sklearn.ensemble`, `sklearn.impute`, `sklearn.metrics`, `sklearn.pipeline`

## `strategy_lab/ml/train_classifier_v1.py`

**Internal imports:** None detected

**Other imports:** `csv`, `json`, `math`, `numpy`, `pathlib`, `sklearn.ensemble`, `sklearn.impute`, `sklearn.metrics`, `sklearn.pipeline`

## `strategy_lab/ml/train_shadow_v1.py`

**Internal imports:** None detected

**Other imports:** `csv`, `datetime`, `hashlib`, `joblib`, `json`, `math`, `numpy`, `pathlib`, `sklearn`, `sklearn.ensemble`, `sklearn.impute`, `sklearn.pipeline`

## `strategy_lab/research/experiment_runner.py`

**Internal imports:** None detected

**Other imports:** `csv`, `datetime`, `hashlib`, `json`, `pathlib`

## `strategy_lab/shadow/automatic_observer.py`

**Internal imports:** None detected

**Other imports:** `contextlib`, `datetime`, `json`, `msvcrt`, `os`, `pathlib`, `sqlite3`, `tempfile`

## `strategy_lab/shadow/run_observer.py`

**Internal imports:** `strategy_lab/shadow/automatic_observer.py`

**Other imports:** `argparse`, `json`, `logging`, `sys`

## `strategy_lab/testnet/__init__.py`

**Internal imports:** None detected

**Other imports:** None detected

## `strategy_lab/testnet/emergency_stop.py`

**Internal imports:** None detected

**Other imports:** `pathlib`

## `strategy_lab/testnet/execution_guard.py`

**Internal imports:** `strategy_lab/testnet/safety.py`

**Other imports:** `decimal`

## `strategy_lab/testnet/safety.py`

**Internal imports:** None detected

**Other imports:** `decimal`

## `strategy_lab/testnet/simulate_order.py`

**Internal imports:** `strategy_lab/testnet/safety.py`

**Other imports:** `asyncio`, `decimal`, `keyring`, `pyinjective.async_client_v2`, `pyinjective.composer_v2`, `pyinjective.core.network`, `pyinjective.proto.cosmos.base.v1beta1.coin_pb2`, `pyinjective.transaction`, `pyinjective.wallet`

## `strategy_lab/testnet/test_order_encoding.py`

**Internal imports:** None detected

**Other imports:** `decimal`, `pyinjective.composer_v2`, `unittest`

## `strategy_lab/testnet/wallet_manager.py`

**Internal imports:** None detected

**Other imports:** `argparse`, `keyring`, `pyinjective.wallet`, `sys`

## `strategy_lab/tests/test_experiment_runner.py`

**Internal imports:** None detected

**Other imports:** `experiment_runner`, `pathlib`, `sys`, `unittest`

## `strategy_lab/tests/test_pagination_safety.py`

**Internal imports:** None detected

**Other imports:** `copy`, `decimal`, `json`, `normalize_executions`, `pathlib`, `sys`, `unittest`

## `strategy_lab/tests/test_shadow_runner.py`

**Internal imports:** `strategy_lab/shadow/run_observer.py`

**Other imports:** `json`, `unittest.mock`

## `stream_price_validator.py`

**Internal imports:** None detected

**Other imports:** `contextlib`, `math`, `pathlib`, `sqlite3`

## `tests/test_market_id_consistency.py`

**Internal imports:** None detected

**Other imports:** `ast`, `pathlib`, `sqlite3`, `types`

## `tests/test_stream_price_integrity.py`

**Internal imports:** None detected

**Other imports:** `ast`, `collections`, `pathlib`, `unittest.mock`

## `tests/test_stream_price_validator.py`

**Internal imports:** `stream_price_validator.py`

**Other imports:** `pytest`, `sqlite3`

## `tools/sentipedia_crawler.py`

**Internal imports:** None detected

**Other imports:** `ast`, `datetime`, `json`, `pathlib`, `sqlite3`

## `universe_baseline.py`

**Internal imports:** None detected

**Other imports:** `pathlib`, `sqlite3`, `statistics`

## `universe_candidates.py`

**Internal imports:** `universe_baseline.py`

**Other imports:** None detected

## `universe_radar.py`

**Internal imports:** `promotion_engine.py`

**Other imports:** `asyncio`, `datetime`, `pathlib`, `requests`, `sqlite3`, `statistics`, `sys`, `time`

## `universe_radar_backup.py`

**Internal imports:** None detected

**Other imports:** `datetime`, `requests`, `statistics`

## `volume_test.py`

**Internal imports:** None detected

**Other imports:** `asyncio`, `pyinjective.async_client_v2`, `pyinjective.core.network`

## `strategy_lab/v2/strategy_v2.py`

**Internal imports:** None detected

**Other imports:** None detected

## `strategy_lab/v2/position_sizing.py`

**Internal imports:** None detected

**Other imports:** `math`

## `strategy_lab/v2/exit_evaluator.py`

**Internal imports:** None detected

**Other imports:** `math`

## `strategy_lab/v2/observer.py`

**Internal imports:** `strategy_lab/v2/strategy_v2.py` (resolved via local script-directory import)

**Other imports:** `datetime`, `json`, `pathlib`, `sqlite3`
