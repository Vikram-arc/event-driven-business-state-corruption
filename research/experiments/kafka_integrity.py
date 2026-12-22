"""Independent reconciliation of captured Kafka evidence."""

import base64
import hashlib


TOPICS = {
    "orders.events",
    "payments.events",
    "inventory.events",
    "shipping.events"
}

EXPECTED_PARTITIONS = {
    (topic, partition)
    for topic in TOPICS
    for partition in range(3)
}


def evaluate(events, summary, boundaries):

    reasons = []

    result = {
        "integrity_version": "1.0",
        "verified": False,
        "record_count": None,
        "reported_record_count": None,
        "partition_count": None,
        "duplicate_offsets": 0,
        "payload_hash_mismatches": 0,
        "offset_gaps": 0,
        "reasons": reasons
    }

    if not isinstance(events, list):
        reasons.append("Event records unavailable")

    if not isinstance(summary, dict):
        reasons.append("Collection summary unavailable")

    if not isinstance(boundaries, list):
        reasons.append("Offset boundaries unavailable")

    if reasons:
        return result

    result["record_count"] = len(events)
    result["reported_record_count"] = summary.get(
        "messages_collected"
    )

    if (
        type(summary.get("messages_collected")) is not int
        or len(events) != summary["messages_collected"]
    ):
        reasons.append("Record count mismatch")

    if summary.get("complete") is not True:
        reasons.append("Collector reported incomplete collection")

    if summary.get("decode_errors") != 0:
        reasons.append("Decoding errors or unknown")

    if summary.get("collection_errors") != []:
        reasons.append("Collection errors or unknown")

    if summary.get("incomplete_partitions") != []:
        reasons.append("Incomplete partitions or unknown")

    if summary.get("partitions_inspected") != 12:
        reasons.append("Unexpected reported partition count")

    partition_map = {}

    try:

        for boundary in boundaries:

            key = (
                boundary["topic"],
                boundary["partition"]
            )

            low = boundary["start_offset"]
            high = boundary["end_offset_exclusive"]

            if key in partition_map:
                raise ValueError("Duplicate partition boundary")

            if (
                type(low) is not int
                or type(high) is not int
                or low < 0
                or high < low
            ):
                raise ValueError("Invalid offset boundary")

            partition_map[key] = (low, high)

    except (ValueError, KeyError, TypeError) as exc:

        reasons.append(str(exc))
        return result

    result["partition_count"] = len(partition_map)

    if set(partition_map) != EXPECTED_PARTITIONS:
        reasons.append("Unexpected topic-partition coverage")

    seen = set()

    partition_counts = {
        key: 0 for key in partition_map
    }

    for record in events:

        try:

            key = (
                record["topic"],
                record["partition"]
            )

            offset = record["offset"]

            if type(offset) is not int:
                raise ValueError("Invalid record offset")

            if key not in partition_map:
                raise ValueError("Undeclared partition")

            low, high = partition_map[key]

            if not low <= offset < high:
                raise ValueError("Offset outside captured boundary")

            identity = (*key, offset)

            if identity in seen:
                result["duplicate_offsets"] += 1
            else:
                seen.add(identity)
                partition_counts[key] += 1

            raw = base64.b64decode(
                record["raw_payload_base64"],
                validate=True
            )

            digest = hashlib.sha256(raw).hexdigest()

            if digest != record["raw_payload_sha256"]:
                result["payload_hash_mismatches"] += 1

            if "decode_error" in record:
                reasons.append("Record contains decoding error")

        except (ValueError, KeyError, TypeError) as exc:

            reasons.append(f"Invalid record: {exc}")

    for key, (low, high) in partition_map.items():

        expected_count = high - low
        observed_count = partition_counts[key]

        if observed_count != expected_count:

            result["offset_gaps"] += (
                expected_count - observed_count
            )

    if result["duplicate_offsets"]:
        reasons.append("Duplicate physical Kafka offsets")

    if result["payload_hash_mismatches"]:
        reasons.append("Raw payload hash mismatch")

    if result["offset_gaps"]:
        reasons.append("Noncontiguous captured offset range")

    result["verified"] = not reasons

    return result
