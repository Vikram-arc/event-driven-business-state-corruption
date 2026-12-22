# Payment Correctness Pilot — Version 1

## Objective
Evaluate how shared data lineage affects detection
of recorded monetary correctness violations.

## Testbed
Order Saga — Java Spring Boot, Kafka, PostgreSQL.

## Original source revision
9016bae6fdbfcbbd16a2c1e2f580e5d2f73c2d1b

## Scenarios
PAY-00: Unmodified transaction.
PAY-01: Incorrect calculated order total.
PAY-02: Incorrect upstream item-price transformation.

## Workload
Product: P100
Quantity: 2
Requested unit price: 50.00
Expected total: 100.00

## Fault magnitude
PAY-01: Add 10.00 to calculated total.
PAY-02: Add 5.00 to each unit price before calculation.

## Evidence sources
Original request
Order items
Order database
Payment database
OrderCreated event
PaymentAuthorized event
Operational metrics
Distributed traces

## Ground truth
Independently calculate expected monetary values
from the original workload specification.

Fault activation alone does not establish corruption.

## Completion
Observe terminal order status and required
downstream evidence within a 60-second pilot window.

Missing or incomplete evidence is inconclusive,
not automatically a correctness violation.

## Evaluation
Record detector verdicts and detection latency.
Separate pilot observations from confirmatory results.

## Limitations
Simulated payment provider.
No actual monetary settlement or refund verification.
Artificially introduced faults.
Single application testbed.
Scientific novelty remains under investigation.
