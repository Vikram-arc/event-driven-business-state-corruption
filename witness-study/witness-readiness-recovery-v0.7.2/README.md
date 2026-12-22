# Readiness recovery v0.7.2

This revision canonicalizes the recovery directory before validation to handle macOS /var and /private/var aliases. It retains the original identity checks and adds equivalent-path and wrong-directory regression tests.

This is a narrow recovery adapter for the observed v0.7 PAY-02 interruption
on 2026-12-21. The target was accepted, the 60-second observation and witness
snapshot exist, but Docker inspect failed before final runtime validation.
This is NOT a completed readiness observation; no late measurement is passed
off as contemporaneous evidence. The first two cases passed and are sealed.

The original v0.7 plan, source kit, existing Docker projects, and three original
case directories remain untouched. Create a new sibling campaign; only the
sealed nonprivate records of the two completed cases are copied byte for byte.
Their private databases and .env files stay in the original directories.
Do not start or collect from the copied cases. The interrupted attempt is
recorded and its nonprivate file digests verified on each recovery invocation.
The replacement uses the unchanged workload and image IDs in a new fresh
project order-saga-witness-dlt-r03-a02; the effective project is recorded in
its case manifest with the original project and recovery record digest.
The original readiness plan remains byte-identical. No gate is removed.
The static adapter is derived from the pinned v0.7 run function with only
the project selection and recovery provenance changes. Subsequent cases run
the original v0.7 code. No automatic retries. If any new case fails, stop.
Prior original Docker project must remain stopped with its 11 containers.
No restart, deletion, rebuild or transaction submission in prepare.

## Usage
```sh
RECOVERY="$HOME/Research/witness-study/witness-readiness-recovery-v0.7.2"
KIT="$HOME/Research/witness-study/witness-dlt-requalification-v0.7"
OLD_CAMPAIGN="$HOME/Research/witness-study/runs/readiness-dlt-nine-001"
RECOVERED="$HOME/Research/witness-study/runs/readiness-dlt-nine-002"

(cd "$RECOVERY" && shasum -a 256 -c SHA256SUMS && python3 -B -m unittest discover -s tests -v)
python3 -B "$RECOVERY/recovery.py" --original-kit "$KIT" prepare --source "$OLD_CAMPAIGN" --output "$RECOVERED" --authorize-recovery
python3 -B "$RECOVERY/recovery.py" --original-kit "$KIT" run --output "$RECOVERED" --scenario PAY-02 --authorize-readiness
```
Review the replacement summary before the remaining cases. For each,
run the same command with the next scenario (INV-02, PAY-00, PAY-01, PAY-03,
INV-01, CTRL-02). After all nine have passed:
```sh
python3 -B "$RECOVERY/recovery.py" --original-kit "$KIT" audit --output "$RECOVERED"
```
Use RECOVERED as the campaign for offline replay and boundary qualification
only after successful audit. Preserve recovery-record.json,
recovery-record.sha256, recovery-audit.json, both campaign directories and
all Docker data. The two carried forward cases are not new trials.
This adapter was tested using synthetic fixtures only, not the Mac's Docker
runtime. The original formal-001 experiment remains unchanged. Readiness is
not a formal research result; reference labels are still unassigned.
