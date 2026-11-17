# Sentinel — rules for Claude

Market monitoring and strategy research for Injective perpetual markets.
**Research and paper trading only.** No code here places a real-money order;
the only signed transactions are tiny Injective **testnet** orders.

Read these when the task touches them (don't duplicate them here):
- `README.md` — what runs today, strategy table, setup, tests, secrets.
- `SENTINEL_PROJECT_STATE.md` — history, current state, latest progress updates.
- `SENTINEL_RESTART.md` — reboot/restart procedure, scheduled tasks.
- `AI_START_HERE.md` — navigation and ML shadow research rules.
- `docs/sentipedia/` — generated architecture, function index, DB schema,
  dependency map. Use it to find code before searching the whole repo.
  It is static AST analysis: it does not prove runtime behaviour.

## Hard rules — never without the user's explicit approval in chat

1. **No real trading.** Never enable live/mainnet orders, never add code that
   could place one. Testnet only, and only through the existing guarded paths.
2. **Never weaken safety.** Keep the emergency stop
   (`strategy_lab/testnet/secrets/TRADING_STOPPED`), execution guards,
   market-ID consistency and price-integrity (TRADE/MARK) protections intact.
3. **Don't change strategies or risk.** No edits to active strategy logic,
   risk parameters, position sizing or execution permissions without
   discussion first.
4. **Frozen specs stay frozen.** `*_FROZEN_SPEC.md` strategies (H1, FC1, FC2,
   FC3, FC4) and the shadow_v1 model are never changed because of forward
   results. A change is a new candidate (e.g. FC5) with its own spec, state
   and journal.
5. **Production database is sacred.** `sentinel_history.db` is never
   modified, reset, overwritten or deleted. Open it read-only
   (`file:...?mode=ro`) for research. Research results go to separate
   databases. Never copy a live SQLite DB file as a "backup" — use the
   SQLite online backup API. Never overwrite existing backups.
6. **One scanner only.** Before starting `sentinel_scanner.py`,
   `universe_radar.py` or `dashboard.py`, check running processes and
   scheduled tasks (see `SENTINEL_RESTART.md`). Never start a duplicate or
   manually duplicate a scheduled job.
7. **No cloud migration** (Azure etc.) until local validation is done.
8. **Secrets** live in Windows Credential Manager via `keyring` (testnet
   wallet key, Telegram token). Never write, print or commit them.

## Working rules

- **Inspect before acting.** Look at processes, files and git state before
  starting, changing or deleting anything. Static analysis ≠ runtime proof:
  verify behaviour before changing it.
- **Small steps.** One change at a time; check each command's output before
  the next.
- **Tests before restart.** Run `.venv\Scripts\python.exe -m pytest` (covers
  `tests/` and `strategy_lab/tests/`) before restarting the scanner. Root
  `*_test.py` files are manual scripts that hit live services — don't run
  them as tests.
- **Regenerate docs after code changes:**
  `.venv\Scripts\python.exe tools\sentipedia_crawler.py`
- **Honest research.** No label leakage or future information; validate
  chronologically on unseen data; judge returns after realistic fees and
  slippage against simple baselines, not accuracy. Paper P&L and MARK prices
  are not executable performance. Small samples don't justify tuning.
- **Keep backups separate** from active code (`*_before_*.py` files are
  historical snapshots; don't edit or import them).

## Git

- Use the project venv: `.venv\Scripts\python.exe`.
- Stage explicit paths only — **never `git add -A` or `git add .`**
  (the tree has many untracked backups, DBs, CSVs and zips).
- Never commit databases, logs, lock files, generated datasets, secrets or
  audit zips without review.
- No destructive git (`reset --hard`, `clean`, force push, branch delete).
- Show the diff and ask before committing or pushing.

## Talking to the user

The user lets Claude do the work but wants to stay oriented. After each piece
of work, say plainly:
- what is **running** now, what is **research/paper only**, and **which file**
  does it;
- never imply something trades with real money when it doesn't.
When state changes, add a dated "Progress update" to
`SENTINEL_PROJECT_STATE.md` and keep the README "What runs today" table true.
