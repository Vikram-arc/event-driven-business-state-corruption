import argparse
import json
import os
import uuid
import urllib.request
import urllib.error

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def append_record(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(record) + "\n")
        file.flush()
        os.fsync(file.fileno())


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--scenario", required=True,
                        choices=["PAY-00", "PAY-01", "PAY-02", "PAY-03", "INV-01", "INV-02", "CMP-01", "CTRL-01", "CTRL-02"])

    parser.add_argument("--customer-id", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--quantity", type=int, default=2)
    parser.add_argument("--unit-price", default="50.00")

    args = parser.parse_args()

    if not 2 <= args.quantity <= 5:
        parser.error("Target quantity must be between 2 and 5")

    try:
        parsed_price = Decimal(args.unit_price)

        if not parsed_price.is_finite():
            raise ValueError("Price must be finite")

        if not Decimal("10.00") <= parsed_price <= Decimal("200.00"):
            raise ValueError("Price outside supported range")

        if parsed_price != parsed_price.quantize(Decimal("0.01")):
            raise ValueError("Price must have cent precision")

        parsed_price = parsed_price.quantize(Decimal("0.01"))

    except (ArithmeticError, ValueError):
        parser.error("Unit price must be $10-$200 with cent precision")

    try:
        customer_uuid = uuid.UUID(args.customer_id)

        if customer_uuid.version != 4:
            raise ValueError("Expected UUID version 4")

        args.customer_id = str(customer_uuid)

    except ValueError:
        parser.error("Customer ID must be a UUIDv4")

    if not args.run_id.replace("-", "").isalnum():
        parser.error("Invalid run ID")

    run_dir = ROOT / "results" / args.run_id
    run_dir.mkdir(parents=True, exist_ok=False)

    trial_id = str(uuid.uuid4())

    quantity = args.quantity
    unit_price = parsed_price
    expected_total = quantity * unit_price

    payload = {
        "customerId": args.customer_id,
        "items": [
            {
                "productId": "P100",
                "quantity": quantity,
                "unitPrice": float(unit_price)
            }
        ]
    }

    request_body = json.dumps(payload).encode("utf-8")

    intent = {
        "trial_id": trial_id,
        "recorded_at": utc_now(),
        "request": payload,
        "request_body": request_body.decode("utf-8"),
        "expected_unit_price": str(unit_price),
        "expected_total": str(expected_total),
        "expected_quantity": quantity,
        "expected_status": ("CANCELLED" if args.scenario in {"CMP-01", "CTRL-01"} else "CONFIRMED"),
        "prepare_only": args.prepare_only
    }

    append_record(
        run_dir / "experiment-metadata.jsonl",
        {
            "trial_id": trial_id,
            "scenario": args.scenario,
            "customer_id": args.customer_id,
            "recorded_at": utc_now()
        }
    )

    append_record(run_dir / "intent.jsonl", intent)

    print(json.dumps(intent, indent=2))

    if args.prepare_only:
        print("Preparation only. No order submitted.")
        return

    request = urllib.request.Request(
        "http://localhost:8081/orders",
        data=request_body,
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    response_record = {
        "trial_id": trial_id,
        "submitted_at": utc_now()
    }

    try:
        with urllib.request.urlopen(
            request, timeout=15
        ) as response:
            response_record["http_status"] = response.status
            response_record["response_body"] = (
                response.read().decode("utf-8")
            )

            body = json.loads(
                response_record["response_body"]
            )

            response_record["order_id"] = body.get("orderId")

    except urllib.error.HTTPError as error:
        response_record["http_status"] = error.code
        response_record["error_body"] = (
            error.read().decode("utf-8")
        )

    except Exception as error:
        response_record["error"] = str(error)
        response_record["submission_outcome"] = "UNKNOWN"

    finally:
        response_record["recorded_at"] = utc_now()
        append_record(
            run_dir / "responses.jsonl",
            response_record
        )

    print(json.dumps(response_record, indent=2))


if __name__ == "__main__":
    main()
