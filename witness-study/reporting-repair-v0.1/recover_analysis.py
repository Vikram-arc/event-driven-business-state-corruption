import sys
import json
import fcntl

from pathlib import Path
from types import SimpleNamespace
from datetime import datetime, timezone

formal, campaign, failed, dest = [
    Path(p).resolve()
    for p in sys.argv[1:]
]

sys.path.insert(0, str(formal))

import analyze
import core as c

assert c.KIT == formal
assert len({formal, campaign, failed, dest}) == 4
assert not dest.exists()
assert not (failed / "SHA256SUMS").exists()

original_write = c.write

def fingerprints(directory):
    return {
        p.name: c.sha(p)
        for p in directory.glob("*.json")
    }

def comparable(path):
    result = c.read(path)

    # Offline timing measurements may vary between executions.
    # All remaining evaluation fields must match.
    result["detector_result"].pop(
        "evaluation_costs", None
    )

    return result

with (campaign / ".campaign.lock").open("r") as lock:

    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)

    plan = analyze.load(campaign)

    names = [
        c.case_name(row) + ".json"
        for row in plan["schedule"]
    ]

    before = fingerprints(failed)

    assert len(names) == 90
    assert all(name in before for name in names)
    assert "campaign-summary.json" in before

    comparison = {}

    def corrected_write(path, record):

        if Path(path).resolve() == dest / "campaign-summary.json":

            counts = dict(record["client_status_counts"])

            assert None in counts
            assert "NOT_OBSERVED" not in counts
            assert all(
                key is None or isinstance(key, str)
                for key in counts
            )

            missing = counts.pop(None)
            counts["NOT_OBSERVED"] = missing

            record["client_status_counts"] = counts

            for name in names:
                assert comparable(failed / name) == comparable(
                    dest / name
                ), f"Evaluation mismatch: {name}"

            comparison["trial_results_matched"] = len(names)
            comparison["missing_status_count"] = missing

        return original_write(path, record)

    c.write = corrected_write

    try:
        analyze.main(SimpleNamespace(
            campaign=campaign,
            output=dest
        ))
    finally:
        c.write = original_write

    verified = c.verify_seal(dest)

    assert fingerprints(failed) == before
    c.verify_seal(formal, plan["kit_sha256"])

    report = {
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "correction": "Serialize None status key as NOT_OBSERVED",
        "frozen_protocol_sha256": c.sha(
            campaign / "frozen-protocol.json"
        ),
        "repair_source_sha256": c.sha(Path(__file__)),
        "original_analyze_sha256": c.sha(formal / "analyze.py"),
        "original_core_sha256": c.sha(formal / "core.py"),
        "failed_analysis_preserved": True,
        "failed_summary_sha256": before["campaign-summary.json"],
        "frozen_implementation_verified": True,
        "trial_results_matched": comparison["trial_results_matched"],
        "comparison_exclusion": "Offline evaluation costs only",
        "missing_status_count": comparison["missing_status_count"],
        "final_analysis_files_verified": len(verified),
        "final_analysis_seal_sha256": c.sha(dest / "SHA256SUMS"),
        "transactions_resubmitted": 0
    }

    original_write(
        Path(__file__).resolve().parent / "repair-record.json",
        report
    )

    print(json.dumps(report, indent=2))
    print("\nREPORTING RECOVERY: PASS")
