$ErrorActionPreference = "Stop"

$root = "C:\Users\miche\inj-sentinel"
$python = Join-Path $root ".venv\Scripts\python.exe"
$script = Join-Path $root "strategy_lab\discovery\collect_discovery.py"
$log = Join-Path $root "strategy_lab\discovery\scheduled_task.log"

Set-Location $root

"=== START $(Get-Date -Format o) ===" | Out-File $log -Append

try {
    & $python $script *>> $log
    $exitCode = $LASTEXITCODE

    "EXIT CODE: $exitCode" | Out-File $log -Append
    exit $exitCode
}
catch {
    "LAUNCH ERROR: $_" | Out-File $log -Append
    exit 1
}
