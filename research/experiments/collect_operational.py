import argparse
import json
import uuid
import urllib.request
import urllib.parse

from datetime import datetime, timezone
from pathlib import Path
from confluent_kafka import Consumer
from confluent_kafka import TopicPartition

ROOT = Path(__file__).resolve().parents[1]

QUERIES = {
    "service_up": "up",
    "http_requests": "http_server_requests_seconds_count",
    "producer_errors": "kafka_producer_record_error_total",
    "listener_requests": "spring_kafka_listener_seconds_count",
    "template_requests": "spring_kafka_template_seconds_count",
    "process_start": "process_start_time_seconds"
}

DLT_TOPICS = [
    "order-service.DLT",
    "payment-service.DLT",
    "inventory-service.DLT",
    "shipping-service.DLT"
]


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def get_json(url):
    with urllib.request.urlopen(
        url, timeout=15
    ) as response:
        return json.load(response)


def collect_prometheus():
    result = {}

    for name, query in QUERIES.items():

        url = (
            "http://localhost:9090/api/v1/query?"
            + urllib.parse.urlencode({"query": query})
        )

        result[name] = get_json(url)

        if result[name]["status"] != "success":
            raise RuntimeError(
                f"Prometheus query failed: {name}"
            )

    return result


def collect_dlt():

    consumer = Consumer({
        "bootstrap.servers": "localhost:9092",
        "group.id": "research-ops-" + str(uuid.uuid4()),
        "enable.auto.commit": False
    })

    result = {}

    try:
        metadata = consumer.list_topics(timeout=10)

        for topic in DLT_TOPICS:

            if topic not in metadata.topics:
                raise RuntimeError(f"Missing topic: {topic}")

            partitions = metadata.topics[topic].partitions

            for partition in sorted(partitions):

                low, high = consumer.get_watermark_offsets(
                    TopicPartition(topic, partition),
                    timeout=10
                )

                result[f"{topic}:{partition}"] = {
                    "low": low,
                    "high": high
                }

    finally:
        consumer.close()

    return result


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument("--run-id", required=True)
    parser.add_argument(
        "--phase",
        choices=["before", "after"],
        required=True
    )

    args = parser.parse_args()

    if not args.run_id.replace("-", "").isalnum():
        parser.error("Invalid run ID")

    result = {
        "phase": args.phase,
        "collection_started_at": utc_now()
    }

    result["prometheus"] = collect_prometheus()
    result["dlt"] = collect_dlt()

    result["jaeger_services"] = get_json(
        "http://localhost:16686/api/services"
    )

    result["collection_finished_at"] = utc_now()

    output = ROOT / "evidence" / args.run_id
    output.mkdir(parents=True, exist_ok=True)

    path = output / f"operational-{args.phase}.json"

    with path.open("x") as file:
        json.dump(result, file, indent=2)

    print("Operational evidence saved:", path)

    for name, response in result["prometheus"].items():
        print(
            name,
            "series:",
            len(response["data"]["result"])
        )

    print("DLT partitions:", len(result["dlt"]))
    print("Jaeger services:",
          len(result["jaeger_services"]["data"]))


if __name__ == "__main__":
    main()
