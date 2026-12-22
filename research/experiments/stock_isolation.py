"""Independent inventory isolation checks for sequential trials."""

import json

from datetime import datetime, timezone
from uuid import UUID

from experiments import environment


def query(database, sql):

    output = environment.compose(
        "exec", "-T", "postgres",
        "psql", "-U", "postgres",
        "-d", database,
        "-X", "-A", "-t", "-q",
        "-v", "ON_ERROR_STOP=1",
        "-c", sql
    )

    return json.loads(output)


def snapshot():

    started = datetime.now(timezone.utc).isoformat()

    orders = query(
        "orders_db",
        """
        SELECT COALESCE(
            json_agg(
                json_build_object(
                    'id', id,
                    'status', status
                ) ORDER BY id
            ),
            '[]'::json
        )
        FROM orders;
        """
    )

    reservations = query(
        "inventory_db",
        """
        SELECT COALESCE(
            json_agg(
                json_build_object(
                    'order_id', order_id,
                    'product_id', product_id,
                    'quantity', quantity
                ) ORDER BY order_id, product_id
            ),
            '[]'::json
        )
        FROM reservations;
        """
    )

    return {
        "snapshot_version": "1.0",
        "started_at": started,
        "finished_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "orders": orders,
        "reservations": reservations
    }


def evaluate(before, after, target_order_id):

    target_order_id = str(UUID(target_order_id))

    reasons = []

    def order_map(snapshot):

        records = snapshot["orders"]

        result = {
            row["id"]: row["status"]
            for row in records
        }

        if len(result) != len(records):
            raise ValueError("Duplicate order identifiers")

        return result

    def reservation_map(snapshot):

        records = snapshot["reservations"]

        result = {
            (row["order_id"], row["product_id"]):
                row["quantity"]
            for row in records
        }

        if len(result) != len(records):
            raise ValueError("Duplicate reservation identifiers")

        return result

    try:

        before_orders = order_map(before)
        after_orders = order_map(after)

        before_reservations = reservation_map(before)
        after_reservations = reservation_map(after)

        new_orders = (
            set(after_orders) - set(before_orders)
        )

        removed_orders = (
            set(before_orders) - set(after_orders)
        )

        changed_orders = {
            order_id
            for order_id in (
                set(before_orders) & set(after_orders)
            )
            if before_orders[order_id]
            != after_orders[order_id]
        }

        pending_before = {
            order_id
            for order_id, status in before_orders.items()
            if status not in {"CONFIRMED", "CANCELLED"}
        }

        unrelated_before = {
            key: value
            for key, value in before_reservations.items()
            if key[0] != target_order_id
        }

        unrelated_after = {
            key: value
            for key, value in after_reservations.items()
            if key[0] != target_order_id
        }

        if new_orders != {target_order_id}:
            reasons.append("Unexpected new order population")

        if removed_orders:
            reasons.append("Existing orders removed")

        if changed_orders:
            reasons.append("Existing order status changed")

        if pending_before:
            reasons.append("Pre-existing nonterminal orders")

        if unrelated_before != unrelated_after:
            reasons.append("Unrelated reservations changed")

        if any(
            key[0] == target_order_id
            for key in before_reservations
        ):
            reasons.append("Target reservation already existed")

        return {
            "isolation_version": "1.0",
            "verified": not reasons,
            "target_order_id": target_order_id,
            "new_orders": sorted(new_orders),
            "removed_orders": sorted(removed_orders),
            "changed_orders": sorted(changed_orders),
            "pending_before": sorted(pending_before),
            "unrelated_reservations_unchanged":
                unrelated_before == unrelated_after,
            "reasons": reasons,
            "scope": (
                "Database boundary checks under "
                "controlled sequential execution"
            )
        }

    except Exception as exc:

        return {
            "isolation_version": "1.0",
            "verified": False,
            "target_order_id": target_order_id,
            "reasons": [repr(exc)]
        }
