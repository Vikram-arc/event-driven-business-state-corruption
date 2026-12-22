"""Conservative continuation of interrupted formal blocks."""

import json

from pathlib import Path


def inspect_block(directory, rows):

    directory = Path(directory)

    completed = []
    pending = []
    blockers = []

    encountered_pending = False
    seen_run_ids = set()

    for row in rows:

        number = row["trial_number"]

        prefix = directory / f"trial-{number:03d}"

        start = prefix.with_suffix(".start.json")
        result = prefix.with_suffix(".result.json")
        log = prefix.with_suffix(".log")

        if result.exists():

            if encountered_pending:
                blockers.append(
                    f"Trial {number}: nonsequential execution"
                )

            if not start.exists() or not log.exists():
                blockers.append(
                    f"Trial {number}: incomplete attempt records"
                )

            try:

                record = json.loads(result.read_text())

                if any(
                    record.get(key) != value
                    for key, value in row.items()
                ):
                    blockers.append(
                        f"Trial {number}: schedule mismatch"
                    )

                run_ids = record.get("run_ids", [])

                if len(run_ids) != 1:
                    blockers.append(
                        f"Trial {number}: unresolved run ID"
                    )

                for run_id in run_ids:

                    if run_id in seen_run_ids:
                        blockers.append(
                            f"Trial {number}: duplicate run ID"
                        )

                    seen_run_ids.add(run_id)

                if record.get("continue_campaign") is not True:
                    blockers.append(
                        f"Trial {number}: requires reconciliation"
                    )

                completed.append(record)

            except Exception as exc:

                blockers.append(
                    f"Trial {number}: invalid result: {exc}"
                )

        elif start.exists() or log.exists():

            blockers.append(
                f"Trial {number}: unresolved interrupted attempt"
            )

            encountered_pending = True

        else:

            pending.append(row)
            encountered_pending = True

    return {
        "recovery_version": "1.0",
        "safe_to_continue": not blockers,
        "completed": completed,
        "pending": pending,
        "blockers": blockers
    }
