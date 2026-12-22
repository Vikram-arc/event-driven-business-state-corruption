import hashlib
import json

from experiments import submission

from experiments.evaluation import execute, load

from experiments.evidence_quality import (
    evaluate as quality_gate
)

from experiments.detector_eligibility import (
    evaluate as eligibility
)

from oracle.business_oracle import evaluate as oracle

from detectors.state_detector import evaluate as d2
from detectors.event_detector import evaluate as d3
from detectors.combined_detector import evaluate as d4
from detectors.intent_detector import evaluate as d5


def verify_intent(trial, order_id):

    try:

        directory, intent, metadata, body = (
            submission.validate_prepared(trial.run_id)
        )

        marker = load(
            directory / "submission-started.json"
        )

        response = submission.read_single_record(
            directory / "responses.jsonl"
        )

        manifest = load(
            directory / "preparation-manifest.json"
        )

        journal = [
            json.loads(line)
            for line in
            trial.journal.read_text().splitlines()
            if line.strip()
        ]

        preparations = [
            entry["details"]["preparation"]
            for entry in journal
            if entry["stage"] == "INTENT_RECORDED"
        ]

        body_hash = hashlib.sha256(body).hexdigest()

        checks = {
            "preparation_journal_matches":
                preparations == [manifest],

            "run_id_matches":
                marker["run_id"] == trial.run_id,

            "trial_id_matches":
                marker["trial_id"]
                == intent["trial_id"]
                == response["trial_id"],

            "customer_matches":
                marker["customer_id"]
                == trial.customer_id
                == intent["request"]["customerId"],

            "request_hash_matches":
                marker["request_body_sha256"]
                == body_hash,

            "submission_accepted":
                response["submission_outcome"]
                == "ACCEPTED",

            "http_status_matches":
                response["http_status"] == 201,

            "order_id_matches":
                response["order_id"] == order_id
        }

        ready = all(checks.values())

        return (
            intent if ready else None,
            {
                "intent_ready": ready,
                "checks": checks
            }
        )

    except Exception as exc:

        return None, {
            "intent_ready": False,
            "error": repr(exc)
        }


def evaluate_trial(
    trial,
    order_id,
    expected_outcome,
    observation,
    stock_isolated=False
):

    evidence = trial.evidence

    if (evidence / "SHA256SUMS").exists():
        raise RuntimeError("Trial already sealed")

    state = load(
        evidence / f"state-{order_id}.json"
    )

    events = [
        json.loads(line)
        for line in
        (trial.kafka / "events.jsonl").read_text().splitlines()
        if line.strip()
    ]

    quality = quality_gate(
        state,
        events,
        load(trial.kafka / "summary.json")
    )

    if state["order_id"] != order_id:
        raise RuntimeError("State correlation mismatch")

    trial.save("evidence-quality-v2.json", quality)

    intent, provenance = verify_intent(
        trial, order_id
    )

    trial.save("intent-provenance.json", provenance)

    state_ready = quality["state_ready"]
    events_ready = quality["events_ready"]
    intent_ready = provenance["intent_ready"]

    final_due = (
        observation["final_evaluation_due"] is True
    )

    execute(
        "detectors/operational.py",
        before=evidence / "operational-before.json",
        after=evidence / "operational-after.json",
        output=evidence / "operational-detector.json"
    )

    execute(
        "detectors/operational_combined.py",
        operational=evidence / "operational-detector.json",
        trace=evidence / f"trace-{order_id}.json",
        output=evidence / "operational-combined.json"
    )

    operational = load(
        evidence / "operational-combined.json"
    )

    operational_ready = (
        not operational["coverage_gaps"]
        and not operational["missing_trace_services"]
        and operational["counter_verdict"]
            != "INCONCLUSIVE"
        and operational["trace_verdict"]
            != "INCONCLUSIVE"
    )

    outputs = {
        "D1": operational,

        "D2": d2(
            state,
            state_ready,
            final_due
        ),

        "D3": d3(
            events,
            order_id,
            events_ready,
            final_due
        ),

        "D4": d4(
            state,
            events,
            order_id,
            state_ready,
            events_ready,
            final_due
        ),

        "D5": d5(
            intent["request"] if intent_ready else {},
            state,
            events,
            order_id,
            state_ready,
            events_ready,
            intent_ready,
            final_due
        )
    }

    readiness = {
        "operational": operational_ready,
        "state": state_ready,
        "events": events_ready,
        "intent": intent_ready
    }

    eligibility_results = {
        detector: eligibility(
            detector,
            readiness,
            final_due,
            output["verdict"]
        )
        for detector, output in outputs.items()
    }

    # Preserve all original detector outputs.
    trial.save("semantic-detectors-v2.json", {
        key: value
        for key, value in outputs.items()
        if key != "D1"
    })

    trial.save(
        "detector-eligibility.json",
        eligibility_results
    )

    reported = {
        key: value["verdict"]
        for key, value in outputs.items()
    }

    effective = {
        key: value["effective_verdict"]
        for key, value in eligibility_results.items()
    }

    if intent_ready:

        before_path = evidence / "stock-before.json"
        after_path = evidence / "stock-after.json"

        oracle_result = oracle(
            intent=intent,
            expected_outcome=expected_outcome,
            state=state,
            events=events,
            quality=quality,
            observation=observation,
            stock_before=(
                load(before_path)
                if before_path.exists() else None
            ),
            stock_after=(
                load(after_path)
                if after_path.exists() else None
            ),
            stock_isolated=stock_isolated
        )

    else:

        oracle_result = {
            "oracle_version": "2.1",
            "verdict": "INCONCLUSIVE",
            "counts": {
                "PASS": 0,
                "FAIL": 0,
                "UNKNOWN": 1
            },
            "checks": [{
                "id": "INTENT_PROVENANCE",
                "verdict": "UNKNOWN",
                "reason": "Original intent not verified"
            }]
        }

    trial.save("oracle-v2.json", oracle_result)

    violations = [
        detector
        for detector, result
        in eligibility_results.items()
        if result["policy_violation"]
    ]

    incomplete = [
        detector
        for detector, result
        in eligibility_results.items()
        if not result["complete_evidence_eligible"]
    ]

    if violations:

        disposition = "PROTOCOL_DEVIATION"

    elif oracle_result["verdict"] == "INCONCLUSIVE":

        disposition = "VALID_ORACLE_INCONCLUSIVE"

    elif incomplete or "INCONCLUSIVE" in effective.values():

        disposition = "VALID_PARTIAL_DETECTOR_EVIDENCE"

    elif oracle_result["verdict"] == "CORRUPTED":

        disposition = "VALID_CORRUPTED"

    else:

        disposition = "VALID_CORRECT"

    summary = {
        "evaluation_version": "2.0",
        "run_id": trial.run_id,
        "scenario": trial.scenario,
        "order_id": order_id,
        "expected_outcome": expected_outcome,
        "oracle_verdict": oracle_result["verdict"],
        "oracle_checks_passed":
            oracle_result["counts"]["PASS"],
        "oracle_checks_failed":
            oracle_result["counts"]["FAIL"],
        "oracle_checks_inconclusive":
            oracle_result["counts"]["UNKNOWN"],
        "reported_detector_verdicts": reported,
        "detector_verdicts": effective,
        "evidence_readiness": readiness,
        "evidence_gate": quality["verdict"],
        "operational_coverage_gaps":
            operational["coverage_gaps"],
        "missing_trace_services":
            operational["missing_trace_services"],
        "incomplete_detectors": incomplete,
        "eligibility_policy_violations": violations,
        "observation": observation,
        "stock_isolation_assumed": stock_isolated,
        "disposition": disposition,
        "formal_analysis_eligible": False
    }

    trial.save("evaluation-summary-v2.json", summary)

    return summary


def evaluate_early_policy(trial, order_id, observation):
    """Evaluate deadline deferral using only the recorded early status.
    No early state/event snapshot is claimed or substituted with final data.
    """
    early = observation["early_observation"]
    processing = (
        early["evidence_available"] is True
        and early["classification"] == "PROCESSING"
        and early["final_evaluation_due"] is False
    )
    intent, provenance = verify_intent(trial, order_id)
    readiness = {"operational": False, "state": False,
                 "events": False, "intent": provenance["intent_ready"]}
    outputs = {
        "D2": d2({}, False, False),
        "D3": d3([], order_id, False, False),
        "D4": d4({}, [], order_id, False, False, False),
        "D5": d5(intent["request"] if intent else {}, {}, [], order_id,
                 False, False, provenance["intent_ready"], False)
    }
    verdicts = {key: value["verdict"] for key, value in outputs.items()}
    eligible = {key: eligibility(key, readiness, False, value)
                for key, value in verdicts.items()}
    result = {
        "scope": "Early deadline-policy check only; no early state/event/operational snapshot",
        "early_observation": early,
        "processing_observed": processing,
        "reported_semantic_verdicts": verdicts,
        "eligibility": eligible,
        "policy_defers": all(value == "INCONCLUSIVE" for value in verdicts.values())
                         and all(not x["policy_violation"] for x in eligible.values()),
        "D1": "NOT_EVALUATED"
    }
    trial.save("early-policy-evaluation.json", result)
    return result
