# Sentinel

Market monitoring and strategy research for Injective perpetual markets.

> **Status (2026-11-13):** research and paper trading only. No code in this
> repository places a real-money order. The only signed transactions are tiny
> test orders on Injective **testnet**.

Nothing here is financial advice, and nothing here has been shown to make
money with real orders.

## What runs today

| Component | Command | What it does |
|---|---|---|
| Scanner | `sentinel_scanner.py` | Streams Injective trades, builds 5-minute market windows, records alerts. Opens no new paper trades (see "Retired" below). |
| Universe Radar | `universe_radar.py --continuous` | Watches the wider market list and promotes active markets to the scanner. |
| Dashboard | `dashboard.py` | Local web page on `127.0.0.1`. Shows the FC3 and FC2 panels, then the retired paper portfolio. |
| FC3 carry (dry run) | `strategy_lab/carry/fc3_carry.py` | Once a day: decides whether to hold long INJ spot + short INJ perp to collect funding. Paper only, $500. |
| FC3 testnet mirror | `strategy_lab/carry/fc3_testnet.py --broadcast` | Repeats the FC3 decision on testnet at about $1 per order. |
| Funding comparison | dashboard panel, `funding_panel.py` | Read-only table of yearly funding rates on Injective and Hyperliquid, from collected data. Not a trading signal. |
| Big-move alerts | `strategy_lab/discovery/move_alerts.py` | Telegram message when any top-1,000 coin moves 10% or more, up or down, in an hour. Information only. Needs a one-time `--setup`. |
| FC2 trend (evaluator) | `strategy_lab/research/fc2_trend.py --update` | Once a day: 60-day trend on BTC and ETH, forward paper record. |
| US carry research (EXP009) | `strategy_lab/collectors/bitnomial_funding.py`, `strategy_lab/carry/us_carry_sampler.py --sample` | Hourly: Kraken US perp (Bitnomial) funding and Kraken spot / perp book costs into the research DB. Public data only, no account. `--report` prints the summary. |

The nightly Task Scheduler job (`strategy_lab/research/run_fc2_hidden.vbs`)
runs FC2, the Injective and Hyperliquid funding collectors, FC3 and the
testnet mirror in that order,
with no console window. Logs go to `logs/`.

## Strategies

| Name | Idea | State | Spec |
|---|---|---|---|
| Alert strategy (V1) | Trade in the direction of abnormal 5-minute activity | **Retired 2026-11-12.** No edge after costs (EXP002). Open positions run to stop or target. | – |
| H1 | Short after a +1% five-minute move | Forward observation only | `strategy_lab/ml/H1_FROZEN_SPEC.md` |
| FC1 | Two momentum/reversal rules picked from a 96-cell grid | Forward observation only; the spec itself expects them to fail | `strategy_lab/research/FC1_FROZEN_SPEC.md` |
| FC2 trend | 60-day trend, BTC and ETH, volatility-sized | Forward paper test, review after 180 days | `strategy_lab/research/FC2_FROZEN_SPEC.md` |
| FC3 carry | Long INJ spot, short INJ perp, collect funding | Dry run + testnet mirror, review 2026-11-25 | `strategy_lab/carry/FC3_FROZEN_SPEC.md` |
| FC4 carry | FC3, but a rebalance is never skipped for cost | Dry run beside FC3 from 2026-11-16 | `strategy_lab/carry/FC4_FROZEN_SPEC.md` |
| ML shadow v1 | Random forest on 5-minute windows | Shadow predictions only; no advantage over baseline so far | `strategy_lab/ml/` |

A frozen spec is not changed on forward results. A change is a new candidate
with its own record.

Research write-ups are in `strategy_lab/research/EXP002` to `EXP007`. In
short: the alert features, the first ML models and an Injective-vs-OKX
lead-lag idea showed no edge after costs. Funding carry (EXP007) is the first
result that looks structural, but its backtest covers only about 170 days.

## Setup

Windows. The scanner and some runners use Windows-only file
locking.

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Start each process in its own PowerShell window from the project root. Read
`SENTINEL_RESTART.md` first: it lists what to check so that two scanners never
run at once.

```powershell
.venv\Scripts\python.exe universe_radar.py --continuous
.venv\Scripts\python.exe sentinel_scanner.py
.venv\Scripts\python.exe dashboard.py
```

## Tests

```powershell
.venv\Scripts\python.exe -m pytest
```

This runs `tests/` and `strategy_lab/tests/`. Four pagination tests are
skipped unless the local sample `strategy_lab/data/inj_trades_sample.json`
exists. The `*_test.py` files in the project root are manual scripts that
call live services, not automated tests.

## Data and secrets

- Databases, journals, logs and research data are git-ignored and live only
  on the machine that runs Sentinel. Back them up separately.
- The testnet wallet key is stored in Windows Credential Manager through
  `keyring`. It is never written to a file in this repository.
- `strategy_lab/testnet/secrets/TRADING_STOPPED` is the emergency stop: while
  that file exists, the testnet mirror sends nothing.
- The Telegram bot token for big-move alerts is also stored in Windows
  Credential Manager (`move_alerts.py --setup`), never in a file.
- `app.py` reads `OPENAI_API_KEY` from the environment.

## More documentation

- `SENTINEL_PROJECT_STATE.md`: project history and current state.
- `SENTINEL_RESTART.md`: reboot and restart procedure.
- `docs/sentipedia/`: generated architecture, function and schema indexes.
