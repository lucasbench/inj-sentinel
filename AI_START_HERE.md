# Sentinel ? AI Start Here

## Purpose

This is the entry point for AI coding sessions working on Sentinel.

Read this document before modifying code. Use the generated Sentipedia
documentation to locate functions and dependencies instead of repeatedly
searching the entire repository.

## Repository navigation

- `sentinel_scanner.py` ? multi-market scanner and reference monitoring
- `paper_trading.py` ? paper trading and position management
- `universe_radar.py` ? market discovery and monitoring
- `dashboard.py` ? dashboard functionality
- `execution_audit/` ? execution evidence and auditing
- `strategy_lab/` ? research, experiments, ML, and testnet components
- `tests/` ? regression tests

These descriptions are navigation hints, not a verified runtime architecture.

## Generated Sentipedia documentation

- `docs/sentipedia/ARCHITECTURE.md` ? component and source-file map
- `docs/sentipedia/DATABASE_SCHEMA.md` ? SQLite tables, indexes, views, and triggers
- `docs/sentipedia/FUNCTION_INDEX.md` ? functions, classes, and source locations
- `docs/sentipedia/DEPENDENCY_MAP.md` ? static import relationships
- `docs/sentipedia/index.json` ? machine-readable source inventory

Regenerate documentation after code changes:

    .\.venv\Scripts\python.exe .\tools\sentipedia_crawler.py

## Safety and development rules

1. Work one step and one PowerShell command at a time.
2. Wait for command output before proceeding.
3. Do not start a second scanner.
4. Do not change the production SQLite database without explicit approval.
5. Do not modify trading strategies, risk parameters, or execution permissions
   without discussion.
6. Preserve market-ID consistency and price-integrity protections.
7. Run regression tests before restarting the scanner.
8. Keep historical backups separate from active implementation.
9. Review Git changes before committing or pushing.
10. Never assume static analysis proves runtime behavior.

## Documentation limitations

Sentipedia currently indexes Python source using AST analysis.
It does not fully resolve dynamic imports, runtime call graphs,
configuration dependencies, or database relationships.

Verify relevant implementation details before changing behavior.

## Current project priorities

- Maintain reliable market monitoring and price-integrity enforcement.
- Keep paper-trading and market-ID protections intact.
- Expand Sentipedia with architecture, database schema, and component maps.
- Preserve reproducible Git checkpoints.

## ML Shadow Research - October 2026

### Current architecture

Sentinel has a research-only machine learning pipeline.

- `strategy_lab/ml/train_shadow_v1.py` - trains the frozen shadow_v1 model.
- `strategy_lab/ml/models/shadow_v1.joblib` - trained model artifact.
- `strategy_lab/ml/models/shadow_v1_metadata.json` - model metadata and feature definitions.
- `strategy_lab/ml/shadow/predictor.py` - generates predictions using recent market windows.
- `strategy_lab/ml/shadow/evaluator.py` - evaluates predictions against subsequent MARK price observations.
- `strategy_lab/ml/shadow/ml_shadow_research.db` - separate research database.
- `strategy_lab/ml/run_ml_shadow.py` - runs predictor and evaluator sequentially.

### Automated execution

Windows Task Scheduler task: Sentinel-ML-Shadow

- Runs every five minutes.
- Uses the project's Python virtual environment.
- Runs the predictor followed by the evaluator.
- Uses a file lock to prevent overlapping runner executions.
- Writes logs to `strategy_lab/ml/logs/ml_shadow.log`.
- Reads the production SQLite database in read-only mode.
- Writes prediction and evaluation results only to the ML research database.
- Does not execute trades.
- Uses Interactive logon and requires an active Windows login session.
- Cannot execute while the computer is asleep.

The scheduled task is local Windows configuration and is not automatically
recreated by cloning the Git repository.

### Model behavior

The current model is shadow_v1, a Random Forest classifier.

It predicts the direction of future market price movement using 14 features
derived from market windows and prior market activity.

The predictor records model probabilities and prediction timestamps.
The evaluator records subsequent MARK price observations and forward returns.

The model does not automatically retrain or update its parameters.
Collecting outcomes is not equivalent to self-learning.

### Known research limitations

- No demonstrated positive trading expectancy.
- Historical training labels use market-window-relative entry times.
- Live shadow evaluations use prediction-time-relative entry prices.
- Historical market-window persistence timestamps are unavailable.
- Zero-trade market windows have missing price-change and buy-percentage fields.
- MARK prices are not guaranteed executable trading prices.
- Trading fees, slippage, and execution constraints require further validation.
- Existing performance samples are small and should not be used to optimize
  strategy thresholds without independent forward validation.

### ML development rules

1. Keep shadow_v1 frozen as a research baseline.
2. Never enable live trading through ML research changes.
3. Never modify the active paper-trading strategy without explicit approval.
4. Use read-only connections when accessing the production database.
5. Store ML research results separately from production trading data.
6. Avoid training-label leakage and future-information contamination.
7. Validate candidate models chronologically using unseen data.
8. Do not promote models based solely on classification accuracy.
9. Evaluate returns after realistic trading costs and against simple baselines.
10. Review scheduled-task behavior and logs before changing automation.
11. Do not commit SQLite databases, runtime logs, lock files, or generated
    datasets without explicit review.
12. Preserve existing model artifacts and reproducibility metadata.

### Next ML milestones

- Collect a larger forward prediction and outcome dataset.
- Resolve training-label and prediction-time alignment.
- Establish reliable feature-availability and missing-data handling.
- Build an independently validated shadow_v2 candidate.
- Develop controlled periodic retraining with model versioning.
- Compare candidate models against shadow_v1 before promotion.
- Keep all model improvements research-only until trading performance
  and execution safety are demonstrated.
