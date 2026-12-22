import json
import time
import uuid
import urllib.request
import urllib.error

from datetime import datetime, timezone

from experiments.observation import (
    POLICY,
    classify_observation
)


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def read_order(order_id, timeout=5):

    order_id = str(uuid.UUID(order_id))

    try:

        with urllib.request.urlopen(
            f"http://localhost:8081/orders/{order_id}",
            timeout=timeout
        ) as response:

            payload = json.loads(response.read())

            if payload.get("orderId") != order_id:
                raise ValueError("Order correlation mismatch")

            status = payload.get("status")

            if not isinstance(status, str) or not status:
                raise ValueError("Missing order status")

            return {
                "recorded_at": utc_now(),
                "evidence_available": True,
                "status": status,
                "http_status": response.status,
                "payload": payload
            }

    except urllib.error.HTTPError as exc:

        return {
            "recorded_at": utc_now(),
            "evidence_available": exc.code == 404,
            "status": None,
            "http_status": exc.code,
            "error": repr(exc)
        }

    except Exception as exc:

        return {
            "recorded_at": utc_now(),
            "evidence_available": False,
            "status": None,
            "http_status": None,
            "error": repr(exc)
        }


def observe(
    order_id,
    started,
    policy=POLICY,
    reader=read_order,
    clock=time.monotonic,
    sleeper=time.sleep
):

    samples = []
    early = None
    final = None

    checkpoints = [
        policy.early_checkpoint_seconds,
        policy.deadline_seconds
    ]

    while True:

        sample_started = clock() - started

        raw = reader(order_id)

        elapsed = clock() - started

        classification = classify_observation(
            status=raw["status"],
            elapsed_seconds=elapsed,
            evidence_available=raw["evidence_available"],
            policy=policy
        )

        sample = {
            **raw,
            **classification,
            "sample_started_seconds": sample_started
        }

        samples.append(sample)

        if (
            early is None
            and sample_started >=
                policy.early_checkpoint_seconds
        ):

            early = sample

        if sample_started >= policy.deadline_seconds:

            final = sample
            break

        remaining = [
            checkpoint - elapsed
            for checkpoint in checkpoints
            if checkpoint > elapsed
        ]

        delay = min(
            [policy.poll_interval_seconds] + remaining
        )

        if elapsed >= policy.deadline_seconds:
            continue

        sleeper(delay)

    return {
        "observation_version": "1.0",
        "order_id": order_id,
        "deadline_seconds": policy.deadline_seconds,
        "early_checkpoint_seconds":
            policy.early_checkpoint_seconds,
        "early_observation": early,
        "final_observation": final,
        "sample_count": len(samples),
        "samples": samples,
        "final_evaluation_due":
            final["final_evaluation_due"],
        "scope":
            "Client-observed workflow status"
    }
