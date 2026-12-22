import argparse
import json
import subprocess
import urllib.request
import uuid
import time

from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = Path.home() / "Research/order-saga"


def collect(order_id):

    order_id = str(uuid.UUID(order_id))

    sql = f"""
        SELECT split_part(traceparent, '-', 2)
        FROM outbox
        WHERE aggregate_id = '{order_id}'
          AND type LIKE '%OrderCreated'
        ORDER BY created_at
        LIMIT 1;
    """

    trace_id = subprocess.check_output(
        [
            "docker", "compose", "exec", "-T",
            "postgres", "psql",
            "-U", "postgres",
            "-d", "orders_db",
            "-X", "-A", "-t", "-q",
            "-v", "ON_ERROR_STOP=1",
            "-c", sql
        ],
        cwd=APP,
        text=True,
        timeout=30
    ).strip()

    if len(trace_id) != 32:
        raise RuntimeError("Missing valid trace ID")

    url = (
        "http://localhost:16686/api/traces/"
        + trace_id
    )

    deadline = time.monotonic() + 30

    while True:

        try:
            with urllib.request.urlopen(
                url, timeout=10
            ) as response:
                raw = json.load(response)

            if raw.get("data"):
                break

        except urllib.error.HTTPError as error:
            if error.code != 404:
                raise

        if time.monotonic() >= deadline:
            raise RuntimeError("Trace unavailable")

        time.sleep(2)

    trace = raw["data"][0]
    spans = trace["spans"]

    services = sorted({
        process["serviceName"]
        for process in trace["processes"].values()
    })

    error_spans = []

    for span in spans:

        tags = {
            tag["key"]: tag["value"]
            for tag in span.get("tags", [])
        }

        error_flag = (
            str(tags.get("error", False)).lower()
            == "true"
        )

        status_error = (
            str(tags.get("otel.status_code", "")).upper()
            == "ERROR"
        )

        http_status = str(
            tags.get(
                "http.response.status_code",
                tags.get("http.status_code", "")
            )
        )

        http_error = (
            http_status.isdigit()
            and int(http_status) >= 500
        )

        if error_flag or status_error or http_error:
            error_spans.append({
                "span_id": span["spanID"],
                "operation": span["operationName"],
                "tags": tags
            })

    expected_services = {
        "order-service",
        "payment-service",
        "inventory-service",
        "shipping-service"
    }

    missing = sorted(
        expected_services - set(services)
    )

    verdict = (
        "ALERT" if error_spans
        else "INCONCLUSIVE" if missing or not spans
        else "NO_ALERT"
    )

    return {
        "order_id": order_id,
        "trace_id": trace_id,
        "collected_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "span_count": len(spans),
        "services": services,
        "missing_services": missing,
        "error_span_count": len(error_spans),
        "error_spans": error_spans,
        "verdict": verdict,
        "raw_trace": raw
    }


def main():

    parser = argparse.ArgumentParser()
    parser.add_argument("--order-id", required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()

    if not args.run_id.replace("-", "").isalnum():
        parser.error("Invalid run ID")

    result = collect(args.order_id)

    directory = ROOT / "evidence" / args.run_id
    directory.mkdir(parents=True, exist_ok=True)

    path = directory / (
        "trace-" + result["order_id"] + ".json"
    )

    with path.open("x") as file:
        json.dump(result, file, indent=2)

    print(json.dumps({
        key: value
        for key, value in result.items()
        if key != "raw_trace"
    }, indent=2))


if __name__ == "__main__":
    main()
