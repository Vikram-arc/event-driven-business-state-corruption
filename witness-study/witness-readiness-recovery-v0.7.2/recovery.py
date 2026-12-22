#!/usr/bin/env python3
"""Carry forward completed v0.7 readiness evidence; replace one interrupted case."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
from datetime import datetime, timezone

KIT=Path(__file__).resolve().parent
ORIGINAL_KIT_SEAL="76c1493c8b75214d53399062496ada0fdd5828e678a3337faac1135bf9f822e3"
ORDER=("CTRL-01","CMP-01","PAY-02","INV-02","PAY-00","PAY-01","PAY-03","INV-01","CTRL-02")
OLD_PROJECT="order-saga-witness-dlt-r03"
NEW_PROJECT=OLD_PROJECT+"-a02"

def need(ok,msg):
    if not ok: raise RuntimeError(msg)
def sha(p):
    with Path(p).open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def read(p):return json.loads(Path(p).read_text())
def now():return datetime.now(timezone.utc).isoformat()
def write(p,obj):
    with Path(p).open("x",encoding="utf8") as f:
        json.dump(obj,f,indent=2,sort_keys=True);f.write("\n");f.flush();os.fsync(f.fileno())
def safe(root,rel):
    rel=Path(rel)
    need(not rel.is_absolute() and ".." not in rel.parts and bool(rel.parts),"Unsafe relative path")
    p=root/rel
    for i in range(1,len(rel.parts)+1):
        need(not (root/Path(*rel.parts[:i])).is_symlink(),"Symlink refused")
    need(p.is_file() and p.resolve().is_relative_to(root.resolve()),"Missing/unsafe file: "+str(p))
    return p
def seal(root):
    records={}
    for line in safe(root,"SHA256SUMS").read_text().splitlines():
        digest,rel=line.split("  ",1)
        need(re.fullmatch(r"[0-9a-f]{64}",digest) and rel not in records,"Invalid/duplicate seal entry")
        need(sha(safe(root,rel))==digest,"Evidence digest mismatch: "+rel)
        records[rel]=digest
    need(bool(records),"Empty seal")
    return records
def sealed_read(root,records,rel):
    need(rel in records,"Unsealed input: "+rel)
    return read(safe(root,rel))
def inventory(root):
    records={}
    for p in sorted(root.rglob("*")):
        rel=p.relative_to(root)
        if "authority" in rel.parts or p.name=="private.env":continue
        need(not p.is_symlink(),"Unexpected symlink in interrupted attempt")
        if p.is_file():records[rel.as_posix()]=sha(p)
    return records
def case_name(pos):
    return f"{pos:02d}-{ORDER[pos-1]}"
def verify_completed(root,pos,digest,project):
    records=seal(root)
    manifest=sealed_read(root,records,"case-manifest.json")
    summary=sealed_read(root,records,"readiness-summary.json")
    need(manifest["position"]==pos and manifest["scenario"]==ORDER[pos-1] and
         manifest["plan_sha256"]==digest and manifest["project"]==project and
         manifest["formal_analysis_eligible"] is False,"Case identity mismatch")
    need(summary["scenario"]==ORDER[pos-1] and summary["readiness_passed"] is True and
         summary["formal_analysis_eligible"] is False and summary["project_stopped"] is True and
         summary["reference_verdict"]=="NOT_ASSIGNED","Case not passed nonformal readiness")
    accepted=sealed_read(root,records,"target/accepted.json")
    warm=sealed_read(root,records,"warmup/accepted.json")
    need(accepted["http_status"]==201 and warm["http_status"]==201 and
         summary["order_id"]==accepted["order_id"] and warm["order_id"]!=accepted["order_id"],
         "Case order identity mismatch")
    return {"seal_sha256":sha(root/"SHA256SUMS"),"order_id":accepted["order_id"],
            "warmup_order_id":warm["order_id"],"files":len(records)}
def verify_interrupted(root,digest):
    need(not (root/"readiness-summary.json").exists(),"Interrupted case already summarized")
    manifest=read(safe(root,"case-manifest.json"))
    need(manifest["position"]==3 and manifest["scenario"]=="PAY-02" and
         manifest["plan_sha256"]==digest and manifest["project"]==OLD_PROJECT and
         manifest["formal_analysis_eligible"] is False,"Wrong interrupted case")
    err=read(safe(root,"case-error.json"))
    need(err["error_type"]=="CalledProcessError" and err["automatic_retry"] is False and
         err["formal_analysis_eligible"] is False and
         "docker" in err["message"] and "inspect" in err["message"] and ".Config.Env" in err["message"],
         "Interruption differs from reviewed Docker inspect failure")
    need(not (root/"environment-after-target.json").exists(),"Unexpected completed after-target snapshot; review")
    accepted=read(safe(root,"target/accepted.json"))
    warm=read(safe(root,"warmup/accepted.json"))
    marker=read(safe(root,"target/submission-started.json"))
    response=read(safe(root,"target/response.json"))
    corr=read(safe(root,"target-correlation.json"))
    need(accepted["http_status"]==201 and warm["http_status"]==201 and
         accepted["order_id"]==response["orderId"]==corr["order_id"] and
         accepted["order_id"]!=warm["order_id"],"Submission outcome not established")
    need(sha(safe(root,"target/request.json"))==accepted["request_sha256"]==marker["request_sha256"] and
         sha(safe(root,"target/response.json"))==accepted["response_sha256"],"Submission hashes differ")
    for rel in ("target/observation-60.json","target/witness-at-deadline.json","collector-status.json","collection-readiness.json"):
        safe(root,rel)
    return {"order_id":accepted["order_id"],"warmup_order_id":warm["order_id"],
            "error":err,"accepted_at":accepted["accepted_at"],"files":inventory(root),
            "classification":"INFRASTRUCTURE_INTERRUPTED_NOT_QUALIFIED","formal_analysis_eligible":False}
def copy_sealed(src,dst):
    records=seal(src)
    dst.mkdir(mode=0o700)
    for rel in sorted(records):
        need(Path(rel).name!="private.env" and "authority" not in Path(rel).parts,"Private data in sealed copy")
        dest=dst/rel;dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(safe(src,rel),dest)
    shutil.copy2(safe(src,"SHA256SUMS"),dst/"SHA256SUMS")
    need(seal(dst)==records and sha(dst/"SHA256SUMS")==sha(src/"SHA256SUMS"),"Copied evidence differs")
def load_modules(orig):
    need(sha(orig/"SHA256SUMS")==ORIGINAL_KIT_SEAL,"Original v0.7 kit seal differs")
    seal(orig);seal(KIT)
    sys.path.insert(0,str(orig))
    import readiness as r
    import deployment_base as b
    need(Path(r.__file__).resolve().parent==orig and Path(b.__file__).resolve().parent==orig,"Wrong original modules")
    return r,b
def copy_plan(source,out):
    for name in ("readiness-plan.json","readiness-plan.sha256"):
        shutil.copy2(safe(source,name),out/name)
        need(sha(out/name)==sha(source/name),"Plan copy differs")
def prepare(args,r,b):
    source,out=args.source.resolve(),args.output.resolve()
    need(args.authorize_recovery,"Explicit recovery authorization required")
    need(source.parent==out.parent and source!=out and not out.exists(),"Use fresh sibling campaign directory")
    plan=r.verify_plan(source)
    need([x["project"] for x in plan["schedule"]]==[f"{r.BASE_PROJECT}-r{i:02d}" for i in range(1,10)],"Unexpected project schedule")
    need(all(not (source/case_name(i)).exists() for i in range(4,10)),"Later cases exist; stop")
    r.no_other_witness()
    old_ids=b.docker("ps","-aq","--filter",f"label=com.docker.compose.project={OLD_PROJECT}").split()
    need(len(old_ids)==11 and not b.docker("ps","-q","--filter",f"label=com.docker.compose.project={OLD_PROJECT}").strip(),"Old project must be retained and stopped")
    b.resource(source)
    digest=sha(source/"readiness-plan.json")
    passed={case_name(i):verify_completed(source/case_name(i),i,digest,plan["schedule"][i-1]["project"]) for i in (1,2)}
    interrupted=verify_interrupted(source/case_name(3),digest)
    ids=[x[k] for x in [*passed.values(),interrupted] for k in ("order_id","warmup_order_id")]
    need(len(ids)==len(set(ids)),"Duplicate order IDs in previous attempts")
    b.PROJECT=NEW_PROJECT
    try:b.project_empty()
    finally:b.PROJECT=b.BASE_PROJECT
    out.mkdir(mode=0o700); copy_plan(source,out)
    for n in passed:copy_sealed(source/n,out/n)
    record={"version":"0.7.2","created_at":now(),"source_campaign":str(source),"recovery_campaign":str(out),
        "plan_sha256":digest,"original_kit_sha256":ORIGINAL_KIT_SEAL,"recovery_kit_sha256":sha(KIT/"SHA256SUMS"),
        "carried_forward":passed,"interrupted":interrupted,"old_container_ids":sorted(old_ids),
        "replacement":{"scenario":"PAY-02","position":3,"original_project":OLD_PROJECT,"new_project":NEW_PROJECT,"replacement_authorized":True},
        "original_plan_unchanged":True,"formal_analysis_eligible":False,"no_automatic_retry":True}
    write(out/"recovery-record.json",record)
    with (out/"recovery-record.sha256").open("x") as f:
        f.write(sha(out/"recovery-record.json")+"\n");f.flush();os.fsync(f.fileno())
    print(json.dumps({"preparation_passed":True,"carried_forward":list(passed),"interrupted_order_id":interrupted["order_id"],
        "replacement_project":NEW_PROJECT,"original_evidence_preserved":True,"plan_sha256":digest,"transactions_submitted":0,
        "new_campaign":str(out)},indent=2))
    print("READINESS RECOVERY PREPARATION: PASS")
def validate(out,r,b):
    # Normalize filesystem aliases consistently with prepare, including macOS /var.
    out=Path(out).resolve()
    digest=sha(safe(out,"recovery-record.json"))
    need(digest==safe(out,"recovery-record.sha256").read_text().strip(),"Recovery record checksum mismatch")
    rec=read(out/"recovery-record.json")
    replacement=rec["replacement"]
    need(rec["version"]=="0.7.2" and rec["recovery_campaign"]==str(out) and
         rec["formal_analysis_eligible"] is False and rec["original_kit_sha256"]==ORIGINAL_KIT_SEAL and
         rec["recovery_kit_sha256"]==sha(KIT/"SHA256SUMS") and
         replacement=={"scenario":"PAY-02","position":3,"original_project":OLD_PROJECT,"new_project":NEW_PROJECT,"replacement_authorized":True},
         "Wrong recovery authorization")
    source=Path(rec["source_campaign"]).resolve()
    need(source.parent==out.parent and source!=out,"Wrong source campaign")
    plan=r.verify_plan(out)
    need(rec["plan_sha256"]==sha(out/"readiness-plan.json")==sha(source/"readiness-plan.json") and
         sha(out/"readiness-plan.sha256")==sha(source/"readiness-plan.sha256"),"Original plan changed")
    for pos in (1,2):
        n=case_name(pos);expected=rec["carried_forward"][n]
        for folder in (source,out):
            need(verify_completed(folder/n,pos,rec["plan_sha256"],plan["schedule"][pos-1]["project"])==expected,"Carried evidence changed")
    need(verify_interrupted(source/case_name(3),rec["plan_sha256"])==rec["interrupted"],"Interrupted evidence changed")
    need(not b.docker("ps","-q","--filter",f"label=com.docker.compose.project={OLD_PROJECT}").strip(),"Interrupted project restarted")
    need(set(b.docker("ps","-aq","--filter",f"label=com.docker.compose.project={OLD_PROJECT}").split())==set(rec["old_container_ids"]),"Interrupted containers changed")
    return plan,rec,digest
def audit_prefix(out,plan,rec,digest,require_all=False):
    ids={rec["interrupted"][k] for k in ("order_id","warmup_order_id")}
    completed=[]
    incomplete=False
    for i in range(1,10):
        path=out/case_name(i)
        if not path.exists():incomplete=True;continue
        need(not incomplete,"Nonsequential recovery cases")
        project=NEW_PROJECT if i==3 else plan["schedule"][i-1]["project"]
        result=verify_completed(path,i,rec["plan_sha256"],project)
        if i==3:
            m=read(path/"case-manifest.json")
            need(m["recovery_record_sha256"]==digest and m["original_project"]==OLD_PROJECT,"Replacement recovery provenance missing")
        current={result[k] for k in ("order_id","warmup_order_id")}
        need(not current&ids,"Duplicate order identity across attempts")
        ids|=current;completed.append(case_name(i))
    need(not require_all or len(completed)==9,"Not all nine cases passed")
    return completed
def run(args,r,b):
    out=args.output.resolve()
    need(args.authorize_readiness,"Explicit readiness authorization required")
    plan,rec,digest=validate(out,r,b)
    completed=audit_prefix(out,plan,rec,digest)
    need(len(completed)>=2 and len(completed)<9 and args.scenario==ORDER[len(completed)],"Only next unattempted case allowed")
    if args.scenario=="PAY-02":
        import adapter
        need(Path(adapter.__file__).resolve().parent==KIT,"Wrong recovery adapter")
        adapter.run(argparse.Namespace(campaign=str(out),scenario=args.scenario,authorize_readiness=True,recovery_digest=digest))
    else:r.run(argparse.Namespace(campaign=str(out),scenario=args.scenario,authorize_readiness=True))
    plan,rec,digest=validate(out,r,b)
    completed=audit_prefix(out,plan,rec,digest)
    print(json.dumps({"completed_cases":completed,"formal_analysis_eligible":False},indent=2))
def audit(args,r,b):
    out=args.output.resolve();plan,rec,digest=validate(out,r,b)
    completed=audit_prefix(out,plan,rec,digest,require_all=True)
    record={"audit_passed":True,"cases":completed,"carried_forward":2,"newly_executed":7,
        "interrupted_attempt_retained":True,"formal_analysis_eligible":False,"reference_labels_assigned":0,
        "recovery_record_sha256":digest,"plan_sha256":rec["plan_sha256"]}
    write(out/"recovery-audit.json",record)
    print(json.dumps(record,indent=2));print("RECOVERED NINE-CASE READINESS: PASS")
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--original-kit",required=True,type=Path)
    sub=p.add_subparsers(dest="action",required=True)
    a=sub.add_parser("prepare");a.add_argument("--source",required=True,type=Path);a.add_argument("--output",required=True,type=Path);a.add_argument("--authorize-recovery",action="store_true")
    a=sub.add_parser("run");a.add_argument("--output",required=True,type=Path);a.add_argument("--scenario",required=True,choices=ORDER);a.add_argument("--authorize-readiness",action="store_true")
    a=sub.add_parser("audit");a.add_argument("--output",required=True,type=Path)
    args=p.parse_args()
    try:
        r,b=load_modules(args.original_kit.resolve())
        if args.action=="prepare":
            # Original existing lock, do not create or alter prior campaign contents.
            with (args.source.resolve()/".readiness.lock").open("r") as lock:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);prepare(args,r,b)
        else:
            with (args.output.resolve()/".readiness.lock").open("a") as lock:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                (run if args.action=="run" else audit)(args,r,b)
    except Exception as exc:
        print("PAUSED:",exc,file=sys.stderr);raise SystemExit(1)
if __name__=="__main__":main()
