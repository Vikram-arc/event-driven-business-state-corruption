"""Independent evidence collection for formal trials."""

import time
import traceback

from experiments.evaluation import execute


def collect(trial, order_id):

    collectors = [
        (
            "operational",
            "experiments/collect_operational.py",
            {
                "run_id": trial.run_id,
                "phase": "after"
            }
        ),
        (
            "state",
            "experiments/collect_state.py",
            {
                "run_id": trial.run_id,
                "order_id": order_id
            }
        ),
        (
            "events",
            "experiments/collect_kafka.py",
            {
                "run_id": f"{trial.run_id}-kafka",
                "timeout": 60
            }
        ),
        (
            "trace",
            "experiments/collect_trace.py",
            {
                "run_id": trial.run_id,
                "order_id": order_id
            }
        )
    ]

    results = {}

    for name, script, arguments in collectors:

        started = time.monotonic()

        trial.record(
            "COLLECTOR_STARTED",
            collector=name
        )

        try:
            execute(script, **arguments)

            result = {
                "status": "COMPLETED",
                "error": None
            }

        except Exception as exc:

            result = {
                "status": "FAILED",
                "error": {
                    "type": type(exc).__name__,
                    "message": str(exc),
                    "traceback": traceback.format_exc()
                }
            }

        result["elapsed_seconds"] = (
            time.monotonic() - started
        )

        results[name] = result

        trial.record(
            "COLLECTOR_FINISHED",
            collector=name,
            status=result["status"]
        )

    summary = {
        "collection_version": "1.0",
        "collectors": results,
        "all_collectors_completed": all(
            item["status"] == "COMPLETED"
            for item in results.values()
        )
    }

    trial.save(
        "formal-collection-summary.json",
        summary
    )

    return summary
