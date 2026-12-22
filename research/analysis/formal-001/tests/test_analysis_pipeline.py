"""Synthetic tests exclusively. Never use real evidence in these fixtures."""
import contextlib
import io
import json
from pathlib import Path
import random
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import UUID

PIPE=Path(__file__).resolve().parents[1]/"pipeline"
sys.path.insert(0,str(PIPE))
import reconcile_campaign as rc
from build_dataset import build_dataset
from performance_metrics import performance,tables
from statistical_tests import comparisons, bootstrap, sign_flip, holm
from run_analysis import run,summarize_delay

def put(p,o):
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(o))

def example(row, run_id, truth="CORRUPTED", verdicts=None, valid=True):
    verdicts=verdicts or {d:"ALERT" for d in rc.DETECTORS}
    resolved=truth in ("CORRECT","CORRUPTED")
    inputs={"environment_valid":valid,"intent_verified":True,"submission_outcome":"ACCEPTED","observation_completed":True,
            "fault_activation":"UNKNOWN","oracle_verdict":truth,"detector_evidence_complete":True,"protocol_deviation":False}
    v={"execution_valid":valid,"oracle_resolved":resolved,"ground_truth_eligible":valid and resolved,"inputs":inputs,
       "disposition":("VALID_"+truth if valid else "INVALID_EXECUTION"),"retain_attempt":True,"flags":[]}
    evaluation={"run_id":run_id,"scenario":row["scenario"],"order_id":str(UUID(int=1000+row["trial_number"])),
        "oracle_verdict":truth,"detector_verdicts":verdicts,
        "detector_eligibility":{d:{"effective_verdict":x,"reported_verdict":x,"complete_evidence_eligible":True,
                "policy_violation":False,"final_evaluation_due":True} for d,x in verdicts.items()},
        "evidence_sizes":{d:{"total_available_bytes":100,"complete":True,"measurement_scope":"synthetic"} for d in rc.DETECTORS},
        "evaluation_costs":{d:{"wall_time_ns":1000000,"cpu_time_ns":900000,"measurement_scope":"synthetic"} for d in ("D1_COUNTERS","D1_COMBINATION","D2","D3","D4","D5","ORACLE")},
        "target_event_serialized_bytes":12,"target_event_count":4,
        "evidence_loading":{"sources":{"events":{"size_bytes":200}}}}
    f={"run_id":run_id,"scenario":row["scenario"],"phase":"formal-experiment","parameters":{**{k:row[k] for k in rc.PARAMS},"application_revision":rc.REVISION},
       "order_id":evaluation["order_id"],"validity":v,"evaluation":evaluation,"stock_isolation":{"verified":True},
       "restoration_verified":True,"submission_outcome":"ACCEPTED","fault_activation":"UNKNOWN","formal_analysis_eligible":False}
    obs={"order_id":f["order_id"],"samples":[{"sample_started_seconds":15.1,"status":"RESERVED","classification":"PROCESSING","evidence_available":True,"final_evaluation_due":False},
        {"sample_started_seconds":60.1,"status":"CONFIRMED","classification":"TERMINAL_OBSERVED","evidence_available":True,"final_evaluation_due":True}]}
    return {"schedule":row,"record":{"elapsed_seconds":100},"final":f,"observation":obs,"integrity":{"files_verified":4}}

def fixture(root):
    c=root/rc.CAMPAIGN; c.mkdir(parents=True); (c/".campaign.lock").touch()
    rows=[]
    rng=random.Random(11)
    for b in range(1,61):
        scenarios=list(rc.SCENARIOS);rng.shuffle(scenarios)
        for i,s in enumerate(scenarios,1):
            rows.append({"trial_number":len(rows)+1,"block":b,"position":i,"scenario":s,"quantity":2,"unit_price":"50.00","monetary_delta":"5.00","quantity_delta":1})
    source={}
    for i in range(81):
        p=root/f"synthetic/s{i:02d}.txt";p.parent.mkdir(exist_ok=True);p.write_text(str(i))
        source[p.relative_to(root).as_posix()]=rc.sha(p)
    prep=c/"prep.json";put(prep,{"fixture":True})
    m={"campaign_id":"formal-001","status":"FROZEN","application_revision":rc.REVISION,"schedule_sha256":rc.schedule_sha(rows),
       "blocks":60,"total_trials":540,"trials_per_block":9}
    put(c/"frozen-protocol.json",{**m,"implementation_sha256":source})
    digest=rc.sha(c/"frozen-protocol.json")
    put(c/"campaign-manifest.json",{**m,"phase":"formal-experiment","schedule":rows,"protocol_sha256":digest,
         "execution_authorized":True,"preparation_sha256":{"prep.json":rc.sha(prep)}})
    for b in range(1,61):
        records=[]
        d=c/f"block-{b:03d}"
        for row in rows[(b-1)*9:b*9]:
            run_id=str(UUID(int=row["trial_number"]))
            e=root/"evidence"/run_id
            truth="CORRECT" if row["scenario"] in ("PAY-00","CTRL-01","CTRL-02") else "CORRUPTED"
            # Deliberately not the pilot pattern: synthetic values have no scientific meaning.
            verdicts={d:("ALERT" if truth=="CORRUPTED" and d in ("D2","D4") else "NO_ALERT") for d in rc.DETECTORS}
            item=example(row,run_id,truth,verdicts)
            f=item["final"]
            put(e/"trial-manifest.json",{"run_id":run_id,"scenario":row["scenario"],"phase":"formal-experiment","parameters":f["parameters"],"campaign_id":"formal-001","protocol_sha256":digest})
            put(e/"final-summary.json",f);put(e/"evaluation-summary-v3.json",f["evaluation"]);put(e/"live-observation.json",item["observation"])
            (e/"SHA256SUMS").write_text("".join(f"{rc.sha(p)}  {p.relative_to(root)}\n" for p in sorted(e.glob("*.json"))))
            receipt=rc.verify_seal(root,run_id)
            r={**row,"run_ids":[run_id],"integrity":receipt,"final_summary":f,"elapsed_seconds":100,"formal_analysis_eligible":False}
            prefix=d/f"trial-{row['trial_number']:03d}"
            put(prefix.with_suffix(".result.json"),r)
            put(prefix.with_suffix(".start.json"),{**row,"protocol_sha256":digest})
            prefix.with_suffix(".log").write_text(f"Run ID: {run_id}\n")
            records.append(r)
        put(d/"block-summary.json",{"block":b,"protocol_sha256":digest,"scheduled_trials":9,"attempted_trials":9,"block_completed":True,"records":records})
    return digest,m["schedule_sha256"]

class UnitTests(unittest.TestCase):
    def setUp(self):
        self.row={"trial_number":1,"block":1,"position":1,"scenario":"PAY-02","quantity":2,"unit_price":"50.00","monetary_delta":"5.00","quantity_delta":1}
        self.sample=example(self.row,str(UUID(int=1)))
    def test_unknown_activation_not_excluded(self):
        t,d,c=build_dataset([self.sample])
        self.assertTrue(t[0]["ground_truth_eligible"])
        self.assertEqual(t[0]["activation"],"UNKNOWN")
    def test_unknown_detector_in_denominator(self):
        self.sample["final"]["evaluation"]["detector_eligibility"]["D1"]["effective_verdict"]="INCONCLUSIVE"
        self.sample["final"]["evaluation"]["detector_verdicts"]["D1"]="INCONCLUSIVE"
        t,d,c=build_dataset([self.sample])
        p=performance([r for r in d if r["detector"]=="D1"])
        self.assertEqual((p["Uc"],p["conservative_coverage"],p["conclusive_recall"]),(1,0,None))
    def test_partial_alert_retained(self):
        self.sample["final"]["evaluation"]["detector_eligibility"]["D1"]["complete_evidence_eligible"]=False
        _,d,_=build_dataset([self.sample])
        self.assertEqual(d[0]["verdict"],"ALERT")
    def test_partial_negative_unresolved(self):
        e=self.sample["final"]["evaluation"]
        e["detector_eligibility"]["D1"].update(effective_verdict="NO_ALERT",complete_evidence_eligible=False)
        e["detector_verdicts"]["D1"]="NO_ALERT"
        _,d,_=build_dataset([self.sample])
        self.assertEqual(d[0]["verdict"],"INCONCLUSIVE")
    def test_invalid_retained_excluded(self):
        t,d,c=build_dataset([example(self.row,str(UUID(int=2)),valid=False)])
        self.assertFalse(t[0]["ground_truth_eligible"])
        self.assertEqual(performance(d)["invalid_execution"],5)
        self.assertEqual(performance(d)["eligible"],0)
    def test_unresolved_oracle_excluded(self):
        t,d,c=build_dataset([example(self.row,str(UUID(int=2)),truth="INCONCLUSIVE")])
        self.assertTrue(t[0]["execution_valid"])
        self.assertFalse(t[0]["ground_truth_eligible"])
    def test_no_truth_from_scenario(self):
        t,d,c=build_dataset([example(self.row,str(UUID(int=2)),truth="CORRECT")])
        p=performance([r for r in d if r["detector"]=="D1"])
        self.assertEqual(p["FP"],1)
        self.assertEqual(p["TP"],0)
    def test_bootstrap_constant(self):
        x=bootstrap([(2,2)]*60,replicates=20)
        self.assertEqual((x["ci_lower_pp"],x["ci_upper_pp"]),(100,100))
        self.assertTrue(x["degenerate_interval"])
    def test_bootstrap_zero_denom(self):
        self.assertEqual(bootstrap([(0,0)],10)["undefined_replicates"],10)
    def test_exact_sign_flip(self):
        self.assertEqual(sign_flip([(1,1),(1,1)])[0],0.5)
    def test_holm(self):
        self.assertEqual(holm([.03,.01]),[.03,.02])
    def test_default_no_significance(self):
        t,d,c=build_dataset([self.sample])
        r=comparisons(t,d,blocks=1)
        self.assertIsNone(r[0]["p_value"])
    def test_delay(self):
        self.sample["schedule"]["scenario"]="CTRL-02"
        t,_,_=build_dataset([self.sample])
        _,x=summarize_delay(t)
        self.assertEqual(x["both_verified"],1)
    def test_seal_tamper_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); run_id=str(UUID(int=1)); e=root/"evidence"/run_id
            put(e/"trial-manifest.json",{});put(e/"final-summary.json",{})
            (e/"SHA256SUMS").write_text("".join(f"{rc.sha(p)}  {p.relative_to(root)}\n" for p in sorted(e.glob("*.json"))))
            self.assertTrue(rc.verify_seal(root,run_id)["verified"])
            put(e/"final-summary.json",{"altered":True})
            with self.assertRaises(rc.ReconciliationError): rc.verify_seal(root,run_id)

class FullSyntheticTests(unittest.TestCase):
    def test_entire_pipeline_and_fail_closed(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            protocol,schedule=fixture(root)
            with patch.object(rc,"PROTOCOL_SHA",protocol),patch.object(rc,"SCHEDULE_SHA",schedule),contextlib.redirect_stdout(io.StringIO()):
                out=run(root,"analysis",figures=True)
                result=json.loads((out/"results.json").read_text())
                self.assertEqual(result["reconciliation"]["ground_truth_eligible"],540)
                self.assertEqual(result["reconciliation"]["unique_runs"],540)
                self.assertEqual(result["overall_performance"][3]["TP"],360)
                self.assertEqual(result["overall_performance"][4]["TP"],0)
                self.assertEqual(result["paired_comparisons"][1]["paired_difference_pp"],-100)
                self.assertTrue((out/"figures/paired_differences.pdf").is_file())
                self.assertTrue((out/"analysis-provenance.json").is_file())
                # Delete only a synthetic block summary; ensure refusal before analysis.
                (root/rc.CAMPAIGN/"block-060/block-summary.json").unlink()
                with self.assertRaises(rc.ReconciliationError): rc.reconcile(root)

if __name__=="__main__":
    unittest.main()
