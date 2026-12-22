"""Formal campaign analysis: read only inputs; write a new output directory."""
import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import json
import platform
from pathlib import Path
import sys

from reconcile_campaign import campaign_lock, reconcile, sha, require
from build_dataset import build_dataset
from performance_metrics import tables
from statistical_tests import comparisons
from cost_analysis import cost_tables

def save_json(path,obj):
    with path.open("x",encoding="utf-8") as f:
        json.dump(obj,f,indent=2,allow_nan=False); f.write("\n")

def save_csv(path,rows):
    with path.open("x",encoding="utf-8",newline="") as f:
        if rows:
            fields=list(dict.fromkeys(k for r in rows for k in r))
            w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(rows)

def summarize_delay(trials):
    d=[r for r in trials if r["scenario"]=="CTRL-02"]
    eligible=[r for r in d if r["ground_truth_eligible"]]
    rows=[]
    for r in d:
        early=r["early_sample_started_seconds"]; final=r["final_sample_started_seconds"]
        deferred=(r["early_evidence_available"] is True and early is not None and 15<=early<60 and
                  r["early_classification"]=="PROCESSING" and r["early_final_evaluation_due"] is False)
        completed=(r["final_evidence_available"] is True and final is not None and final>=60 and
                   r["final_status"]=="CONFIRMED" and r["final_evaluation_due"] is True)
        rows.append({"run_id":r["run_id"],"block":r["block"],"ground_truth_eligible":r["ground_truth_eligible"],
                     "oracle":r["oracle"],"early_status":r["early_status"],"early_classification":r["early_classification"],
                     "early_sample_started_seconds":early,"early_deferral_verified":deferred,
                     "final_status":r["final_status"],"final_sample_started_seconds":final,"final_confirmation_verified":completed})
    a=[r for r in rows if r["ground_truth_eligible"]]
    return rows,{"scheduled":len(d),"ground_truth_eligible":len(eligible),
                 "early_deferral_verified":sum(r["early_deferral_verified"] for r in a),
                 "final_confirmation_verified":sum(r["final_confirmation_verified"] for r in a),
                 "both_verified":sum(r["early_deferral_verified"] and r["final_confirmation_verified"] for r in a),
                 "scope":"Observation-policy evaluation, not early detector performance."}

def run(root, mode, assumptions=None, figures=True):
    root=root.resolve()
    # Hold shared campaign lock for reconciliation and all outputs.
    with campaign_lock(root):
        raw, report=reconcile(root)
        trials, detectors, costs=build_dataset(raw)
        require(len(trials)==540 and len(detectors)==2700,"Unexpected normalized row counts")
        report.update({"execution_valid":sum(r["execution_valid"] for r in trials),
                       "ground_truth_eligible":sum(r["ground_truth_eligible"] for r in trials),
                       "dispositions":dict(Counter(r["disposition"] for r in trials)),
                       "unattempted_trials":0,
                       "excluded_invalid":sum(not r["execution_valid"] for r in trials),
                       "valid_oracle_unresolved":sum(r["execution_valid"] and not r["oracle_resolved"] for r in trials)})
        stamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        out=root/"analysis/formal-001/reports"/(mode+"-"+stamp)
        out.mkdir(parents=True,exist_ok=False)
        save_json(out/"reconciliation.json",report)
        # Reconciliation exports no per-scenario detector estimates.
        if mode=="reconcile":
            print(json.dumps(report,indent=2))
            print(f"RECONCILIATION PASS: {out}")
            return out
        table_dir=out/"tables";table_dir.mkdir()
        overall,scenario,flow,silent,activation=tables(trials,detectors)
        paired=comparisons(trials,detectors,assumptions)
        time_cost,size_cost=cost_tables(trials,detectors,costs)
        delay,delay_summary=summarize_delay(trials)
        for name,rows in {"trials":trials,"detector_evaluations":detectors,"evaluation_cost_observations":costs,
                          "overall_performance":overall,"scenario_performance":scenario,"analysis_population":flow,
                          "silent_corruption":silent,"activation_oracle_counts":activation,"paired_comparisons":paired,
                          "offline_time_costs":time_cost,"serialized_evidence_costs":size_cost,"delayed_control":delay}.items():
            save_csv(table_dir/(name+".csv"),rows)
        save_json(out/"results.json",{"reconciliation":report,"overall_performance":overall,"scenario_performance":scenario,
                  "analysis_population":flow,"silent_corruption":silent,"paired_comparisons":paired,
                  "activation_oracle_counts":activation,"offline_time_costs":time_cost,"serialized_evidence_costs":size_cost,
                  "delayed_control":delay_summary,
                  "limitations":["Block bootstrap intervals are conditional on sufficient block independence; shared infrastructure and sequential execution may violate this.",
                                 "Sign-flip tests are disabled by default, because exchangeability is not established.",
                                 "D1 timing excludes trace processing during collection; its measured phases are reported separately.",
                                 "Serialized bytes are not network traffic; offline evaluation times are not production detection latency.",
                                 "The oracle and D5 share original-intent evidence and business assumptions.",
                                 "Pilot, readiness, and warmup trials are excluded. Scenario assignments do not determine ground truth."]})
        if figures:
            from generate_figures import generate
            generate(out/"figures",overall,scenario,paired)
        # A failed/partial run is distinguishable: success receipt written last.
        source_dir=Path(__file__).resolve().parent
        save_json(out/"analysis-provenance.json",{"created_at":datetime.now(timezone.utc).isoformat(),"mode":mode,
                   "python":sys.version,"platform":platform.platform(),"exchangeability_justification":assumptions,
                   "source_sha256":{p.name:sha(p) for p in sorted(source_dir.glob("*.py"))},
                   "output_sha256":{p.relative_to(out).as_posix():sha(p) for p in sorted(out.rglob("*")) if p.is_file()}})
        print(f"ANALYSIS COMPLETE: {out}")
        return out

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,required=True,help="Research project root")
    action=parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--reconcile-only",action="store_true")
    action.add_argument("--analyze",action="store_true")
    parser.add_argument("--no-figures",action="store_true")
    # Opt-in is deliberately explicit and requires independently defensible assumptions.
    parser.add_argument("--exchangeability-justification",type=Path,
                        help="Text file documenting justification agreed before result inspection; omit for descriptive analysis")
    args=parser.parse_args()
    try:
        assumptions=None
        if args.exchangeability_justification:
            assumptions=args.exchangeability_justification.read_text(encoding="utf-8").strip()
            require(bool(assumptions),"Empty exchangeability justification")
        run(args.root,"reconcile" if args.reconcile_only else "analysis",assumptions,not args.no_figures)
    except Exception as exc:
        print(f"ANALYSIS STOPPED: {type(exc).__name__}: {exc}",file=sys.stderr)
        return 1
    return 0

if __name__=="__main__":
    raise SystemExit(main())
