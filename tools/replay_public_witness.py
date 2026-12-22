#!/usr/bin/env python3

"""Portable author-side replay of sealed witness evidence.

Historical protocols and scientific implementation remain unchanged.
Only path resolution and the documented reporting correction are
applied in memory.
"""

import argparse
import copy
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from datetime import datetime, timezone
from types import SimpleNamespace

sys.dont_write_bytecode = True

parser = argparse.ArgumentParser()

parser.add_argument("--release", type=Path, required=True)
parser.add_argument("--evidence", type=Path, required=True)
parser.add_argument("--formal-research", type=Path, required=True)
parser.add_argument("--python", type=Path, required=True)
parser.add_argument("--output", type=Path, required=True)

args = parser.parse_args()

release = args.release.resolve()
public = args.evidence.resolve()
research = args.formal_research.resolve()
python = args.python.absolute()
output = args.output.resolve()

witness = release / "witness-study"
kit = witness / "witness-formal-v0.8"
campaign = public / "witness-001"
qualification = public / "witness-qualification"

historical = (
    witness / "runs/witness-001-analysis-002"
)

repair = (
    witness / "reporting-repair-v0.1/recover_analysis.py"
)

assert not output.exists()
assert python.is_file()

def sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def read(path):
    return json.loads(Path(path).read_text())

def snapshot(root):
    return {
        p.relative_to(root).as_posix(): sha(p)
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }

expected_sources = {
    kit / "analyze.py":
        "7036318c513c24dbae03ccf08d1166ae6f09ac8e72f073f4e152f5dcba5c54c0",
    kit / "core.py":
        "1b0f77bf7b0dd886924a6f2ec1f671d5b313fad18cf978c60f288cc2d23107e5",
    repair:
        "fa3a563da2d6db77fc4978c8b12c11e50a731cd54421188b03b5d385b0791330"
}

for path, expected in expected_sources.items():
    assert sha(path) == expected, (
        f"Frozen implementation changed: {path.name}"
    )

assert sha(campaign / "frozen-protocol.json") == (
    "bda074453f815c33e26c65aba299378c4"
    "b6a54c1740b5639dc4f090225c033c9"
)

assert sha(historical / "SHA256SUMS") == (
    "32974aeabd7708273bd46d2b1fabfb27e"
    "d953c4c53fb0295f8e6937f186aee3f"
)

assert sha(historical / "campaign-summary.json") == (
    "a775723f6124a2b9d2b8db9c11c30e09"
    "345928d80844498e3fe9d56b16462fc1"
)

sys.path.insert(0, str(kit))

import analyze
import core as c

assert c.KIT == kit

historical_seal = c.verify_seal(historical)
assert len(historical_seal) == 91

original_load = analyze.load
original_write = c.write
original_worker = analyze.run_worker

# Authenticate the original plan before resolving any paths.
original_plan = original_load(campaign)

ready = original_plan["qualified_deployment"]

integration = witness / Path(ready["integration"]).name
application = release / "application/order-saga"

assert integration.is_dir()
assert application.is_dir()
assert research.is_dir()

# Verify the complete historical integration seal.
c.verify_seal(
    integration,
    ready["source"]["integration_manifest_sha256"]
)

portable_plan = copy.deepcopy(original_plan)

for name in original_plan["paths"]:
    target = qualification / name
    assert target.is_dir(), f"Missing dependency: {name}"
    portable_plan["paths"][name] = str(target)

portable_plan["qualified_deployment"].update({
    "research_root": str(research),
    "integration": str(integration),
    "app": str(application)
})

# Verify all pinned qualification proofs using public paths.
assert analyze.qualified_proof(portable_plan) is True

print("Frozen source and protocol verification: PASS")
print("Historical analysis verification: PASS")
print("Portable qualification proof: PASS")

before = {
    "campaign": snapshot(campaign),
    "qualification": snapshot(qualification),
    "integration": snapshot(integration),
    "kit": snapshot(kit),
    "historical_analysis": snapshot(historical)
}

case_names = [
    c.case_name(row) + ".json"
    for row in original_plan["schedule"]
]

assert len(case_names) == 90

# Restrict access to the original research workspaces in
# the parent process, except the installed Python environment.
base = Path.home() / "Research"

blocked = [
    base / "Ecommerce-Correctness-Research",
    base / "witness-study",
    base / "order-saga",
    base / "submission-reproducibility-audit"
]

blocked = [p.resolve() for p in blocked]

venv = python.parent.parent.resolve()

def audit(event, values):
    if event not in {
        "open", "os.listdir", "os.scandir"
    } or not values:
        return

    value = values[0]

    if not isinstance(value, (str, bytes, os.PathLike)):
        return

    path = Path(os.fsdecode(value)).resolve()

    if path == venv or venv in path.parents:
        return

    if any(
        path == denied or denied in path.parents
        for denied in blocked
    ):
        raise PermissionError(
            "Original workspace access blocked"
        )

sys.addaudithook(audit)

def portable_load(path):
    authenticated = original_load(path)

    assert authenticated == original_plan

    return copy.deepcopy(portable_plan)

def portable_worker(
    unused_python, role, source, temp, input_data
):
    # Preserve the frozen worker implementation, its
    # isolated interpreter flags and separate input trees.
    return original_worker(
        python, role, source, temp, input_data
    )

correction = {}
matched = []

def comparable(path):
    result = read(path)

    result["detector_result"].pop(
        "evaluation_costs", None
    )

    return result

def corrected_write(path, record):

    if Path(path).resolve() == (
        output / "campaign-summary.json"
    ):
        counts = dict(record["client_status_counts"])

        assert None in counts
        assert "NOT_OBSERVED" not in counts
        assert all(
            k is None or isinstance(k, str)
            for k in counts
        )

        missing = counts.pop(None)
        assert missing == 1

        counts["NOT_OBSERVED"] = missing
        record["client_status_counts"] = counts

        correction.update({
            "correction":
                "Serialize None status key as NOT_OBSERVED",
            "missing_status_count": missing,
            "historical_repair_sha256": sha(repair)
        })

        for name in case_names:
            assert comparable(historical / name) == comparable(
                output / name
            ), f"Historical case comparison failed: {name}"

            matched.append(name)

        assert record == read(
            historical / "campaign-summary.json"
        ), "Historical aggregate summary differs"

    return original_write(path, record)

analyze.load = portable_load
analyze.run_worker = portable_worker
c.write = corrected_write

try:
    analyze.main(SimpleNamespace(
        campaign=campaign,
        output=output
    ))
finally:
    analyze.load = original_load
    analyze.run_worker = original_worker
    c.write = original_write

verified = c.verify_seal(output)

assert len(verified) == 91
assert len(matched) == 90

summary = read(output / "campaign-summary.json")

assert summary["scheduled"] == 90
assert summary["reconciled"] == 90
assert summary["execution_valid"] == 89
assert summary["excluded_invalid"] == 1

assert summary["reference_counts"] == {
    "CORRUPTED": 60,
    "CORRECT": 29,
    "INCONCLUSIVE": 1
}

metrics = summary["detector_metrics"]["metrics"]

expected_tp = {
    "D1": 0,
    "D2": 40,
    "D3": 30,
    "D4": 40,
    "D5": 60
}

for detector, expected in expected_tp.items():
    assert metrics[detector]["TP"] == expected
    assert metrics[detector]["FP"] == 0

assert sha(output / "campaign-summary.json") == sha(
    historical / "campaign-summary.json"
)

after = {
    "campaign": snapshot(campaign),
    "qualification": snapshot(qualification),
    "integration": snapshot(integration),
    "kit": snapshot(kit),
    "historical_analysis": snapshot(historical)
}

assert before == after, "Public evidence or source changed"

receipt = {
    "recorded_at": datetime.now(timezone.utc).isoformat(),
    "scope": "author-side public witness computational replay",
    "frozen_protocol_sha256":
        sha(campaign / "frozen-protocol.json"),
    "historical_protocol_modified": False,
    "frozen_scientific_source_modified": False,
    "path_resolution": "In-memory only",
    "qualification_proof_verified": True,
    "scheduled_cases": 90,
    "reconciled_cases": 90,
    "valid_target_executions": 89,
    "excluded_technical_attempts": 1,
    "historical_case_records_matched": len(matched),
    "comparison_exclusion": "Offline evaluation costs only",
    "historical_summary_byte_identical": True,
    "summary_sha256": sha(output / "campaign-summary.json"),
    "corrected_analysis_files_verified": len(verified),
    "corrected_analysis_seal_sha256":
        sha(output / "SHA256SUMS"),
    "reference_counts": summary["reference_counts"],
    "detector_true_positives": expected_tp,
    "detector_false_positives": {
        d: metrics[d]["FP"] for d in expected_tp
    },
    "reporting_correction": correction,
    "public_inputs_unchanged": True,
    "transactions_resubmitted": 0,
    "parent_process_original_workspace_guard": True,
    "independent_replication_claimed": False,
    "clean_machine_reproduction_claimed": False
}

receipt_path = output.parent / (
    output.name + "-receipt.json"
)

receipt_path.write_text(
    json.dumps(receipt, indent=2) + "\n"
)

print("\n=== PUBLIC WITNESS REPLAY RECEIPT ===")
print(json.dumps(receipt, indent=2))
print("\nReceipt:", receipt_path)
print("PUBLIC WITNESS COMPUTATIONAL REPLAY: PASS")
