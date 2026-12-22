"""Offline regression replay of the completed pilot campaign."""

import json
import traceback

from collections import Counter
from pathlib import Path
from uuid import UUID

from experiments.replay_v3 import replay, verify_seal


ROOT = Path(__file__).resolve().parents[1]

CAMPAIGN = (
    ROOT / "experiments/campaigns/pilot-001"
)

OUTPUT = ROOT / "analysis/v3-campaign-replay-001"

DETECTORS = ["D1", "D2", "D3", "D4", "D5"]


def main():

    run_ids = []

    for block in range(1, 6):

        directory = CAMPAIGN / f"block-{block}"

        files = sorted(
            directory.glob("trial-*.result.json")
        )

        if len(files) != 9:
            raise RuntimeError(
                f"Block {block}: expected 9 results, "
                f"found {len(files)}"
            )

        for path in files:

            record = json.loads(path.read_text())

            run_id = record["summary"]["run_id"]

            if (
                record["passed"] is not True
                or record["exit_code"] != 0
                or record["summary"]["evaluation"]["run_id"] != run_id
                or record["run_ids"] != [run_id]
            ):
                raise RuntimeError(
                    f"Campaign record validation failed: {path}"
                )

            run_ids.append(str(UUID(run_id)))

    if len(run_ids) != 45 or len(set(run_ids)) != 45:
        raise RuntimeError(
            "Expected 45 unique pilot run identifiers"
        )

    OUTPUT.mkdir(parents=True, exist_ok=False)

    scenarios = Counter()
    oracle_counts = Counter()

    confusion = {
        detector: Counter()
        for detector in DETECTORS
    }

    discrepancies = []
    failures = []
    completed = []

    files_verified = 0
    detector_matches = 0
    oracle_matches = 0

    for index, run_id in enumerate(run_ids, 1):

        try:

            result = replay(run_id)

            with (OUTPUT / f"{run_id}.json").open("x") as file:
                json.dump(result, file, indent=2)

            scenarios[result["scenario"]] += 1

            evaluation = result["evaluation"]

            truth = evaluation["oracle_verdict"]

            oracle_counts[truth] += 1

            files_verified += (
                result["integrity_after"]["files_verified"]
            )

            for name, comparison in result["comparisons"].items():

                if comparison["match"]:

                    if name == "ORACLE":
                        oracle_matches += 1
                    else:
                        detector_matches += 1

                else:

                    discrepancies.append({
                        "run_id": run_id,
                        "component": name,
                        **comparison
                    })

            for detector in DETECTORS:

                verdict = evaluation["detector_verdicts"][detector]

                mapping = {
                    ("CORRUPTED", "ALERT"): "TP",
                    ("CORRUPTED", "NO_ALERT"): "FN",
                    ("CORRECT", "ALERT"): "FP",
                    ("CORRECT", "NO_ALERT"): "TN"
                }

                category = mapping.get(
                    (truth, verdict),
                    "UNRESOLVED"
                )

                confusion[detector][category] += 1

            completed.append(run_id)

            print(
                f"[{index:02d}/45] "
                f"{result['scenario']} "
                f"{run_id[:8]} "
                f"match={result['all_verdicts_match']} "
                f"integrity=VERIFIED",
                flush=True
            )

        except Exception as exc:

            failures.append({
                "run_id": run_id,
                "error": repr(exc),
                "traceback": traceback.format_exc()
            })

            print(
                f"[{index:02d}/45] "
                f"{run_id[:8]} ERROR: {exc}",
                flush=True
            )

    # Verify the retained infrastructure-failure attempt.
    # This attempt is not part of the 45 submitted trials.

    failed_attempt = (
        "197a68f9-acca-4fdb-906d-aa4c9698ef55"
    )

    try:

        failed_attempt_integrity = verify_seal(
            ROOT / "evidence" / failed_attempt
        )

    except Exception as exc:

        failed_attempt_integrity = {
            "verified": False,
            "error": repr(exc)
        }

    metrics = {}

    for detector, counts in confusion.items():

        tp = counts["TP"]
        fn = counts["FN"]
        fp = counts["FP"]
        tn = counts["TN"]

        metrics[detector] = {
            "TP": tp,
            "FN": fn,
            "FP": fp,
            "TN": tn,
            "unresolved": counts["UNRESOLVED"],
            "recall": tp / (tp + fn) if tp + fn else None,
            "false_positive_rate":
                fp / (fp + tn) if fp + tn else None
        }

    summary = {
        "campaign": "pilot-001",
        "phase": "pilot-replay",
        "formal_analysis_eligible": False,
        "expected_trials": 45,
        "completed_trials": len(completed),
        "unique_trials": len(set(completed)),
        "scenario_counts": dict(scenarios),
        "oracle_counts": dict(oracle_counts),
        "detector_verdict_matches": detector_matches,
        "oracle_verdict_matches": oracle_matches,
        "files_checksum_verified": files_verified,
        "retained_failed_attempt_integrity":
            failed_attempt_integrity,
        "detector_metrics": metrics,
        "discrepancies": discrepancies,
        "execution_failures": failures
    }

    summary["replay_passed"] = (
        len(completed) == 45
        and len(scenarios) == 9
        and all(count == 5 for count in scenarios.values())
        and detector_matches == 225
        and oracle_matches == 45
        and not discrepancies
        and not failures
        and failed_attempt_integrity["verified"]
    )

    with (OUTPUT / "campaign-summary.json").open("x") as file:
        json.dump(summary, file, indent=2)

    print("\n===== CAMPAIGN REPLAY SUMMARY =====")
    print(json.dumps(summary, indent=2))

    if not summary["replay_passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
