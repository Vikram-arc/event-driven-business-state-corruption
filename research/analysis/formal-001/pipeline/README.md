# Formal-001 analysis pipeline (v1.0)

This is an independent, read-only analysis package for the frozen formal-001
campaign. It does not import, run, or modify the experiment application or any
frozen research source. It is pinned to the protocol and schedule hashes
recorded before formal execution.

## Installation and tests (safe while campaign is running)

From the research repository root:

    unzip -n ~/Downloads/formal-analysis-v1.zip -d .
    .venv-analysis/bin/python -m unittest discover -s analysis/formal-001/tests -p 'test_*.py' -v

All tests use temporary synthetic data. No data from the real campaign are used.
The environment running the tests must have NumPy and Matplotlib (figures).

## Run only after every formal block has finished

    .venv-analysis/bin/python analysis/formal-001/pipeline/run_analysis.py --root "$PWD" --reconcile-only

Review the report. Only if reconciliation is successful:

    .venv-analysis/bin/python analysis/formal-001/pipeline/run_analysis.py --root "$PWD" --analyze

Optional: --no-figures skips plot generation (useful when plotting libraries
are unavailable). The analysis command repeats all integrity checks.

The runner refuses an active campaign lock, a missing/incomplete block,
unexpected or duplicate run, inconsistent provenance, amended protocol file,
or hash/seal mismatch. Interrupted or invalid attempts requiring manual
reconciliation are not silently replaced; stop and examine the retained
records before any additional analysis. The current implementation expects a
completed block summary for each of the 60 blocks, a single correlated run
per scheduled trial, and the frozen directory layout. Other recovery formats
must receive a documented, reviewable reconciliation before proceeding.

The outputs go to a new timestamped directory under
analysis/formal-001/reports/. Existing files are not overwritten.
A complete analysis has analysis-provenance.json written last.

## Outputs

- reconciliation.json: verified protocol, schedule, campaign, run and evidence
  counts, validity disposition counts, excluded/unresolved counts.
- tables/trials.csv: one row per scheduled transaction; pilot, readiness and
  warmups are excluded; invalid/unresolved attempts are retained.
- tables/detector_evaluations.csv: five rows per trial, effective and reported
  outcomes, evidence eligibility, byte measurements.
- tables/analysis_population.csv, activation_oracle_counts.csv:
  assignments, activation and actual oracle truth accounted for separately.
- tables/overall_performance.csv, scenario_performance.csv:
  confusion counts, conservative coverage, conclusive recall, FPR,
  false-alert proportions, specificity, precision, accuracy, evidence
  completeness, unresolved rates and denominator counts. Rates are fractions
  (not percentages); missing/undefined ratios are blank in CSV, null in JSON.
- tables/silent_corruption.csv: eligible D1 NO_ALERT on oracle-corrupted
  executions; absent/inconclusive operational evidence is not counted as silent.
- tables/paired_comparisons.csv: D4-D1 and D5-D4 coverage differences in
  percentage points, paired 10,000-replicate block-bootstrap percentile
  intervals and degeneracy flags. Resampling uses the 60 scheduled blocks,
  including blocks with no resolved corrupted transactions; undefined
  replicates are reported separately.
- tables/delayed_control.csv and results.json delayed_control: CTRL-02
  observation-policy deferral and confirmation; no early detector-performance
  inference.
- tables/offline_time_costs.csv, serialized_evidence_costs.csv, and
  evaluation_cost_observations.csv: median, quartiles, IQR, p95, and missing
  counts for valid executions. Separate D1 counter and combination phases;
  trace processing during collection is not included. Evidence size measures
  available serialized data, not network volume. Full Kafka collection bytes
  and serialized target-event bytes are separate metrics.
- figures/: editable-source PDF vector plots and PNG previews.
- results.json: machine-readable results with qualifications.
- analysis-provenance.json: analysis source and output SHA-256 checksums.

## Statistical policy

Conservative coverage uses all oracle-confirmed corrupted, execution-valid
transactions, including unresolved detector verdicts. Oracle-unresolved
transactions are reported separately. No filtering by expected fault response
or detector correctness; an unresolved activation does not by itself exclude
a valid execution. The effective eligibility logic is applied conservatively:
a partial positive can alert, while an incomplete negative cannot establish
absence of corruption.

The primary comparisons are descriptive by default. Block bootstrap intervals
are conditional on sufficiently independent blocks and may be degenerate. No
unqualified inferential significance claims should be made. Sign-flip tests
are available only via --exchangeability-justification FILE, which must contain
a defensible justification agreed before examining formal results; there is
no automatic assumption that detector labels are exchangeable. The chosen
implementation uses two-sided tests, exact sign enumeration with up to 16
nonzero blocks, otherwise 100,000 Monte Carlo sign flips with +1 correction.
Holm adjusts the two p-values only if both are defined. No automatic p-value
interpretation is performed.

This analysis implementation is separate from the frozen experiment protocol.
Synthetic tests validate code and schemas, not external validity or scientific
hypotheses. The study's real results need final campaign-level reconciliation,
review of missing data, scope limitations, and assumption assessment before
manuscript claims. The original evidence is never edited.
