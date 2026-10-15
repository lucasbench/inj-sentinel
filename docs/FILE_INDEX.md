# Sentipedia — File Index

**Source:** GitHub `main` tree reviewed 2026-10-14. This is a **curated starting map**, not yet an exhaustive verified file-by-file description. Click paths to inspect current source. Names and roles must be verified against implementation before modification.

## Main application
| File | Responsibility / investigation starting point |
|---|---|
| [sentinel_scanner.py](../sentinel_scanner.py) | Scanner, market windows, price integrity and paper-position monitoring |
| [universe_radar.py](../universe_radar.py) | Broad market monitoring |
| [universe_candidates.py](../universe_candidates.py) | Universe candidate selection |
| [universe_baseline.py](../universe_baseline.py) | Universe baseline logic |
| [promotion_engine.py](../promotion_engine.py) | Market promotion |
| [anomaly_engine.py](../anomaly_engine.py) | Anomaly analysis |
| [alert_engine.py](../alert_engine.py) | Alerts and persistence |
| [decision_engine.py](../decision_engine.py) | Trading decision logic |
| [paper_trading.py](../paper_trading.py) | Paper positions, portfolio, settings |
| [paper_engine.py](../paper_engine.py) | Paper events / market price observations |
| [stream_price_validator.py](../stream_price_validator.py) | Streamed TRADE price validation |
| [dashboard.py](../dashboard.py) | Local dashboard and HTTP routes |
| [sentinel_logging.py](../sentinel_logging.py) | Logging helpers |
| [signal_analytics.py](../signal_analytics.py) | Signal analysis |
| [injective_candidate_matcher.py](../injective_candidate_matcher.py) | Candidate matching |

## Research and execution safety
| Directory / file | Purpose |
|---|---|
| [strategy_lab/collectors](../strategy_lab/collectors) | Historical trades, normalization, candle validation |
| [strategy_lab/discovery](../strategy_lab/discovery) | Research-only Early Movers discovery |
| [strategy_lab/ml](../strategy_lab/ml) | H1 forward evaluator and frozen spec |
| [strategy_lab/research](../strategy_lab/research) | Experimental strategy evaluation |
| [strategy_lab/shadow](../strategy_lab/shadow) | Read-only evidence observer |
| [strategy_lab/testnet](../strategy_lab/testnet) | Testnet simulation and safety utilities |
| [strategy_lab/tests](../strategy_lab/tests) | Strategy Lab tests |
| [execution_audit](../execution_audit) | Separate paper-trade execution evidence |
| [tests](../tests) | Main application tests |

## Important operational documentation
- [SENTINEL_PROJECT_STATE.md](../SENTINEL_PROJECT_STATE.md)
- [SENTINEL_RESTART.md](../SENTINEL_RESTART.md)
- [README.md](../README.md)

## Legacy and diagnostic source
The tree also contains older `sentinel_scanner_*.py` copies, test scripts, and diagnostics. Do **not** infer that these are active launch targets or delete them based on their names.

## Coverage and limitations
GitHub excludes untracked local files and ignored databases. The October 12 project-state audit references untracked historical collectors and testnet guard files that were not present in the reviewed tracked tree. A later push may change this inventory. The full Python file/symbol listing is a follow-up task.
