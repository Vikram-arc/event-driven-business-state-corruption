import argparse
import json

from decimal import Decimal
from pathlib import Path


EXPECTED_SERVICES = {
    "order-service:8081",
    "payment-service:8082",
    "inventory-service:8083",
    "shipping-service:8084",
    "order-view-service:8086"
}


def series(snapshot, name):

    return snapshot["prometheus"][name]["data"]["result"]


def series_map(records):

    return {
        tuple(sorted(row["metric"].items())):
            Decimal(row["value"][1])
        for row in records
    }


def evaluate(before, after):

    alerts = []
    gaps = []
    observations = {}

    for phase, snapshot in [
        ("before", before),
        ("after", after)
    ]:

        health = {
            row["metric"]["instance"]:
                Decimal(row["value"][1])
            for row in series(snapshot, "service_up")
        }

        missing = EXPECTED_SERVICES - set(health)

        if missing:
            gaps.append(
                f"{phase}: missing health targets {sorted(missing)}"
            )

        for service in EXPECTED_SERVICES & set(health):

            if health[service] != 1:
                alerts.append(
                    f"{phase}: scrape unavailable for {service}"
                )

    start_before = series_map(
        series(before, "process_start")
    )

    start_after = series_map(
        series(after, "process_start")
    )

    for key in start_before.keys() & start_after.keys():

        if start_before[key] != start_after[key]:
            gaps.append(f"Process restarted: {dict(key)}")

    if start_before.keys() != start_after.keys():
        gaps.append("Process metric coverage changed")

    if not start_before or not start_after:
        gaps.append("Process start metrics unavailable")

    predicates = {
        "http_requests":
            lambda labels:
                labels.get("status", "").startswith("5"),

        "producer_errors":
            lambda labels: True,

        "listener_requests":
            lambda labels:
                labels.get("error", "none") != "none",

        "template_requests":
            lambda labels:
                labels.get("error", "none") != "none"
                or labels.get("result", "").lower() == "failure"
                or labels.get("exception", "none") != "none"
    }

    for name, is_error in predicates.items():

        previous = series_map(series(before, name))
        current = series_map(series(after, name))

        increase = Decimal("0")

        if not previous or not current:
            gaps.append(f"Missing metric family: {name}")

        for key, value in current.items():

            labels = dict(key)

            if not is_error(labels):
                continue

            old = previous.get(key)

            if old is None:
                if value > 0:
                    gaps.append(
                        f"New nonzero error series: {name}"
                    )
                continue

            if value < old:
                gaps.append(f"Counter reset: {name}")
                continue

            increase += value - old

        for key in previous.keys() - current.keys():
            if is_error(dict(key)):
                gaps.append(f"Error series disappeared: {name}")

        observations[name + "_increase"] = str(increase)

        if increase > 0:
            alerts.append(f"{name} increased by {increase}")

    for phase, snapshot in [
        ("before", before),
        ("after", after)
    ]:

        producers = {
            row["metric"]["instance"]
            for row in series(snapshot, "producer_errors")
        }

        missing = EXPECTED_SERVICES - producers

        if missing:
            gaps.append(
                f"{phase}: producer coverage missing "
                f"for {sorted(missing)}"
            )

    dlt_increase = 0

    if before["dlt"].keys() != after["dlt"].keys():
        gaps.append("DLT partition coverage changed")

    for key in before["dlt"].keys() & after["dlt"].keys():

        old = before["dlt"][key]["high"]
        new = after["dlt"][key]["high"]

        if new < old:
            gaps.append(f"DLT watermark reset: {key}")
        else:
            dlt_increase += new - old

    observations["dlt_offset_increase"] = dlt_increase

    if dlt_increase > 0:
        alerts.append("Dead-letter offsets increased")

    if alerts:
        verdict = "ALERT"
    elif gaps:
        verdict = "INCONCLUSIVE"
    else:
        verdict = "NO_ALERT"

    return {
        "detector": "D1_OPERATIONAL",
        "verdict": verdict,
        "alerts": alerts,
        "coverage_gaps": gaps,
        "observations": observations,
        "scope": "Window-level operational counters",
        "trace_error_check": "NOT_IMPLEMENTED"
    }


def main():

    parser = argparse.ArgumentParser()

    for name in ["before", "after", "output"]:
        parser.add_argument("--" + name, required=True)

    args = parser.parse_args()

    before = json.loads(Path(args.before).read_text())
    after = json.loads(Path(args.after).read_text())

    result = evaluate(before, after)

    output = json.dumps(result, indent=2)

    with Path(args.output).open("x") as file:
        file.write(output + "\n")

    print(output)


if __name__ == "__main__":
    main()
