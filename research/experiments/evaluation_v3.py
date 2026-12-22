"""Outcome-independent formal evaluation engine."""

from detectors import (
    operational,
    operational_combined,
    state_detector,
    event_detector,
    combined_detector,
    intent_detector
)

from oracle import business_oracle

from experiments import (
    evidence_quality,
    detector_eligibility
)

from experiments.evaluation_cost import measure


def evaluate_inputs(
    *,
    order_id,
    intent,
    intent_verified,
    expected_outcome,
    state,
    events,
    kafka_summary,
    operational_before,
    operational_after,
    trace,
    observation,
    stock_before=None,
    stock_after=None,
    stock_isolated=False
):

    errors = {}
    costs = {}

    final_due = (
        observation.get("final_evaluation_due") is True
    )

    def safe_evaluate(name, function, *args, **kwargs):

        try:
            result, cost = measure(
                function, *args, **kwargs
            )

            costs[name] = cost

            return result

        except Exception as exc:

            errors[name] = {
                "type": type(exc).__name__,
                "message": str(exc)
            }

            return {
                "verdict": "INCONCLUSIVE",
                "evaluation_error": errors[name]
            }

    state = state if isinstance(state, dict) else {}

    # Preserve unavailable evidence for the quality gate.
    # Missing evidence is not equivalent to an empty stream.
    raw_events = events

    quality = evidence_quality.evaluate(
        state,
        raw_events,
        kafka_summary if isinstance(kafka_summary, dict) else {},
        expected_order_id=order_id
    )

    # Normalize only after evidence availability is assessed.
    events = raw_events if isinstance(raw_events, list) else []

    state_ready = quality["state_ready"]
    events_ready = quality["events_ready"]

    intent_ready = (
        intent_verified is True
        and isinstance(intent, dict)
        and isinstance(intent.get("request"), dict)
    )

    request = intent["request"] if intent_ready else {}

    # D1: operational counters and distributed traces.

    counters = {
        "verdict": "INCONCLUSIVE",
        "alerts": [],
        "coverage_gaps": ["Counter evidence unavailable"]
    }

    if (
        final_due
        and isinstance(operational_before, dict)
        and isinstance(operational_after, dict)
    ):

        counters = safe_evaluate(
            "D1_COUNTERS",
            operational.evaluate,
            operational_before,
            operational_after
        )

    counters.setdefault("alerts", [])
    counters.setdefault(
        "coverage_gaps",
        ["Counter evaluation unavailable"]
    )

    trace_result = {
        "verdict": "INCONCLUSIVE",
        "error_span_count": None,
        "missing_services": ["Trace evidence unavailable"]
    }

    if (
        final_due
        and isinstance(trace, dict)
        and trace.get("verdict") in {
            "ALERT", "NO_ALERT", "INCONCLUSIVE"
        }
        and isinstance(trace.get("missing_services"), list)
        and type(trace.get("error_span_count")) is int
        and trace["error_span_count"] >= 0
    ):
        trace_result = dict(trace)

        if trace_result["verdict"] == "NO_ALERT" and (
            trace_result["missing_services"]
            or trace_result["error_span_count"] != 0
        ):
            trace_result["verdict"] = "INCONCLUSIVE"

        if (
            trace_result["verdict"] == "ALERT"
            and trace_result["error_span_count"] == 0
        ):
            trace_result["verdict"] = "INCONCLUSIVE"

    counters_ready = (
        counters["verdict"] in {"ALERT", "NO_ALERT"}
        and not counters["coverage_gaps"]
    )

    traces_ready = (
        trace_result["verdict"] in {"ALERT", "NO_ALERT"}
        and not trace_result["missing_services"]
    )

    d1 = safe_evaluate(
        "D1_COMBINATION",
        operational_combined.evaluate,
        counters,
        trace_result
    )

    # D2–D5: unchanged detector algorithms.

    results = {
        "D1": d1,

        "D2": safe_evaluate(
            "D2",
            state_detector.evaluate,
            state,
            state_ready,
            final_due
        ),

        "D3": safe_evaluate(
            "D3",
            event_detector.evaluate,
            events,
            order_id,
            events_ready,
            final_due
        ),

        "D4": safe_evaluate(
            "D4",
            combined_detector.evaluate,
            state,
            events,
            order_id,
            state_ready,
            events_ready,
            final_due
        ),

        "D5": safe_evaluate(
            "D5",
            intent_detector.evaluate,
            request,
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
        "counters": counters_ready,
        "traces": traces_ready,
        "state": state_ready,
        "events": events_ready,
        "intent": intent_ready
    }

    eligibility = {}

    for detector, result in results.items():

        eligibility[detector] = (
            detector_eligibility.evaluate(
                detector,
                readiness,
                final_due,
                result["verdict"],
                granular_operational=True
            )
        )

    # Independent oracle: no detector verdicts or
    # fault activation records are passed to it.

    if intent_ready:

        oracle = safe_evaluate(
            "ORACLE",
            business_oracle.evaluate,
            intent,
            expected_outcome,
            state,
            events,
            quality,
            observation,
            stock_before=stock_before,
            stock_after=stock_after,
            stock_isolated=stock_isolated
        )

    else:

        oracle = {
            "verdict": "INCONCLUSIVE",
            "reason": "Original intent not verified"
        }

    return {
        "evaluation_version": "3.0",
        "order_id": order_id,
        "evidence_quality": quality,
        "evidence_readiness": readiness,
        "operational_components": {
            "counters": counters,
            "trace": trace_result
        },
        "detector_results": results,
        "detector_eligibility": eligibility,
        "detector_verdicts": {
            name: result["effective_verdict"]
            for name, result in eligibility.items()
        },
        "oracle": oracle,
        "oracle_verdict": oracle["verdict"],
        "evaluation_costs": costs,
        "evaluation_errors": errors,
        "final_evaluation_due": final_due
    }
