"""Research-only runtime fault activation verification."""

import re
import subprocess

from decimal import Decimal
from uuid import UUID

from experiments import environment


SCENARIOS = {
    "PAY-01": ("order-service", "orderTotal"),
    "PAY-02": ("order-service", "unitPrice"),
    "PAY-03": ("payment-service", "paymentAmount"),
    "INV-01": ("inventory-service", "reservationQuantity"),
    "INV-02": ("order-service", "quantity"),
    "CMP-01": ("inventory-service", "inventoryRelease")
}

CONTROLS = {"PAY-00", "CTRL-01", "CTRL-02"}

PATTERN = re.compile(
    r"RESEARCH_FAULT_ACTIVATED "
    r"scenario=(?P<scenario>[A-Z]+-\d+) "
    r"orderId=(?P<order_id>[0-9a-fA-F-]{36}) "
    r"field=(?P<field>\w+) "
    r"before=(?P<before>-?\d+(?:\.\d+)?) "
    r"after=(?P<after>-?\d+(?:\.\d+)?)"
)


def evaluate(
    scenario,
    order_id,
    logs,
    *,
    monetary_delta=None,
    quantity_delta=1,
    quantity=2,
    collection_complete=True
):

    UUID(order_id)

    if scenario not in SCENARIOS and scenario not in CONTROLS:
        raise ValueError("Unsupported scenario")

    source_verified = isinstance(logs, dict)

    sources = (
        logs if source_verified
        else {"UNATTRIBUTED": logs}
    )

    records = [
        {
            **match.groupdict(),
            "service": service
        }
        for service, raw in sources.items()
        for match in PATTERN.finditer(raw)
        if match.group("order_id").lower() == order_id.lower()
    ]

    result = {
        "activation_version": "1.1",
        "source_attribution_available": source_verified,
        "scenario": scenario,
        "order_id": order_id,
        "collection_complete": collection_complete,
        "records": records,
        "matching_records": [],
        "unexpected_records": [],
        "status": "UNKNOWN"
    }

    if scenario in CONTROLS:
        result["status"] = (
            "UNKNOWN" if records or not collection_complete
            else "NOT_APPLICABLE"
        )
        result["unexpected_records"] = records
        return result

    expected_service, expected_field = SCENARIOS[scenario]

    for record in records:

        if (
            record["scenario"] != scenario
            or record["field"] != expected_field
            or (
                source_verified
                and record["service"] != expected_service
            )
        ):
            result["unexpected_records"].append(record)
            continue

        before = Decimal(record["before"])
        after = Decimal(record["after"])

        if scenario.startswith("PAY-"):

            default = "5.00" if scenario == "PAY-02" else "10.00"

            expected_delta = Decimal(
                str(monetary_delta)
                if monetary_delta is not None
                else default
            )

            valid = after - before == expected_delta

        elif scenario == "CMP-01":

            valid = (
                before == Decimal(quantity)
                and after == 0
            )

        else:

            valid = (
                before == Decimal(quantity)
                and after - before == Decimal(quantity_delta)
            )

        if valid:
            result["matching_records"].append(record)
        else:
            result["unexpected_records"].append(record)

    if result["unexpected_records"]:
        result["status"] = "UNKNOWN"

    elif result["matching_records"]:
        result["status"] = "ACTIVATED"

    elif collection_complete:
        result["status"] = "NOT_ACTIVATED"

    return result


def collect(
    trial,
    order_id,
    *,
    monetary_delta=None,
    quantity_delta=1,
    quantity=2
):

    services = [
        "order-service",
        "payment-service",
        "inventory-service"
    ]

    logs = {}
    errors = []

    for service in services:

        try:
            container_id = environment.compose(
                "ps", "-q", service
            )

            if not container_id:
                raise RuntimeError(
                    f"Container unavailable: {service}"
                )

            process = subprocess.run(
                ["docker", "logs", "--timestamps", container_id],
                capture_output=True,
                text=True,
                timeout=30,
                check=True
            )

            raw = process.stdout + "\n" + process.stderr

            trial.save(
                f"activation-logs-{service}.json",
                {
                    "service": service,
                    "container_id": container_id,
                    "stdout": process.stdout,
                    "stderr": process.stderr
                }
            )

            logs[service] = raw

        except Exception as exc:

            errors.append({
                "service": service,
                "error": repr(exc)
            })

    result = evaluate(
        trial.scenario,
        order_id,
        logs,
        monetary_delta=monetary_delta,
        quantity_delta=quantity_delta,
        quantity=quantity,
        collection_complete=not errors
    )

    result["collection_errors"] = errors

    # Missing markers cannot establish nonactivation
    # without a verified complete log history.
    result["log_history_completeness_verified"] = False

    if result["status"] == "NOT_ACTIVATED":
        result["status"] = "UNKNOWN"

    if errors:
        result["status"] = "UNKNOWN"

    trial.save("fault-activation.json", result)

    return result
