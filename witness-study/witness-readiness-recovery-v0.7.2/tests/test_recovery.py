import argparse
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock,patch
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import recovery as r

def put(p,obj):
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(obj))
def make_seal(p):
    (p/"SHA256SUMS").write_text("".join(f"{r.sha(f)}  {f.relative_to(p)}\n" for f in sorted(p.rglob("*")) if f.is_file() and f.name not in ("SHA256SUMS","private.env") and "authority" not in f.relative_to(p).parts))
def completed(p,i,digest,project=None,oid=None):
    project=project or f"order-saga-witness-dlt-r{i:02d}"
    oid=oid or f"order-{i}"
    put(p/"case-manifest.json",{"position":i,"scenario":r.ORDER[i-1],"project":project,"plan_sha256":digest,"formal_analysis_eligible":False})
    put(p/"readiness-summary.json",{"scenario":r.ORDER[i-1],"order_id":oid,"readiness_passed":True,"project_stopped":True,"formal_analysis_eligible":False,"reference_verdict":"NOT_ASSIGNED"})
    put(p/"target/accepted.json",{"http_status":201,"order_id":oid})
    put(p/"warmup/accepted.json",{"http_status":201,"order_id":f"warm-{i}"})
    make_seal(p)
def interrupted(p,digest):
    put(p/"case-manifest.json",{"position":3,"scenario":"PAY-02","project":r.OLD_PROJECT,"plan_sha256":digest,"formal_analysis_eligible":False})
    put(p/"case-error.json",{"error_type":"CalledProcessError","message":"docker inspect .Config.Env failed","automatic_retry":False,"formal_analysis_eligible":False})
    put(p/"target/request.json",{"anything":"request"});put(p/"target/response.json",{"orderId":"failed-order"})
    req=r.sha(p/"target/request.json");res=r.sha(p/"target/response.json")
    put(p/"target/submission-started.json",{"request_sha256":req})
    put(p/"target/accepted.json",{"http_status":201,"order_id":"failed-order","accepted_at":"timestamp","request_sha256":req,"response_sha256":res})
    put(p/"warmup/accepted.json",{"http_status":201,"order_id":"failed-warm"})
    put(p/"target-correlation.json",{"order_id":"failed-order"})
    for rel in ("target/observation-60.json","target/witness-at-deadline.json","collector-status.json","collection-readiness.json"):put(p/rel,{})
    (p/"private.env").write_text("do not copy")
    put(p/"authority/private.json",{"private":True})
class Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.source=self.root/"old";self.source.mkdir();self.out=self.root/"new"
        self.plan={"schedule":[{"position":i,"scenario":s,"project":f"order-saga-witness-dlt-r{i:02d}"} for i,s in enumerate(r.ORDER,1)]}
        put(self.source/"readiness-plan.json",self.plan);self.digest=r.sha(self.source/"readiness-plan.json")
        (self.source/"readiness-plan.sha256").write_text(self.digest+"\n")
        for i in (1,2):completed(self.source/r.case_name(i),i,self.digest)
        interrupted(self.source/r.case_name(3),self.digest)
        self.rm=Mock();self.rm.BASE_PROJECT="order-saga-witness-dlt";self.rm.verify_plan.return_value=self.plan
        self.b=Mock();self.b.BASE_PROJECT=self.rm.BASE_PROJECT
        def docker(*args):
            return "\n".join(f"id{i}" for i in range(11)) if args[:2]==("ps","-aq") else ""
        self.b.docker.side_effect=docker
        self.args=argparse.Namespace(source=self.source,output=self.out,authorize_recovery=True)
    def prep(self):r.prepare(self.args,self.rm,self.b)
    def test_prepare_and_validate(self):
        before=r.inventory(self.source)
        self.prep()
        plan,rec,digest=r.validate(self.out,self.rm,self.b)
        self.assertEqual(r.audit_prefix(self.out,plan,rec,digest),["01-CTRL-01","02-CMP-01"])
        self.assertEqual(r.inventory(self.source),before)
        self.assertFalse((self.out/"03-PAY-02").exists())
        self.assertFalse((self.out/"01-CTRL-01/private.env").exists())
        self.assertEqual(r.sha(self.out/"readiness-plan.json"),self.digest)
    def test_interrupted_order_duplicate_rejected(self):
        self.prep()
        p=self.out/"03-PAY-02";completed(p,3,self.digest,r.NEW_PROJECT,"failed-order")
        m=r.read(p/"case-manifest.json");m.update(recovery_record_sha256=r.sha(self.out/"recovery-record.json"),original_project=r.OLD_PROJECT);put(p/"case-manifest.json",m);make_seal(p)
        plan,rec,digest=r.validate(self.out,self.rm,self.b)
        with self.assertRaisesRegex(RuntimeError,"Duplicate order"):r.audit_prefix(self.out,plan,rec,digest)
    def test_wrong_project_rejected(self):
        self.prep();completed(self.out/"03-PAY-02",3,self.digest)
        plan,rec,digest=r.validate(self.out,self.rm,self.b)
        with self.assertRaisesRegex(RuntimeError,"Case identity"):r.audit_prefix(self.out,plan,rec,digest)
    def test_original_interruption_tamper(self):
        self.prep();put(self.source/"03-PAY-02/target/observation-60.json",{"changed":True})
        with self.assertRaisesRegex(RuntimeError,"Interrupted evidence changed"):r.validate(self.out,self.rm,self.b)
    def test_fresh_path_required(self):
        self.prep()
        with self.assertRaisesRegex(RuntimeError,"fresh sibling"):self.prep()
    def test_partial_replacement_blocks(self):
        self.prep();(self.out/"03-PAY-02").mkdir()
        plan,rec,digest=r.validate(self.out,self.rm,self.b)
        with self.assertRaisesRegex(RuntimeError,"Missing/unsafe"):r.audit_prefix(self.out,plan,rec,digest)
    def test_passed_case_tamper(self):
        self.prep();put(self.out/"01-CTRL-01/readiness-summary.json",{})
        with self.assertRaisesRegex(RuntimeError,"Evidence digest mismatch"):r.validate(self.out,self.rm,self.b)
    def test_wrong_failure_rejected(self):
        put(self.source/"03-PAY-02/case-error.json",{"error_type":"Other","automatic_retry":False,"formal_analysis_eligible":False})
        with self.assertRaisesRegex(RuntimeError,"Interruption differs"):self.prep()
    def test_authorization_required(self):
        self.args.authorize_recovery=False
        with self.assertRaisesRegex(RuntimeError,"authorization"):self.prep()
    def test_equivalent_parent_alias(self):
        self.prep()
        alias=self.root/"alias"
        alias.symlink_to(self.root.resolve(),target_is_directory=True)
        plan,rec,digest=r.validate(alias/"new",self.rm,self.b)
        self.assertEqual(rec["recovery_campaign"],str(self.out.resolve()))
        self.assertEqual(r.audit_prefix(self.out,plan,rec,digest),["01-CTRL-01","02-CMP-01"])
    def test_different_directory_rejected(self):
        import shutil
        self.prep()
        different=self.root/"different"
        shutil.copytree(self.out,different)
        with self.assertRaisesRegex(RuntimeError,"Wrong recovery authorization"):
            r.validate(different,self.rm,self.b)
    def test_full_audit(self):
        self.prep();d=r.sha(self.out/"recovery-record.json")
        p=self.out/"03-PAY-02";completed(p,3,self.digest,r.NEW_PROJECT)
        m=r.read(p/"case-manifest.json");m.update(recovery_record_sha256=d,original_project=r.OLD_PROJECT);put(p/"case-manifest.json",m);make_seal(p)
        for i in range(4,10):completed(self.out/r.case_name(i),i,self.digest)
        r.audit(self.args,self.rm,self.b)
        self.assertTrue(r.read(self.out/"recovery-audit.json")["audit_passed"])
if __name__=="__main__":unittest.main()
