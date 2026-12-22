import argparse
import json
import subprocess
import uuid

from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = Path.home() / "Research" / "order-saga"


def query(database, sql):
    result = subprocess.run(
        [
            "docker", "compose", "exec", "-T",
            "postgres", "psql",
            "-U", "postgres",
            "-d", database,
            "-X", "-A", "-t", "-q",
            "-v", "ON_ERROR_STOP=1",
            "-c", sql
        ],
        cwd=APP,
        capture_output=True,
        text=True,
        check=True,
        timeout=30
    )

    return json.loads(result.stdout.strip(), parse_float=str)


def collect(database, table, condition):
    return query(
        database,
        f"""
        SELECT COALESCE(
            json_agg(row_to_json(t)),
            '[]'::json
        )
        FROM (
            SELECT * FROM {table}
            WHERE {condition}
        ) t;
        """
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--order-id", required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()

    order_id = str(uuid.UUID(args.order_id))

    if not args.run_id.replace("-", "").isalnum():
        parser.error("Invalid run ID")

    condition = f"order_id = '{order_id}'::uuid"

    started_at = datetime.now(timezone.utc).isoformat()

    evidence = {
        "order_id": order_id,
        "collection_started_at": started_at,
        "orders": collect(
            "orders_db",
            "orders",
            f"id = '{order_id}'::uuid"
        ),
        "order_items": collect(
            "orders_db", "order_items", condition
        ),
        "payments": collect(
            "payments_db", "payments", condition
        ),
        "reservations": collect(
            "inventory_db", "reservations", condition
        ),
        "shipments": collect(
            "shipping_db", "shipments", condition
        )
    }

    evidence["collection_finished_at"] = (
        datetime.now(timezone.utc).isoformat()
    )

    output = ROOT / "evidence" / args.run_id
    output.mkdir(parents=True, exist_ok=True)

    path = output / f"state-{order_id}.json"

    with path.open("x", encoding="utf-8") as file:
        json.dump(evidence, file, indent=2)

    print(json.dumps(evidence, indent=2))
    print(f"\nEvidence saved: {path}")


if __name__ == "__main__":
    main()
