#!/usr/bin/env python3
"""Live no-bypass qualification. Never a formal transaction or detector comparison."""
import argparse,collections,fcntl,hashlib,json,os,secrets,shutil,sys,time,uuid,runpy
from decimal import Decimal
from pathlib import Path

KIT=Path(__file__).resolve().parent
CASES=[
 ("AUTHORIZE-PRE","AUTHORIZE","BEFORE_COMMIT","SUCCEED","payment-service"),
 ("RESERVE-PRE","RESERVE","BEFORE_COMMIT","SUCCEED","inventory-service"),
 ("SHIP-PRE","SHIP","BEFORE_COMMIT","SUCCEED","shipping-service"),
 ("REFUND-PRE","REFUND","BEFORE_COMMIT","FAIL","payment-service"),
 ("RELEASE-PRE","RELEASE","BEFORE_COMMIT","FAIL","inventory-service"),
 ("AUTHORIZE-POST","AUTHORIZE","AFTER_COMMIT","SUCCEED","payment-service"),
]
INITIAL={"P100":100,"P200":5}
D=("D1","D2","D3","D4","D5")
def need(ok,msg):
    if not ok:raise ValueError(msg)
def read(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def counter(rows):return collections.Counter(rows)
def expected(name):
    effects={
        "AUTHORIZE-PRE":[],
        "RESERVE-PRE":[("AUTHORIZE",10000)],
        "SHIP-PRE":[("AUTHORIZE",10000),("RESERVE","P100",2)],
        "REFUND-PRE":[("AUTHORIZE",10000),("RESERVE","P100",2),("SHIP","FAILED"),("RELEASE","P100",2)],
        "RELEASE-PRE":[("AUTHORIZE",10000),("RESERVE","P100",2),("SHIP","FAILED"),("REFUND",10000)],
        "AUTHORIZE-POST":[("AUTHORIZE",10000)],
    }[name]
    events=["OrderCreated"]
    if name not in {"AUTHORIZE-PRE","AUTHORIZE-POST"}:events+=["PaymentAuthorized"]
    if name in {"SHIP-PRE","REFUND-PRE","RELEASE-PRE"}:events+=["InventoryReserved"]
    if name in {"REFUND-PRE","RELEASE-PRE"}:events+=["ShipmentFailed"]
    if name=="REFUND-PRE":events+=["InventoryReleased"]
    if name=="RELEASE-PRE":events+=["PaymentRefunded"]
    return {"effects":counter(effects),"events":counter(events),
            "payment":None if name.startswith("AUTHORIZE") else ("REFUNDED" if name=="RELEASE-PRE" else "AUTHORIZED"),
            "reservation":name in {"SHIP-PRE","RELEASE-PRE"},
            "shipment":"FAILED" if name in {"REFUND-PRE","RELEASE-PRE"} else None,
            "stock":{"P100":98 if name in {"SHIP-PRE","RELEASE-PRE"} else 100,"P200":5}}
def local_checks(name,state,stock,order_id):
    ex=expected(name)
    pay=state["payments"];res=state["reservations"];ship=state["shipments"]
    return {
       "single_correlated_order":len(state["orders"])==1 and state["orders"][0]["id"]==order_id and state["order_id"]==order_id,
       "payment":not pay if ex["payment"] is None else len(pay)==1 and pay[0]["order_id"]==order_id and pay[0]["status"]==ex["payment"] and Decimal(str(pay[0]["amount"]))==Decimal("100.00"),
       "reservation":not res if not ex["reservation"] else len(res)==1 and res[0]["order_id"]==order_id and res[0]["product_id"]=="P100" and res[0]["quantity"]==2,
       "shipment":not ship if ex["shipment"] is None else len(ship)==1 and ship[0]["order_id"]==order_id and ship[0]["status"]==ex["shipment"],
       "stock":stock==ex["stock"]
    }
def verify_qualification_inputs(campaign,replay,r,b):
    plan=r.verify_plan(campaign)
    # Recheck replay summary and its per-case binding to the retained case seals.
    report=read(replay/"replay-summary.json")
    need(report["phase"]=="readiness-replay-only" and report["formal_analysis_eligible"] is False and
         report["frozen_protocol_sha256"]==r.PROTOCOL_SHA and report["readiness_cases_replayed"]==9 and
         report["detector_evidence_complete_all_cases"] is True and report["reference_labels_assigned"]==0,
         "Readiness replay not complete")
    need([x["scenario"] for x in report["rows"]]==list(r.ORDER),"Unexpected replay rows")
    for pos,scenario in enumerate(r.ORDER,1):
        case=campaign/f"{pos:02d}-{scenario}"
        b.verify_sums(case)
        s=read(case/"readiness-summary.json")
        detail=read(replay/f"{pos:02d}-{scenario}.json")
        need(s["readiness_passed"] is True and s["formal_analysis_eligible"] is False and
             detail["case_seal_sha256"]==sha(case/"SHA256SUMS") and detail["scenario"]==scenario,
             "Readiness/replay correlation mismatch")
        row=report["rows"][pos-1]
        need(all(row["complete_eligibility"].get(d) is True for d in D) and not row["detector_errors"] and
             row["kafka_integrity"] is True and row["reference_label_assigned"] is False,"Replay incomplete")
    return plan
def prepare(args,r,b):
    campaign=args.campaign.resolve();replay=args.replay.resolve();out=args.output.resolve()
    need(not out.exists(),"Output already exists")
    plan=verify_qualification_inputs(campaign,replay,r,b)
    need(not any(out.is_relative_to(p.resolve()) for p in (campaign,replay,Path(plan["app"]),Path(plan["research_root"]),Path(plan["integration"]))),"Write outside original/readiness trees")
    out.mkdir(parents=True,mode=0o700)
    spec={"phase":"boundary-qualification-only","formal_analysis_eligible":False,
          "readiness_campaign":str(campaign),"replay":str(replay),
          "readiness_plan_sha256":sha(campaign/"readiness-plan.json"),"replay_summary_sha256":sha(replay/"replay-summary.json"),
          "kit_sha256":sha(KIT/"SHA256SUMS"),"readiness_kit_sha256":sha(Path(r.__file__).parent/"SHA256SUMS"),
          "cases":[{"position":i+1,"name":n,"kind":k,"mode":m,"carrier_policy":c,"service":s,"project":f"{r.BASE_PROJECT}-b{i+1:02d}"} for i,(n,k,m,c,s) in enumerate(CASES)],
          "observation_seconds":60,"quantity":2,"unit_price_cents":5000,
          "fault_injection_disabled":True,"reference_label_assigned":False}
    b.write(out/"boundary-plan.json",spec)
    with (out/"boundary-plan.sha256").open("x") as f:
        f.write(sha(out/"boundary-plan.json")+"\n");f.flush();os.fsync(f.fileno())
    print("BOUNDARY QUALIFICATION PREPARATION: PASS — no transactions submitted")
def create_case(out,spec,plan,row,r,b):
    case=out/f'{row["position"]:02d}-{row["name"]}'
    need(not case.exists(),"Existing case; preserve and review, no retry")
    case.mkdir(mode=0o700);authority=case/"authority";authority.mkdir(mode=0o700)
    integration=Path(plan["integration"]);Ledger=b.backend(integration)
    lid="boundary-"+uuid.uuid4().hex
    Ledger.create(authority/"ledger.sqlite",lid,INITIAL,row["carrier_policy"])
    b.write(case/"initial-witness-snapshot.json",Ledger(authority/"ledger.sqlite").snapshot())
    # Copy the test-only wrapper to a sealed case path before exposing it to the container.
    wrapper=case/"failure_gate.py";shutil.copyfile(KIT/"failure_gate.py",wrapper)
    need(sha(wrapper)==sha(KIT/"failure_gate.py"),"Gate source differs")
    cfg=b.render(Path(plan["app"]),integration,authority,lid)
    cfg["name"]=row["project"]
    for svc,rec in plan["images"].items():
        service=cfg["services"][svc];service.pop("build",None);service["image"]=rec["image"];service["pull_policy"]="never"
    gate=cfg["services"]["witness"]
    gate["command"]=["python","-B","/opt/failure_gate.py","--db","/ledger/ledger.sqlite","--log","/ledger/denials.jsonl",
                     "--kind",row["kind"],"--mode",row["mode"]]
    gate["environment"]["PYTHONPATH"]="/opt/witness"
    gate["volumes"].append({"type":"bind","source":str(wrapper),"target":"/opt/failure_gate.py","read_only":True})
    b.write(case/"compose.json",cfg)
    with os.fdopen(os.open(case/"private.env",os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"w") as f:
        f.write("WITNESS_APP_TOKEN="+secrets.token_urlsafe(32)+"\nWITNESS_DB_PASSWORD="+secrets.token_urlsafe(32)+"\n")
    b.write(case/"jar-checksums.json",plan["jars"])
    data={**row,"integration":plan["integration"],"app":plan["app"],"ledger_id":lid,
          "kafka_cluster_id":b.cluster_id(lid),"expected_stock":INITIAL,"customer_id":str(uuid.uuid4()),
          "boundary_plan_sha256":sha(out/"boundary-plan.json"),"compose_sha256":sha(case/"compose.json"),"gate_sha256":sha(wrapper),
          "formal_analysis_eligible":False}
    b.write(case/"case-manifest.json",data)
    return case,data,cfg
def outbox(case,oid,b):
    oid=str(uuid.UUID(oid))
    return {db:json.loads(b.sql(case,db,"SELECT COALESCE(json_agg(row_to_json(t)),'[]'::json) FROM (SELECT id,aggregate_id,type,published_at FROM outbox WHERE aggregate_id='"+oid+"'::uuid ORDER BY id) t;")) for db in ("orders_db","payments_db","inventory_db","shipping_db")}
def types_outbox(rows):
    return counter(x["type"].split(".")[-1] for v in rows.values() for x in v)
def dlt_deltas(before,after):
    x=before["dlt"];y=after["dlt"]
    need(set(x)==set(y) and bool(x),"DLT partition coverage changed")
    return {k:y[k]["high"]-x[k]["high"] for k in x}
def logs_and_stop(case,b):
    logs=case/"application-logs";logs.mkdir()
    for svc in b.APP_SERVICES+("witness",):
        (logs/(svc+".log")).write_text(b.compose(case,"logs","--no-color",svc))
    b.compose(case,"stop","-t","30",*b.APP_SERVICES,capture=False,timeout=240)
    b.compose(case,"stop","-t","15","witness",capture=False,timeout=120)
def run(args,r,b):
    out=args.output.resolve();need(args.authorize_boundary,"Explicit boundary authorization required")
    spec=read(out/"boundary-plan.json")
    need(sha(out/"boundary-plan.json")== (out/"boundary-plan.sha256").read_text().strip(),"Plan checksum changed")
    need(spec["phase"]=="boundary-qualification-only" and spec["formal_analysis_eligible"] is False and spec["kit_sha256"]==sha(KIT/"SHA256SUMS") and spec["readiness_kit_sha256"]==sha(Path(r.__file__).parent/"SHA256SUMS"),"Unexpected plan or kit")
    campaign=Path(spec["readiness_campaign"]);replay=Path(spec["replay"])
    need(sha(campaign/"readiness-plan.json")==spec["readiness_plan_sha256"] and sha(replay/"replay-summary.json")==spec["replay_summary_sha256"],"Preparation inputs changed")
    plan=r.verify_plan(campaign)
    row=next(x for x in spec["cases"] if x["name"]==args.case)
    for prior in spec["cases"][:row["position"]-1]:
        p=out/f'{prior["position"]:02d}-{prior["name"]}'
        b.verify_sums(p)
        need(read(p/"boundary-summary.json")["qualification_passed"] is True,"Prior case not qualified")
    need(row["project"]==f"{r.BASE_PROJECT}-b{row['position']:02d}","Wrong corrected boundary project")
    r.no_other_witness();b.PROJECT=row["project"];b.project_empty()
    # Check all host ports using the known prior project template before creating an attempt.
    for a in range(30):
        try:b.verify_ports(campaign/"02-CMP-01");break
        except RuntimeError as exc:
            if "Host port unavailable" not in str(exc) or a==29:raise
            time.sleep(5)
    case,data,cfg=create_case(out,spec,plan,row,r,b)
    try:
        b.resource(case);b.compose(case,"config","--quiet")
        b.write(case/"case-started.json",{"at":b.now(),"formal_analysis_eligible":False})
        b.compose(case,"up","-d","--no-build","--pull","never",capture=False,timeout=600)
        pre=b.check_all(case,data);r.verify_runtime(case,plan,data,cfg,pre)
        # Verify effective witness command and read-only wrapper mount.
        wid=pre["containers"]["witness"]["container_id"]
        actual=json.loads(b.docker("inspect","-f","{{json .Config.Cmd}}",wid))
        need(actual==cfg["services"]["witness"]["command"],"Actual gate command differs")
        need(b.docker("exec",wid,"sha256sum","/opt/failure_gate.py").split()[0]==data["gate_sha256"],"Mounted gate differs")
        need(any(x["destination"]=="/opt/failure_gate.py" and x["read_write"] is False for x in pre["containers"]["witness"]["mounts"]),"Gate not read-only")
        b.write(case/"preflight.json",pre)
        r.patch_collectors(case,plan)
        runid=str(uuid.uuid4())
        need(r.collect(case,plan,"collect_operational.py",runid,"--phase","before"),"Baseline collector failed")
        print("Submitting one isolated boundary qualification order",flush=True)
        intent,oid,start=r.send(case,"target",data["customer_id"],2,5000,row["carrier_policy"])
        b.write(case/"target-correlation.json",{"collector_run_id":runid,"attempt_id":intent["attempt_id"],"order_id":oid})
        ob=r.observed(case,"target",oid,start,60)
        Ledger=b.backend(Path(data["integration"]));ledger=Ledger(case/"authority/ledger.sqlite")
        deadline=ledger.snapshot();b.write(case/"witness-at-deadline.json",deadline)
        for name,run,opts in [("collect_state.py",runid,("--order-id",oid)),("collect_kafka.py",runid+"-kafka",()),("collect_operational.py",runid,("--phase","after"))]:
            need(r.collect(case,plan,name,run,*opts),"Collector failed: "+name)
        root=case/"evidence"/runid;k=case/"evidence"/(runid+"-kafka")
        state=read(root/f"state-{oid}.json");events=[json.loads(line) for line in (k/"events.jsonl").read_text().splitlines() if line.strip()]
        ki_src=Path(plan["research_root"])/"experiments/kafka_integrity.py"
        need(sha(ki_src)==plan["frozen_source_verified"]["experiments/kafka_integrity.py"],"Kafka verifier changed")
        ki=runpy.run_path(str(ki_src))["evaluate"](events,read(k/"summary.json"),read(k/"offset-boundaries.json"))
        b.write(case/"kafka-integrity.json",ki)
        ending=b.check_all(case,data,wait=False,pristine=False);r.verify_runtime(case,plan,data,cfg,ending);b.write(case/"environment-after.json",ending)
        boxes=outbox(case,oid,b);b.write(case/"target-outbox.json",boxes)
        pending=r.outbox_pending(case);b.write(case/"outbox-pending.json",pending)
        lag=r.check_groups(case,"after");b.write(case/"consumer-lag-summary.json",lag)
        delta=dlt_deltas(read(root/"operational-before.json"),read(root/"operational-after.json"));b.write(case/"dlt-deltas.json",delta)
        settle=ledger.snapshot();b.write(case/"witness-before-close.json",settle)
        logs_and_stop(case,b)
        closed=ledger.snapshot();b.write(case/"witness-closed.json",closed)
        denied=case/"authority/denials.jsonl"
        records=[json.loads(line) for line in denied.read_text().splitlines() if line.strip()] if denied.exists() else []
        b.write(case/"boundary-denials.json",records)
        # State and outbox must not change between collection and application shutdown.
        boxes_closed=outbox(case,oid,b);b.write(case/"target-outbox-after-stop.json",boxes_closed)
        stock_closed=b.db_stock(case);b.write(case/"stock-after-stop.json",stock_closed)
        q=f"order_id = '{str(uuid.UUID(oid))}'::uuid"
        def table(db,table,cond):return json.loads(b.sql(case,db,f"SELECT COALESCE(json_agg(row_to_json(t)),'[]'::json) FROM (SELECT * FROM {table} WHERE {cond}) t;"),parse_float=str)
        state_closed={"order_id":oid,"orders":table("orders_db","orders",f"id = '{oid}'::uuid"),
                     "order_items":table("orders_db","order_items",q),"payments":table("payments_db","payments",q),
                     "reservations":table("inventory_db","reservations",q),"shipments":table("shipping_db","shipments",q)}
        b.write(case/"state-after-stop.json",state_closed)
        b.compose(case,"stop","-t","20",capture=False,timeout=240)
        need(not b.docker("ps","-q","--filter",f"label=com.docker.compose.project={b.PROJECT}").strip(),"Project not stopped")
        from witness.ledger import verify_snapshot,canonical
        replayed=verify_snapshot(closed)
        target_events=counter(x["event_type"] for x in events if x.get("order_id")==oid)
        ex=expected(row["name"]);actual_effects=r.effects(closed,oid)
        matching_receipts=[x for x in closed["entries"] if x["command"]["kind"]==row["kind"] and x["command"]["order_id"]==oid]
        expected_hash=matching_receipts[0]["receipt_sha256"] if len(matching_receipts)==1 else None
        expected_seq=matching_receipts[0]["sequence"] if len(matching_receipts)==1 else None
        expected_cmd={"order_id":oid,"kind":row["kind"],"operation_id":oid+":"+row["kind"]+(":P100" if row["kind"] in {"RESERVE","RELEASE"} else "")}
        if row["kind"] in {"AUTHORIZE","REFUND"}:expected_cmd["amount_cents"]=10000
        if row["kind"] in {"RESERVE","RELEASE"}:expected_cmd.update(product_id="P100",quantity=2)
        post=row["mode"]=="AFTER_COMMIT"
        denial_verified=bool(records) and all(x["mode"]==row["mode"] and x["command"]==expected_cmd and
            x["command_sha256"]==hashlib.sha256(canonical(expected_cmd)).hexdigest() and
            x["committed_receipt_sha256"]==(expected_hash if post else None) and
            x["committed_sequence"]==(expected_seq if post else None) for x in records)
        witness_log=(case/"application-logs/witness.log").read_text()
        responses_503=witness_log.count('POST /effects HTTP/1.1" 503')
        status=ob["order"]["status"]
        expected_order_status=(status=="CANCELLED") if row["kind"] in {"REFUND","RELEASE"} else status not in {"CONFIRMED","CANCELLED"}
        checks={"failure_requests_observed":denial_verified,"http_503_observed":responses_503>=len(records)>0,
                "client_status_not_false_success":expected_order_status and len(state_closed["orders"])==1 and state_closed["orders"][0]["status"]==status,"blocked_effect_commit_policy":len(matching_receipts)==(1 if post else 0),
                "expected_effects":actual_effects==ex["effects"],"no_foreign_receipts":all(x["command"]["order_id"]==oid for x in closed["entries"]),
                "witness_stable":deadline==settle==closed,
                "stock_reconciled":ending["stock"]==stock_closed==replayed["stock"],
                "local_state_stable":all(sorted(state[t],key=lambda x:json.dumps(x,sort_keys=True,default=str))==sorted(state_closed[t],key=lambda x:json.dumps(x,sort_keys=True,default=str)) for t in ("orders","order_items","payments","reservations","shipments")),
                "outbox_stable":boxes==boxes_closed,"outbox_events":types_outbox(boxes_closed)==ex["events"],
                "kafka_integrity":ki["verified"],"kafka_events":target_events==ex["events"],
                "dlt_expected_service":sum(v for k,v in delta.items() if k.startswith(row["service"]+".DLT:"))>=1 and all(v==0 for k,v in delta.items() if not k.startswith(row["service"]+".DLT:")),
                "outbox_drained":not any(pending.values()),"consumer_groups_drained":lag["all_groups_seen"] and lag["all_numeric_lags_zero"],
                "observation_deadline":ob["sample_started_seconds"]>=60,
                **{"local_"+k:v for k,v in local_checks(row["name"],state_closed,stock_closed,oid).items()}}
        summary={"phase":"boundary-qualification-only","case":row["name"],"mode":row["mode"],"blocked_operation":row["kind"],"order_id":oid,
                 "denial_count":len(records),"observed_http_503_count":responses_503,"committed_blocked_operation_receipts":len(matching_receipts),"terminal_status_observed":ob["order"]["status"],
                 "checks":checks,"witness_effects":r.rows(actual_effects),"target_events":dict(target_events),
                 "formal_analysis_eligible":False,"reference_label_assigned":False,"qualification_passed":all(checks.values()),
                 "scope":"Specific live persistent HTTP 503 test; no general proof of absence of bypass or real settlement"}
        b.write(case/"boundary-summary.json",summary);r.seal(case)
        print(json.dumps(summary,indent=2))
        need(summary["qualification_passed"],"Boundary qualification failed; preserve and review")
        print(row["name"]+" BOUNDARY QUALIFICATION: PASS — NOT FORMAL DATA")
    except BaseException as exc:
        if not (case/"boundary-summary.json").exists():b.write(case/"case-error.json",{"at":b.now(),"type":type(exc).__name__,"message":str(exc),"formal_analysis_eligible":False,"automatic_retry":False})
        raise
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--readiness-kit",type=Path,required=True)
    sub=p.add_subparsers(dest="action",required=True)
    a=sub.add_parser("prepare");a.add_argument("--campaign",required=True,type=Path);a.add_argument("--replay",required=True,type=Path);a.add_argument("--output",required=True,type=Path)
    a=sub.add_parser("run");a.add_argument("--output",required=True,type=Path);a.add_argument("--case",choices=[x[0] for x in CASES],required=True);a.add_argument("--authorize-boundary",action="store_true")
    args=p.parse_args()
    sys.path.insert(0,str(args.readiness_kit.resolve()))
    import deployment_base as b
    import readiness as r
    need(Path(r.__file__).resolve().parent==args.readiness_kit.resolve() and Path(b.__file__).resolve().parent==args.readiness_kit.resolve(),"Wrong readiness modules")
    b.verify_sums(args.readiness_kit.resolve());b.verify_sums(KIT)
    if args.action=="prepare":prepare(args,r,b)
    else:
        with (args.output.resolve()/".boundary.lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);run(args,r,b)
if __name__=="__main__":main()
