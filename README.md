\# Sentinel



\*\*Market Intelligence \& Paper Signal Engine for Injective\*\*



Sentinel is an experimental market-monitoring, signal-analysis, and paper-trading system built around Injective perpetual markets.



The project continuously observes market activity, builds rolling market windows, detects anomalous behavior, generates directional signals, and tests those signals through an equity-aware paper-trading engine.



> \*\*Status:\*\* Active development / paper-trading validation  

> Sentinel does not currently execute live-money trades.



\---



\## Current Architecture



Sentinel currently includes:



\- Dynamic Injective perpetual-market discovery

\- Multi-market live trade streaming

\- Universe Radar market monitoring

\- Dynamic market promotion

\- Core, promoted, and activity-based watchlists

\- Open-position market pinning

\- 5-minute market-window persistence

\- Anomaly and signal detection

\- Signal Journal

\- Trade decision engine

\- Paper-trading execution engine

\- Equity-aware risk management

\- Live position monitoring

\- Web dashboard

\- Historical signal evaluation



The system uses SQLite for persistent market, signal, and paper-trading data.



\---



\## Market Monitoring



Sentinel discovers available Injective perpetual markets and dynamically selects markets for active monitoring.



The active scanner universe can contain:



\- Core markets

\- Promoted markets

\- Activity-selected markets

\- Markets pinned because Sentinel has an open paper position



The Universe Radar monitors broader market activity and can promote markets into the active Sentinel watchlist.



\---



\## Market Windows



Live market activity is aggregated into rolling 5-minute market windows.



Stored market data includes metrics such as:



\- Open price

\- High price

\- Low price

\- Close price

\- Trade count

\- Quantity

\- Notional activity

\- Price movement

\- Buy/sell activity

\- Liquidations



These windows provide historical input for anomaly detection, signal analysis, and later performance evaluation.



\---



\## Signal Engine



Sentinel evaluates market windows for abnormal activity and can generate directional signals.



Signals currently contain information such as:



\- Market

\- Direction

\- Confidence

\- Anomaly score

\- Reference price

\- Trade activity ratios

\- Notional ratios

\- Range expansion

\- Price movement



Qualified signals are persisted for later analysis.



\---



\## Signal Journal



The Signal Journal tracks qualified market events and their subsequent performance.



Forward evaluation currently includes:



\- 5-minute result

\- 15-minute result

\- 30-minute result

\- 60-minute result



This system is currently undergoing validation to ensure that repeated observations of one continuous anomaly are not incorrectly treated as statistically independent signal events.



\---



\## Paper Trading



Sentinel includes an automated paper-trading engine.



When an actionable signal passes the required checks, Sentinel can create and manage a simulated position.



Current functionality includes:



\- LONG and SHORT positions

\- Fresh live execution pricing

\- Stop-loss calculation

\- Take-profit calculation

\- Position sizing

\- Risk/reward calculation

\- Realized P\&L

\- Unrealized P\&L

\- Portfolio equity tracking



\---



\## Risk Management



Paper trading uses equity-aware risk management.



Current controls include:



\- Risk per trade

\- Maximum portfolio risk

\- Maximum number of open positions

\- One open position per symbol

\- Remaining risk-capacity calculation

\- Position sizing based on current portfolio equity



Risk settings are configurable and are intentionally being kept conservative during validation.



\---



\## Execution Safety



Several execution-safety protections have been added during development.



\### Fresh Entry Pricing



Paper trades use a fresh live market price instead of the historical signal reference price.



Entry prices older than the configured freshness limit are rejected.



\### Temporal Protection



Market observations that occurred before a position was opened cannot close that position.



Historical candles that overlap the position entry boundary are also prevented from incorrectly managing the trade.



\### Exit Timestamp Integrity



Live exits use the timestamp of the market observation that triggered the exit rather than the later processing timestamp.



\### Race-Safe Closing



Multiple position-management paths may observe the same position.



Database status checks prevent multiple managers from reporting the same position as independently closed.



\---



\## Live Position Management



Open positions can be monitored using live market data.



Sentinel currently supports position management from:



\- Streamed trade prices

\- Injective mark-price monitoring

\- Historical market windows



Position markets remain pinned to Sentinel monitoring while the position is open.



\---



\## Dashboard



Sentinel includes a local Flask dashboard that displays system state and paper-trading activity.



Current dashboard components include:



\- Paper portfolio

\- Current equity

\- Realized P\&L

\- Open risk

\- Available risk

\- Open positions

\- Win/loss record

\- Current market price

\- Entry price

\- Stop price

\- Target price

\- Unrealized P\&L

\- Signal information

\- Market/watchlist information



\---



\## Current Validation Phase



Sentinel is currently undergoing an extended paper-trading soak test.



The current focus is validating the integrity of the data and execution pipeline before modifying trading thresholds or optimizing strategy performance.



Primary investigation areas are:



1\. \*\*Signal-event independence\*\*



&#x20;  Determine whether repeated qualifying 5-minute windows represent genuinely new signal events or repeated observations of one continuous anomaly.



2\. \*\*Forward-evaluation coverage\*\*



&#x20;  Investigate `NO DATA` results in the 5m / 15m / 30m / 60m signal evaluator.



3\. \*\*Market coverage\*\*



&#x20;  Verify how the Universe Radar, promoted markets, active scanner subscriptions, and anomaly-processing universe interact.



4\. \*\*Performance integrity\*\*



&#x20;  Confirm that performance statistics represent valid signal/trade observations before using them to tune the strategy.



No strategy thresholds should be optimized until these validation checks are complete.



\---



\## Development Philosophy



Sentinel is being developed incrementally:



\*\*Observe → Measure → Test → Fix → Regression Test → Soak Test → Optimize\*\*



Execution correctness and data integrity take priority over maximizing short-term paper-trading performance.



\---



\## Disclaimer



Sentinel is an experimental software project for research, development, and paper-trading purposes.



It is not financial advice and should not be assumed to produce profitable trading results. Cryptocurrency and derivatives trading involve substantial risk.

