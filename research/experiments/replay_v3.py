"""Read-only replay of sealed V2 experimental evidence."""

import argparse
import hashlib
import json
import subprocess

from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

from experiments.evaluation_v2 import verify_intent
from experiments.evaluation_v3 import evaluate_inputs
from experiments.evidence_loading import EvidenceLoader
from experiments.evaluation_cost import evidence_size


ROOT = Path(__file__).resolve().parents[1]


def verify_seal(evidence):

    manifest = evidence / "SHA256SUMS"

    if not manifest.is_file():
        raise RuntimeError("Evidence seal missing")

    digest = hashlib.sha256(
        manifest.read_bytes()
    ).hexdigest()

    process = subprocess.run(
        ["shasum", "-a", "256", "-c", str(manifest)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=180
    )

    if process.returncode != 0:
        raise RuntimeError(
            "Evidence integrity failure:\n"
            + process.stdout
            + process.stderr
        )

    return {
        "verified": True,
        "manifest_sha256": digest,
        "files_verified": len(
            manifest.read_text().splitlines()
        )
    }


def replay(run_id):

    run_id = str(UUID(run_id))

    evidence = ROOT / "evidence" / run_id
    kafka = ROOT / "evidence" / f"{run_id}-kafka"
    results = ROOT / "results" / run_id

    integrity_before = verify_seal(evidence)

    loader = EvidenceLoader()

    reference = loader.load(
        "reference",
        evidence / "evaluation-summary-v2.json"
    )

    manifest = loader.load(
        "manifest",
        evidence / "trial-manifest.json"
    )

    if reference is None or manifest is None:
        raise RuntimeError(
            "Required replay metadata unavailable"
        )

    if reference["run_id"] != run_id:
        raise RuntimeError("Reference run ID mismatch")

    order_id = str(UUID(reference["order_id"]))

    original_intent = loader.load(
        "intent",
        results / "intent.jsonl",
        expected_type=list,
        jsonl=True
    )

    if not original_intent or len(original_intent) != 1:
        raise RuntimeError("Invalid original intent")

    trial = SimpleNamespace(
        run_id=run_id,
        scenario=reference["scenario"],
        customer_id=original_intent[0]["request"]["customerId"],
        evidence=evidence,
        kafka=kafka,
        results=results,
        journal=evidence / "lifecycle.jsonl"
    )

    intent, provenance = verify_intent(
        trial, order_id
    )

    state = loader.load(
        "state",
        evidence / f"state-{order_id}.json"
    )

    events = loader.load(
        "events",
        kafka / "events.jsonl",
        expected_type=list,
        jsonl=True
    )

    kafka_summary = loader.load(
        "kafka_summary",
        kafka / "summary.json"
    )

    before = loader.load(
        "operational_before",
        evidence / "operational-before.json"
    )

    after = loader.load(
        "operational_after",
        evidence / "operational-after.json"
    )

    trace = loader.load(
        "trace",
        evidence / f"trace-{order_id}.json"
    )

    stock_before = loader.load(
        "stock_before",
        evidence / "stock-before.json"
    )

    stock_after = loader.load(
        "stock_after",
        evidence / "stock-after.json"
    )

    # Never evaluate a trace belonging to another order.

    if trace is not None:
        if trace.get("order_id") != order_id:
            trace = None

    evaluation = evaluate_inputs(
        order_id=order_id,
        intent=intent,
        intent_verified=provenance["intent_ready"],
        expected_outcome=reference["expected_outcome"],
        state=state,
        events=events,
        kafka_summary=kafka_summary,
        operational_before=before,
        operational_after=after,
        trace=trace,
        observation=reference["observation"],
        stock_before=stock_before,
        stock_after=stock_after,
        stock_isolated=reference["stock_isolation_assumed"]
    )

    comparisons = {}

    for detector in ["D1", "D2", "D3", "D4", "D5"]:

        previous = reference["detector_verdicts"][detector]
        current = evaluation["detector_verdicts"][detector]

        comparisons[detector] = {
            "v2": previous,
            "v3": current,
            "match": previous == current
        }

    comparisons["ORACLE"] = {
        "v2": reference["oracle_verdict"],
        "v3": evaluation["oracle_verdict"],
        "match": (
            reference["oracle_verdict"]
            == evaluation["oracle_verdict"]
        )
    }

    # Record target-order event size separately from the
    # full historical Kafka collection.

    target_events = [
        event for event in (events or [])
        if event.get("order_id") == order_id
    ]

    target_event_bytes = sum(
        len(
            json.dumps(
                event,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False
            ).encode("utf-8")
        ) + 1
        for event in target_events
    )

    loading = loader.summary()

    requirements = {
        "D1": [
            "operational_before",
            "operational_after",
            "trace"
        ],
        "D2": ["state"],
        "D3": ["events", "kafka_summary"],
        "D4": ["state", "events", "kafka_summary"],
        "D5": [
            "intent", "state",
            "events", "kafka_summary"
        ]
    }

    sizes = {
        detector: evidence_size(loading, sources)
        for detector, sources in requirements.items()
    }

    integrity_after = verify_seal(evidence)

    if integrity_before != integrity_after:
        raise RuntimeError("Evidence seal changed")

    return {
        "replay_version": "1.0",
        "run_id": run_id,
        "scenario": reference["scenario"],
        "order_id": order_id,
        "phase": "pilot-replay",
        "formal_analysis_eligible": False,
        "integrity_before": integrity_before,
        "integrity_after": integrity_after,
        "intent_provenance": provenance,
        "evidence_loading": loading,
        "evidence_sizes": sizes,
        "target_event_count": len(target_events),
        "target_event_serialized_bytes": target_event_bytes,
        "comparisons": comparisons,
        "all_verdicts_match": all(
            item["match"]
            for item in comparisons.values()
        ),
        "evaluation": evaluation
    }


def main():

    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--output", required=True)

    args = parser.parse_args()

    output = Path(args.output).resolve()

    allowed = (ROOT / "analysis").resolve()

    if not output.is_relative_to(allowed):
        parser.error("Replay output must be under analysis/")

    if output.exists():
        parser.error("Replay output already exists")

    result = replay(args.run_id)

    output.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with output.open("x") as file:
        json.dump(result, file, indent=2)

    print(json.dumps({
        "run_id": result["run_id"],
        "scenario": result["scenario"],
        "integrity_verified":
            result["integrity_after"]["verified"],
        "intent_verified":
            result["intent_provenance"]["intent_ready"],
        "comparisons": result["comparisons"],
        "all_verdicts_match":
            result["all_verdicts_match"],
        "evaluation_errors":
            result["evaluation"]["evaluation_errors"],
        "output": str(output)
    }, indent=2))

    if not result["all_verdicts_match"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
