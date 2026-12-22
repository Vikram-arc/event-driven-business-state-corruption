# witness-001 supplemental campaign kit v0.8

Read PROTOCOL.md before preparing. The kit is prospective and must pass the Mac preparation gate. It does not change any original source tree, Docker image, readiness or boundary attempt. All Docker resources created during formal trials use fresh order-saga-witness-dlt-fNNN names. Do not prune, delete, overwrite or commit/reset the reviewed dirty worktree. Keep private.env and authority SQLite files private. Test-only witness copies in tests/fixture_witness are not used by formal execution.

## First stage only — verify and prepare
```sh
FORMAL="$HOME/Research/witness-study/witness-formal-v0.8"
KIT="$HOME/Research/witness-study/witness-dlt-requalification-v0.7"
RECOVERY="$HOME/Research/witness-study/witness-readiness-recovery-v0.7.2"
REPLAY="$HOME/Research/witness-study/witness-replay-v0.5"
RECOVERED="$HOME/Research/witness-study/runs/readiness-dlt-nine-002"
REPLAY_OUTPUT="$HOME/Research/witness-study/runs/readiness-dlt-replay-001"
BOUNDARY="$HOME/Research/witness-study/runs/boundary-dlt-001"
FORMAL_RUN="$HOME/Research/witness-study/runs/witness-001"

(cd "$FORMAL" && shasum -a 256 -c SHA256SUMS && python3 -B -m unittest discover -s tests -v) && \
python3 -B "$FORMAL/campaign.py" prepare \
    --qualified-kit "$KIT" --recovery-kit "$RECOVERY" --replay-kit "$REPLAY" \
    --recovered "$RECOVERED" --replay "$REPLAY_OUTPUT" --boundary "$BOUNDARY" \
    --output "$FORMAL_RUN"
```

Preparation checks known qualification hashes, recovered readiness/preserved interruption, all 81 original frozen files, exact image IDs, 317 boundary evidence files, and repeats 45 detector-only readiness verdicts through the new offline worker. It checks resources and all future Compose project names without creating containers. It writes a draft protocol and exact schedule to a new directory named witness-001. No trial submitted, no reference labels assigned. Review first block, schedule and preparation summary with the researcher before freeze. A failed preparation must not be silently retried into an existing directory.

## After independent review / explicit approval only
Freeze the reviewed draft SHA-256 with campaign.py freeze --output "$FORMAL_RUN" --reviewed-sha256 DIGEST --authorize-freeze. The kit hash binds the analysis, runner, tests and protocol. No orders submitted during freeze. After freeze and review, run only trial 1 with campaign.py run --output "$FORMAL_RUN" --trial 1 --authorize-trial. Review acquisition summary, source binding and closure before any further run. Subsequent trials are sequential with explicit per-trial authorization. Do not start the entire campaign before reviewing trial 1. No performance/reference evaluation between formal trials. Missing detector evidence or unexpected fault effects are not grounds for replacement.

If any case pauses or exits nonzero, preserve all files and stopped/running Docker state; do not run again or advance until manual review. For an incomplete sealed technical attempt only, after verifying submission/outcome uncertainty and preserving and stopping the exact project, a separately reviewed record-invalid command can record a reason and move forward with the next scheduled slot, never replace the invalid slot. Do not use this for a completed acquisition or for a detector disagreement. The engine will require a verified disposition before continuing. Review any stopped state before running record-invalid; no automatic stop/retry/cleanup by this command.

After all 90 slots have a verified acquisition or explicit technical disposition, run analyze.py --campaign "$FORMAL_RUN" --output NEW_SEPARATE_DIRECTORY. It validates sealed case artifacts and target identity, evaluates two whitelisted inputs in separate interpreter processes using frozen original detector sources and qualified witness backend, and reports reference/detector results without pooling original formal-001. This is separation by inputs/source/process, not an adversarial OS sandbox. The two processes share the same trusted host. The original oracle diagnostic is not reference truth.

## Verification limitations
Synthetic local tests cover schedule, parameterization, integrity, runtime continuity, manual invalid disposition, conservative metrics, missing effects, corruption, compensation, incomplete witness window, foreign receipts, and input separation. Live Docker behavior and the full new end-to-end acquisition/analysis have not run in the authoring workspace. The Mac preparation gate replays detector inputs from the nonformal readiness evidence and confirms all original readiness detector decisions; it does not compute reference labels for readiness. Stop on any discrepancy rather than weakening gates.
