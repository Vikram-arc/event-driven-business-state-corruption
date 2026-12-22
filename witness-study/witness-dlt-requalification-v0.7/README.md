# Corrected witness requalification v0.7

## Scope
The first v0.6 AUTHORIZE-PRE qualification failed: an intentionally unavailable
external authorization endpoint was denied but Kafka DLT publication repeatedly
failed because the Avro producer factory lacked schema.registry.url. Retain that
attempt, logs, images, containers and original plans. This is not a replacement
formal trial. The Java regression test passed locally on the Mac after the
correction. A successful unit test does **not** establish live DLT recovery.

The source gate requires the exact original v0.2 integration package, the nine
original integration source postimages, the two corrected DLT source/test
postimages, the original Git baseline revision, and the new linked branch
research/witness-validation-dlt-fix. The DLT patch is included for provenance
only: do NOT apply it again if you already made the two Java changes. Do not
commit or reset the new worktree while this kit expects its reviewed dirty tree.

All new Docker projects and service image tags use order-saga-witness-dlt.
Application image tags include :v0.7. The original projects and volumes are
never removed or rebuilt. The same loopback ports and resource thresholds are
retained. Only one witness project may run. The existing DLT/drain and all
other boundary checks remain mandatory. The readiness port wait happens before
creating a case directory, not as an automatic transaction retry.

## Stage A — corrected deployment, no submissions
```zsh
KIT="$HOME/Research/witness-study/witness-dlt-requalification-v0.7"
APP="$HOME/Research/order-saga-witness-dlt"
INTEGRATION="$HOME/Research/witness-study/witness-integration-v0.2"
RUN="$HOME/Research/witness-study/runs/readiness-dlt-smoke-001"
RESEARCH="$HOME/Research/Ecommerce-Correctness-Research"

(cd "$KIT" && shasum -a 256 -c SHA256SUMS && python3 -B -m unittest discover -s tests -v)
python3 -B "$KIT/deploy.py" prepare --app "$APP" --integration "$INTEGRATION" --run "$RUN"
```

If preparation fails, stop. Never modify a manifest to force a match. If it
passes, confirm that the original and all prior witness projects are stopped:
```zsh
docker ps --format '{{.Names}}'
```
Only after confirming previous projects are idle and preserved:
```zsh
python3 -B "$KIT/deploy.py" deploy --run "$RUN" --authorize-deploy
python3 -B "$KIT/deploy.py" check --run "$RUN"
```
Share the preflight result. There are no order submissions yet. New images
are built from the corrected candidate and JAR hashes are verified in all five
application containers. Existing v0.7 image tags block a new build.

## Stage B — after deployment preflight review, one smoke
```zsh
python3 -B "$KIT/deploy.py" smoke --run "$RUN" --authorize-smoke
```
Retain and review the new smoke result before preparing the nine cases.

## Stage C — after successful new smoke, requalify all nine scenarios
```zsh
CAMPAIGN="$HOME/Research/witness-study/runs/readiness-dlt-nine-001"
python3 -B "$KIT/readiness.py" prepare --research-root "$RESEARCH" --app "$APP" --integration "$INTEGRATION" --smoke-run "$RUN" --campaign "$CAMPAIGN"
docker compose -p order-saga-witness-dlt --env-file "$RUN/private.env" -f "$RUN/compose.json" stop
python3 -B "$KIT/readiness.py" run --campaign "$CAMPAIGN" --scenario CTRL-01 --authorize-readiness
```
Review CTRL-01 before executing the remaining fixed order:
CMP-01, PAY-02, INV-02, PAY-00, PAY-01, PAY-03, INV-01, CTRL-02.
No automatic retries. Each project uses the corrected smoke image IDs and
fresh data. Use the already corrected v0.5.1 offline replay against the new
campaign and a new output directory, not the old replay. Confirm exact tool
version and path with the reviewer if uncertain.

## Stage D — after nine new readiness passes and complete new replay
```zsh
REPLAY_OUTPUT="$HOME/Research/witness-study/runs/readiness-dlt-replay-001"
BOUNDARY="$HOME/Research/witness-study/runs/boundary-dlt-001"
python3 -B "$KIT/boundary.py" --readiness-kit "$KIT" prepare --campaign "$CAMPAIGN" --replay "$REPLAY_OUTPUT" --output "$BOUNDARY"
python3 -B "$KIT/boundary.py" --readiness-kit "$KIT" run --output "$BOUNDARY" --case AUTHORIZE-PRE --authorize-boundary
```
The new boundary project names differ from all old ones. Do not run remaining
cases before reviewing the new first case, including DLT destination progress,
consumer groups drained, no unauthorized effects and stable operation IDs.
Do not reuse old plans, delete volumes, or continue after failure.

## Evidence scope
All outputs are nonformal. No change to formal-001, original source checkout,
original witness backend, original nine readiness cases, original detector
code, or failed boundary data. Keep credentials and raw databases private.
This kit includes the corrected configuration provenance, revised deployment,
readiness and boundary scripts and synthetic tests. The live Docker behavior
and full corrected-image qualification have not been executed in the authoring
workspace. The external authority remains simulated.
