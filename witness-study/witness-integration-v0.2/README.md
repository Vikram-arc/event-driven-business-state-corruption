# Witness Java integration candidate v0.2

This package is the next readiness stage, not an authorization to run new research transactions. It contains an application patch, backend prototype with new receipt transport, source audit, isolated worktree installer, cross-language tests and draft protocol. Do not replace the v0.1 readiness directory or touch formal-001. Read SOURCE-AUDIT.md before deploying.

## Step 1 — validate the package, create separate worktree

Assuming the package is extracted to ~/Research/witness-study/witness-integration-v0.2:

```sh
KIT="$HOME/Research/witness-study/witness-integration-v0.2"
APP="$HOME/Research/order-saga-witness"
REV=7898bd4e876ac85178de749de82da6489106a6dc
(cd "$KIT" && shasum -a 256 -c SHA256SUMS)
git -C "$HOME/Research/order-saga" worktree add -b research/witness-validation "$APP" "$REV"
python3 -B "$KIT/tools/apply_integration.py" --application-root "$APP" --expected-revision "$REV" --check-only
python3 -B "$KIT/tools/apply_integration.py" --application-root "$APP" --expected-revision "$REV"
```

The installer refuses a primary checkout, wrong branch, wrong revision, dirty tree, existing new files or altered originals. It does not commit. If anything fails, stop and inspect rather than overwrite or reset.

## Step 2 — verify backend and wire transport

```sh
(cd "$KIT/backend" && python3 -B -m unittest discover -s tests -v)
python3 -B "$KIT/tools/test_wire.py" --application-root "$APP"
```

These are local isolated HTTP/SQLite tests only. They never use the main application databases or submit e-commerce orders. Expected final marker: CROSS-LANGUAGE WIRE AND LEDGER TESTS: PASS.

## Step 3 — full application compilation and affected tests (in new worktree)

```sh
cd "$APP"
mvn -pl order-service,payment-service,inventory-service,shipping-service -am \
  '-Dtest=Research*FaultInjector*Test,ResearchCompensationFaultTest,Witness*BoundaryTest' \
  -Dsurefire.failIfNoSpecifiedTests=false test > "$KIT/java-boundary-tests.log" 2>&1
status=$?
grep -E 'Tests run:|BUILD SUCCESS|BUILD FAILURE|\[ERROR\]' "$KIT/java-boundary-tests.log"
echo "Maven exit status: $status"
git --no-pager diff --check
git status --short
```

Do not proceed if the exit status is nonzero or any intended test class was absent. The newly authored tests target payment propagation/refund, inventory rejection/skip-release, and authority-controlled shipping. The previous 38 Java injector and binding tests should remain intact. Additional integration/legacy tests will follow after reviewing the full build configuration. Do not commit or run Docker yet.

## Deployment is not ready until the next review

The witness mode accepts the Spring properties research.witness.enabled, research.witness.url, research.witness.token, research.witness.ledger-id (expected ledger identity). For an isolated validation deployment, all payment, inventory and shipping services must use enabled=true, the same case-specific ledger identity and endpoint, and a private token. PSP and local shipping failure rates must be zero. The backend carrier policy supplies the external outcome. The client accepts restricted identifiers and integer cents only; it uses stable operation IDs and fails closed with no legacy fallback when enabled.

The backend's server is a trusted local test endpoint. Never expose it publicly, write the token into Git or archived evidence, share .env files, or mount its SQLite file inside the services. Use a separate, controlled network and test data. The standalone evaluator's evidence gate flags have not yet been connected to auditable live evidence.

Please provide the Maven test summary, and separately the **sanitized Compose source** (not a live expanded config or .env) with service names, build/image names, resource paths, ports, networks, volume names and dependency/healthcheck structures. Remove credentials, private registry details, and any unrelated personal/company information before sharing. This is needed to design safe separate Compose project/volume/image/port settings and the execution harness without disturbing the previous research stack.
