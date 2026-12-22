REQUIREMENTS = {
    "D1": frozenset({"operational"}),
    "D2": frozenset({"state"}),
    "D3": frozenset({"events"}),
    "D4": frozenset({"state", "events"}),
    "D5": frozenset({"state", "events", "intent"})
}


def evaluate(
    detector,
    evidence,
    final_due,
    verdict,
    *,
    granular_operational=False
):

    if detector not in REQUIREMENTS:
        raise ValueError("Unknown detector")

    if verdict not in {
        "ALERT",
        "NO_ALERT",
        "INCONCLUSIVE"
    }:
        raise ValueError("Unknown detector verdict")

    required = REQUIREMENTS[detector]

    if detector == "D1" and granular_operational:
        required = frozenset({"counters", "traces"})

    available = {
        source
        for source in required
        if evidence.get(source) is True
    }

    missing = required - available

    if not final_due:

        classification = "NOT_DUE"

    elif not missing:

        classification = "COMPLETE"

    elif available:

        classification = "PARTIAL"

    else:

        classification = "UNAVAILABLE"

    policy_violation = False

    if not final_due and verdict != "INCONCLUSIVE":

        policy_violation = True

    elif missing and verdict == "NO_ALERT":

        policy_violation = True

    elif not available and verdict == "ALERT":

        policy_violation = True

    if policy_violation:

        effective_verdict = "INCONCLUSIVE"

    else:

        effective_verdict = verdict

    return {
        "detector": detector,
        "eligibility_version": "1.1",
        "classification": classification,
        "required_evidence": sorted(required),
        "available_evidence": sorted(available),
        "missing_evidence": sorted(missing),
        "final_evaluation_due": final_due,
        "reported_verdict": verdict,
        "effective_verdict": effective_verdict,
        "policy_violation": policy_violation,
        "complete_evidence_eligible": (
            final_due
            and not missing
            and not policy_violation
        )
    }
