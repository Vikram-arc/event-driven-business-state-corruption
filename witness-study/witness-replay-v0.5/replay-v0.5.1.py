#!/usr/bin/env python3
"""Read-only readiness evidence replay. No orders, no Docker, no formal labels."""
import argparse, hashlib, json, math, os, re, shutil, sys, tempfile, uuid
from decimal import Decimal
from pathlib import Path

PROTOCOL="72b94746b539f37b3809aecbfcf5ecfa47a564aa5fb86928af1a2d3c08c9cea5"
ORDER=("CTRL-01","CMP-01","PAY-02","INV-02","PAY-00","PAY-01","PAY-03","INV-01","CTRL-02")
D=("D1","D2","D3","D4","D5")
def require(x,msg):
    if not x: raise ValueError(msg)
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p): return json.loads(p.read_text())
def write(p,x):
    with p.open("x") as f:
        json.dump(x,f,indent=2,default=str,allow_nan=False);f.write("\n");f.flush();os.fsync(f.fileno())
def uid(x):
    require(isinstance(x,str) and str(uuid.UUID(x))==x,"Invalid UUID")
    return x
def within(root,relative):
    p=root/relative
    require(not Path(relative).is_absolute() and ".." not in Path(relative).parts and p.resolve().is_relative_to(root.resolve()) and p.is_file() and not p.is_symlink(),"Unsafe or missing input: "+str(relative))
    return p
def verify_manifest(root):
    records={}
    for line in (root/"SHA256SUMS").read_text().splitlines():
        digest,relative=line.split("  ",1)
        require(relative not in records and re.fullmatch(r"[0-9a-f]{64}",digest),"Invalid seal entry")
        require(sha(within(root,relative))==digest,"Checksum mismatch: "+relative)
        records[relative]=digest
    require(bool(records),"Empty manifest")
    return records
class Sealed:
    def __init__(self,root):
        self.root=root
        self.seal=verify_manifest(root)
    def path(self,rel):
        require(rel in self.seal,"Input not sealed: "+rel)
        p=within(self.root,rel)
        require(sha(p)==self.seal[rel],"Input changed: "+rel)
        return p
    def read(self,rel): return read(self.path(rel))
def verify_frozen(root,tmp):
    p=root/"experiments/campaigns/formal-001/frozen-protocol.json"
    require(sha(p)==PROTOCOL,"Unexpected frozen protocol")
    files=read(p)["implementation_sha256"]
    for rel,digest in files.items():
        src=within(root,rel)
        require(sha(src)==digest,"Original frozen file mismatch: "+rel)
        if rel.endswith(".py") and rel.startswith(("experiments/","detectors/","oracle/","workloads/")):
            dst=tmp/rel;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(src,dst)
            require(sha(dst)==digest,"Frozen copy differs: "+rel)
    return files
def intent_and_observation(case,role,customer=None):
    i=case.read(role+"/intent.json")
    accepted=case.read(role+"/accepted.json")
    marker=case.read(role+"/submission-started.json")
    request=case.path(role+"/request.json")
    response=case.path(role+"/response.json")
    digest=sha(request)
    require(digest==accepted["request_sha256"]==marker["request_sha256"],"Request hash mismatch")
    require(sha(response)==accepted["response_sha256"],"Response hash mismatch")
    oid=uid(accepted["order_id"]);attempt=uid(i["attempt_id"])
    require(accepted["http_status"]==201 and read(response)["orderId"]==oid,"Submission correlation mismatch")
    raw=json.loads(request.read_text(),parse_float=Decimal)
    require(set(raw)=={"customerId","items"} and len(raw["items"])==1,"Unsupported request shape")
    uid(raw["customerId"])
    if customer is not None:require(raw["customerId"]==customer,"Target customer mismatch")
    item=raw["items"][0]
    require(set(i)=={"attempt_id","product_id","quantity","unit_price_cents","expected_carrier_outcome"},"Intent schema mismatch")
    require(set(item)=={"productId","quantity","unitPrice"} and item["productId"]==i["product_id"] and type(item["quantity"]) is int and item["quantity"]==i["quantity"]>0,"Requested item mismatch")
    require(type(i["unit_price_cents"]) is int and i["unit_price_cents"]>0 and Decimal(str(item["unitPrice"]))*100==i["unit_price_cents"],"Requested price mismatch")
    require(i["expected_carrier_outcome"] in {"BOOKED","FAILED"},"Invalid external carrier fixture")
    obs=case.read(role+"/observation-60.json")
    elapsed=obs["sample_started_seconds"]
    require(type(elapsed) in (int,float) and math.isfinite(elapsed) and elapsed>=60 and obs["elapsed_seconds"]>=elapsed,"Observation deadline unverified")
    require(obs["order"]["orderId"]==oid,"Observation correlation mismatch")
    return {"intent":i,"request":read(request),"oid":oid,"attempt":attempt,"observation":obs,"request_sha256":digest}
def detector_inputs(case,t):
    correlation=case.read("target-correlation.json")
    require(correlation["attempt_id"]==t["attempt"] and correlation["order_id"]==t["oid"],"Collector correlation mismatch")
    runid=uid(correlation["collector_run_id"]);oid=t["oid"]
    root=f"evidence/{runid}/"
    stream=f"evidence/{runid}-kafka/"
    events=[json.loads(line) for line in case.path(stream+"events.jsonl").read_text().splitlines() if line.strip()]
    return {"state":case.read(root+f"state-{oid}.json"),
            "events":events,"kafka_summary":case.read(stream+"summary.json"),
            "boundaries":case.read(stream+"offset-boundaries.json"),
            "operational_before":case.read(root+"operational-before.json"),
            "operational_after":case.read(root+"operational-after.json"),
            "trace":case.read(root+f"trace-{oid}.json")}
def witness_audit(case,t,w,manifest,summary,ledger_mod,ref_mod):
    initial=case.read("initial-witness-snapshot.json")
    warm=case.read("warmup/witness-snapshot.json")
    before=case.read("witness-before.json")
    deadline=case.read("target/witness-at-deadline.json")
    settle=case.read("target/witness-before-close.json")
    closed=case.read("target/witness-closed.json")
    for snap in (initial,warm,before,deadline,settle,closed):
        ledger_mod.verify_snapshot(snap)
        require(snap["configuration"]==initial["configuration"],"Witness configuration changed")
    require(initial["configuration"]["ledger_id"]==manifest["ledger_id"] and not initial["entries"],"Nonpristine or wrong ledger")
    require(initial["configuration"]["initial_stock"]==manifest["expected_stock"],"Wrong initial stock")
    require(warm==before and deadline==settle==closed and closed["entries"][:len(before["entries"])]==before["entries"],"Witness observation windows not stable")
    require(all(x["command"]["order_id"]==w["oid"] for x in before["entries"]),"Foreign warm-up receipt")
    target=closed["entries"][len(before["entries"]):]
    require(all(x["command"]["order_id"]==t["oid"] for x in target),"Foreign target receipt")
    require(len(target)>0,"No target boundary receipts")
    for tx in (t,w):
        require(tx["intent"]["expected_carrier_outcome"]==("BOOKED" if initial["configuration"]["carrier_policy"]=="SUCCEED" else "FAILED"),"Carrier intent mismatch")
    require(t["observation"]["order"]["status"] in {"CONFIRMED","CANCELLED"},"No terminal status observed")
    require(summary["project_stopped"] is True,"No recorded project shutdown")
    require(summary["witness_unchanged_from_deadline_to_shutdown"] is True,"No recorded window closure")
    observation={
        "attempt_id":t["attempt"],"order_id":t["oid"],
        "intent_sha256":ledger_mod.digest(t["intent"]),
        "snapshot_sha256":closed["snapshot_sha256"],
        "submission_accepted":True,"correlation_verified":True,
        "deadline_reached":True,
        # Deliberately false: readiness data cannot establish fail-closed boundary behavior.
        "boundary_coverage_verified":False,
        "witness_window_closed":True,
        "terminal_status":t["observation"]["order"]["status"]
    }
    result=ref_mod.evaluate(t["intent"],closed,observation)
    require(result["verdict"]=="INCONCLUSIVE" and result.get("reason")=="Observation gate not proven: boundary_coverage_verified","Reference gate did not fail closed for the expected reason")
    return {"snapshot_integrity_verified":True,"configuration_stable":True,"prefix_and_order_correlation_verified":True,
            "target_receipts":len(target),"warmup_receipts":len(before["entries"]),
            "boundary_coverage_verified":False,"reference_result":result,
            "reference_label_assigned":False,"observation_receipt":observation}
def replay_one(t,inputs,evaluation,kafka):
    # No witness snapshot, scenario, activation, predicted fault effects, prior detector results
    # or witness contract outcome is passed to the original evaluation engine.
    integrity=kafka.evaluate(inputs["events"],inputs["kafka_summary"],inputs["boundaries"])
    trace=inputs["trace"] if inputs["trace"].get("order_id")==t["oid"] else None
    obs={"final_evaluation_due":True,"final_observation":{"status":t["observation"]["order"]["status"],"evidence_available":True}}
    out=evaluation.evaluate_inputs(order_id=t["oid"],intent={"request":t["request"]},
        intent_verified=True,expected_outcome="SHIPMENT_FAILED" if t["intent"]["expected_carrier_outcome"]=="FAILED" else "SUCCESS",
        state=inputs["state"],events=inputs["events"] if integrity["verified"] else None,
        kafka_summary=inputs["kafka_summary"],operational_before=inputs["operational_before"],
        operational_after=inputs["operational_after"],trace=trace,observation=obs,
        stock_before=None,stock_after=None,stock_isolated=False)
    # Original oracle output is diagnostic only, with stock obligations deliberately unavailable.
    return {"order_id":t["oid"],"request_sha256":t["request_sha256"],"kafka_integrity":integrity,
            "intent_provenance":"Verified readiness request/accepted response hashes and correlation; not original v3 submission journal",
            "detector_verdicts":out["detector_verdicts"],"detector_eligibility":out["detector_eligibility"],
            "evidence_readiness":out["evidence_readiness"],"evidence_quality":out["evidence_quality"],
            "operational_components":out["operational_components"],"detector_results":out["detector_results"],
            "evaluation_errors":out["evaluation_errors"],"evaluation_costs":out["evaluation_costs"],
            "original_oracle_diagnostic":{"verdict":out["oracle_verdict"],"stock_isolated":False,"not_reference_truth":True},
            "formal_analysis_eligible":False}
def run(args):
    campaign=args.campaign.resolve();out=args.output.resolve()
    require(not out.exists() and not out.is_relative_to(campaign),"New output directory outside readiness campaign required")
    planpath=campaign/"readiness-plan.json";plan=read(planpath)
    require(sha(planpath)==(campaign/"readiness-plan.sha256").read_text().strip(),"Plan checksum mismatch")
    require(plan["original_protocol_sha256"]==PROTOCOL and plan["formal_analysis_eligible"] is False,"Unexpected plan")
    require([x["scenario"] for x in plan["schedule"]]==list(ORDER),"Wrong readiness schedule")
    root=Path(plan["research_root"]);backend=Path(plan["integration"])
    require(not any(out.is_relative_to(p.resolve()) for p in (root,backend,Path(plan["app"]))),"Output must be outside original and witness source trees")
    backend_seal=verify_manifest(backend)
    require(sha(backend/"SHA256SUMS")==plan["source"]["integration_manifest_sha256"],"Integration manifest changed")
    for name in ("__init__.py","ledger.py","reference.py"):
        require("backend/witness/"+name in backend_seal,"Unsealed backend source")
    with tempfile.TemporaryDirectory(prefix="witness-offline-") as d:
        tmp=Path(d).resolve()
        sources=verify_frozen(root,tmp)
        for name in ("__init__.py","ledger.py","reference.py"):
            path=tmp/"witness"/name;path.parent.mkdir(exist_ok=True);shutil.copyfile(backend/"backend/witness"/name,path)
            require(sha(path)==backend_seal["backend/witness/"+name],"Backend copy differs")
        sys.path.insert(0,str(tmp))
        from experiments import evaluation_v3,kafka_integrity
        from witness import ledger,reference
        for mod in (evaluation_v3,kafka_integrity,ledger,reference):
            require(Path(mod.__file__).resolve().is_relative_to(tmp),"Module imported from wrong source")
        out.mkdir(parents=True,mode=0o700)
        rows=[];seen=set()
        for position,scenario in enumerate(ORDER,1):
            case=Sealed(campaign/f"{position:02d}-{scenario}")
            m=case.read("case-manifest.json");s=case.read("readiness-summary.json")
            require(m["scenario"]==scenario and m["position"]==position and m["plan_sha256"]==sha(planpath) and s["scenario"]==scenario,"Readiness case correlation")
            require(s["readiness_passed"] is True and s["formal_analysis_eligible"] is False,"Nonready or formal case")
            t=intent_and_observation(case,"target",m["target_customer"]);w=intent_and_observation(case,"warmup")
            require(t["oid"]==s["order_id"] and t["attempt"]==s["run_id"] and t["oid"]!=w["oid"],"Case target correlation mismatch")
            require(not ({t["oid"],w["oid"]}&seen),"Duplicate order identity");seen.update((t["oid"],w["oid"]))
            report=replay_one(t,detector_inputs(case,t),evaluation_v3,kafka_integrity)
            # Witness gate is audited after detector evaluation, with no detector data supplied.
            gate=witness_audit(case,t,w,m,s,ledger,reference)
            record={"scenario":scenario,"sealed_files_verified":len(case.seal),"case_seal_sha256":sha(case.root/"SHA256SUMS"),"detectors":report,"witness_gate":gate}
            require(verify_manifest(case.root)==case.seal,"Evidence changed during replay")
            write(out/f"{position:02d}-{scenario}.json",record)
            rows.append({"scenario":scenario,"detectors":report["detector_verdicts"],
                "complete_eligibility":{k:v["complete_evidence_eligible"] for k,v in report["detector_eligibility"].items()},
                "kafka_integrity":report["kafka_integrity"]["verified"],
                "detector_errors":{k:v for k,v in report["evaluation_errors"].items() if k!="ORACLE"},
                "witness_snapshot_verified":True,"reference_verdict":gate["reference_result"]["verdict"],
                "reference_label_assigned":False})
            print(f"Replayed {position}/9: {scenario}",flush=True)
        result={"phase":"readiness-replay-only","formal_analysis_eligible":False,"frozen_protocol_sha256":PROTOCOL,
                "frozen_files_verified":len(sources),"readiness_cases_replayed":len(rows),"rows":rows,
                "detector_evidence_complete_all_cases":all(all(row["complete_eligibility"].values()) and row["kafka_integrity"] and not row["detector_errors"] for row in rows),
                "reference_boundary_coverage_pending":True,"reference_labels_assigned":0,"formal_performance_computed":False}
        write(out/"replay-summary.json",result)
        print(json.dumps(result,indent=2))
        print("READINESS REPLAY COMPLETE — NO FORMAL LABELS OR PERFORMANCE ESTIMATES")
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--campaign",required=True,type=Path);p.add_argument("--output",required=True,type=Path)
    run(p.parse_args())
