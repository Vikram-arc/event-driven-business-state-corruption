# Isolated witness deployment / readiness v0.3

**Scope:** ONE disposable PAY-00 readiness deployment, not a validation campaign. This is the next step after the v0.2 Java integration and the observed 51/51 Maven tests on the Mac. This package does not replace or modify the application code, witness backend, formal-001 artifacts, original Docker configuration or historical experiment results.

## Deployment isolation

The template was derived from the uploaded Compose review: same five application services and versioned Kafka, PostgreSQL, Schema Registry, Prometheus and Jaeger infrastructure images. The original project is `order-saga`; the new project is `order-saga-witness`. All published ports bind only to 127.0.0.1. Internal service URLs remain unchanged. Kafka's external advertised listener changes to localhost:19092 and a fresh cluster identity is assigned per prepared run. PostgreSQL, Kafka and Prometheus use new project-labeled volumes; Kafka's declared configuration/secrets mounts are also project-specific. Grafana is optional and **not started** during readiness, because the detector collectors rely on Prometheus/Jaeger rather than the dashboard. Do not enable the dashboard until after review.

The witness uses the existing v0.2 Python source, read-only inside a separate Python container. Only the witness container mounts the separate authority SQLite directory. The application sends actual effect commands to that endpoint; its service databases are still local projections. The token and DB password are generated per deployment and stored in a mode-0600 private.env file. Never upload this file, resolved Compose output, raw Docker inspect output, or environment dumps. These credentials are local test credentials, not protection against privileged users with Docker access.

| Service | Host port |
|---|---:|
| order / payment / inventory / shipping / order-view | 18081 / 18082 / 18083 / 18084 / 18086 |
| Kafka / PostgreSQL / Schema Registry | 19092 / 15432 / 18085 |
| Prometheus / Jaeger query / Jaeger OTLP | 19090 / 26686 / 14318 |
| witness | 18765 |
| Grafana (not started) | 13000 |

Memory: the observed original stack used about 6.65 GiB of the 7.75 GiB Docker VM (approximately 86%). Do not run the full projects concurrently. The candidate uses Java heap limits, per-container memory limits, a bounded Jaeger in-memory trace store (1000 traces; verify actual Jaeger startup), and an aggregate observed memory gate below 80%. These are new deployment settings, subject to readiness testing. Jaeger retention can affect trace coverage, so do not adopt this setting for formal supplemental trials without demonstrating completeness and freezing it. General Jaeger memory storage documentation: https://www.jaegertracing.io/docs/1.76/deployment/#memory (the online documentation for 1.60 redirects; the actual 1.60 image flag must be checked). Kafka 3.8.0 declared volume locations: https://hub.docker.com/layers/apache/kafka/3.8.0/images/sha256-c9aea96a4813e77e703541b1d8f7d58c9ee05b77353da33684db55c840548791?tab=layers . Image IDs and application JAR hashes are recorded on the Mac.

## Commands

```sh
DEPLOY="$HOME/Research/witness-study/witness-deployment-v0.3"
INTEGRATION="$HOME/Research/witness-study/witness-integration-v0.2"
APP="$HOME/Research/order-saga-witness"
RUN="$HOME/Research/witness-study/runs/readiness-001"

(cd "$DEPLOY" && shasum -a 256 -c SHA256SUMS)
python3 -B -m unittest discover -s "$DEPLOY/tests" -v

python3 -B "$DEPLOY/deploy.py" prepare \
    --app "$APP" --integration "$INTEGRATION" --run "$RUN"
```

Expected: ISOLATED PREPARATION: PASS. This is offline; no container starts and no transaction is submitted. The package verifies the revision, linked worktree, nine postimage hashes, exact set of modified/untracked application files, and v0.2 package checksums. It expects the current patch to remain uncommitted until readiness/source freeze. The new run directory is write-once. Initial witness stock is P100=100, P200=5 based on original inventory integration tests; the actual fresh local warehouse stock is verified before any submission. If the migration seed differs, the preflight refuses execution rather than replenishing automatically.

### Original project preservation and consent

Only if you agree to pause the original environment, after confirming formal evidence already contains the needed traces and the prior archive is preserved:

```sh
docker compose -p order-saga \
    -f "$HOME/Research/order-saga/docker-compose.yml" \
    --profile app --profile obs stop
```

This stops the original containers, not removing them or their volumes. Any unexported in-memory Jaeger traces may be lost. There is no automated stop of the original project in the deployment script. Never run down -v, prune, rm volumes, or reuse original volumes. To resume the original environment later, first stop the witness project, then use the original Compose project's start command.

### Start only the separate project (no orders)

```sh
python3 -B "$DEPLOY/deploy.py" deploy --run "$RUN" --authorize-deploy
```

This command checks no running original containers, no existing witness project containers/networks/volumes, free ports, free host filesystem space and Docker memory. It rebuilds five JARs in the linked worktree with Maven, records their checksums, builds project-specific service images, and starts the isolated stack. New container images may need pulling from the original public image registries. The default Compose command uses no unrelated profiles or projects. On partial deployment failure, preserve state and logs; do not rerun with a clean-up flag or retry blindly.

```sh
python3 -B "$DEPLOY/deploy.py" check --run "$RUN"
```

Expected: ISOLATED DEPLOYMENT PREFLIGHT: PASS — no orders submitted.

It verifies all active services, no OOM/restart, isolated network and named/anonymous volume separation from the old project, actual application JAR checksums, three effect-service witness configuration settings, the fresh Kafka cluster ID and saga topics, application health, Prometheus scrape targets, Schema Registry and Jaeger health, empty orders/payments/reservations/shipments, exact initial stock and pristine witness journal. Report retained in the run directory. Note: the complete Spring/Docker build and runtime preflight cannot be tested on the assistant workspace (no Docker or full application build context). Share the final preflight report/error before submitting the first order.

### First non-formal smoke (only after preflight review)

```sh
python3 -B "$DEPLOY/deploy.py" smoke --run "$RUN" --authorize-smoke
```

This sends exactly one synthetic clean order (P100, quantity 2, unit price 50.00) after rechecking the pristine setup. It saves the original request, intent and correlation, observes at 15 and 60 seconds, snapshots the ledger, and verifies a 10000-cent authorization, two-unit reservation, successful booking, no unrelated receipts, confirmed local order and resulting P100=98. It deliberately does NOT label formal correctness, invent observation-gate flags, run D1–D5 or execute the nine-case readiness study. A failed or uncertain submission is preserved; the same smoke attempt cannot be retried. Full effect-boundary/fault activation, fail-closed live probes, graceful closure, raw evidence acquisition, detector input port remapping and reconciliation must still be designed/verified for those next studies.

### Troubleshooting / safe stop

Use `docker ps -a --filter label=com.docker.compose.project=order-saga-witness` to inspect existing witness containers, and redact any sensitive output before sharing. The separate project can be paused without deleting any evidence or volumes:

```sh
docker compose -p order-saga-witness \
  --env-file "$RUN/private.env" -f "$RUN/compose.json" stop
```

Do not restart the original stack while the witness stack remains running. Do not expose either stack to the public internet. No destructive cleanup command is included.
