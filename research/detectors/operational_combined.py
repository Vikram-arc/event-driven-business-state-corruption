import argparse
import json
from pathlib import Path


def evaluate(operational, trace):

    verdicts = [
        operational["verdict"],
        trace["verdict"]
    ]

    if "ALERT" in verdicts:
        verdict = "ALERT"
    elif any(v != "NO_ALERT" for v in verdicts):
        verdict = "INCONCLUSIVE"
    else:
        verdict = "NO_ALERT"

    return {
        "detector": "D1_OPERATIONAL_COMBINED",
        "verdict": verdict,
        "counter_verdict": operational["verdict"],
        "trace_verdict": trace["verdict"],
        "operational_alerts": operational["alerts"],
        "coverage_gaps": operational["coverage_gaps"],
        "trace_error_count": trace["error_span_count"],
        "missing_trace_services": trace["missing_services"],
        "scope": "Operational counters and trace error signals"
    }


def main():

    parser = argparse.ArgumentParser()

    for name in ["operational", "trace", "output"]:
        parser.add_argument("--" + name, required=True)

    args = parser.parse_args()

    operational = json.loads(
        Path(args.operational).read_text()
    )

    trace = json.loads(
        Path(args.trace).read_text()
    )

    result = evaluate(operational, trace)

    output = json.dumps(result, indent=2)

    with Path(args.output).open("x") as file:
        file.write(output + "\n")

    print(output)


if __name__ == "__main__":
    main()
