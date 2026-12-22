# Independent witness boundary qualification v0.6

This is **qualification**, not formal experimentation. It retains all prior readiness and 540 formal trial evidence. It intentionally returns a persistent HTTP 503 for one selected witness operation per fresh Compose project. The original witness HTTP server, separate SQLite ledger, Java service JARs, and application Docker images are unchanged; only the test endpoint is wrapped. All research corruption switches remain disabled. No experiment detector is evaluated here.

Six fixed cases:
- AUTHORIZE-PRE: no payment authorization in witness or application; no downstream effects.
- RESERVE-PRE: authorization applied, reservation refused technically; no stock change nor downstream effects.
- SHIP-PRE: authorization and reservation applied; no shipment or fake domain rejection.
- REFUND-PRE: carrier reports failure, release succeeds, technical refund failure leaves payment authorized.
- RELEASE-PRE: carrier reports failure, refund succeeds, technical release failure leaves inventory reserved.
- AUTHORIZE-POST: authorization commits in witness before persistent 503 responses; Java application must not publish authorization or start downstream effects. All repeats must refer to the same durable receipt, not charge again.

Each case submits exactly one order of 2 P100 at $50.00 and collects at/after the recorded 60-second deadline. The two compensation cases use intentional carrier failure. Every case uses fresh fixture ledger, database and Kafka cluster with the original witness-ready application images. The replacement endpoint injects an application-protocol HTTP 503; AUTHORIZE-POST simulates an unsuccessful acknowledgment after a committed external effect. It does not simulate a real financial network or prove every transport failure mode. No auto-resubmission or volume removal. Existing readiness projects are kept stopped.

## Usage

```sh
BOUNDARY_KIT="$HOME/Research/witness-study/witness-boundary-v0.6"
READINESS_KIT="$HOME/Research/witness-study/witness-readiness-v0.4"
CAMPAIGN="$HOME/Research/witness-study/runs/readiness-nine-001"
REPLAY_OUTPUT="$HOME/Research/witness-study/runs/readiness-replay-001"
BOUNDARY="$HOME/Research/witness-study/runs/boundary-001"

(cd "$BOUNDARY_KIT" && shasum -a 256 -c SHA256SUMS && python3 -B -m unittest discover -s tests -v)

python3 -B "$BOUNDARY_KIT/boundary.py" --readiness-kit "$READINESS_KIT" prepare \
    --campaign "$CAMPAIGN" --replay "$REPLAY_OUTPUT" --output "$BOUNDARY"

python3 -B "$BOUNDARY_KIT/boundary.py" --readiness-kit "$READINESS_KIT" run \
    --output "$BOUNDARY" --case AUTHORIZE-PRE --authorize-boundary
```

Review only the first summary before running remaining cases. Each case preflights available ports before creating a new case directory. Unexpected readiness/deployment/collection errors pause and preserve files. No automatic replacement. If an error occurs before case completion, the case project may still be running; do not automatically retry or remove it.

## Evidence checks

Verify original v0.4 plan, replay binding, source/image identities, pristine ledgers, read-only wrapper mount and hash, actual endpoint command and health. Record each validated faulted command and any committed receipt in the boundary gate log; verify observed HTTP 503 responses, durable receipt counts and expected effects, stable witness across deadline and shutdown, state and outbox snapshots after shutdown, event record integrity, DLT progress, consumer lag and stock reconciliation. Do not treat technical failures as ordinary domain rejection. Case outputs remain nonformal, no reference verdict is assigned. Keep secret files and SQLite databases private. Do not share unreviewed logs.

The tool was checked through eight synthetic unit tests plus actual witness HTTP/SQLite integration checks for persistent precommit and postcommit failures. It has not been run against the user's Docker deployment. Its expected state and event assertions are qualification checks rather than ground truth for the formal experiment. A successful set of cases provides bounded empirical evidence for the specified paths, not universal proof of impossibility of bypass, all failure modes or independent actual settlements. Any failed check must be reviewed before finalizing the reference gate.
