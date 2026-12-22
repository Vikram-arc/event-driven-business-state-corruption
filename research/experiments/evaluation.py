import json
import subprocess
import sys

from pathlib import Path

from experiments.evidence_gate import evaluate


ROOT = Path(__file__).resolve().parents[1]


def execute(script, **arguments):

    command = [
        sys.executable,
        str(ROOT / script)
    ]

    for name, value in arguments.items():

        command.extend([
            "--" + name.replace("_", "-"),
            str(value)
        ])

    subprocess.run(
        command,
        cwd=ROOT,
        check=True,
        timeout=180
    )


def load(path):
    return json.loads(path.read_text())


def evaluate_trial(trial, order_id):

    evidence = trial.evidence

    state = evidence / f"state-{order_id}.json"
    trace = evidence / f"trace-{order_id}.json"
    events = trial.kafka / "events.jsonl"
    intent = trial.results / "intent.jsonl"

    execute(
        "oracle/payment_oracle.py",
        intent=intent,
        state=state,
        events=events,
        output=evidence / "oracle.json"
    )

    execute(
        "detectors/compare_payment.py",
        state=state,
        events=events,
        output=evidence / "internal-detectors.json"
    )

    execute(
        "detectors/intent_payment.py",
        intent=intent,
        state=state,
        events=events,
        output=evidence / "intent-detector.json"
    )

    execute(
        "detectors/operational.py",
        before=evidence / "operational-before.json",
        after=evidence / "operational-after.json",
        output=evidence / "operational-detector.json"
    )

    execute(
        "detectors/operational_combined.py",
        operational=evidence / "operational-detector.json",
        trace=trace,
        output=evidence / "operational-combined.json"
    )

    event_records = [
        json.loads(line)
        for line in events.read_text().splitlines()
        if line.strip()
    ]

    gate = evaluate(
        load(state),
        event_records,
        load(trial.kafka / "summary.json")
    )

    trial.save("evidence-gate.json", gate)

    oracle = load(evidence / "oracle.json")

    internal = load(
        evidence / "internal-detectors.json"
    )

    intent_result = load(
        evidence / "intent-detector.json"
    )

    operational = load(
        evidence / "operational-combined.json"
    )

    verdicts = {
        "D1": operational["verdict"],
        **{
            detector["detector"].split("_")[0]:
                detector["verdict"]
            for detector in internal["detectors"]
        },
        "D5": intent_result["verdict"]
    }

    if gate["verdict"] != "READY":
        disposition = "BUSINESS_EVIDENCE_INCONCLUSIVE"

    elif oracle["verdict"] == "INCONCLUSIVE":
        disposition = "VALID_ORACLE_INCONCLUSIVE"

    elif "INCONCLUSIVE" in verdicts.values():
        disposition = "VALID_PARTIAL_DETECTOR_EVIDENCE"

    elif oracle["verdict"] == "CORRUPTED":
        disposition = "VALID_CORRUPTED"

    else:
        disposition = "VALID_CORRECT"

    summary = {
        "run_id": trial.run_id,
        "scenario": trial.scenario,
        "order_id": order_id,
        "oracle_verdict": oracle["verdict"],
        "oracle_checks_passed": oracle["checks_passed"],
        "oracle_checks_failed": oracle["checks_failed"],
        "oracle_checks_inconclusive":
            oracle["checks_inconclusive"],
        "detector_verdicts": verdicts,
        "operational_coverage_gaps":
            operational["coverage_gaps"],
        "evidence_gate": gate["verdict"],
        "disposition": disposition,
        "formal_analysis_eligible": False
    }

    trial.save("evaluation-summary.json", summary)

    return summary
