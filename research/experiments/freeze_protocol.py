"""Freeze formal research methodology and implementation."""

import hashlib
import json
import platform
import subprocess
import sys

from pathlib import Path
from datetime import datetime, timezone
from collections import Counter

from experiments import environment
from experiments.lifecycle import write_once
from experiments.generate_formal_schedule import generate


ROOT = Path(__file__).resolve().parents[1]

CAMPAIGN = ROOT / "experiments/campaigns/formal-001"

EXPECTED_DOCUMENTS = {
    "protocol/formal-methodology-v1.0.md":
        "697fbdb7c7803941e7829be6e3786bd41d6c6c037b2b6266b520bf65e1892ff2",

    "protocol/statistical-analysis-plan-v1.0.md":
        "9a2cd0f7cd50de29d763405430f4a57444de13347a8898fbf84cb44f4915ea8f"
}

EXPECTED_REVISION = (
    "7898bd4e876ac85178de749de82da6489106a6dc"
)

EXPECTED_SCHEDULE = (
    "1d1a5f7fcdca8c6c7c1dfc469c7f4faa"
    "41644f654283b5cf0948d10b26e3d19d"
)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def freeze():

    destination = CAMPAIGN / "frozen-protocol.json"

    require(
        not destination.exists(),
        "Protocol already frozen"
    )

    require(
        not (CAMPAIGN / "campaign-manifest.json").exists(),
        "Campaign manifest already exists"
    )

    draft = json.loads(
        (CAMPAIGN / "draft-schedule.json").read_text()
    )

    require(
        draft["execution_authorized"] is False,
        "Draft schedule unexpectedly authorized"
    )

    require(
        draft["application_revision"] == EXPECTED_REVISION,
        "Application revision mismatch"
    )

    schedule = draft["schedule"]

    digest = hashlib.sha256(
        json.dumps(
            schedule,
            sort_keys=True,
            separators=(",", ":")
        ).encode()
    ).hexdigest()

    require(
        digest == draft["schedule_sha256"]
        == EXPECTED_SCHEDULE,
        "Schedule checksum mismatch"
    )

    require(
        schedule == generate(60, 20261217),
        "Schedule regeneration mismatch"
    )

    require(
        len(schedule) == 540,
        "Unexpected schedule size"
    )

    counts = Counter(
        row["scenario"] for row in schedule
    )

    require(
        len(counts) == 9
        and all(n == 60 for n in counts.values()),
        "Unbalanced experimental scenarios"
    )

    for relative, expected in EXPECTED_DOCUMENTS.items():

        require(
            sha256(ROOT / relative) == expected,
            f"Protocol document changed: {relative}"
        )

    environment.verify_clean_configuration()
    environment.wait_healthy()

    snapshot = environment.snapshot()

    require(
        snapshot["git"]["revision"] == EXPECTED_REVISION,
        "Application revision changed"
    )

    require(
        snapshot["git"]["working_tree_clean"],
        "Application working tree is dirty"
    )

    implementation = {}

    for directory in [
        "experiments",
        "detectors",
        "oracle",
        "workloads",
        "tests"
    ]:

        for path in sorted(
            (ROOT / directory).rglob("*.py")
        ):

            implementation[
                path.relative_to(ROOT).as_posix()
            ] = sha256(path)

    requirements = ROOT / "requirements-lock.txt"

    require(
        requirements.is_file(),
        "Dependency lock file missing"
    )

    implementation["requirements-lock.txt"] = (
        sha256(requirements)
    )

    # Include the methodology and analysis plan in
    # the checksums verified by the campaign runner.
    implementation.update(EXPECTED_DOCUMENTS)

    packages = subprocess.check_output(
        [sys.executable, "-m", "pip", "freeze"],
        text=True
    ).splitlines()

    protocol = {
        "protocol_version": "1.0",
        "campaign_id": "formal-001",
        "frozen_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "status": "FROZEN",
        "research_title": (
            "Detecting Silent Business-State Corruption "
            "in Event-Driven E-Commerce Microservices: "
            "An Empirical Study"
        ),
        "application_revision": EXPECTED_REVISION,
        "schedule_sha256": digest,
        "random_seed": 20261217,
        "blocks": 60,
        "trials_per_block": 9,
        "total_trials": 540,
        "detectors": ["D1", "D2", "D3", "D4", "D5"],
        "scenario_counts": dict(counts),
        "protocol_documents": EXPECTED_DOCUMENTS,
        "implementation_sha256": implementation,
        "initial_inventory_target": 4000,
        "observation_policy": {
            "early_seconds": 15,
            "final_seconds": 60
        },
        "infrastructure_policy": {
            "minimum_free_disk_gib": 20,
            "aggregate_memory_pause_percent": 80,
            "automatic_transaction_retries": False,
            "outcome_based_stopping": False
        },
        "runtime": {
            "python": sys.version,
            "platform": platform.platform(),
            "architecture": platform.machine(),
            "installed_packages": packages
        },
        "environment_at_freeze": snapshot,
        "pilot_results_excluded": True,
        "readiness_results_excluded": True
    }

    write_once(destination, protocol)

    print(json.dumps({
        "protocol_frozen": True,
        "protocol_sha256": sha256(destination),
        "implementation_files": len(implementation),
        "protocol_documents": EXPECTED_DOCUMENTS,
        "schedule_sha256": digest,
        "application_revision": EXPECTED_REVISION,
        "total_trials": len(schedule),
        "scenario_counts": dict(counts),
        "execution_authorized": False
    }, indent=2))


if __name__ == "__main__":
    freeze()
