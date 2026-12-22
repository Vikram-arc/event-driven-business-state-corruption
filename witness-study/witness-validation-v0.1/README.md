# Independent effect witness — readiness kit v0.1

**Not yet integrated with Java or Docker Compose.** The original 540 formal trials remain sealed and unchanged. This is the first implementation milestone: an independent simulated payment/warehouse/carrier endpoint, a separate bounded external-effect reference evaluator, and synthetic readiness tests. No new formal experiments or observed detector performance are claimed.

## 1. Verify the prototype

Unzip into a new directory outside the existing research source tree.

    cd witness-validation-v0.1
    shasum -a 256 -c SHA256SUMS
    python3 -B -m unittest discover -s tests -v

No third-party dependencies, live services, original evidence or application mutations required. The tests run local HTTP against an ephemeral loopback port for one test; other tests use temporary SQLite databases. Expected: 32 tests pass.

## 2. Export precise historical Java source for integration review

Run from the extracted kit. The exporter reads the exact historical commit by Git archive, not the working tree; it does not modify any repository, deploy services, or export databases, raw evidence, Git history, .env, or application resource configuration.

    python3 -B tools/export_application_review.py \
      --application-root "$HOME/Research/order-saga" \
      --output "$HOME/Downloads/witness-application-source-review.zip"

Inspect it locally for embedded credentials, third-party restrictions and any proprietary information before sharing it privately. The export contains only selected service/common-module Java sources and build descriptors at the historical revision; any source file could still have sensitive content. Do not make it public. Provide the verified summary and upload only the reviewed source ZIP to continue integration. Compose configuration and dependency wiring may be inspected separately later.

## 3. Prototype API (optional local smoke test; no live application)

The HTTP endpoint is not production infrastructure. Run in an isolated test environment only. By default it binds to loopback; never expose to the public Internet. Tokens are a demonstration access boundary, not production authentication. Create a new disposable database:

    mkdir -p local-witness
    python3 -B -m witness.server init --db local-witness/demo.db \
      --ledger-id demo --stock '{"P100":100}' --carrier SUCCEED
    export WITNESS_APP_TOKEN="$(python3 -c 'import secrets; print(secrets.token_hex(24))')"
    python3 -B -m witness.server serve --db local-witness/demo.db

Only POST /effects with Authorization: Bearer $WITNESS_APP_TOKEN executes a simulated effect. The command contains operation_id, order_id, kind, and either positive amount_cents (AUTHORIZE, REFUND), product_id and positive quantity (RESERVE, RELEASE), or no other fields (SHIP). GET /health is the only read endpoint. Payment and stock state are reconstructed from atomically committed receipt history; carrier booking outcome is determined by the backend's preselected configuration rather than caller-supplied data. There is no expected contract, scenario or detector result available to the service.

The administrative evaluator runs separately with a private snapshot:

    python3 -B -m witness.server snapshot --db local-witness/demo.db \
      --output local-witness/snapshot.json

The reference CLI accepts three independently produced files (--intent, --snapshot, --observation) and writes a fresh --output. Tests demonstrate their schemas. The future acquisition harness must independently attest correlation and coverage gates; synthetic fixtures asserting these flags are NOT evidence of live readiness. A snapshot is not intrinsically proof that all real effects were captured.

Do not attach the prototype to the live historical system before integration review. Preserve the original frozen detector implementations in the new experiment. See VALIDATION-PROTOCOL-DRAFT.md for boundaries, limitations and planned supplemental design.
