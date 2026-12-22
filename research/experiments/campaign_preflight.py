"""Infrastructure safety checks for formal experiments."""

import json
import shutil
import subprocess

from pathlib import Path
from datetime import datetime, timezone

from experiments import environment


ROOT = Path(__file__).resolve().parents[1]

MIN_FREE_DISK_GIB = 20
MAX_MEMORY_PERCENT = 80


def memory_snapshot():

    result = subprocess.run(
        [
            "docker", "stats", "--no-stream",
            "--format", "{{json .}}"
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=60
    )

    containers = []

    for line in result.stdout.splitlines():

        record = json.loads(line)

        if not record["Name"].startswith("order-saga-"):
            continue

        containers.append({
            "name": record["Name"],
            "memory_usage": record["MemUsage"],
            "memory_percent": float(
                record["MemPerc"].rstrip("%")
            )
        })

    if len(containers) != 11:
        raise RuntimeError(
            f"Expected 11 containers, found {len(containers)}"
        )

    return {
        "containers": containers,
        "aggregate_memory_percent": round(
            sum(c["memory_percent"] for c in containers),
            2
        )
    }


def required_stock(rows):

    return sum(
        1 + row["quantity"] + row["quantity_delta"]
        for row in rows
    )


def evaluate(rows, revision):

    environment.verify_clean_configuration()
    environment.wait_healthy()

    snapshot = environment.snapshot()
    memory = memory_snapshot()

    free_disk = shutil.disk_usage(ROOT).free / 1024**3

    stock_required = required_stock(rows)
    stock_available = snapshot["stock"].get("P100", 0)

    failures = []

    if snapshot["git"]["revision"] != revision:
        failures.append("Application revision mismatch")

    if not snapshot["git"]["working_tree_clean"]:
        failures.append("Application working tree is dirty")

    if stock_available < stock_required:
        failures.append("Insufficient inventory")

    if free_disk < MIN_FREE_DISK_GIB:
        failures.append("Insufficient disk capacity")

    if memory["aggregate_memory_percent"] >= MAX_MEMORY_PERCENT:
        failures.append("Docker memory threshold exceeded")

    if not all(
        item.get("status") == "UP"
        for item in snapshot["health"].values()
    ):
        failures.append("Unhealthy application service")

    return {
        "preflight_version": "1.0",
        "recorded_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "passed": not failures,
        "failures": failures,
        "scheduled_trials": len(rows),
        "stock_required": stock_required,
        "stock_available": stock_available,
        "available_disk_gib": round(free_disk, 2),
        "memory": memory,
        "environment": snapshot
    }
