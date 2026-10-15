# Sentipedia — Start Here

**Repository:** `lucasbench/inj-sentinel`  
**Documentation branch:** `docs/sentipedia-foundation`  
**Initial source review:** 2026-10-14  
**Status:** Foundation / partial inventory. Do not treat this as a completed code audit.

## Read in this order
1. [Safety rules](SAFETY_RULES.md) before suggesting changes.
2. [Project state](../SENTINEL_PROJECT_STATE.md) for last documented audit, known gaps, and dated observations.
3. [Restart guide](../SENTINEL_RESTART.md) for Windows process/task procedures and outstanding deployment cautions.
4. [Architecture](ARCHITECTURE.md) for component overview.
5. [File index](FILE_INDEX.md) to find likely source owners.
6. [Function index](FUNCTION_INDEX.md) for how to generate a precise, source-derived symbol catalog.

## Source of truth
- Actual code at a **specific Git commit** is authoritative for implementation.
- Project-state and restart documents are evidence of **dated observations**, not proof of current runtime health.
- Local uncommitted files, SQLite databases, secrets, scheduled-task configuration, and running processes are **not visible from GitHub**.
- A function name or file name is not proof of runtime ownership: inspect call sites and side effects.
- Do not claim tests passed unless a run result is available.

## New-chat handoff
Ask: "Read Sentipedia's docs/START_HERE.md and the current SENTINEL_PROJECT_STATE.md; verify the latest commit and relevant source before making changes."

Record at the end of each development session: branch and commit, files changed, tests and outcomes, live-process effects, unresolved risks, and the exact next step.

## Documentation workflow
Make documentation changes in the same branch/PR as related code changes. Regenerate the source symbol catalog with `python tools/generate_function_index.py` once the generator is added; review prose and safety notes manually. Until then, [FUNCTION_INDEX.md](FUNCTION_INDEX.md) is an explicit placeholder, not an exhaustive index.
