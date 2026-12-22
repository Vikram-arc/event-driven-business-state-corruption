"""Protocol-bound, outcome-independent formal campaign runner."""

import argparse
import hashlib
import json
import fcntl
import re
import subprocess
import sys
import time

from pathlib import Path
from uuid import UUID
from datetime import datetime, timezone

from experiments import environment
from experiments.campaign_recovery import inspect_block
from experiments.campaign_preflight import evaluate
from experiments.lifecycle import write_once
from experiments.replay_v3 import verify_seal
from experiments.generate_formal_schedule import generate


ROOT = Path(__file__).resolve().parents[1]
CAMPAIGN = ROOT / "experiments/campaigns/formal-001"


def now():
    return datetime.now(timezone.utc).isoformat()


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path):
    return json.loads(path.read_text())


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def load_campaign():

    manifest_path = CAMPAIGN / "campaign-manifest.json"
    protocol_path = CAMPAIGN / "frozen-protocol.json"

    manifest = read_json(manifest_path)

    require(
        manifest["campaign_id"] == "formal-001",
        "Campaign ID mismatch"
    )

    require(
        manifest["status"] == "FROZEN",
        "Campaign is not frozen"
    )

    require(
        manifest["execution_authorized"] is True,
        "Execution not authorized"
    )

    require(
        sha256(protocol_path) == manifest["protocol_sha256"],
        "Protocol checksum mismatch"
    )

    protocol = read_json(protocol_path)

    schedule = manifest["schedule"]

    digest = hashlib.sha256(
        json.dumps(
            schedule,
            sort_keys=True,
            separators=(",", ":")
        ).encode()
    ).hexdigest()

    require(
        digest == manifest["schedule_sha256"],
        "Schedule checksum mismatch"
    )

    require(
        digest == protocol["schedule_sha256"],
        "Schedule does not match frozen protocol"
    )

    require(
        manifest["application_revision"]
        == protocol["application_revision"],
        "Application revision mismatch"
    )

    require(
        manifest["blocks"] == protocol["blocks"],
        "Block count mismatch"
    )

    require(
        schedule == generate(
            manifest["blocks"],
            manifest["random_seed"]
        ),
        "Schedule reproducibility failure"
    )

    require(
        len(schedule) == manifest["blocks"] * 9,
        "Unexpected schedule size"
    )

    # Verify frozen research implementation files.
    for relative_path, expected_hash in (
        protocol["implementation_sha256"].items()
    ):

        path = (ROOT / relative_path).resolve()

        require(
            path.is_relative_to(ROOT),
            "Invalid implementation path"
        )

        require(
            sha256(path) == expected_hash,
            f"Implementation changed: {relative_path}"
        )

    return manifest


def parameters(row, manifest):

    return {
        "quantity": row["quantity"],
        "unit_price": row["unit_price"],
        "monetary_delta": row["monetary_delta"],
        "quantity_delta": row["quantity_delta"],
        "application_revision":
            manifest["application_revision"]
    }


def verify_trial(run_id, row, manifest):

    run_id = str(UUID(run_id))
    directory = ROOT / "evidence" / run_id

    integrity = verify_seal(directory)

    trial = read_json(
        directory / "trial-manifest.json"
    )

    final = read_json(
        directory / "final-summary.json"
    )

    require(
        trial["run_id"] == final["run_id"] == run_id,
        "Run ID mismatch"
    )

    require(
        trial["scenario"] == final["scenario"]
        == row["scenario"],
        "Scenario mismatch"
    )

    require(
        trial["phase"] == final["phase"]
        == "formal-experiment",
        "Incorrect experimental phase"
    )

    require(
        trial["campaign_id"] == manifest["campaign_id"],
        "Campaign membership mismatch"
    )

    require(
        trial["protocol_sha256"]
        == manifest["protocol_sha256"],
        "Trial protocol mismatch"
    )

    require(
        trial["parameters"] == final["parameters"]
        == parameters(row, manifest),
        "Workload parameter mismatch"
    )

    return final, integrity


def pause_reasons(final, exit_code):

    reasons = []

    if exit_code != 0:
        reasons.append("EXECUTOR_NONZERO_EXIT")

    if final["submission_outcome"] != "ACCEPTED":
        reasons.append("SUBMISSION_NOT_CONFIRMED")

    if final["restoration_verified"] is not True:
        reasons.append("RESTORATION_UNVERIFIED")

    if final["execution_error"] is not None:
        reasons.append("EXECUTION_ERROR")

    validity = final["validity"]

    if not validity["inputs"]["environment_valid"]:
        reasons.append("INVALID_ENVIRONMENT")

    if validity["inputs"]["protocol_deviation"]:
        reasons.append("PROTOCOL_DEVIATION")

    # Detector and oracle verdicts are deliberately
    # excluded from campaign stopping decisions.

    return reasons


def execute_trial(directory, row, manifest):

    number = row["trial_number"]
    prefix = directory / f"trial-{number:03d}"

    started = time.monotonic()

    write_once(
        prefix.with_suffix(".start.json"),
        {
            **row,
            "started_at": now(),
            "protocol_sha256":
                manifest["protocol_sha256"]
        }
    )

    command = [
        sys.executable, "-u",
        "-m", "experiments.run_trial_v3",
        "--scenario", row["scenario"],
        "--revision", manifest["application_revision"],
        "--quantity", str(row["quantity"]),
        "--unit-price", row["unit_price"],
        "--monetary-delta", row["monetary_delta"],
        "--quantity-delta", str(row["quantity_delta"]),
        "--phase", "formal-experiment",
        "--campaign-id", manifest["campaign_id"],
        "--protocol-sha256", manifest["protocol_sha256"]
    ]

    run_ids = set()
    exit_code = None
    final = None
    integrity = None
    error = None
    reasons = []

    try:

        with prefix.with_suffix(".log").open("x") as log:

            process = subprocess.Popen(
                command,
                cwd=ROOT,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True
            )

            try:

                for line in process.stdout:

                    log.write(line)
                    log.flush()

                    print(line, end="", flush=True)

                    match = re.match(
                        r"^Run ID:\s*([0-9a-f-]{36})\s*$",
                        line
                    )

                    if match:
                        run_ids.add(match.group(1))

                exit_code = process.wait()

            except KeyboardInterrupt:

                # Allow executor cleanup before returning.
                process.wait()
                raise

        require(
            len(run_ids) == 1,
            f"Expected one run ID: {run_ids}"
        )

        run_id = next(iter(run_ids))

        final, integrity = verify_trial(
            run_id, row, manifest
        )

        reasons = pause_reasons(final, exit_code)

        environment.verify_clean_configuration()
        environment.wait_healthy()

    except (Exception, KeyboardInterrupt) as exc:

        error = repr(exc)
        reasons.append("CAMPAIGN_EXECUTION_EXCEPTION")

    result = {
        **row,
        "run_ids": sorted(run_ids),
        "exit_code": exit_code,
        "error": error,
        "pause_reasons": reasons,
        "continue_campaign": not reasons,
        "integrity": integrity,
        "final_summary": final,
        "elapsed_seconds": time.monotonic() - started,
        "finished_at": now(),
        "formal_analysis_eligible": False
    }

    write_once(
        prefix.with_suffix(".result.json"),
        result
    )

    return result


def verify_prior_blocks(block, manifest):

    for previous in range(1, block):

        directory = CAMPAIGN / f"block-{previous:03d}"

        summary = read_json(
            directory / "block-summary.json"
        )

        require(
            summary["block_completed"] is True,
            f"Previous block {previous} requires review"
        )

        require(
            summary["protocol_sha256"]
            == manifest["protocol_sha256"],
            "Previous block protocol mismatch"
        )


def run_block(block, manifest):

    require(
        1 <= block <= manifest["blocks"],
        "Invalid block number"
    )

    verify_prior_blocks(block, manifest)

    rows = [
        row for row in manifest["schedule"]
        if row["block"] == block
    ]

    require(len(rows) == 9, "Invalid block size")

    directory = CAMPAIGN / f"block-{block:03d}"

    directory.mkdir(exist_ok=True)

    require(
        not (directory / "block-summary.json").exists(),
        "Block already finalized; review existing summary"
    )

    recovery = inspect_block(directory, rows)

    require(
        recovery["safe_to_continue"],
        f"Recovery blocked: {recovery['blockers']}"
    )

    records = recovery["completed"]
    pending = recovery["pending"]

    # Reverify completed evidence before continuing.
    for record in records:

        run_id = record["run_ids"][0]

        final, integrity = verify_trial(
            run_id, record, manifest
        )

        require(
            integrity.get("verified") is True,
            "Previously completed evidence is invalid"
        )

        require(
            final == record["final_summary"],
            "Previously recorded summary changed"
        )

        require(
            integrity == record["integrity"],
            "Previously recorded seal changed"
        )

        require(
            not pause_reasons(final, record["exit_code"]),
            "Previously completed trial requires review"
        )

    preflight = evaluate(
        pending,
        manifest["application_revision"]
    )

    from uuid import uuid4

    write_once(
        directory / f"preflight-{uuid4()}.json",
        preflight
    )

    require(
        preflight["passed"],
        f"Preflight failed: {preflight['failures']}"
    )

    for row in pending:

        # Revalidate the frozen protocol before each trial.
        current = load_campaign()

        require(
            current == manifest,
            "Campaign manifest changed during execution"
        )

        print(
            f"\n===== FORMAL TRIAL "
            f"{row['trial_number']}/"
            f"{manifest['total_trials']}: "
            f"{row['scenario']} =====",
            flush=True
        )

        result = execute_trial(
            directory, row, manifest
        )

        records.append(result)

        if not result["continue_campaign"]:

            print(
                "CAMPAIGN PAUSED: retain evidence; "
                "no automatic retry.",
                flush=True
            )

            break

    completed = (
        len(records) == 9
        and all(
            record["continue_campaign"]
            for record in records
        )
    )

    report = {
        "block": block,
        "protocol_sha256": manifest["protocol_sha256"],
        "scheduled_trials": 9,
        "attempted_trials": len(records),
        "block_completed": completed,
        "records": records,
        "finished_at": now(),
        "formal_analysis_eligible": False
    }

    write_once(
        directory / "block-summary.json",
        report
    )

    print(json.dumps({
        "block": block,
        "scheduled_trials": 9,
        "attempted_trials": len(records),
        "block_completed": completed
    }, indent=2))

    return completed


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument("--block", type=int, required=True)
    parser.add_argument("--execute", action="store_true")

    args = parser.parse_args()

    if not args.execute:
        parser.error(
            "Explicit --execute authorization required"
        )

    with (CAMPAIGN / ".campaign.lock").open("a") as lock:

        fcntl.flock(
            lock,
            fcntl.LOCK_EX | fcntl.LOCK_NB
        )

        manifest = load_campaign()

        completed = run_block(
            args.block, manifest
        )

    raise SystemExit(0 if completed else 1)


if __name__ == "__main__":
    main()
