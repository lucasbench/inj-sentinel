# Sentipedia — Safety Rules

These rules summarize the repository's documented local-first operating constraints. Confirm against current source and operator approval before execution.

1. Preserve active V1 scanner, Universe Radar, dashboard, paper-trading processes, strategies, risk parameters, and databases unless explicitly authorized.
2. No real-money or mainnet order execution is authorized. Testnet simulation is not proof of successful broadcast.
3. Never delete, reset, or overwrite production SQLite files, backups, research ledgers, or checkpoints as a documentation task.
4. The October 12 audit did **not** establish a complete consistent production backup and isolated restore. Verify recovery independently before risky changes.
5. Do not launch duplicate scanner or paper-trading workers. Inspect running processes and scheduled tasks first.
6. Do not confuse shadow observation, historical research, paper trading, and on-chain execution.
7. No strategy or ML profitability is established by the existing exploratory research.
8. Keep generated documentation read-only with respect to application modules and databases.
9. Do not place API keys, wallet secrets, personal tokens, or database contents in Git or documentation.
10. Documentation-only changes must not import or execute Sentinel application modules.

## Important dated deployment warning
The repository's `SENTINEL_RESTART.md` dated 2026-10-14 states that the TRADE-price integrity patch was present in source but **not yet activated and validated in a restarted scanner**. Verify newer evidence before claiming otherwise.

## Operational references
- [Project state](../SENTINEL_PROJECT_STATE.md)
- [Windows restart guide](../SENTINEL_RESTART.md)
