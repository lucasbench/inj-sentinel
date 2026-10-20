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
