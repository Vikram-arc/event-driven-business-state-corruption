# Independent witness readiness v0.4

**Readiness only — not formal analysis.** The existing v0.3 PAY-00 smoke must have passed. This package exercises all nine scenario mechanisms and controls using isolated, fresh Compose projects, fresh SQLite authority ledgers, fresh Kafka clusters, and fresh application databases. It reuses the 11 image identities from the completed smoke without rebuilding or pulling. The original research tree, frozen protocol, application worktree source, and original Compose project are not modified. No service is stopped automatically except the new case project after its own evidence capture.

## Prerequisites and execution

Use the exact linked application worktree patched by v0.2, the verified v0.2 integration package, and the completed v0.3 smoke run. The original formal application project must remain stopped. Do not commit/reset/repatch the witness worktree yet. Have Docker running and at least 20 GiB free. Verify each command succeeds before proceeding.

```zsh
KIT="$HOME/Research/witness-study/witness-readiness-v0.4"
INTEGRATION="$HOME/Research/witness-study/witness-integration-v0.2"
APP="$HOME/Research/order-saga-witness"
RESEARCH="$HOME/Research/Ecommerce-Correctness-Research"
SMOKE="$HOME/Research/witness-study/runs/readiness-001"
CAMPAIGN="$HOME/Research/witness-study/runs/readiness-nine-001"

(cd "$KIT" && shasum -a 256 -c SHA256SUMS && python3 -B -m unittest discover -s tests -v)

python3 -B "$KIT/readiness.py" prepare \
  --research-root "$RESEARCH" --app "$APP" \
  --integration "$INTEGRATION" --smoke-run "$SMOKE" \
  --campaign "$CAMPAIGN"
```

The preparation step verifies smoke evidence, frozen collectors/detector/oracle files, the patched source, image IDs and local dependencies. It creates a write-once readiness plan; it submits no orders. Only **after** this succeeds and the smoke project is confirmed to be idle, stop the completed smoke project (do not remove containers or volumes):

```zsh
docker compose --project-name order-saga-witness \
  --env-file "$SMOKE/private.env" \
  -f "$SMOKE/compose.json" stop
```

Run only the first case and review its summary:

```zsh
python3 -B "$KIT/readiness.py" run \
  --campaign "$CAMPAIGN" --scenario CTRL-01 --authorize-readiness
```

Wait for the command to finish. Each case creates one warm-up and one target order and observes each for 60 seconds after the accepted response. It verifies environment and witness identity, records intent and response before/after submission, saves copied endpoint-adapted operational/trace/state/Kafka collectors and results, checks Kafka integrity, checks outbox/consumer progress and fault activation, checks the witness ledger against the expected readiness pattern, stops only its new case project at the end, and seals captured records. Expect a few minutes per case plus container startup. No repeat on failure. If a case fails, preserve all files and containers, return the first error and case directory to the review workflow; do not rerun with a different ID. Do not run the remainder automatically until first case reviewed.

## Fixed readiness sequence

| Position | Scenario | Predicted external simulator effects for target |
|---:|---|---|
| 1 | CTRL-01 | $100 authorization, reserve 2, carrier failure, $100 refund, release 2 |
| 2 | CMP-01 | Same as CTRL-01 but no release |
| 3 | PAY-02 | $120 authorization, reserve 2, book shipment |
| 4 | INV-02 | $150 authorization, reserve 3, book shipment |
| 5 | PAY-00 | $100 authorization, reserve 2, book shipment |
| 6 | PAY-01 | $110 authorization, reserve 2, book shipment |
| 7 | PAY-03 | $110 authorization, reserve 2, book shipment |
| 8 | INV-01 | $100 authorization, reserve 3, book shipment |
| 9 | CTRL-02 | $100 authorization, reserve 2, delayed but booked shipment |

All planned targets request 2 P100 at $50.00. For applicable faults, monetary delta is $10.00, quantity delta is 1. Warm-up requests 1 P100 at $10; its distinct customer and quantity do not activate the target mutations. CTRL-02 has 25-second artificial shipping delay. CTRL-01 and CMP-01 configure the witness carrier to fail for both warm-up and target. Each case has its own private settings and remains retained after stop.

## Evidence and limitations

Expected readiness effects derive from the assigned scenario, so they are not ground-truth labels or detector efficacy evidence. The summary explicitly records `reference_verdict: NOT_ASSIGNED` and `formal_analysis_eligible: false`. Contract observations are saved independently of D1–D5; the original detector code is not modified or evaluated here. Witness completion and integrity gates, live failure paths, bypass/isolation verification, and preregistration still need review before a separate supplemental campaign. This is an external **simulated** payment/warehouse/carrier authority, not actual commercial settlement. No independent human validation is implied. The kit has synthetic tests plus source-adapter compile checks; it has not been executed against Docker in the delivery environment.

The original smoke data remain unchanged. Checksums cover exported records, not the private SQLite database or private credential file. Retain those privately. Do not share credentials, raw container configuration, or unreviewed logs. No automatic retries, cleanup, volume deletion, or original campaign alteration.
