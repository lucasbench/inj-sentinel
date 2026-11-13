import logging
from pathlib import Path
from logging.handlers import RotatingFileHandler

LOG_DIR = Path("logs")
LOG_FILE = LOG_DIR / "sentinel.log"

def setup_logger(name="sentinel"):
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    root = logging.getLogger("sentinel")
    root.setLevel(logging.INFO)
    root.propagate = False

    if not root.handlers:
        formatter = logging.Formatter(
            "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
        )

        file_handler = RotatingFileHandler(
            LOG_FILE,
            maxBytes=5_000_000,
            backupCount=5,
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)

        console_handler = logging.StreamHandler()
        console_handler.setFormatter(formatter)

        root.addHandler(file_handler)
        root.addHandler(console_handler)

    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)

    if logger is not root:
        logger.propagate = True

    return logger
