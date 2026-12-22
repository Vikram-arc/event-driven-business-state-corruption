import argparse
import base64
import hashlib
import io
import json
import time
import uuid

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import requests
from confluent_kafka import Consumer, TopicPartition
from fastavro import parse_schema, schemaless_reader

ROOT = Path(__file__).resolve().parents[1]

TOPICS = [
    "orders.events",
    "payments.events",
    "inventory.events",
    "shipping.events"
]

REGISTRY = "http://localhost:8085"


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def json_default(value):
    if isinstance(value, Decimal):
        return str(value)

    if isinstance(value, datetime):
        return value.isoformat()

    if isinstance(value, uuid.UUID):
        return str(value)

    if isinstance(value, bytes):
        return base64.b64encode(value).decode("ascii")

    raise TypeError(type(value).__name__)


def write_json(path, value):
    path.write_text(
        json.dumps(value, indent=2, default=json_default),
        encoding="utf-8"
    )


def decode_event(raw, schemas, schema_dir):
    if raw is None or len(raw) < 5 or raw[0] != 0:
        raise ValueError("Invalid Confluent Avro payload")

    schema_id = int.from_bytes(raw[1:5], "big")

    if schema_id not in schemas:
        response = requests.get(
            f"{REGISTRY}/schemas/ids/{schema_id}",
            timeout=10
        )
        response.raise_for_status()

        definition = response.json()
        schema = json.loads(definition["schema"])

        write_json(
            schema_dir / f"schema-{schema_id}.json",
            definition
        )

        schemas[schema_id] = (
            schema["name"],
            parse_schema(schema)
        )

    event_type, parsed = schemas[schema_id]

    payload = schemaless_reader(
        io.BytesIO(raw[5:]),
        parsed
    )

    return schema_id, event_type, payload


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--timeout", type=int, default=60)
    args = parser.parse_args()

    if not args.run_id.replace("-", "").isalnum():
        parser.error("Invalid run ID")

    output = ROOT / "evidence" / args.run_id
    output.mkdir(parents=True, exist_ok=False)

    schema_dir = output / "schemas"
    schema_dir.mkdir()

    consumer = Consumer({
        "bootstrap.servers": "localhost:9092",
        "group.id": f"research-{uuid.uuid4()}",
        "enable.auto.commit": False,
        "enable.auto.offset.store": False,
        "auto.offset.reset": "error",
        "enable.partition.eof": True
    })

    schemas = {}
    boundaries = {}
    pending = {}
    assignments = []

    count = 0
    decode_errors = 0
    collection_errors = []
    started_at = utc_now()

    try:
        metadata = consumer.list_topics(timeout=10)

        for topic in TOPICS:
            for partition in metadata.topics[topic].partitions:
                tp = TopicPartition(topic, partition)

                low, high = consumer.get_watermark_offsets(
                    tp, timeout=10, cached=False
                )

                key = (topic, partition)
                boundaries[key] = (low, high)

                if low < high:
                    pending[key] = high
                    assignments.append(
                        TopicPartition(topic, partition, low)
                    )

        write_json(
            output / "offset-boundaries.json",
            [
                {
                    "topic": topic,
                    "partition": partition,
                    "start_offset": low,
                    "end_offset_exclusive": high
                }
                for (topic, partition), (low, high)
                in boundaries.items()
            ]
        )

        if assignments:
            consumer.assign(assignments)

        deadline = time.monotonic() + args.timeout

        with (output / "events.jsonl").open(
            "w", encoding="utf-8"
        ) as file:

            while pending and time.monotonic() < deadline:
                msg = consumer.poll(1.0)

                if msg is None:
                    continue

                key = (msg.topic(), msg.partition())

                if msg.error():
                    if msg.error().code() == -191:
                        if key in pending:
                            if msg.offset() >= pending[key]:
                                pending.pop(key)
                    else:
                        collection_errors.append(str(msg.error()))
                    continue

                if key not in pending:
                    continue

                if msg.offset() >= pending[key]:
                    pending.pop(key)
                    continue

                raw = msg.value()

                record = {
                    "topic": msg.topic(),
                    "partition": msg.partition(),
                    "offset": msg.offset(),
                    "kafka_timestamp": msg.timestamp(),
                    "collected_at": utc_now(),
                    "key": msg.key(),
                    "headers": msg.headers(),
                    "raw_payload_base64": (
                        base64.b64encode(raw).decode("ascii")
                        if raw is not None else None
                    ),
                    "raw_payload_sha256": (
                        hashlib.sha256(raw).hexdigest()
                        if raw is not None else None
                    )
                }

                try:
                    schema_id, event_type, payload = (
                        decode_event(raw, schemas, schema_dir)
                    )

                    record.update({
                        "schema_id": schema_id,
                        "event_type": event_type,
                        "event_id": payload.get("eventId"),
                        "order_id": payload.get("orderId"),
                        "payload": payload
                    })

                except Exception as error:
                    record["decode_error"] = str(error)
                    decode_errors += 1

                file.write(
                    json.dumps(record, default=json_default)
                    + "\n"
                )

                count += 1

                if msg.offset() + 1 >= pending[key]:
                    pending.pop(key)

    finally:
        consumer.close()

    summary = {
        "started_at": started_at,
        "finished_at": utc_now(),
        "messages_collected": count,
        "decode_errors": decode_errors,
        "collection_errors": collection_errors,
        "partitions_inspected": len(boundaries),
        "incomplete_partitions": [
            {
                "topic": topic,
                "partition": partition,
                "end_offset_exclusive": high
            }
            for (topic, partition), high in pending.items()
        ],
        "complete": (
            not pending
            and decode_errors == 0
            and not collection_errors
        )
    }

    write_json(output / "summary.json", summary)

    print(json.dumps(summary, indent=2))
    print(f"\nEvidence directory: {output}")

    if not summary["complete"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
