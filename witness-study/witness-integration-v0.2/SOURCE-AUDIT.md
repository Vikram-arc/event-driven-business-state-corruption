# Source audit and integration decisions

Status: integration candidate v0.2, 2026-12-20. No new live application trial.

Input: revision 7898bd4e876ac85178de749de82da6489106a6dc; source review archive SHA-256 1ab9a5e1b79282b15f146fea0fb9b64f2516b81ce907f9e0e8b6c41737be6427. Archive had 95 members; archive CRC and checksum verified. The application source export is not the complete Maven/Docker build context. There are no reviewed compose definitions, properties, Avro schema resources or migration resources in this export. Original source files remain unmodified.

## Authority mapping

| Mechanism | Original effect path | v0.2 |
| --- | --- | --- |
| PAY-01 | OrderService transforms calculated total; OrderCreated carries total | unchanged; payment sends actual received total |
| PAY-02 | OrderService transforms unit price before total calculation | unchanged; payment sends coherently inflated total |
| PAY-03 | PaymentListener transforms amount before FakePsp.authorize | transformed amount sent to authoritative authorization |
| INV-01 | InventoryListener transforms quantities before reserve | transformed amount reaches external reservation |
| INV-02 | OrderService transforms original item quantity before downstream propagation | unchanged; actual payment and reserve requests carry mutated effects |
| CMP-01 | InventoryService.release checks faultInjector.shouldSkipRelease before deleting reservations | return remains before external release; authoritative warehouse keeps reserved units |
| PAY-00, CTRL-01, CTRL-02 | normal confirmation, carrier failure/compensation, intentional shipping delay | shipping delay preserved; carrier outcome is configured on external authority, not supplied by application |

These are **source-level expectations**, not measured validation outcomes. A live readiness run must establish actual activation, boundary reach and reference classifications per scenario. The witness does not ingest original intent, scenario, application event payloads, or detector decisions. The eventual independent reference compares externally recorded effects to separately captured request intent, not the old oracle. The existing D1–D5 implementation is not part of the patch.

## Integration choices and limitations

- With study mode enabled, payment asks the witness to authorize the actual amount before committing the local payment or emitting the authorization event. The bounded study does not include authorization declines at the original FakePsp threshold; random PSP failures must be disabled. Refund calls precede local refund status mutation. If the local authorized payment is absent, no witness refund occurs; that missing effect must be assessed independently.
- Inventory is restricted to one product line per order. The original row-lock read remains; the witness makes the reservation decision. A discrepancy between the local availability and witness result is a technical failure, not a success or decline. Local stock/row updates remain projections. The external warehouse must start with exactly the same available units as the fresh isolated inventory DB. Release uses the actual stored reserved quantity. The skip-release fault remains ahead of any release call.
- Shipping uses the external carrier's fixed policy for the ledger. A random or forced local failure rate is rejected in witness mode; configure the authority to FAIL for cancellation scenarios. Preserve the existing shipping delay for CTRL-02. Do not use the previous runner's shipping-failure override unchanged.
- Stable operation IDs use order UUID and effect kind, plus product for stock effects; they represent one logical operation per order/product within the study's bounded design. Repeated identical operations return the same receipt, conflicts fail. This cannot independently measure distinct duplicate *intents* that map to the same logical key. It is not a general multi-payment or multi-item saga.
- The Python readiness backend retains the existing SQLite authoritative ledger and reference evaluator. The v0.2 HTTP response adds strict receipt headers, derived from the committed JSON receipt. The Java client verifies command hash, body hash, ledger identity and receipt metadata, then uses the authoritative result. A wrong expected ledger is rejected before applying an operation. This is a local trusted endpoint protocol, not cryptographic attestation or protection against a malicious authority.
- Network or mismatched receipt failures throw, never switch to the legacy simulator. The existing Kafka transaction and retry mechanisms may redeliver. External and local transactions are not atomic; if an external commit happens before local rollback, evidence persists for reconciliation. Do not retry a target transaction or generate a different operation ID to hide an uncertain effect. No claim of exactly-once cross-system atomicity.
- The witness switch defaults off for the original test environment. A campaign readiness gate must independently verify enabled settings on all three participating services and reject any effect bypass; startup alone is insufficient. The services have no API for reading the witness history; do not mount its SQLite DB or reference output into application containers.
- This is still an independently stored **simulated** payment/warehouse/carrier authority, not a bank, real physical warehouse, or independent human reviewer. Shared business requirements and correlation remain unavoidable; the stronger claim is independent effect evidence and a separate reference implementation, not universally independent correctness.
- No historical source, frozen detector, campaign manifests, results or evidence files have been changed. The 540 formal-001 observations stay as originally published. The proposed 90 supplemental observations are not yet authorized.

## Verification performed in this workspace

- Uploaded archive checksum/CRC verification and review of the Java call paths.
- Backend's 32 readiness tests passed against the revised HTTP server.
- Actual Java 21 standalone client compiled using the JDK compiler module; cross-language HTTP tests passed with both carrier policies, receipt/ledger reconciliation, exact idempotent repeats, conflicting payload, wrong ledger, invalid token, insufficient stock, unknown product, rejected refund, malformed successful-HTTP response and unavailable endpoint.
- The Spring/Maven service test files are included but have not been executed here. Maven and full build resources are unavailable in this environment; run the commands in README on the complete worktree.
- No Docker deployment, live application transaction, frozen detector replay, reference-evidence sufficiency gate or supplemental campaign performed.

## Next gates

1. Verify and apply patch to a linked worktree at original revision. Run Java boundary tests and existing targeted injector tests; preserve logs.
2. Review sanitized Docker Compose structure, application property names, build contexts, volumes, network/port mapping, and migration initialization. Build a new separate Compose project with isolated image names, volumes and host ports; do not restart the original project's containers.
3. Exercise actual integration on fresh DBs and ledger with independently captured request/response binding. Demonstrate failure without bypass when witness unavailable; prove all external effects and isolated warmups. Resolve operational reconciliation and observation gates before executing nine readiness cases.
4. Freeze the new integration and detector checksums, independent reference acquisition policy, schedule, and analysis plan only after readiness is reviewed. Keep all readiness data out of the supplemental validation results.
