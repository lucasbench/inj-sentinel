# SENTINEL - WINDOWS REBOOT AND RESTART GUIDE

Updated: 2026-10-14
Project: C:\Users\miche\inj-sentinel

## IMPORTANT

The TRADE-price integrity patch is present in source code but has
not yet been activated or verified in a restarted scanner.

Do not start duplicate scanner instances. Do not enable live orders.
Do not delete or reset SQLite databases.

## 1. Before rebooting

Open PowerShell in the Sentinel project directory:

    cd C:\Users\miche\inj-sentinel

Check the running processes:

    Get-CimInstance Win32_Process |
        Where-Object { $_.CommandLine -match 'sentinel_scanner.py|dashboard.py|universe_radar.py' } |
        Select-Object ProcessId, ParentProcessId, CommandLine

Allow running database operations to finish before shutting down.
Use a normal Windows restart rather than forcibly terminating Python.

## 2. After reboot - inspect first

Open PowerShell:

    cd C:\Users\miche\inj-sentinel

Check whether any Sentinel processes started automatically:

    Get-CimInstance Win32_Process |
        Where-Object { $_.CommandLine -match 'sentinel_scanner.py|dashboard.py|universe_radar.py' } |
        Select-Object ProcessId, ParentProcessId, CommandLine

Check relevant scheduled tasks:

    Get-ScheduledTask |
        Where-Object { $_.TaskName -match 'Sentinel' } |
        Select-Object TaskName, State

Do not manually start a process if it is already running.

## 3. Known manual startup commands

Run each process in its own PowerShell window, from the project root.

Universe Radar:

    .\.venv\Scripts\python.exe .\universe_radar.py --continuous

Scanner:

    .\.venv\Scripts\python.exe .\sentinel_scanner.py

Dashboard:

    .\.venv\Scripts\python.exe .\dashboard.py

IMPORTANT: These are known invocation commands, not yet an
approved unattended restart sequence.

The scanner may manage paper trading internally. Do not launch a
separate paper trader without verifying its ownership.

The dashboard and scanner previously showed parent/child Python
process pairs. Investigate whether these are reloaders or duplicate
workers before interpreting process counts.

## 4. Other scheduled components

Previously identified:

- Sentinel-H1-Forward-Research
- Sentinel-Shadow-Observer

These are separate from the scanner and dashboard.

Verify Task Scheduler configuration and status rather than
launching additional manual copies.

Execution Audit does not have a confirmed automatic schedule.
Do not start catch-up without preserving its evidence.

## 5. Verify after startup

Confirm:
- Exactly one intended scanner worker is managing positions.
- Universe Radar is running once.
- Dashboard responds normally.
- No unexpected database write failures occur.
- Market-health and integrity records are updating.
- Open paper positions are visible and accounted for.
- No live order execution has been enabled.

The TRADE-price gate must be verified using real streamed prices
before declaring the patched scanner production-ready.

## 6. Recovery and rollback

If the patched scanner behaves unexpectedly:

1. Avoid launching additional scanner copies.
2. Preserve logs, database state, and process information.
3. Stop the affected process gracefully.
4. Review the Git checkpoint and previous known-good revision.
5. Restore only through an explicitly reviewed rollback procedure.

Do not overwrite production SQLite or reset paper positions.
Do not run destructive Git commands.

## 7. Next-chat instructions

Read SENTINEL_PROJECT_STATE.md first.
Proceed one PowerShell command at a time.
Verify existing processes and scheduled tasks before starting anything.
Do not modify production strategy or risk parameters.
Do not activate real trading.


## 8. Verified Windows Task Scheduler configuration

Verified on 2026-10-14.

| Task | Repetition | Multiple instances |
| --- | --- | --- |
| Sentinel-H1-Forward-Research | Every 5 minutes | IgnoreNew |
| Sentinel-Microcap-Discovery | Every 15 minutes | IgnoreNew |
| Sentinel-Shadow-Observer | Every 5 minutes | IgnoreNew |

All three tasks:
- Are enabled.
- Use C:\Users\miche\inj-sentinel as their working directory.
- Have configured repetition triggers.
- Were in Ready state when inspected.

Ready does not mean Running.

IgnoreNew prevents overlapping instances launched by the same
scheduled task. It does not prevent manually launched duplicates.

No direct scanner, dashboard, or Universe Radar launcher was found
among these Sentinel-named scheduled tasks.

After reboot:
1. Inspect existing Python processes before launching anything.
2. Verify the scheduled tasks and their last-run results.
3. Start missing manual components only after confirming they
   are not already running.
4. Do not manually duplicate scheduled research jobs.

Whether these tasks execute immediately at Windows startup
has not been verified.

The patched TRADE-price gate remains unactivated and requires
real streamed-price validation before controlled deployment.
