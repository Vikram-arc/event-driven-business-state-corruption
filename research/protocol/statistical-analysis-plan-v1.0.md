# Statistical Analysis Plan

## Analysis population

The formal campaign contains 540 scheduled target
transactions across 60 randomized complete blocks.

All attempts will be reconciled and reported.

Pilot, readiness, and warmup transactions are
excluded from formal detector-performance estimates.

The target transaction is the paired evaluation unit.
The randomized block is the clustering unit.

## Hypotheses

H1:
Combined state and event verification provides
greater corruption-detection coverage than
conventional operational monitoring.

Primary comparison: D4 versus D1.

H2:
Propagated corruption can remain internally
consistent and evade verification based solely
on persisted state and business events.

Evaluation: scenario-specific detection coverage
for PAY-02 and INV-02.

H3:
Intent-aware verification provides incremental
corruption-detection coverage over combined
state and event verification.

Primary comparison: D5 versus D4.

H4:
The observation policy defers semantic judgments
during legitimate asynchronous processing.

Evaluation: CTRL-02 early and final observations.

H5:
Detector configurations differ in evidence
requirements and offline evaluation costs.

Evaluation: serialized evidence size and offline
wall-clock and CPU evaluation time.

## Primary outcomes

Corruption-detection coverage.
Paired absolute difference in detection coverage.

For oracle-confirmed corrupted transactions:

TP = ALERT
FN = NO_ALERT
Uc = INCONCLUSIVE or unavailable detector verdict

Conclusive recall = TP / (TP + FN)

Conservative detection coverage =
TP / (TP + FN + Uc)

The conservative measure is the primary
detection-coverage outcome.

## Secondary outcomes

For oracle-confirmed correct transactions:

FP = ALERT
TN = NO_ALERT
Un = INCONCLUSIVE or unavailable detector verdict

Conclusive false-positive rate =
FP / (FP + TN)

Observed false-alert proportion =
FP / (FP + TN + Un)

Conservative false-alert upper proportion =
(FP + Un) / (FP + TN + Un)

Report unresolved outcomes separately.

Report specificity, precision, and accuracy
for conclusive evaluations with denominators.

Report detector evidence completeness and
inconclusive rates independently.

Undefined metrics must be reported as undefined,
not replaced with zero.

## Primary comparisons

1. D4 versus D1.
2. D5 versus D4.

Comparisons are paired using the same transactions.

Report absolute differences in percentage points.

## Statistical uncertainty

Use block-level bootstrap resampling to preserve
within-block detector pairing and workload dependence.

Use 10000 bootstrap replicates.

Bootstrap random seed: 20261218.

Report two-sided 95 percent percentile confidence
intervals for paired coverage differences.

Report degenerate bootstrap intervals explicitly.

The block bootstrap assumes sufficiently independent
blocks. Sequential execution and shared infrastructure
may violate this assumption.

## Hypothesis testing

Use a paired block-level permutation or sign-flip
test for primary coverage differences, subject to
the relevant exchangeability assumptions.

Use exact enumeration when feasible, otherwise
100000 Monte Carlo permutations.

Permutation random seed: 20261219.

Apply Holm correction across the two primary
hypothesis tests.

Significance threshold: adjusted p < 0.05.

If test assumptions are not defensible, report
descriptive effect sizes and uncertainty without
unsupported significance claims.

Other detector comparisons are secondary
or exploratory.

## Sample-size rationale

Sixty blocks provide 60 scheduled observations
per scenario across diverse workload profiles.

For 60 independent Bernoulli observations with
zero failures, the exact one-sided 95 percent
upper failure-probability bound is approximately
4.87 percent.

This is a conditional precision rationale,
not a guaranteed confidence bound for dependent
experimental observations.

The study is a fixed-budget controlled evaluation,
not a formally powered confirmatory trial.

No sample-size adjustment based on observed
formal detector performance is permitted.

## Missing and invalid observations

Retain all attempted transactions.

Exclude invalid executions from ground-truth-based
performance estimates and report exclusion reasons.

Report unresolved oracle outcomes separately.

Do not exclude otherwise valid transactions solely
because fault activation is unresolved.

Include unresolved detector outcomes in conservative
detection-coverage denominators.

Do not automatically replace invalid executions.

## Scenario-specific analysis

Report all nine scenarios individually.

Report assigned fault scenario, observed activation,
actual oracle outcome, and detector verdict separately.

Do not assume that every fault assignment
produces actual corruption.

## Cost analysis

Report median, interquartile range, and 95th
percentile for offline evaluation time.

Report serialized detector evidence size.

Distinguish full Kafka collection size from
target-transaction event size.

Do not interpret offline evaluation time as
production detection latency or runtime overhead.

## Reporting policy

Report results regardless of whether hypotheses
are supported.

Do not claim novelty, statistical significance,
or generalizability beyond the available evidence.

