# Sentipedia — Architecture Overview

**Scope:** Initial component map derived from the repository's README, project-state report, restart guide, and source tree. Detailed call graphs and database write-path verification remain outstanding.

```text
Injective market data
       |
       +--> universe_radar.py / universe_* --> market discovery and monitoring
       |
       +--> sentinel_scanner.py --> rolling market windows
                    |                    |
                    v                    v
             anomaly_engine.py     market/price integrity checks
                    |
                    v
             alert_engine.py / decision_engine.py
                    |
                    v
             paper_trading.py / paper_engine.py
                    |
                    v
              sentinel_history.db
                    |
                    +--> dashboard.py (local UI)
                    +--> strategy_lab/ (research, shadow, discovery)
                    +--> execution_audit/ (separate paper-entry evidence)
```

This is a **conceptual map**, not a verified complete call graph.

## Production / local V1
- `universe_radar.py`: broader market-universe monitoring.
- `sentinel_scanner.py`: live scanner and integration point for market windows, monitoring, and paper-position management.
- `anomaly_engine.py`, `alert_engine.py`, `decision_engine.py`: anomaly, alert, and decision responsibilities; inspect implementation before editing.
- `paper_trading.py`: paper positions, settings, portfolio accounting.
- `paper_engine.py`: paper events and market-price observations; **not interchangeable** with `paper_trading.py`.
- `dashboard.py`: local Flask UI; audit endpoints before any remote exposure.
- `stream_price_validator.py`: validation of streamed TRADE prices against independent references, per October 14 patch notes.

## Research and evidence systems
- `strategy_lab/ml/`: frozen H1 forward hypothesis and research-only evaluator.
- `strategy_lab/shadow/`: read-only evidence observer; **not independent ML inference**.
- `strategy_lab/research/`: exploratory strategy experiments, not validated trading performance.
- `strategy_lab/discovery/`: separate Early Movers market discovery.
- `strategy_lab/collectors/`: historical data utilities; completeness/pagination require verification.
- `strategy_lab/testnet/`: testnet wallet, safety checks and order simulation; no verified broadcast.
- `execution_audit/`: paper-entry and quote evidence, separate from shadow observer.

## Operational boundaries
Production SQLite is `sentinel_history.db`. Research databases, evidence files, and runtime logs are not committed. October 12 row counts and process IDs are **historical snapshots**. The October 14 restart guide identifies three research/discovery scheduled tasks, but does not establish unattended startup of scanner/dashboard/radar.

## Pending verification
Complete database schema and writer map, actual call graph, all entrypoints, all HTTP routes, task configurations, execution safety integration, and current patch deployment status.
