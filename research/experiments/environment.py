import json
import subprocess
import time
import uuid
from decimal import Decimal
import urllib.request

from pathlib import Path
from datetime import datetime, timezone


APP = Path.home() / "Research" / "order-saga"

PORTS = {
    "order-service": 8081,
    "payment-service": 8082,
    "inventory-service": 8083,
    "shipping-service": 8084,
    "order-view-service": 8086
}


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def compose(*args, override=None, timeout=180):
    command = [
        "docker", "compose",
        "-f", str(APP / "docker-compose.yml")
    ]

    if override:
        command.extend(["-f", str(override)])

    command.extend(["--profile", "app", "--profile", "obs"])
    command.extend(args)

    result = subprocess.run(
        command,
        cwd=APP,
        capture_output=True,
        text=True,
        check=True,
        timeout=timeout
    )

    return result.stdout.strip()


def health_snapshot():
    health = {}

    for service, port in PORTS.items():
        try:
            with urllib.request.urlopen(
                f"http://localhost:{port}/actuator/health",
                timeout=5
            ) as response:
                health[service] = json.load(response)

        except Exception as exc:
            health[service] = {
                "status": "UNAVAILABLE",
                "error": str(exc)
            }

    return health


def wait_healthy(timeout=120):
    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:
        health = health_snapshot()

        if all(
            value.get("status") == "UP"
            for value in health.values()
        ):
            return health

        time.sleep(2)

    raise RuntimeError(
        f"Application readiness failed: {health}"
    )


def spring_config(service):
    raw = compose(
        "exec", "-T", service,
        "sh", "-c",
        'printf "%s" "${SPRING_APPLICATION_JSON:-}"'
    )

    return json.loads(raw) if raw else {}


def verify_clean_configuration():
    for service in PORTS:
        config = spring_config(service)

        if config.get("research"):
            raise RuntimeError(
                f"Existing research configuration: {service}"
            )


def stock_snapshot():
    raw = compose(
        "exec", "-T", "postgres",
        "psql", "-U", "postgres",
        "-d", "inventory_db",
        "-X", "-A", "-t", "-q",
        "-v", "ON_ERROR_STOP=1",
        "-c",
        """
        SELECT COALESCE(
            json_object_agg(product_id, available),
            '{}'::json
        )
        FROM stock;
        """
    )

    return json.loads(raw)


def git_snapshot():
    revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"],
        cwd=APP,
        text=True
    ).strip()

    status = subprocess.check_output(
        ["git", "status", "--porcelain"],
        cwd=APP,
        text=True
    ).strip()

    return {
        "revision": revision,
        "working_tree_clean": not status,
        "working_tree_status": status
    }


def snapshot():
    return {
        "recorded_at": utc_now(),
        "git": git_snapshot(),
        "health": health_snapshot(),
        "stock": stock_snapshot(),
        "research_configuration": {
            service: spring_config(service).get("research")
            for service in PORTS
        }
    }


def fault_service(scenario):
    if scenario in {"PAY-00", "PAY-03"}:
        return "payment-service"

    if scenario in {"PAY-01", "PAY-02", "INV-02"}:
        return "order-service"

    if scenario == "CTRL-02":
        return "shipping-service"

    if scenario == "INV-01":
        return "inventory-service"

    raise ValueError(f"Unsupported scenario: {scenario}")


def validate_fault_parameters(
    quantity, monetary_delta, quantity_delta
):
    if type(quantity) is not int or not 2 <= quantity <= 5:
        raise ValueError("Target quantity must be 2-5")

    if type(quantity_delta) is not int or quantity_delta not in (1, 2):
        raise ValueError("Quantity delta must be 1 or 2")

    delta = Decimal(str(monetary_delta))

    if delta not in {
        Decimal("1.00"),
        Decimal("5.00"),
        Decimal("10.00"),
        Decimal("25.00")
    }:
        raise ValueError("Unsupported monetary delta")

    return str(delta.quantize(Decimal("0.01")))


def configure_fault(
    scenario,
    customer_id,
    evidence_dir,
    *,
    quantity=2,
    monetary_delta=None,
    quantity_delta=1
):
    if monetary_delta is None:
        monetary_delta = (
            "5.00" if scenario == "PAY-02" else "10.00"
        )

    monetary_delta = validate_fault_parameters(
        quantity, monetary_delta, quantity_delta
    )
    service = fault_service(scenario)

    customer = uuid.UUID(customer_id)

    if customer.version != 4:
        raise ValueError("Expected UUIDv4 customer ID")

    verify_clean_configuration()

    if scenario == "CTRL-02":
        config = {"research": {"shipping-delay-ms": 25000},
                  "shipping": {"failure-rate": 0.0}}
    elif scenario in {"PAY-01", "PAY-02", "INV-02"}:
        config = {
            "research": {
                "fault": {
                    "enabled": True,
                    "customer-id": str(customer),
                    "scenario": scenario,
                    "total-delta": (
                        monetary_delta if scenario == "PAY-01"
                        else "10.00"
                    ),
                    "unit-price-delta": (
                        monetary_delta if scenario == "PAY-02"
                        else "5.00"
                    ),
                    "quantity-delta": quantity_delta
                }
            }
        }
    elif scenario == "INV-01":
        config = {
            "research": {
                "inventory-fault": {
                    "enabled": True,
                    "target-quantity": quantity,
                    "scenario": "INV-01",
                    "quantity-delta": quantity_delta
                }
            }
        }
    else:
        config = {
            "research": {
                "payment-fault": {
                    "enabled": scenario == "PAY-03",
                    "customer-id": str(customer),
                    "scenario": scenario,
                    "amount-delta": monetary_delta
                }
            }
        }

    override = Path(evidence_dir) / "fault-config.yml"

    document = {
        "services": {
            service: {
                "environment": {
                    "SPRING_APPLICATION_JSON": json.dumps(config)
                }
            }
        }
    }

    with override.open("x") as file:
        json.dump(document, file, indent=2)

    compose(
        "up", "-d",
        "--no-deps",
        "--no-build",
        "--force-recreate",
        service,
        override=override
    )

    wait_healthy()

    observed = spring_config(service)

    if observed != config:
        raise RuntimeError("Fault configuration mismatch")

    return {
        "recorded_at": utc_now(),
        "scenario": scenario,
        "service": service,
        "configuration": observed,
        "override": str(override)
    }


CANCELLATION_SCENARIOS = {"CMP-01", "CTRL-01"}


def configure_cancellation(
    scenario, evidence_dir, *, quantity=2
):
    validate_fault_parameters(quantity, "10.00", 1)
    verify_clean_configuration()

    inventory_config = {
        "research": {
            "inventory-fault": {
                "enabled": scenario == "CMP-01",
                "target-quantity": quantity,
                "scenario": "CMP-01"
            }
        }
    }

    shipping_config = {
        "shipping": {
            "failure-rate": 1.0
        }
    }

    configurations = {
        "inventory-service": inventory_config,
        "shipping-service": shipping_config
    }

    override = evidence_dir / "fault-config.yml"

    document = {
        "services": {
            service: {
                "environment": {
                    "SPRING_APPLICATION_JSON": json.dumps(config)
                }
            }
            for service, config in configurations.items()
        }
    }

    with override.open("x") as file:
        json.dump(document, file, indent=2)

    compose(
        "up", "-d",
        "--no-deps",
        "--no-build",
        "--force-recreate",
        *configurations.keys(),
        override=override
    )

    wait_healthy()

    observed = {
        service: spring_config(service)
        for service in configurations
    }

    if observed != configurations:
        raise RuntimeError("Cancellation configuration mismatch")

    return {
        "recorded_at": utc_now(),
        "scenario": scenario,
        "services": list(configurations),
        "configuration": observed,
        "override": str(override)
    }


def restore(scenario="PAY-00"):
    if scenario in CANCELLATION_SCENARIOS:
        services = ["inventory-service", "shipping-service"]

        compose(
            "up", "-d",
            "--no-deps",
            "--no-build",
            "--force-recreate",
            *services
        )

        health = wait_healthy()
        verify_clean_configuration()

        if spring_config("shipping-service").get("shipping"):
            raise RuntimeError("Shipping override not removed")

        shipping_rate = compose(
            "exec", "-T", "shipping-service", "sh", "-c",
            'printf "%s" "${SHIPPING_FAILURE_RATE:-}"'
        )

        if shipping_rate not in ("", "0", "0.0"):
            raise RuntimeError("Shipping failure rate not restored")

        return {
            "recorded_at": utc_now(),
            "services": services,
            "restoration_verified": True,
            "health": health
        }

    service = fault_service(scenario)

    compose(
        "up", "-d",
        "--no-deps",
        "--no-build",
        "--force-recreate",
        service
    )

    health = wait_healthy()
    verify_clean_configuration()
    if scenario == "CTRL-02":
        config = spring_config("shipping-service")
        if config.get("shipping"):
            raise RuntimeError("Shipping override not removed")
        for name in ("RESEARCH_SHIPPING_DELAY_MS", "SHIPPING_FAILURE_RATE"):
            value = compose("exec", "-T", "shipping-service", "sh", "-c", 'printf "%s" "${' + name + ':-}"')
            if value not in ("", "0", "0.0"):
                raise RuntimeError(f"Unexpected restored setting: {name}")

    return {
        "recorded_at": utc_now(),
        "service": service,
        "restoration_verified": True,
        "health": health
    }
