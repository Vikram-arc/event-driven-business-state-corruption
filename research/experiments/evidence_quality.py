from collections import Counter
import uuid


REQUIRED_TABLES = (
    "orders",
    "order_items",
    "payments",
    "reservations",
    "shipments"
)


def evaluate(
    state,
    events,
    collection_summary,
    *,
    expected_order_id=None
):

    state_gaps = []
    event_gaps = []

    state_order_id = state.get("order_id")

    order_id = (
        expected_order_id
        if expected_order_id is not None
        else state_order_id
    )

    if state_order_id != order_id:
        state_gaps.append(
            "State order identifier missing or mismatched"
        )

    try:
        uuid.UUID(str(order_id))
    except (ValueError, TypeError, AttributeError):
        state_gaps.append("Invalid order identifier")
        event_gaps.append("Invalid order identifier")

    for table in REQUIRED_TABLES:

        if table not in state:
            state_gaps.append(
                f"Missing table evidence: {table}"
            )

        elif not isinstance(state[table], list):
            state_gaps.append(
                f"Invalid table evidence: {table}"
            )

        else:
            for row in state[table]:

                if not isinstance(row, dict):
                    state_gaps.append(
                        f"Invalid record in {table}"
                    )
                    continue

                identifier = (
                    row.get("id")
                    if table == "orders"
                    else row.get("order_id")
                )

                if identifier != order_id:
                    state_gaps.append(
                        f"Correlation mismatch: {table}"
                    )

    for field in (
        "collection_started_at",
        "collection_finished_at"
    ):
        if not state.get(field):
            state_gaps.append(
                f"Missing state collection metadata: {field}"
            )

    if collection_summary.get("complete") is not True:
        event_gaps.append("Kafka collection incomplete")

    if collection_summary.get("decode_errors") != 0:
        event_gaps.append("Kafka decoding errors or unknown")

    if collection_summary.get("collection_errors") != []:
        event_gaps.append("Kafka collection errors or unknown")

    if collection_summary.get("incomplete_partitions") != []:
        event_gaps.append("Incomplete Kafka partitions or unknown")

    if collection_summary.get("partitions_inspected") != 12:
        event_gaps.append("Unexpected Kafka partition coverage")

    counts = Counter()

    if not isinstance(events, list):
        event_gaps.append("Invalid event collection")

    else:

        for event in events:

            if not isinstance(event, dict):
                event_gaps.append("Invalid event record")
                continue

            if event.get("order_id") != order_id:
                continue

            if not event.get("event_type"):
                event_gaps.append("Missing event type")
                continue

            if not isinstance(event.get("payload"), dict):
                event_gaps.append("Invalid event payload")
                continue

            counts[event["event_type"]] += 1

    state_ready = not state_gaps
    events_ready = not event_gaps

    return {
        "gate_version": "2.1",
        "order_id": order_id,
        "verdict": (
            "READY"
            if state_ready and events_ready
            else "INCONCLUSIVE"
        ),
        "state_ready": state_ready,
        "events_ready": events_ready,
        "state_gaps": state_gaps,
        "event_gaps": event_gaps,
        "reasons": state_gaps + event_gaps,
        "record_counts": {
            table: len(state[table])
            if isinstance(state.get(table), list)
            else None
            for table in REQUIRED_TABLES
        },
        "event_counts": dict(counts),
        "scope": "Evidence availability and integrity only"
    }
