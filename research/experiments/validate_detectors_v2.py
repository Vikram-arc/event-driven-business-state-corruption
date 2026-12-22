import copy
import json

from pathlib import Path
from oracle.payment_oracle import evaluate as oracle
from detectors.compare_payment import evaluate as detect

from detectors.intent_payment import evaluate as d5

ROOT = Path(__file__).resolve().parents[1]

order_id = "b8e2e28c-11e6-4041-9752-a4b519411363"

original_state = json.loads(
    (ROOT / "evidence/state-baseline-001"
     / f"state-{order_id}.json").read_text(),
    parse_float=str
)

original_events = [
    json.loads(line, parse_float=str)
    for line in (
        ROOT / "evidence/kafka-baseline-001/events.jsonl"
    ).read_text().splitlines()
]

original_events = [
    event for event in original_events
    if event.get("order_id") == order_id
]

request = json.loads(
    (ROOT / "workloads/baseline-t01-intent.json").read_text()
)["request"]

expected = {
    "CONTROL": ("CORRECT", ["NO_ALERT"] * 3),
    "TOTAL_CORRUPTION": (
        "CORRUPTED",
        ["NO_ALERT", "NO_ALERT", "ALERT"]
    ),
    "COMMON_SOURCE_CORRUPTION": (
        "CORRUPTED",
        ["NO_ALERT"] * 3
    )
}

results = []

for scenario, expectation in expected.items():

    state = copy.deepcopy(original_state)
    events = copy.deepcopy(original_events)

    if scenario != "CONTROL":

        state["orders"][0]["total_amount"] = "109.80"
        state["payments"][0]["amount"] = "109.80"

        for event in events:
            payload = event["payload"]

            if event["event_type"] == "OrderCreated":
                payload["totalAmount"] = "109.80"

            elif event["event_type"] == "PaymentAuthorized":
                payload["amount"] = "109.80"

    if scenario == "COMMON_SOURCE_CORRUPTION":

        state["order_items"][0]["unit_price"] = "54.90"

        for event in events:
            if event["event_type"] in (
                "OrderCreated", "PaymentAuthorized"
            ):
                event["payload"]["items"][0]["unitPrice"] = "54.90"

    ground_truth = oracle(request, state, events)
    detectors = detect(state, events)

    verdicts = [d["verdict"] for d in detectors]

    passed = (
        ground_truth["verdict"] == expectation[0]
        and verdicts == expectation[1]
    )

    result = {
        "scenario": scenario,
        "oracle": ground_truth["verdict"],
        "failed_properties": ground_truth["checks_failed"],
        "detectors": verdicts,
        "test_passed": passed
    }

    intent_result = d5(request, state, events)

    expected_d5 = (
        "NO_ALERT" if scenario == "CONTROL"
        else "ALERT"
    )

    result["d5"] = intent_result["verdict"]

    result["test_passed"] = (
        result["test_passed"]
        and intent_result["verdict"] == expected_d5
    )

    results.append(result)
    print(json.dumps(result, indent=2))

output = ROOT / "results/instrumentation-validation-002.json"

with output.open("x") as file:
    json.dump({
        "synthetic_fixture": True,
        "results": results
    }, file, indent=2)

assert all(r["test_passed"] for r in results)

print("\nALL INSTRUMENTATION TESTS PASSED")
