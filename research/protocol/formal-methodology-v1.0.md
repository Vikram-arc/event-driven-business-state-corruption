# Formal Experimental Methodology

## Research title

Detecting Silent Business-State Corruption in
Event-Driven E-Commerce Microservices:
An Empirical Study

## Target publication

IEEE Access

## Research questions

RQ1: Under what failure conditions does business-state
corruption remain undetected by conventional operational
monitoring?

RQ2: How effectively do state-based, event-based,
combined, and intent-aware verification detect
business-state corruption?

RQ3: What are the limitations and evidence-processing
costs associated with these verification approaches?

## Experimental design

- Controlled experimental study.
- Randomized complete-block design.
- 60 blocks.
- Nine scenarios per block.
- 540 scheduled target transactions.
- Five detector evaluations per target transaction.
- 2,700 paired detector evaluations.
- Random seed: 20261217.
- Matched workload parameters within each block.
- Variable workload parameters across blocks.
- Sequential transaction execution.
- Pilot and readiness experiments excluded from
  formal statistical analysis.

## Experimental scenarios

PAY-00: Correct payment workflow.
PAY-01: Incorrect persisted order total.
PAY-02: Propagated incorrect unit price.
PAY-03: Incorrect recorded payment amount.
INV-01: Incorrect inventory reservation quantity.
INV-02: Propagated incorrect order quantity.
CMP-01: Missing inventory compensation.
CTRL-01: Legitimate shipment-failure cancellation.
CTRL-02: Legitimate asynchronous processing delay.

## Detector configurations

D1: Conventional operational monitoring.
D2: Persisted business-state verification.
D3: Business-event verification.
D4: Combined state and event verification.
D5: Intent-aware state and event verification.

All detectors evaluate evidence associated with the
same target transaction.

Detector implementations must not consume fault
activation markers, scenario labels, or oracle verdicts
as detection inputs.

## Workload parameters

Product: P100.
Quantity: 2 through 5.
Unit price: USD 10.00 through 200.00.
Monetary fault delta: USD 1, 5, 10, or 25.
Quantity fault delta: 1 or 2 units.

Parameters are generated before formal execution
and preserved in the frozen schedule.

## Observation policy

Early observation: 15 seconds.
Final observation deadline: 60 seconds.

The delayed-processing control evaluates whether
the observation policy appropriately defers premature
semantic judgments.

Early observation does not constitute a complete
early detector-performance evaluation.

## Ground truth

Ground truth is determined using the independently
implemented business oracle.

Oracle inputs include original transaction intent,
expected workflow contract, persisted state,
business events, and inventory evidence when
stock isolation is verified.

Oracle verdicts:

- CORRECT
- CORRUPTED
- INCONCLUSIVE

Fault configuration or activation alone does not
establish actual business-state corruption.

The oracle and intent-aware detector share some
evidence and business assumptions. This limitation
must be disclosed in the manuscript.

## Detector outcomes

- ALERT
- NO_ALERT
- INCONCLUSIVE

Silent corruption relative to D1 is defined as
oracle-confirmed corruption with an eligible
D1 NO_ALERT verdict.

Missing operational evidence must not be interpreted
as evidence of normal operation.

## Execution validity

Execution validity is determined independently
of detector correctness.

All attempted experiments must be retained.

Unexpected detector verdicts, oracle verdicts,
or unresolved fault activation must not trigger
selective transaction retries.

Invalid executions and unresolved outcomes must
be reported separately.

## Infrastructure policy

- Initial P100 inventory target: 4000 units.
- Inventory modification documented before execution.
- No planned inventory changes during the campaign.
- Minimum available disk space: 20 GiB.
- Approximate aggregate container memory threshold: 80%.
- Application revision and configuration verification.
- Infrastructure preflight before every block.
- Evidence checksum verification after every trial.
- Maintenance restricted to transaction boundaries.
- All infrastructure maintenance documented.

## Interruption policy

Previously completed and verified transactions
must not be repeated.

Unattempted transactions may be executed following
successful recovery validation.

Unresolved submissions, failed restoration,
or evidence-integrity failures require manual review.

No automatic replacement of invalid attempts.

## Reproducibility

Preserve the application revision, research source
checksums, workload schedule, runtime configuration,
transaction intent, raw evidence, detector results,
oracle results, and execution validity records.

Retain SHA-256 evidence manifests.

Formal analysis eligibility is assigned only after
campaign-level reconciliation.

## Scope limitations

- Single controlled e-commerce testbed.
- Artificially injected fault mechanisms.
- One product and bounded workload parameters.
- Simulated payment authorization.
- No independent external financial settlement ledger.
- Shared assumptions between oracle and detectors.
- Offline evaluation costs rather than production
  runtime overhead.
- No claim of universal detection effectiveness.

