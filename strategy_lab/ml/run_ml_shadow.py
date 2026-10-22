import msvcrt
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PREDICTOR = ROOT / "strategy_lab/ml/shadow/predictor.py"
EVALUATOR = ROOT / "strategy_lab/ml/shadow/evaluator.py"

LOG_DIR = ROOT / "strategy_lab/ml/logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)

LOG_FILE = LOG_DIR / "ml_shadow.log"
LOCK_FILE = LOG_DIR / "ml_shadow.lock"


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def log(message):
    line = f"[{timestamp()}] {message}"
    print(line, flush=True)

    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def run_script(name, path):
    log(f"Starting {name}")

    try:
        result = subprocess.run(
            [sys.executable, str(path)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=240,
        )
    except subprocess.TimeoutExpired:
        log(f"{name} timed out after 240 seconds")
        return 1
    except Exception as exc:
        log(f"{name} failed: {exc}")
        return 1

    if result.stdout:
        for line in result.stdout.splitlines():
            log(f"{name}: {line}")

    if result.stderr:
        for line in result.stderr.splitlines():
            log(f"{name} STDERR: {line}")

    log(f"{name} exit code: {result.returncode}")
    return result.returncode


def main():
    with LOCK_FILE.open("a+b") as lock:
        lock.seek(0)
        lock.write(b"\0")
        lock.flush()
        lock.seek(0)

        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            log("Another ML shadow runner is active. Skipping.")
            return 0

        try:
            log("ML shadow research cycle started")

            if not PREDICTOR.is_file() or not EVALUATOR.is_file():
                log("Required ML script missing")
                return 1

            result = run_script("Predictor", PREDICTOR)
            if result != 0:
                log("Predictor failed. Evaluation skipped.")
                return result

            result = run_script("Evaluator", EVALUATOR)

            log("ML shadow research cycle finished")
            return result

        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


if __name__ == "__main__":
    sys.exit(main())
