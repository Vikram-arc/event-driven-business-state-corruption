"""Outcome-independent experimental validity classification."""

from dataclasses import dataclass, asdict


@dataclass(frozen=True)
class TrialValidity:
    environment_valid: bool
    intent_verified: bool
    submission_outcome: str
    observation_completed: bool
    fault_activation: str
    oracle_verdict: str
    detector_evidence_complete: bool
    protocol_deviation: bool = False


def classify(trial: TrialValidity):

    if trial.submission_outcome not in {
        "NOT_SUBMITTED", "ACCEPTED", "UNKNOWN"
    }:
        raise ValueError("Invalid submission outcome")

    if trial.fault_activation not in {
        "ACTIVATED", "NOT_ACTIVATED",
        "UNKNOWN", "NOT_APPLICABLE"
    }:
        raise ValueError("Invalid fault activation status")

    if trial.oracle_verdict not in {
        "CORRECT", "CORRUPTED",
        "INCONCLUSIVE", "NOT_EVALUATED"
    }:
        raise ValueError("Invalid oracle verdict")

    flags = []

    if not trial.environment_valid:
        flags.append("INVALID_ENVIRONMENT")

    if not trial.intent_verified:
        flags.append("INTENT_UNVERIFIED")

    if trial.submission_outcome == "UNKNOWN":
        flags.append("SUBMISSION_UNKNOWN")

    if trial.submission_outcome == "NOT_SUBMITTED":
        flags.append("NOT_SUBMITTED")

    if not trial.observation_completed:
        flags.append("OBSERVATION_INCOMPLETE")

    if trial.protocol_deviation:
        flags.append("PROTOCOL_DEVIATION")

    execution_valid = (
        trial.environment_valid
        and trial.intent_verified
        and trial.submission_outcome == "ACCEPTED"
        and trial.observation_completed
        and not trial.protocol_deviation
    )

    if trial.fault_activation == "NOT_ACTIVATED":
        flags.append("FAULT_NOT_ACTIVATED")

    if trial.fault_activation == "UNKNOWN":
        flags.append("FAULT_ACTIVATION_UNKNOWN")

    oracle_resolved = trial.oracle_verdict in {
        "CORRECT", "CORRUPTED"
    }

    if not oracle_resolved:
        flags.append("ORACLE_UNRESOLVED")

    if not trial.detector_evidence_complete:
        flags.append("PARTIAL_DETECTOR_EVIDENCE")

    if not execution_valid:
        disposition = "INVALID_EXECUTION"

    elif not oracle_resolved:
        disposition = "VALID_ORACLE_INCONCLUSIVE"

    elif not trial.detector_evidence_complete:
        disposition = "VALID_PARTIAL_DETECTOR_EVIDENCE"

    else:
        disposition = "VALID_" + trial.oracle_verdict

    return {
        "classification_version": "1.0",
        "inputs": asdict(trial),
        "execution_valid": execution_valid,
        "oracle_resolved": oracle_resolved,
        "disposition": disposition,
        "flags": flags,
        "retain_attempt": True,
        "ground_truth_eligible": (
            execution_valid and oracle_resolved
        )
    }
