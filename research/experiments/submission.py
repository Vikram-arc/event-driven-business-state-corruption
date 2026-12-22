import hashlib
import json
import os
import subprocess
import sys
import time
import uuid
import urllib.request
import urllib.error

from pathlib import Path
from datetime import datetime, timezone


ROOT = Path(__file__).resolve().parents[1]


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def write_once(path, record):
    with path.open("x", encoding="utf-8") as file:
        file.write(json.dumps(record, indent=2) + "\n")
        file.flush()
        os.fsync(file.fileno())


def read_single_record(path):
    records = [
        json.loads(line)
        for line in path.read_text().splitlines()
        if line.strip()
    ]

    if len(records) != 1:
        raise RuntimeError(
            f"Expected exactly one record: {path}"
        )

    return records[0]


def digest(path):
    return hashlib.sha256(
        path.read_bytes()
    ).hexdigest()


def validate_run_id(run_id):
    if str(uuid.UUID(run_id)) != run_id:
        raise ValueError("Expected canonical UUID run ID")


def prepare(
    scenario,
    run_id,
    customer_id,
    *,
    quantity=2,
    unit_price="50.00"
):

    validate_run_id(run_id)

    subprocess.run(
        [
            sys.executable,
            str(ROOT / "workloads/submit_order.py"),
            "--scenario", scenario,
            "--run-id", run_id,
            "--customer-id", customer_id,
            "--quantity", str(quantity),
            "--unit-price", str(unit_price),
            "--prepare-only"
        ],
        cwd=ROOT,
        check=True,
        timeout=30
    )

    directory = ROOT / "results" / run_id

    intent_path = directory / "intent.jsonl"
    metadata_path = directory / "experiment-metadata.jsonl"

    intent = read_single_record(intent_path)
    metadata = read_single_record(metadata_path)

    if intent["trial_id"] != metadata["trial_id"]:
        raise RuntimeError("Trial ID mismatch")

    if intent["request"]["customerId"] != customer_id:
        raise RuntimeError("Customer ID mismatch")

    if metadata["scenario"] != scenario:
        raise RuntimeError("Scenario mismatch")

    if not intent.get("prepare_only"):
        raise RuntimeError("Intent was not prepared")

    manifest = {
        "recorded_at": utc_now(),
        "run_id": run_id,
        "trial_id": intent["trial_id"],
        "intent_sha256": digest(intent_path),
        "metadata_sha256": digest(metadata_path),
        "request_body_sha256": hashlib.sha256(
            intent["request_body"].encode("utf-8")
        ).hexdigest()
    }

    write_once(
        directory / "preparation-manifest.json",
        manifest
    )

    return manifest


def validate_prepared(run_id):

    validate_run_id(run_id)

    directory = ROOT / "results" / run_id

    intent_path = directory / "intent.jsonl"
    metadata_path = directory / "experiment-metadata.jsonl"

    manifest = json.loads(
        (directory / "preparation-manifest.json").read_text()
    )

    if manifest["run_id"] != run_id:
        raise RuntimeError("Run ID mismatch")

    if digest(intent_path) != manifest["intent_sha256"]:
        raise RuntimeError("Intent checksum mismatch")

    if digest(metadata_path) != manifest["metadata_sha256"]:
        raise RuntimeError("Metadata checksum mismatch")

    intent = read_single_record(intent_path)
    metadata = read_single_record(metadata_path)

    if not (
        intent["trial_id"]
        == metadata["trial_id"]
        == manifest["trial_id"]
    ):
        raise RuntimeError("Trial ID mismatch")

    if not intent.get("prepare_only"):
        raise RuntimeError("Not a prepared intent")

    body = intent["request_body"].encode("utf-8")

    if hashlib.sha256(body).hexdigest() != (
        manifest["request_body_sha256"]
    ):
        raise RuntimeError("Request body checksum mismatch")

    if json.loads(body) != intent["request"]:
        raise RuntimeError("Request body mismatch")

    if intent["request"]["customerId"] != metadata["customer_id"]:
        raise RuntimeError("Customer correlation mismatch")

    return directory, intent, metadata, body


def submit_prepared(run_id):

    directory, intent, metadata, body = (
        validate_prepared(run_id)
    )

    marker = directory / "submission-started.json"
    response_path = directory / "responses.jsonl"

    if marker.exists() or response_path.exists():
        raise RuntimeError(
            "Submission already attempted. "
            "Automatic retry prohibited."
        )

    request = urllib.request.Request(
        "http://localhost:8081/orders",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    # Exclusive creation prevents concurrent submissions
    # through this module for the same run ID.
    write_once(marker, {
        "recorded_at": utc_now(),
        "run_id": run_id,
        "trial_id": intent["trial_id"],
        "customer_id": metadata["customer_id"],
        "request_body_sha256": hashlib.sha256(
            body
        ).hexdigest()
    })

    started = time.monotonic()

    result = {
        "trial_id": intent["trial_id"],
        "submitted_at": utc_now(),
        "http_status": None,
        "order_id": None,
        "error": None,
        "submission_outcome": "UNKNOWN"
    }

    try:
        with urllib.request.urlopen(
            request, timeout=30
        ) as response:

            result["http_status"] = response.status

            result["response_body"] = (
                response.read().decode("utf-8")
            )

            order_id = json.loads(
                result["response_body"]
            ).get("orderId")

            if response.status == 201 and order_id:
                result["order_id"] = str(uuid.UUID(order_id))
                result["submission_outcome"] = "ACCEPTED"

    except urllib.error.HTTPError as exc:
        result["http_status"] = exc.code
        result["error_body"] = exc.read().decode(
            "utf-8", errors="replace"
        )
        result["error"] = repr(exc)

    except Exception as exc:
        result["error"] = repr(exc)

    finally:
        result["recorded_at"] = utc_now()

        result["elapsed_ms"] = round(
            (time.monotonic() - started) * 1000, 3
        )

        with response_path.open("x", encoding="utf-8") as file:
            file.write(json.dumps(result) + "\n")
            file.flush()
            os.fsync(file.fileno())

    return result
