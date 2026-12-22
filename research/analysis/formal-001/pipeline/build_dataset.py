"""Normalize eligible outcomes without inferring labels from assigned scenarios."""
from reconcile_campaign import DETECTORS, require

def build_dataset(reconciled):
    trials, detectors, costs = [], [], []
    for item in reconciled:
        s, f, r = item["schedule"], item["final"], item["record"]
        v = f["validity"]
        e = f.get("evaluation") or {}
        inputs = v["inputs"]
        truth = e.get("oracle_verdict") or inputs["oracle_verdict"]
        require(truth in ("CORRECT","CORRUPTED","INCONCLUSIVE","NOT_EVALUATED"), f"Unknown oracle outcome {f['run_id']}")
        require(inputs["oracle_verdict"] == truth, f"Oracle/validity disagreement {f['run_id']}")
        require(v["oracle_resolved"] == (truth in ("CORRECT","CORRUPTED")), f"Oracle resolution disagreement {f['run_id']}")
        valid = v["execution_valid"] is True
        require(valid == (inputs["environment_valid"] is True and inputs["intent_verified"] is True and inputs["submission_outcome"] == "ACCEPTED" and inputs["observation_completed"] is True and inputs["protocol_deviation"] is False), f"Execution validity disagreement {f['run_id']}")
        require(v["ground_truth_eligible"] == (valid and truth in ("CORRECT","CORRUPTED")), f"Ground-truth eligibility disagreement {f['run_id']}")
        require(v["retain_attempt"] is True, f"Unexpected retention policy {f['run_id']}")
        o = item["observation"] or {}
        # Use the actual first sample begun at or after each frozen checkpoint.
        # The named summaries may not retain sample-start timestamps.
        def checkpoint(seconds, name):
            return next((s for s in o.get("samples",[]) if
                         isinstance(s.get("sample_started_seconds"),(int,float))
                         and s["sample_started_seconds"] >= seconds), o.get(name) or {})
        early, final = checkpoint(15,"early_observation"), checkpoint(60,"final_observation")
        base = {**s, "run_id": f["run_id"], "order_id": f.get("order_id"), "oracle":truth,
                "activation":f.get("fault_activation"), "disposition":v["disposition"],
                "execution_valid": valid, "ground_truth_eligible": valid and truth in ("CORRECT","CORRUPTED"),
                "oracle_resolved": truth in ("CORRECT","CORRUPTED"),
                "exclusion_flags": ";".join(v["flags"]),
                "restoration_verified": f["restoration_verified"], "submission_outcome":f["submission_outcome"],
                "stock_isolation_verified":(f.get("stock_isolation") or {}).get("verified"),
                "early_status":early.get("status"), "early_classification":early.get("classification"),
                "early_evidence_available": early.get("evidence_available"),
                "early_final_evaluation_due": early.get("final_evaluation_due"),
                "early_sample_started_seconds":early.get("sample_started_seconds"),
                "final_status":final.get("status"), "final_classification":final.get("classification"),
                "final_evidence_available": final.get("evidence_available"),
                "final_evaluation_due": final.get("final_evaluation_due"),
                "final_sample_started_seconds":final.get("sample_started_seconds"),
                "target_event_count":e.get("target_event_count"),
                "target_event_serialized_bytes":e.get("target_event_serialized_bytes"),
                "full_kafka_bytes":((e.get("evidence_loading") or {}).get("sources") or {}).get("events",{}).get("size_bytes"),
                "elapsed_seconds":r["elapsed_seconds"], "files_verified":item["integrity"]["files_verified"]}
        trials.append(base)
        common = {k:base[k] for k in ("trial_number","block","scenario","run_id","oracle","activation","execution_valid","ground_truth_eligible")}
        for d in DETECTORS:
            el = (e.get("detector_eligibility") or {}).get(d) or {}
            verdict = (e.get("detector_verdicts") or {}).get(d)
            effective = el.get("effective_verdict")
            if verdict is not None and effective is not None:
                require(verdict == effective, f"Effective verdict disagreement {f['run_id']} {d}")
            if (verdict not in ("ALERT","NO_ALERT") or effective != verdict or
                el.get("policy_violation") is not False or el.get("final_evaluation_due") is not True):
                verdict = "INCONCLUSIVE"
            # Partial positive evidence can legitimately alert; partial negative evidence cannot establish absence.
            if verdict == "NO_ALERT" and el.get("complete_evidence_eligible") is not True:
                verdict = "INCONCLUSIVE"
            sizes = (e.get("evidence_sizes") or {}).get(d) or {}
            detectors.append({**common,"detector":d,"verdict":verdict,
                              "reported_verdict":el.get("reported_verdict"),
                              "eligibility_classification":el.get("classification"),
                              "complete_evidence":el.get("complete_evidence_eligible") is True,
                              "policy_violation":el.get("policy_violation"),
                              "serialized_evidence_bytes":sizes.get("total_available_bytes"),
                              "size_complete":sizes.get("complete") is True,
                              "evidence_size_scope":sizes.get("measurement_scope")})
        for name, value in (e.get("evaluation_costs") or {}).items():
            costs.append({**common, "measurement":name,"scope":value.get("measurement_scope"),
                          "wall_time_ns":value.get("wall_time_ns"),"cpu_time_ns":value.get("cpu_time_ns")})
    return trials, detectors, costs
