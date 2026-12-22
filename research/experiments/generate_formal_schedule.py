"""Generate a reproducible randomized complete-block schedule."""

import argparse
import json
import random
import hashlib

from pathlib import Path
from datetime import datetime, timezone
from collections import Counter

ROOT = Path(__file__).resolve().parents[1]

SCENARIOS = [
    "PAY-00", "PAY-01", "PAY-02", "PAY-03",
    "INV-01", "INV-02", "CMP-01",
    "CTRL-01", "CTRL-02"
]

REVISION = "7898bd4e876ac85178de749de82da6489106a6dc"


def generate(blocks, seed):

    if blocks < 1:
        raise ValueError("At least one block is required")

    rng = random.Random(seed)
    schedule = []

    for block in range(1, blocks + 1):

        # Use matched workload parameters within each block.
        quantity = rng.randint(2, 5)
        price_cents = rng.randint(1000, 20000)
        unit_price = (
            f"{price_cents // 100}."
            f"{price_cents % 100:02d}"
        )

        monetary_delta = rng.choice([
            "1.00", "5.00", "10.00", "25.00"
        ])

        quantity_delta = rng.choice([1, 2])

        scenarios = SCENARIOS.copy()
        rng.shuffle(scenarios)

        for position, scenario in enumerate(scenarios, 1):

            schedule.append({
                "trial_number": len(schedule) + 1,
                "block": block,
                "position": position,
                "scenario": scenario,
                "quantity": quantity,
                "unit_price": unit_price,
                "monetary_delta": monetary_delta,
                "quantity_delta": quantity_delta
            })

    return schedule


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument("--blocks", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261217)

    args = parser.parse_args()

    schedule = generate(args.blocks, args.seed)

    assert schedule == generate(args.blocks, args.seed)

    counts = Counter(
        row["scenario"] for row in schedule
    )

    assert len(schedule) == args.blocks * 9
    assert all(
        counts[s] == args.blocks for s in SCENARIOS
    )

    for block in range(1, args.blocks + 1):

        rows = [
            row for row in schedule
            if row["block"] == block
        ]

        assert len(rows) == 9
        assert {r["scenario"] for r in rows} == set(SCENARIOS)

        assert len({
            (
                r["quantity"],
                r["unit_price"],
                r["monetary_delta"],
                r["quantity_delta"]
            )
            for r in rows
        }) == 1

    schedule_bytes = json.dumps(
        schedule,
        sort_keys=True,
        separators=(",", ":")
    ).encode()

    manifest = {
        "schedule_version": "1.0",
        "campaign_id": "formal-001",
        "created_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "phase": "formal-experiment",
        "status": "DRAFT",
        "execution_authorized": False,
        "application_revision": REVISION,
        "random_seed": args.seed,
        "design": "randomized complete block",
        "blocks": args.blocks,
        "trials_per_block": 9,
        "total_trials": len(schedule),
        "schedule_sha256": hashlib.sha256(
            schedule_bytes
        ).hexdigest(),
        "schedule": schedule
    }

    output = (
        ROOT / "experiments" / "campaigns"
        / "formal-001" / "draft-schedule.json"
    )

    output.parent.mkdir(parents=True, exist_ok=True)

    with output.open("x") as file:
        json.dump(manifest, file, indent=2)

    print("\n===== FORMAL SCHEDULE SUMMARY =====")

    print(json.dumps({
        "campaign_id": manifest["campaign_id"],
        "status": manifest["status"],
        "execution_authorized": False,
        "random_seed": args.seed,
        "blocks": args.blocks,
        "total_trials": len(schedule),
        "detector_evaluations": len(schedule) * 5,
        "scenario_counts": dict(counts),
        "quantity_distribution": dict(Counter(
            r["quantity"] for r in schedule
        )),
        "monetary_delta_distribution": dict(Counter(
            r["monetary_delta"] for r in schedule
        )),
        "quantity_delta_distribution": dict(Counter(
            r["quantity_delta"] for r in schedule
        )),
        "unique_workload_profiles": len({
            (
                r["quantity"],
                r["unit_price"],
                r["monetary_delta"],
                r["quantity_delta"]
            )
            for r in schedule
        }),
        "schedule_sha256": manifest["schedule_sha256"],
        "first_block": schedule[:9],
        "output": str(output)
    }, indent=2))

    print("\nDRAFT FORMAL SCHEDULE: PASS")


if __name__ == "__main__":
    main()
