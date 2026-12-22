"""Evaluate newly collected evidence without reference verdicts."""

import json

from experiments.evaluation_v2 import verify_intent
from experiments.evaluation_v3 import evaluate_inputs
from experiments.evidence_loading import EvidenceLoader
from experiments.evaluation_cost import evidence_size
from experiments import kafka_integrity


def evaluate_trial(
    trial,
    order_id,
    expected_outcome,
    observation,
    *,
    stock_isolated=False
):

    loader = EvidenceLoader()

    intent_records = loader.load(
        "intent",
        trial.results / "intent.jsonl",
        expected_type=list,
        jsonl=True
    )

    try:
        intent, provenance = verify_intent(trial, order_id)

    except Exception as exc:
        intent = None
        provenance = {
            "intent_ready": False,
            "verification_error": repr(exc)
        }

    if not intent_records or len(intent_records) != 1:
        provenance["intent_ready"] = False

    state = loader.load(
        "state",
        trial.evidence / f"state-{order_id}.json"
    )

    events = loader.load(
        "events",
        trial.kafka / "events.jsonl",
        expected_type=list,
        jsonl=True
    )

    kafka_summary = loader.load(
        "kafka_summary",
        trial.kafka / "summary.json"
    )

    boundaries = loader.load(
        "kafka_boundaries",
        trial.kafka / "offset-boundaries.json",
        expected_type=list
    )

    integrity = kafka_integrity.evaluate(
        events,
        kafka_summary,
        boundaries
    )

    trial.save(
        "kafka-integrity.json",
        integrity
    )

    # Unverified records must not support event-based
    # detector or oracle conclusions.
    verified_events = (
        events if integrity["verified"] else None
    )

    before = loader.load(
        "operational_before",
        trial.evidence / "operational-before.json"
    )

    after = loader.load(
        "operational_after",
        trial.evidence / "operational-after.json"
    )

    trace = loader.load(
        "trace",
        trial.evidence / f"trace-{order_id}.json"
    )

    trace_correlation_error = None

    if trace is not None:
        if trace.get("order_id") != order_id:
            trace_correlation_error = "Trace order ID mismatch"
            trace = None

    stock_before = loader.load(
        "stock_before",
        trial.evidence / "stock-before.json"
    )

    stock_after = loader.load(
        "stock_after",
        trial.evidence / "stock-after.json"
    )

    evaluation = evaluate_inputs(
        order_id=order_id,
        intent=intent,
        intent_verified=provenance["intent_ready"],
        expected_outcome=expected_outcome,
        state=state,
        events=verified_events,
        kafka_summary=kafka_summary,
        operational_before=before,
        operational_after=after,
        trace=trace,
        observation=observation,
        stock_before=stock_before,
        stock_after=stock_after,
        stock_isolated=stock_isolated
    )

    loading = loader.summary()

    requirements = {
        "D1": [
            "operational_before",
            "operational_after",
            "trace"
        ],
        "D2": ["state"],
        "D3": [
            "events", "kafka_summary",
            "kafka_boundaries"
        ],
        "D4": [
            "state", "events", "kafka_summary",
            "kafka_boundaries"
        ],
        "D5": [
            "intent", "state",
            "events", "kafka_summary",
            "kafka_boundaries"
        ]
    }

    sizes = {
        detector: evidence_size(loading, sources)
        for detector, sources in requirements.items()
    }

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

    summary = {
        "adapter_version": "1.1",
        "kafka_integrity": integrity,
        "run_id": trial.run_id,
        "scenario": trial.scenario,
        "order_id": order_id,
        "phase": trial.phase,
        "expected_outcome": expected_outcome,
        "intent_provenance": provenance,
        "evidence_loading": loading,
        "evidence_sizes": sizes,
        "trace_correlation_error": trace_correlation_error,
        "target_event_count": len(target_events),
        "target_event_serialized_bytes": target_event_bytes,
        "stock_isolation_assumed": stock_isolated,
        "formal_analysis_eligible": False,
        **evaluation
    }

    trial.save("evaluation-summary-v3.json", summary)

    return summary
