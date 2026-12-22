"""Read-only replay of sealed final-version V3 evidence."""

import argparse
import json

from pathlib import Path
from uuid import UUID

from experiments.replay_v3 import verify_seal
from experiments.live_evaluation_v3 import evaluate_trial
from experiments import stock_isolation


ROOT = Path(__file__).resolve().parents[1]


class ReplayTrial:

    def __init__(self, run_id, manifest, intent):

        self.run_id = run_id
        self.scenario = manifest["scenario"]
        self.phase = manifest["phase"]
        self.customer_id = intent["request"]["customerId"]

        self.evidence = ROOT / "evidence" / run_id
        self.kafka = ROOT / "evidence" / f"{run_id}-kafka"
        self.results = ROOT / "results" / run_id
        self.journal = self.evidence / "lifecycle.jsonl"

        self.generated = {}

    def save(self, filename, record):

        if filename in self.generated:
            raise RuntimeError(
                f"Duplicate replay artifact: {filename}"
            )

        # Capture generated artifacts in memory only.
        self.generated[filename] = record


def read_json(path):

    return json.loads(path.read_text())


def replay(run_id):

    run_id = str(UUID(run_id))

    directory = ROOT / "evidence" / run_id
    results = ROOT / "results" / run_id

    integrity_before = verify_seal(directory)

    reference = read_json(
        directory / "evaluation-summary-v3.json"
    )

    manifest = read_json(
        directory / "trial-manifest.json"
    )

    observation = read_json(
        directory / "live-observation.json"
    )

    if reference["adapter_version"] != "1.1":
        raise RuntimeError("Unsupported reference adapter")

    if reference["run_id"] != run_id:
        raise RuntimeError("Reference run ID mismatch")

    if reference["scenario"] != manifest["scenario"]:
        raise RuntimeError("Scenario mismatch")

    order_id = str(UUID(reference["order_id"]))

    if observation["order_id"] != order_id:
        raise RuntimeError("Observation order ID mismatch")

    intents = [
        json.loads(line)
        for line in
        (results / "intent.jsonl").read_text().splitlines()
        if line.strip()
    ]

    if len(intents) != 1:
        raise RuntimeError("Invalid intent record count")

    trial = ReplayTrial(
        run_id,
        manifest,
        intents[0]
    )

    isolation = stock_isolation.evaluate(
        read_json(directory / "isolation-before.json"),
        read_json(directory / "isolation-after.json"),
        order_id
    )

    continuity = read_json(
        directory / "container-continuity.json"
    )

    stock_isolated = (
        isolation["verified"] is True
        and continuity["verified"] is True
    )

    expected_outcome = (
        "SHIPMENT_FAILED"
        if trial.scenario in {"CMP-01", "CTRL-01"}
        else "SUCCESS"
    )

    evaluation = evaluate_trial(
        trial=trial,
        order_id=order_id,
        expected_outcome=expected_outcome,
        observation=observation,
        stock_isolated=stock_isolated
    )

    comparisons = {}

    for detector in ["D1", "D2", "D3", "D4", "D5"]:

        original = reference["detector_verdicts"][detector]
        replayed = evaluation["detector_verdicts"][detector]

        comparisons[detector] = {
            "original": original,
            "replayed": replayed,
            "match": original == replayed
        }

    comparisons["ORACLE"] = {
        "original": reference["oracle_verdict"],
        "replayed": evaluation["oracle_verdict"],
        "match": (
            reference["oracle_verdict"]
            == evaluation["oracle_verdict"]
        )
    }

    checks = {
        "verdicts_match": all(
            item["match"]
            for item in comparisons.values()
        ),
        "kafka_integrity_matches": (
            evaluation["kafka_integrity"]
            == reference["kafka_integrity"]
        ),
        "stock_isolation_matches": (
            stock_isolated
            == reference["stock_isolation_assumed"]
        ),
        "evidence_readiness_matches": (
            evaluation["evidence_readiness"]
            == reference["evidence_readiness"]
        ),
        "detector_eligibility_matches": (
            evaluation["detector_eligibility"]
            == reference["detector_eligibility"]
        ),
        "expected_outcome_matches": (
            expected_outcome
            == reference["expected_outcome"]
        ),
        "target_event_count_matches": (
            evaluation["target_event_count"]
            == reference["target_event_count"]
        ),
        "target_event_bytes_match": (
            evaluation["target_event_serialized_bytes"]
            == reference["target_event_serialized_bytes"]
        ),
        "intent_verified": (
            evaluation["intent_provenance"]["intent_ready"]
            is True
        ),
        "no_evaluation_errors": (
            not evaluation["evaluation_errors"]
        )
    }

    integrity_after = verify_seal(directory)

    checks["evidence_unchanged"] = (
        integrity_before == integrity_after
    )

    return {
        "replay_version": "1.0",
        "run_id": run_id,
        "scenario": trial.scenario,
        "phase": "final-readiness-replay",
        "formal_analysis_eligible": False,
        "integrity_before": integrity_before,
        "integrity_after": integrity_after,
        "comparisons": comparisons,
        "checks": checks,
        "all_checks_passed": all(checks.values()),
        "evaluation": evaluation
    }


def main():

    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--output", required=True)

    args = parser.parse_args()

    output = Path(args.output).resolve()

    if not output.is_relative_to(
        (ROOT / "analysis").resolve()
    ):
        parser.error("Output must be under analysis/")

    if output.exists():
        parser.error("Output already exists")

    result = replay(args.run_id)

    output.parent.mkdir(parents=True, exist_ok=True)

    with output.open("x") as file:
        json.dump(result, file, indent=2)

    print(json.dumps({
        "run_id": result["run_id"],
        "scenario": result["scenario"],
        "comparisons": result["comparisons"],
        "checks": result["checks"],
        "all_checks_passed": result["all_checks_passed"],
        "output": str(output)
    }, indent=2))

    if not result["all_checks_passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
