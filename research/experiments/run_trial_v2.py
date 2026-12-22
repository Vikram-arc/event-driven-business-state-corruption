import argparse
import json
import subprocess
import time
import traceback

from experiments import environment
from experiments import submission
from experiments import warmup

from experiments.lifecycle import (
    Trial,
    ROOT,
    experiment_lock
)

from experiments.evaluation import execute
from experiments.evaluation_v2 import evaluate_trial, evaluate_early_policy
from experiments.live_observation import observe


EXPECTED_REVISION = (
    "338acca1f2a4a9f326f99591eed372d121e6102d"
)


def preflight(trial):

    environment.verify_clean_configuration()
    environment.wait_healthy()

    snapshot = environment.snapshot()

    trial.save(
        "environment-before.json",
        snapshot
    )

    if not snapshot["git"]["working_tree_clean"]:
        raise RuntimeError("Application working tree is dirty")

    if snapshot["git"]["revision"] != EXPECTED_REVISION:
        raise RuntimeError("Unexpected application revision")

    if snapshot["stock"].get("P100", 0) < (4 if trial.scenario in {"INV-01", "INV-02"} else 3):
        raise RuntimeError("Insufficient inventory")

    service = ("inventory-service" if trial.scenario in environment.CANCELLATION_SCENARIOS else environment.fault_service(trial.scenario))

    image = environment.compose(
        "images", "-q", service
    )

    if not image:
        raise RuntimeError(f"Image unavailable: {service}")

    trial.save("image-provenance.json", {
        "service": service,
        "pre_configuration_image_id": image,
        "application_revision": EXPECTED_REVISION
    })


def collect_evidence(trial, order_id):

    execute(
        "experiments/collect_operational.py",
        run_id=trial.run_id,
        phase="after"
    )

    execute(
        "experiments/collect_state.py",
        run_id=trial.run_id,
        order_id=order_id
    )

    execute(
        "experiments/collect_kafka.py",
        run_id=f"{trial.run_id}-kafka",
        timeout=60
    )

    execute(
        "experiments/collect_trace.py",
        run_id=trial.run_id,
        order_id=order_id
    )


def validate_expected_result(scenario, summary):

    expected = {
    "PAY-00": {
        "oracle": "CORRECT",
        "detectors": {
            "D1": "NO_ALERT",
            "D2": "NO_ALERT",
            "D3": "NO_ALERT",
            "D4": "NO_ALERT",
            "D5": "NO_ALERT"
        }
    },
    "PAY-03": {
        "oracle": "CORRUPTED",
        "detectors": {
            "D1": "NO_ALERT",
            "D2": "ALERT",
            "D3": "ALERT",
            "D4": "ALERT",
            "D5": "ALERT"
        }
    },
    "INV-01": {
        "oracle": "CORRUPTED",
        "detectors": {
            "D1": "NO_ALERT",
            "D2": "ALERT",
            "D3": "NO_ALERT",
            "D4": "ALERT",
            "D5": "ALERT"
        }
    },
    "PAY-01": {
        "oracle": "CORRUPTED",
        "detectors": {
            "D1": "NO_ALERT",
            "D2": "ALERT",
            "D3": "ALERT",
            "D4": "ALERT",
            "D5": "ALERT"
        }
    },
    "PAY-02": {
        "oracle": "CORRUPTED",
        "detectors": {
            "D1": "NO_ALERT",
            "D2": "NO_ALERT",
            "D3": "NO_ALERT",
            "D4": "NO_ALERT",
            "D5": "ALERT"
        }
    },
    "INV-02": {
        "oracle": "CORRUPTED",
        "detectors": {
            "D1": "NO_ALERT",
            "D2": "NO_ALERT",
            "D3": "NO_ALERT",
            "D4": "NO_ALERT",
            "D5": "ALERT"
        }
    },
    "CMP-01": {
        "oracle": "CORRUPTED",
        "detectors": {
            "D1": "NO_ALERT",
            "D2": "ALERT",
            "D3": "ALERT",
            "D4": "ALERT",
            "D5": "ALERT"
        }
    },
    "CTRL-02": {
        "oracle": "CORRECT",
        "detectors": {f"D{i}": "NO_ALERT" for i in range(1, 6)}
    },
    "CTRL-01": {
        "oracle": "CORRECT",
        "detectors": {
            "D1": "NO_ALERT",
            "D2": "NO_ALERT",
            "D3": "NO_ALERT",
            "D4": "NO_ALERT",
            "D5": "NO_ALERT"
        }
    }
}[scenario]

    checks = {
        "oracle_matches":
            summary["oracle_verdict"] == expected["oracle"],

        "detectors_match":
            summary["detector_verdicts"]
            == expected["detectors"],

        "evidence_ready":
            summary["evidence_gate"] == "READY",

        "operational_coverage_complete":
            not summary["operational_coverage_gaps"]
    }

    return {
        "expected": expected,
        "observed": {
            "oracle": summary["oracle_verdict"],
            "detectors": summary["detector_verdicts"]
        },
        "checks": checks,
        "validation_passed": all(checks.values())
    }


def run(scenario):

    with experiment_lock():

        trial = Trial(scenario)

        restoration_required = False
        restoration_verified = False

        error = None
        summary = None
        validation = None
        order_id = None

        print("Run ID:", trial.run_id)
        print("Scenario:", scenario)
        print("Evidence:", trial.evidence)

        try:

            preflight(trial)
            trial.record("ENVIRONMENT_READY")

            preparation = submission.prepare(
                scenario,
                trial.run_id,
                trial.customer_id
            )

            trial.record(
                "INTENT_RECORDED",
                preparation=preparation
            )

            # Set before configuration because a failed
            # deployment may still change the environment.
            restoration_required = True

            cancellation = scenario in environment.CANCELLATION_SCENARIOS
            expected_status = "CANCELLED" if cancellation else "CONFIRMED"
            if cancellation:
                configuration = environment.configure_cancellation(scenario, trial.evidence)
            else:
                configuration = environment.configure_fault(scenario, trial.customer_id, trial.evidence)

            trial.save(
                "configuration-verification.json",
                configuration
            )

            services = (["inventory-service", "shipping-service"] if cancellation
                        else [environment.fault_service(scenario)])
            deployed = []
            for service in services:
                container_id = environment.compose("ps", "-q", service)
                if not container_id:
                    raise RuntimeError(f"Configured container unavailable: {service}")
                image_id = subprocess.check_output(
                    ["docker", "inspect", "--format", "{{.Image}}", container_id], text=True
                ).strip()
                deployed.append({"service": service, "container_id": container_id, "image_id": image_id})
            trial.save("deployed-image.json", {"services": deployed} if cancellation else deployed[0])

            trial.record("FAULT_CONFIGURED")

            warmup_result = warmup.warm_up(
                trial.evidence,
                trial.customer_id,
                expected_status=expected_status
            )

            trial.record(
                "WARMUP_COMPLETED",
                order_id=warmup_result["order_id"]
            )

            warmup.wait_metric_coverage(
                trial.evidence
            )

            warmup.validate_quiet_window(
                trial.evidence,
                duration=15
            )

            trial.record("BASELINE_VALIDATED")

            stock_before = environment.stock_snapshot()

            trial.save(
                "stock-before.json",
                stock_before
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
                    f"Final baseline coverage gaps: {gaps}"
                )

            trial.record("BASELINE_CAPTURED")

            trial.record("SUBMISSION_STARTING")

            observation_started = time.monotonic()

            response = submission.submit_prepared(
                trial.run_id
            )

            if response["submission_outcome"] != "ACCEPTED":

                trial.record(
                    "SUBMISSION_UNKNOWN",
                    response=response
                )

                raise RuntimeError(
                    "Submission outcome unknown. "
                    "Do not retry automatically."
                )

            order_id = response["order_id"]

            trial.record(
                "SUBMITTED",
                order_id=order_id
            )

            observation = observe(
                order_id=order_id,
                started=observation_started
            )

            trial.save(
                "live-observation.json",
                observation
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

            if scenario == "CTRL-02":
                early_result = evaluate_early_policy(trial, order_id, observation)

            collect_evidence(trial, order_id)

            stock_after = environment.stock_snapshot()

            trial.save(
                "stock-after.json",
                stock_after
            )

            expected_stock = dict(stock_before)
            expected_stock["P100"] -= (0 if scenario == "CTRL-01" else 3 if scenario in {"INV-01", "INV-02"} else 2)

            stock_verified = (
                stock_after == expected_stock
            )

            trial.save("stock-validation.json", {
                "expected": expected_stock,
                "observed": stock_after,
                "verified": stock_verified
            })

            trial.record("EVIDENCE_COLLECTED")

            summary = evaluate_trial(
                trial=trial,
                order_id=order_id,
                expected_outcome="SHIPMENT_FAILED" if cancellation else "SUCCESS",
                observation=observation,
                stock_isolated=True
            )

            trial.record(
                "EVALUATION_COMPLETED",
                oracle=summary["oracle_verdict"],
                detectors=summary["detector_verdicts"]
            )

            validation = validate_expected_result(
                scenario,
                summary
            )

            validation["checks"]["stock_verified"] = (
                stock_verified
            )

            validation["checks"]["intent_verified"] = (
                summary["evidence_readiness"]["intent"]
            )

            validation["checks"]["deadline_reached"] = (
                observation["final_evaluation_due"]
            )

            validation["checks"]["no_policy_violations"] = (
                not summary["eligibility_policy_violations"]
            )

            validation["checks"]["all_detectors_eligible"] = (
                not summary["incomplete_detectors"]
            )

            validation["checks"]["oracle_complete"] = (
                summary["oracle_checks_inconclusive"] == 0
            )

            validation["checks"]["final_status_observed"] = (
                observation["final_observation"][
                    "evidence_available"
                ]
                and observation["final_observation"][
                    "status"
                ] == expected_status
            )

            if scenario == "CTRL-02":
                validation["checks"]["early_processing_observed"] = early_result["processing_observed"]
                validation["checks"]["early_policy_defers"] = early_result["policy_defers"]

            validation["validation_passed"] = all(
                validation["checks"].values()
            )

            trial.save(
                "automation-validation.json",
                validation
            )

            trial.record(
                "QUALITY_VALIDATED",
                passed=validation["validation_passed"]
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

                    restoration = environment.restore(scenario)

                    trial.save(
                        "restoration.json",
                        restoration
                    )

                    restoration_verified = restoration[
                        "restoration_verified"
                    ]

                    trial.record(
                        "ENVIRONMENT_RESTORED"
                    )

                except (Exception, KeyboardInterrupt) as exc:

                    trial.save(
                        "restoration-error.json",
                        {
                            "error": repr(exc),
                            "traceback":
                                traceback.format_exc()
                        }
                    )

                    trial.record(
                        "RESTORATION_FAILED",
                        error=str(exc)
                    )

            else:

                trial.record(
                    "RESTORATION_NOT_REQUIRED"
                )

            passed = (
                error is None
                and validation is not None
                and validation["validation_passed"]
                and restoration_verified
            )

            final = {
                "run_id": trial.run_id,
                "scenario": scenario,
                "order_id": order_id,
                "execution_error": error,
                "evaluation": summary,
                "automation_validation": validation,
                "restoration_required":
                    restoration_required,
                "restoration_verified":
                    restoration_verified,
                "automation_validation_passed": passed,
                "formal_analysis_eligible": False
            }

            trial.save(
                "final-summary.json",
                final
            )

            manifest = trial.seal()

            subprocess.run(
                [
                    "shasum", "-a", "256",
                    "-c", str(manifest)
                ],
                cwd=ROOT,
                check=True
            )

            print("\n========== FINAL SUMMARY ==========")
            print(json.dumps(final, indent=2))

            print("\nRun ID:", trial.run_id)
            print("Evidence:", trial.evidence)

            print(
                "\nAUTOMATION VALIDATION:",
                "PASS" if passed else "FAIL"
            )

        return passed


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--scenario",
        required=True,
        choices=["PAY-00", "PAY-01", "PAY-02", "PAY-03", "INV-01", "INV-02", "CMP-01", "CTRL-01", "CTRL-02"]
    )

    args = parser.parse_args()

    passed = run(args.scenario)

    raise SystemExit(0 if passed else 1)


if __name__ == "__main__":
    main()
