import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVALUATOR = ROOT / "strategy_lab/ml/h1_forward_evaluator.py"
LOG_DIR = ROOT / "strategy_lab/ml/logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)

timestamp = datetime.now(timezone.utc).isoformat()
log_file = LOG_DIR / "h1_forward.log"

result = subprocess.run(
    [sys.executable, str(EVALUATOR)],
    cwd=ROOT,
    capture_output=True,
    text=True,
    timeout=240
)

with log_file.open("a", encoding="utf-8") as log:
    log.write(f"\n[{timestamp}] Exit code: {result.returncode}\n")
    log.write(result.stdout)
    log.write(result.stderr)

print(f"Evaluator exit code: {result.returncode}")
print(f"Log: {log_file}")

sys.exit(result.returncode)
