# Read-only witness readiness replay v0.5

This is a **development/readiness** analysis of the nine completed v0.4 cases. It does not start Docker, submit orders, modify existing evidence, alter the original 540-trial formal campaign, assign new ground-truth labels, or estimate detector performance.

Usage:

```sh
REPLAY="$HOME/Research/witness-study/witness-replay-v0.5"
CAMPAIGN="$HOME/Research/witness-study/runs/readiness-nine-001"
OUTPUT="$HOME/Research/witness-study/runs/readiness-replay-001"

(cd "$REPLAY" && shasum -a 256 -c SHA256SUMS && python3 -B -m unittest discover -s tests -v)

"$HOME/Research/Ecommerce-Correctness-Research/.venv/bin/python" -B \
    "$REPLAY/replay.py" --campaign "$CAMPAIGN" --output "$OUTPUT"
```

Output directory must not exist. On failure retain any partial output and review before another replay. Replay is offline and does not require Docker. Do not upload full unreviewed case logs or private environment files; the compact replay summary is sufficient for the next decision.

## Gates

- Verify the original protocol digest, every frozen implementation/document checksum (81), the v0.2 integration manifest bound by the v0.4 plan, and each v0.4 case seal.
- Use copies of verified frozen source and witness source in a clean temporary directory. Reconstruct D5 intent from the actual preserved request, verify accepted-response and request hashes, binding to order ID, target customer, quantity and integer-cent price, and recorded 60-second deadline.
- Re-run Kafka integrity verification and the original D1–D5 evaluation engine using only the evidence permitted by its original design. No witness receipts, fault labels, activation or expected detector outcomes supplied to the detector evaluator. The frozen evaluator also executes the original oracle; its verdict is saved **only as diagnostic** with stock isolation disabled because the original oracle's exact observation/stock-isolation contract is not available here. Do not use this oracle as reference truth.
- Audit witness snapshots separately, re-execute journal integrity and check stable configuration, warm-up prefix, target-order correlation and observed closure. The separate witness reference evaluator is invoked with boundary coverage explicitly **false**. It must return INCONCLUSIVE for that reason; no reference label is assigned. Passing positive-path readiness does not prove no bypass on errors. Shared business requirements also remain.
- Keep effective detector verdicts and eligibility as observed, including any unexpected or incomplete outcomes. No expected-verdict gates. No formal accuracy/coverage metrics are calculated.

## Checks and limitations

Eight synthetic unit tests passed. The witness gate was additionally exercised against the actual v0.2 backend and reference implementation with a synthetic ledger in the authoring environment. The full nine-case replay requires the retained local evidence and the complete frozen research source; it has not yet been run against the user's local records. It uses the local research virtual environment, not a new dependency stack. It is not a re-execution of the original v3 lifecycle or an independent ground-truth certification.

Next: review detector eligibility, complete live boundary failure/no-bypass tests, verify final reference observation gate, then freeze a separately identified supplemental campaign. A new analysis must not be merged into formal-001.
