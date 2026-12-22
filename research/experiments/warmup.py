import json
import time
import uuid
import urllib.request

from decimal import Decimal
from datetime import datetime, timezone

from experiments.environment import (
    stock_snapshot,
    wait_healthy,
    spring_config
)

from experiments.collect_operational import (
    collect_prometheus,
    collect_dlt
)

from detectors.operational import (
    EXPECTED_SERVICES,
    evaluate
)


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def write_record(path, record):
    with path.open("x") as file:
        json.dump(record, file, indent=2)
        file.write("\n")


def wait_confirmed(order_id, timeout=60, expected_status="CONFIRMED"):
    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:
        with urllib.request.urlopen(
            f"http://localhost:8081/orders/{order_id}",
            timeout=5
        ) as response:
            state = json.load(response)

        status = state.get("status")

        if status == expected_status:
            return state

        if status in {"CONFIRMED", "CANCELLED"}:
            raise RuntimeError(
                f"Unexpected warm-up terminal status: {state}"
            )

        time.sleep(1)

    raise RuntimeError("Warm-up confirmation timeout")


def warm_up(
    evidence_dir,
    target_customer_id,
    expected_status="CONFIRMED"
):

    wait_healthy()

    customer_id = str(uuid.uuid4())

    if customer_id == target_customer_id:
        raise RuntimeError("Customer ID collision")

    config = spring_config("payment-service")
    fault = config.get("research", {}).get(
        "payment-fault", {}
    )

    if fault.get("customer-id") == customer_id:
        raise RuntimeError("Warm-up matches fault target")

    before = stock_snapshot()

    # One unit for warm-up, two for the experiment.
    if before.get("P100", 0) < 3:
        raise RuntimeError("Insufficient inventory")

    payload = {
        "customerId": customer_id,
        "items": [{
            "productId": "P100",
            "quantity": 1,
            "unitPrice": 10.00
        }]
    }

    intent = {
        "recorded_at": utc_now(),
        "customer_id": customer_id,
        "target_customer_id": target_customer_id,
        "request": payload,
        "stock_before": before
    }

    write_record(
        evidence_dir / "warmup-intent.json",
        intent
    )

    request = urllib.request.Request(
        "http://localhost:8081/orders",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    result = {
        "submitted_at": utc_now(),
        "order_id": None,
        "http_status": None,
        "error": None
    }

    try:
        with urllib.request.urlopen(
            request, timeout=30
        ) as response:
            result["http_status"] = response.status
            result["response_body"] = (
                response.read().decode("utf-8")
            )
            result["order_id"] = json.loads(
                result["response_body"]
            ).get("orderId")

    except Exception as exc:
        result["error"] = repr(exc)

    finally:
        result["recorded_at"] = utc_now()

        write_record(
            evidence_dir / "warmup-response.json",
            result
        )

    if (
        result["http_status"] != 201
        or not result["order_id"]
    ):
        raise RuntimeError(
            "Warm-up submission unsuccessful or uncertain. "
            "Do not retry automatically."
        )

    state = wait_confirmed(
        result["order_id"],
        expected_status=expected_status
    )

    expected = dict(before)

    if expected_status == "CONFIRMED":
        expected["P100"] -= 1

    deadline = time.monotonic() + 60
    after = stock_snapshot()

    while after != expected and time.monotonic() < deadline:
        time.sleep(1)
        after = stock_snapshot()

    summary = {
        "recorded_at": utc_now(),
        "order_id": result["order_id"],
        "customer_id": customer_id,
        "status": state["status"],
        "stock_before": before,
        "stock_after": after,
        "stock_verified": after == expected
    }

    write_record(
        evidence_dir / "warmup-summary.json",
        summary
    )

    if not summary["stock_verified"]:
        raise RuntimeError("Unexpected inventory change")

    return summary


def metric_coverage(snapshot):

    gaps = []

    prometheus = snapshot["prometheus"]

    for name in [
        "service_up",
        "process_start",
        "producer_errors"
    ]:
        rows = prometheus[name]["data"]["result"]

        instances = {
            row["metric"].get("instance")
            for row in rows
        }

        missing = EXPECTED_SERVICES - instances

        if missing:
            gaps.append(
                f"{name}: missing {sorted(missing)}"
            )

        if name == "service_up":
            for row in rows:
                instance = row["metric"].get("instance")

                if (
                    instance in EXPECTED_SERVICES
                    and Decimal(row["value"][1]) != 1
                ):
                    gaps.append(
                        f"Unhealthy scrape: {instance}"
                    )

    for name in [
        "http_requests",
        "listener_requests",
        "template_requests"
    ]:
        if not prometheus[name]["data"]["result"]:
            gaps.append(f"Empty metric family: {name}")

    if len(snapshot["dlt"]) != 12:
        gaps.append("Unexpected DLT partition coverage")

    return gaps


def operational_snapshot():
    return {
        "recorded_at": utc_now(),
        "prometheus": collect_prometheus(),
        "dlt": collect_dlt()
    }


def wait_metric_coverage(evidence_dir, timeout=90):

    deadline = time.monotonic() + timeout
    attempts = []

    try:
        while time.monotonic() < deadline:

            snapshot = operational_snapshot()
            gaps = metric_coverage(snapshot)

            attempts.append({
                "recorded_at": utc_now(),
                "coverage_gaps": gaps
            })

            if not gaps:
                return snapshot

            time.sleep(5)

        raise RuntimeError(
            f"Metric coverage timeout: {attempts[-1:]}"
        )

    finally:
        write_record(
            evidence_dir / "metric-coverage-attempts.json",
            attempts
        )


def validate_quiet_window(
    evidence_dir,
    duration=15
):
    before = operational_snapshot()

    time.sleep(duration)

    after = operational_snapshot()

    result = evaluate(before, after)

    result["baseline_coverage_gaps"] = (
        metric_coverage(before)
        + metric_coverage(after)
    )

    write_record(
        evidence_dir / "quiet-window-before.json",
        before
    )

    write_record(
        evidence_dir / "quiet-window-after.json",
        after
    )

    write_record(
        evidence_dir / "quiet-window-validation.json",
        result
    )

    if (
        result["verdict"] != "NO_ALERT"
        or result["baseline_coverage_gaps"]
    ):
        raise RuntimeError(
            f"Baseline validation failed: {result}"
        )

    return result
