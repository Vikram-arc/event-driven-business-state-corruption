"""Outcome-independent experimental trial executor."""

import argparse
import json
import subprocess
import time
import traceback

from uuid import UUID

from experiments import (
    environment,
    submission,
    warmup,
    formal_collection,
    fault_activation,
    stock_isolation
)

from experiments.lifecycle import (
    Trial,
    ROOT,
    experiment_lock
)

from experiments.evaluation import execute
from experiments.live_observation import observe
from experiments.live_evaluation_v3 import evaluate_trial

from experiments.formal_validity import (
    TrialValidity,
    classify
)


SCENARIOS = [
    "PAY-00", "PAY-01", "PAY-02", "PAY-03",
    "INV-01", "INV-02", "CMP-01",
    "CTRL-01", "CTRL-02"
]


def deployed_services():

    records = {}

    for service in environment.PORTS:

        container_id = environment.compose(
            "ps", "-q", service
        )

        if not container_id:
            raise RuntimeError(
                f"Container unavailable: {service}"
            )

        raw = subprocess.check_output(
            ["docker", "inspect", container_id],
            text=True,
            timeout=30
        )

        record = json.loads(raw)[0]

        records[service] = {
            "container_id": container_id,
            "image_id": record["Image"],
            "started_at": record["State"]["StartedAt"],
            "restart_count": record["RestartCount"],
            "running": record["State"]["Running"]
        }

    return records


def preflight(trial, revision, quantity, quantity_delta):

    environment.verify_clean_configuration()
    environment.wait_healthy()

    snapshot = environment.snapshot()

    trial.save("environment-before.json", snapshot)

    if not snapshot["git"]["working_tree_clean"]:
        raise RuntimeError("Application working tree is dirty")

    if snapshot["git"]["revision"] != revision:
        raise RuntimeError("Application revision mismatch")

    required_stock = 1 + quantity + quantity_delta

    if snapshot["stock"].get("P100", 0) < required_stock:
        raise RuntimeError("Insufficient inventory")

    trial.save(
        "image-provenance.json",
        {
            "application_revision": revision,
            "services": deployed_services()
        }
    )


def run(
    scenario,
    *,
    revision,
    quantity,
    unit_price,
    monetary_delta,
    quantity_delta,
    phase="formal-readiness",
    campaign_id=None,
    protocol_sha256=None
):

    monetary_delta = environment.validate_fault_parameters(
        quantity, monetary_delta, quantity_delta
    )

    parameters = {
        "quantity": quantity,
        "unit_price": unit_price,
        "monetary_delta": monetary_delta,
        "quantity_delta": quantity_delta,
        "application_revision": revision
    }

    with experiment_lock():

        trial = Trial(
            scenario,
            phase=phase,
            parameters=parameters,
            campaign_id=campaign_id,
            protocol_sha256=protocol_sha256
        )

        print("Run ID:", trial.run_id, flush=True)

        environment_valid = False
        observation_completed = False
        restoration_required = False
        restoration_verified = False

        submission_outcome = "NOT_SUBMITTED"

        activation_status = "UNKNOWN"
        order_id = None
        evaluation = None
        collection = None
        activation = None
        isolation = None
        isolation_before = None
        error = None

        cancellation = (
            scenario in environment.CANCELLATION_SCENARIOS
        )

        expected_outcome = (
            "SHIPMENT_FAILED" if cancellation else "SUCCESS"
        )

        try:

            preflight(
                trial,
                revision,
                quantity,
                quantity_delta
            )

            trial.record("ENVIRONMENT_READY")

            preparation = submission.prepare(
                scenario,
                trial.run_id,
                trial.customer_id,
                quantity=quantity,
                unit_price=unit_price
            )

            trial.record(
                "INTENT_RECORDED",
                preparation=preparation
            )

            restoration_required = True

            if cancellation:

                configuration = environment.configure_cancellation(
                    scenario,
                    trial.evidence,
                    quantity=quantity
                )

            else:

                configuration = environment.configure_fault(
                    scenario,
                    trial.customer_id,
                    trial.evidence,
                    quantity=quantity,
                    monetary_delta=monetary_delta,
                    quantity_delta=quantity_delta
                )

            trial.save(
                "configuration-verification.json",
                configuration
            )

            trial.record("FAULT_CONFIGURED")

            warmup_result = warmup.warm_up(
                trial.evidence,
                trial.customer_id,
                expected_status=(
                    "CANCELLED" if cancellation else "CONFIRMED"
                )
            )

            trial.record(
                "WARMUP_COMPLETED",
                order_id=warmup_result["order_id"]
            )

            warmup.wait_metric_coverage(trial.evidence)

            warmup.validate_quiet_window(
                trial.evidence,
                duration=15
            )

            isolation_before = stock_isolation.snapshot()

            trial.save(
                "isolation-before.json",
                isolation_before
            )

            trial.save(
                "stock-before.json",
                environment.stock_snapshot()
            )

            execute(
                "experiments/collect_operational.py",
                run_id=trial.run_id,
                phase="before"
            )

            baseline = json.loads(
                (
                    trial.evidence
                    / "operational-before.json"
                ).read_text()
            )

            gaps = warmup.metric_coverage(baseline)

            if gaps:
                raise RuntimeError(
                    f"Baseline coverage gaps: {gaps}"
                )

            services_before = deployed_services()

            trial.save(
                "services-before-submission.json",
                services_before
            )

            environment_valid = True

            trial.record("BASELINE_CAPTURED")

            trial.record("SUBMISSION_STARTING")

            started = time.monotonic()

            # If submission raises unexpectedly, its
            # outcome must remain UNKNOWN, not retried.

            submission_outcome = "UNKNOWN"

            response = submission.submit_prepared(
                trial.run_id
            )

            submission_outcome = response[
                "submission_outcome"
            ]

            if submission_outcome != "ACCEPTED":

                trial.record(
                    "SUBMISSION_UNKNOWN",
                    response=response
                )

                raise RuntimeError(
                    "Submission outcome unknown; no retry"
                )

            order_id = str(UUID(response["order_id"]))

            trial.record(
                "SUBMITTED",
                order_id=order_id
            )

            observation = observe(
                order_id=order_id,
                started=started
            )

            trial.save(
                "live-observation.json",
                observation
            )

            observation_completed = (
                observation["final_evaluation_due"] is True
            )

            trial.record(
                "FINAL_OBSERVATION_CAPTURED",
                classification=observation[
                    "final_observation"
                ]["classification"],
                elapsed_seconds=observation[
                    "final_observation"
                ]["elapsed_seconds"]
            )

            trial.record("OBSERVATION_COMPLETED")

            collection = formal_collection.collect(
                trial, order_id
            )

            try:

                trial.save(
                    "stock-after.json",
                    environment.stock_snapshot()
                )

            except Exception as exc:

                trial.save(
                    "stock-collection-error.json",
                    {"error": repr(exc)}
                )

            try:

                isolation_after = stock_isolation.snapshot()

                trial.save(
                    "isolation-after.json",
                    isolation_after
                )

                isolation = stock_isolation.evaluate(
                    isolation_before,
                    isolation_after,
                    order_id
                )

            except Exception as exc:

                isolation = {
                    "verified": False,
                    "reasons": [repr(exc)]
                }

            trial.save(
                "stock-isolation.json",
                isolation
            )

            try:

                activation = fault_activation.collect(
                    trial,
                    order_id,
                    monetary_delta=monetary_delta,
                    quantity_delta=quantity_delta,
                    quantity=quantity
                )

                activation_status = activation["status"]

            except Exception as exc:

                trial.save(
                    "activation-collection-error.json",
                    {"error": repr(exc)}
                )

            services_after = deployed_services()

            trial.save(
                "services-after-collection.json",
                services_after
            )

            continuity_verified = (
                services_before == services_after
                and all(
                    service["running"]
                    for service in services_after.values()
                )
            )

            trial.save(
                "container-continuity.json",
                {
                    "verified": continuity_verified
                }
            )

            if not continuity_verified:
                environment_valid = False

                activation_status = "UNKNOWN"

            # Missing log markers alone do not prove
            # that a configured fault did not execute.

            if activation_status == "NOT_ACTIVATED":
                activation_status = "UNKNOWN"

            trial.record(
                "EVIDENCE_COLLECTED",
                fault_activation=activation_status
            )

            evaluation = evaluate_trial(
                trial=trial,
                order_id=order_id,
                expected_outcome=expected_outcome,
                observation=observation,
                stock_isolated=(
                    isolation is not None
                    and isolation.get("verified") is True
                    and continuity_verified
                )
            )

            trial.record(
                "EVALUATION_COMPLETED",
                oracle=evaluation["oracle_verdict"],
                detectors=evaluation["detector_verdicts"]
            )

        except (Exception, KeyboardInterrupt) as exc:

            error = {
                "type": type(exc).__name__,
                "message": str(exc),
                "traceback": traceback.format_exc()
            }

            trial.save("execution-error.json", error)

            trial.record(
                "EXECUTION_FAILED",
                error=str(exc)
            )

        finally:

            if restoration_required:

                try:

                    restoration = environment.restore(
                        scenario
                    )

                    trial.save(
                        "restoration.json",
                        restoration
                    )

                    restoration_verified = (
                        restoration["restoration_verified"]
                        is True
                    )

                    trial.record("ENVIRONMENT_RESTORED")

                except (Exception, KeyboardInterrupt) as exc:

                    trial.save(
                        "restoration-error.json",
                        {
                            "error": repr(exc),
                            "traceback": traceback.format_exc()
                        }
                    )

                    trial.record("RESTORATION_FAILED")

            else:

                trial.record("RESTORATION_NOT_REQUIRED")

            result = evaluation or {}

            eligibility = result.get(
                "detector_eligibility", {}
            )

            detector_evidence_complete = (
                len(eligibility) == 5
                and all(
                    item.get("complete_evidence_eligible")
                    is True
                    for item in eligibility.values()
                )
                and not result.get("evaluation_errors")
            )

            validity = classify(
                TrialValidity(
                    environment_valid=environment_valid,
                    intent_verified=result.get(
                        "evidence_readiness", {}
                    ).get("intent") is True,
                    submission_outcome=submission_outcome,
                    observation_completed=observation_completed,
                    fault_activation=activation_status,
                    oracle_verdict=result.get(
                        "oracle_verdict", "NOT_EVALUATED"
                    ),
                    detector_evidence_complete=(
                        detector_evidence_complete
                    ),
                    protocol_deviation=(
                        error is not None
                        or bool(result.get("evaluation_errors"))
                        or (
                            restoration_required
                            and not restoration_verified
                        )
                    )
                )
            )

            readiness_execution_completed = (
                error is None
                and evaluation is not None
                and restoration_verified
            )

            final = {
                "executor_version": "3.1",
                "run_id": trial.run_id,
                "scenario": scenario,
                "phase": trial.phase,
                "parameters": parameters,
                "order_id": order_id,
                "submission_outcome": submission_outcome,
                "fault_activation": activation_status,
                "activation_details": activation,
                "stock_isolation": isolation,
                "collection": collection,
                "evaluation": evaluation,
                "validity": validity,
                "execution_error": error,
                "restoration_required": restoration_required,
                "restoration_verified": restoration_verified,
                "readiness_execution_completed":
                    readiness_execution_completed,
                "formal_analysis_eligible": False
            }

            trial.save("final-summary.json", final)

            manifest = trial.seal()

            subprocess.run(
                ["shasum", "-a", "256", "-c", str(manifest)],
                cwd=ROOT,
                check=True
            )

            print("\n===== V3 TRIAL SUMMARY =====")

            print(json.dumps({
                "run_id": trial.run_id,
                "scenario": scenario,
                "parameters": parameters,
                "oracle": result.get("oracle_verdict"),
                "detectors": result.get("detector_verdicts"),
                "activation": activation_status,
                "stock_isolation_verified": (
                    isolation is not None
                    and isolation.get("verified") is True
                    and environment_valid
                ),
                "validity": validity,
                "restoration_verified": restoration_verified,
                "readiness_execution_completed":
                    readiness_execution_completed,
                "formal_analysis_eligible": False
            }, indent=2))

        return readiness_execution_completed


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--scenario",
        required=True,
        choices=SCENARIOS
    )

    parser.add_argument("--revision", required=True)
    parser.add_argument("--quantity", type=int, required=True)
    parser.add_argument("--unit-price", required=True)
    parser.add_argument("--monetary-delta", required=True)
    parser.add_argument("--quantity-delta", type=int, required=True)

    parser.add_argument(
        "--phase",
        choices=["formal-readiness", "formal-experiment"],
        default="formal-readiness"
    )

    parser.add_argument("--campaign-id")
    parser.add_argument("--protocol-sha256")

    args = parser.parse_args()

    if args.phase == "formal-experiment":
        if not args.campaign_id or not args.protocol_sha256:
            parser.error(
                "Formal execution requires campaign ID "
                "and protocol SHA256"
            )

        if (
            len(args.protocol_sha256) != 64
            or any(
                c not in "0123456789abcdef"
                for c in args.protocol_sha256
            )
        ):
            parser.error("Invalid protocol SHA256")

    elif args.campaign_id or args.protocol_sha256:
        parser.error(
            "Campaign metadata requires formal-experiment phase"
        )

    completed = run(
        args.scenario,
        revision=args.revision,
        quantity=args.quantity,
        unit_price=args.unit_price,
        monetary_delta=args.monetary_delta,
        quantity_delta=args.quantity_delta,
        phase=args.phase,
        campaign_id=args.campaign_id,
        protocol_sha256=args.protocol_sha256
    )

    raise SystemExit(0 if completed else 1)


if __name__ == "__main__":
    main()
