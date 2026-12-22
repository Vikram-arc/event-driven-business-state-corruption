import math
from dataclasses import dataclass


@dataclass(frozen=True)
class ObservationPolicy:

    deadline_seconds: int = 60
    early_checkpoint_seconds: int = 15
    poll_interval_seconds: int = 1

    def __post_init__(self):

        if not (
            0 < self.early_checkpoint_seconds
            < self.deadline_seconds
        ):
            raise ValueError("Invalid observation checkpoints")

        if self.poll_interval_seconds <= 0:
            raise ValueError("Invalid polling interval")


POLICY = ObservationPolicy()

TERMINAL_STATES = {
    "CONFIRMED",
    "CANCELLED"
}


def classify_observation(
    status,
    elapsed_seconds,
    evidence_available=True,
    policy=POLICY
):

    if (
        not math.isfinite(elapsed_seconds)
        or elapsed_seconds < 0
    ):
        raise ValueError("Invalid elapsed time")

    deadline_reached = (
        elapsed_seconds >= policy.deadline_seconds
    )

    if not evidence_available:
        classification = "EVIDENCE_UNAVAILABLE"

    elif status is None:

        classification = (
            "ORDER_ABSENT_AT_DEADLINE"
            if deadline_reached
            else "ORDER_NOT_YET_OBSERVED"
        )

    elif status in TERMINAL_STATES:

        classification = "TERMINAL_OBSERVED"

    elif deadline_reached:

        classification = "NONTERMINAL_AT_DEADLINE"

    else:

        classification = "PROCESSING"

    return {
        "status": status,
        "elapsed_seconds": elapsed_seconds,
        "deadline_seconds": policy.deadline_seconds,
        "deadline_reached": deadline_reached,
        "evidence_available": evidence_available,
        "classification": classification,
        "final_evaluation_due": deadline_reached
    }
