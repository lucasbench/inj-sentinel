import sqlite3
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PRODUCTION_DB = ROOT / "sentinel_history.db"
RESEARCH_DB = ROOT / "strategy_lab/ml/shadow/ml_shadow_research.db"

ENTRY_TOLERANCE = 120
EXIT_TOLERANCE = 120
HORIZON_SECONDS = 900


def open_production():
    db = sqlite3.connect(
        f"file:{PRODUCTION_DB.as_posix()}?mode=ro",
        uri=True,
    )
    db.execute("PRAGMA query_only = ON")
    return db


def first_mark(db, symbol, start, tolerance, now):
    row = db.execute(
        """
        SELECT observed_at, price
        FROM market_price_observations
        WHERE symbol = ?
          AND price_source = 'MARK'
          AND observed_at >= ?
          AND observed_at <= ?
          AND observed_at <= ?
          AND price > 0
        ORDER BY observed_at ASC, id ASC
        LIMIT 1
        """,
        (symbol, start, start + tolerance, now),
    ).fetchone()

    return row


def main():
    now = int(time.time())

    production = open_production()
    research = sqlite3.connect(RESEARCH_DB)
    research.execute("PRAGMA busy_timeout = 5000")

    predictions = research.execute(
        """
        SELECT id, symbol, predicted_at, status,
               entry_observed_at, entry_price
        FROM predictions
        WHERE status IN ('PREDICTED', 'ENTRY_RECORDED')
        ORDER BY predicted_at, id
        """
    ).fetchall()

    counts = {
        "entries": 0,
        "evaluated": 0,
        "no_entry": 0,
        "no_exit": 0,
        "waiting": 0,
    }

    for (
        prediction_id,
        symbol,
        predicted_at,
        status,
        entry_time,
        entry_price,
    ) in predictions:

        if status == "PREDICTED":
            entry = first_mark(
                production,
                symbol,
                predicted_at,
                ENTRY_TOLERANCE,
                now,
            )

            if entry is None:
                if now > predicted_at + ENTRY_TOLERANCE:
                    research.execute(
                        """
                        UPDATE predictions
                        SET status = 'NO_ENTRY'
                        WHERE id = ? AND status = 'PREDICTED'
                        """,
                        (prediction_id,),
                    )
                    counts["no_entry"] += 1
                else:
                    counts["waiting"] += 1

                continue

            entry_time, entry_price = entry

            research.execute(
                """
                UPDATE predictions
                SET entry_observed_at = ?,
                    entry_price = ?,
                    status = 'ENTRY_RECORDED'
                WHERE id = ? AND status = 'PREDICTED'
                """,
                (entry_time, entry_price, prediction_id),
            )

            counts["entries"] += 1

        exit_target = entry_time + HORIZON_SECONDS

        if now < exit_target:
            counts["waiting"] += 1
            continue

        exit_row = first_mark(
            production,
            symbol,
            exit_target,
            EXIT_TOLERANCE,
            now,
        )

        if exit_row is None:
            if now > exit_target + EXIT_TOLERANCE:
                research.execute(
                    """
                    UPDATE predictions
                    SET status = 'NO_EXIT'
                    WHERE id = ? AND status = 'ENTRY_RECORDED'
                    """,
                    (prediction_id,),
                )
                counts["no_exit"] += 1
            else:
                counts["waiting"] += 1

            continue

        exit_time, exit_price = exit_row

        gross_return_pct = (
            (exit_price / entry_price) - 1.0
        ) * 100.0

        research.execute(
            """
            UPDATE predictions
            SET exit_observed_at = ?,
                exit_price = ?,
                gross_return_pct = ?,
                evaluated_at = ?,
                status = 'EVALUATED'
            WHERE id = ? AND status = 'ENTRY_RECORDED'
            """,
            (
                exit_time,
                exit_price,
                gross_return_pct,
                now,
                prediction_id,
            ),
        )

        counts["evaluated"] += 1

    research.commit()

    total = research.execute(
        """
        SELECT status, COUNT(*)
        FROM predictions
        GROUP BY status
        ORDER BY status
        """
    ).fetchall()

    print("ML Shadow Forward Evaluator")
    print("Predictions inspected:", len(predictions))

    for key, value in counts.items():
        print(f"{key}: {value}")

    print("Ledger status totals:")
    for status, count in total:
        print(f"  {status}: {count}")

    print("Production DB: read-only")
    print("Orders placed: 0")

    production.close()
    research.close()


if __name__ == "__main__":
    main()