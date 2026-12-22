#!/usr/bin/env python3
"""Isolated one-case-per-project readiness, not the supplemental formal campaign."""
import argparse, collections, hashlib, json, os, re, secrets, shutil, subprocess, sys, time
import uuid, urllib.request, runpy, fcntl
from pathlib import Path
import deployment_base as b

KIT=Path(__file__).resolve().parent
ORDER=("CTRL-01","CMP-01","PAY-02","INV-02","PAY-00","PAY-01","PAY-03","INV-01","CTRL-02")
CANCEL={"CTRL-01","CMP-01"}
FAULTS={"PAY-01","PAY-02","PAY-03","INV-01","INV-02","CMP-01"}
PROTOCOL_SHA="72b94746b539f37b3809aecbfcf5ecfa47a564aa5fb86928af1a2d3c08c9cea5"
COLLECTORS=("collect_operational.py","collect_kafka.py","collect_state.py","collect_trace.py")
BASE_PROJECT=b.BASE_PROJECT
INITIAL={"P100":100,"P200":5}
QUANTITY=2; PRICE_CENTS=5000; DELTA_CENTS=1000; QDELTA=1
need=b.need; write=b.write; sha=b.sha; now=b.now

def read(p):return json.loads(Path(p).read_text())

def verify_frozen(root):
    protocol=root/"experiments/campaigns/formal-001/frozen-protocol.json"
    need(sha(protocol)==PROTOCOL_SHA,"Original frozen protocol differs; stop")
    frozen=read(protocol)["implementation_sha256"]
    paths=[f"experiments/{n}" for n in (*COLLECTORS,"kafka_integrity.py")]
    # Verify available frozen detector/oracle and their original supporting implementation.
    paths+=sorted(p for p in frozen if p.startswith(("detectors/","oracle/")) and p.endswith(".py"))
    for p in paths:
        need(p in frozen and sha(root/p)==frozen[p],"Frozen code mismatch: "+p)
    python=root/".venv/bin/python"
    need(python.is_file(),"Research .venv Python unavailable")
    b.call([python,"-c","import requests, confluent_kafka, fastavro"])
    return {p:frozen[p] for p in paths}

def image_records(smoke):
    final=read(smoke/"smoke/environment-after.json")
    jars=read(smoke/"jar-checksums.json")
    need(final["project"]==BASE_PROJECT and set(final["containers"])==b.REQUIRED,"Unexpected smoke services")
    result={}
    for svc,rec in final["containers"].items():
        tag=b.docker("inspect","-f","{{.Config.Image}}",rec["container_id"]).strip()
        iid=b.docker("image","inspect","-f","{{.Id}}",tag).strip()
        need(iid==rec["image_id"],"Smoke image/tag identity changed: "+svc)
        if svc in b.APP_SERVICES:
            need(rec["jar_sha256"]==jars[svc]["sha256"],"Smoke JAR mismatch: "+svc)
        result[svc]={"image":tag,"image_id":iid}
    return result,jars

def prepare(args):
    root,app,integration,smoke,campaign=(Path(getattr(args,k)).expanduser().resolve() for k in ("research_root","app","integration","smoke_run","campaign"))
    need(not campaign.exists(),"Readiness directory already exists")
    need(not any(campaign.is_relative_to(p) for p in (root,app,integration,smoke)),"Use separate readiness directory")
    source=b.verify_application(app,integration)
    frozen=verify_frozen(root)
    summary=read(smoke/"smoke/smoke-summary.json")
    need(summary.get("smoke_passed") is True and summary.get("formal_analysis_eligible") is False,"Smoke must pass first")
    previous=read(smoke/"deployment.json")
    need(previous["source"]==source and previous["app"]==str(app) and previous["integration"]==str(integration),"Smoke source mismatch")
    Ledger=b.backend(integration)
    snapshot=Ledger(smoke/"authority/ledger.sqlite").snapshot()
    need(snapshot==read(smoke/"smoke/witness-snapshot.json"),"Smoke ledger changed after capture")
    images,jars=image_records(smoke)
    campaign.mkdir(parents=True,mode=0o700)
    plan={"created_at":now(),"phase":"supplemental-readiness-only","formal_analysis_eligible":False,
          "research_root":str(root),"app":str(app),"integration":str(integration),
          "smoke_run":str(smoke),"smoke_summary_sha256":sha(smoke/"smoke/smoke-summary.json"),
          "smoke_witness_sha256":snapshot["snapshot_sha256"],
          "original_protocol_sha256":PROTOCOL_SHA,"frozen_source_verified":frozen,
          "source":source,"images":images,"jars":jars,
          "quantity":QUANTITY,"unit_price_cents":PRICE_CENTS,"monetary_delta_cents":DELTA_CENTS,
          "quantity_delta":QDELTA,"warmup_quantity":1,"warmup_price_cents":1000,"early_seconds":15,
          "final_seconds":60,"shipping_delay_ms":25000,
          "schedule":[{"position":i+1,"scenario":s,"project":f"{BASE_PROJECT}-r{i+1:02d}",
                       "carrier_policy":"FAIL" if s in CANCEL else "SUCCEED"} for i,s in enumerate(ORDER)]}
    write(campaign/"readiness-plan.json",plan)
    with (campaign/"readiness-plan.sha256").open("x") as f:
        f.write(sha(campaign/"readiness-plan.json")+"\n"); f.flush(); os.fsync(f.fileno())
    print(json.dumps({"cases":9,"first_scenario":ORDER[0],"smoke_preserved":True,
                      "image_ids_verified":len(images),"frozen_files_verified":len(frozen),
                      "plan_sha256":sha(campaign/"readiness-plan.json"),"formal_analysis_eligible":False},indent=2))
    print("NINE-CASE READINESS PREPARATION: PASS — no transactions submitted")

def verify_plan(campaign):
    need(sha(campaign/"readiness-plan.json")== (campaign/"readiness-plan.sha256").read_text().strip(),"Readiness plan checksum differs")
    plan=read(campaign/"readiness-plan.json")
    need(plan["phase"]=="supplemental-readiness-only" and plan["formal_analysis_eligible"] is False,"Not readiness")
    need([r["scenario"] for r in plan["schedule"]]==list(ORDER),"Schedule changed")
    need(b.verify_application(Path(plan["app"]),Path(plan["integration"]))==plan["source"],"Application changed")
    need(verify_frozen(Path(plan["research_root"]))==plan["frozen_source_verified"],"Frozen source changed")
    for svc,rec in plan["images"].items():
        need(b.docker("image","inspect","-f","{{.Id}}",rec["image"]).strip()==rec["image_id"],f"Image changed: {svc}")
    return plan

def no_other_witness():
    b.original_stopped()
    running=b.docker("ps","--format",'{{.Label "com.docker.compose.project"}}').splitlines()
    need(not any(x==b.LEGACY_WITNESS_PREFIX or x.startswith(b.LEGACY_WITNESS_PREFIX+"-") for x in running),
         "Another witness project is running. Stop only that completed project; do not delete evidence.")

def settings(cfg,scenario,customer):
    for svc in b.APP_SERVICES:
        env=cfg["services"][svc]["environment"]
        j=json.loads(env["SPRING_APPLICATION_JSON"])
        r=j["research"]
        if svc=="order-service" and scenario in {"PAY-01","PAY-02","INV-02"}:
            r["fault"]={"enabled":True,"customer-id":customer,"scenario":scenario,
                        "total-delta":"10.00","unit-price-delta":"10.00","quantity-delta":QDELTA}
        if svc=="payment-service" and scenario=="PAY-03":
            r["payment-fault"]={"enabled":True,"customer-id":customer,"scenario":scenario,"amount-delta":"10.00"}
        if svc=="inventory-service" and scenario in {"INV-01","CMP-01"}:
            r["inventory-fault"]={"enabled":True,"target-quantity":QUANTITY,"scenario":scenario,"quantity-delta":QDELTA}
        if svc=="shipping-service" and scenario=="CTRL-02":r["shipping-delay-ms"]=25000
        env["SPRING_APPLICATION_JSON"]=json.dumps(j,separators=(",",":"))
    return cfg

def create_case(campaign,plan,row):
    scenario=row["scenario"]; case=campaign/f"{row['position']:02d}-{scenario}"
    need(not case.exists(),"Case already exists: never replace/retry")
    case.mkdir(mode=0o700); (case/"authority").mkdir(mode=0o700)
    integration=Path(plan["integration"])
    Ledger=b.backend(integration); ledger_id=f"readiness-{uuid.uuid4().hex}"
    Ledger.create(case/"authority/ledger.sqlite",ledger_id,INITIAL,row["carrier_policy"])
    write(case/"initial-witness-snapshot.json",Ledger(case/"authority/ledger.sqlite").snapshot())
    customer=str(uuid.uuid4())
    cfg=settings(b.render(Path(plan["app"]),integration,case/"authority",ledger_id),scenario,customer)
    cfg["name"]=row["project"]
    for svc,rec in plan["images"].items():
        s=cfg["services"][svc];s.pop("build",None);s["image"]=rec["image"];s["pull_policy"]="never"
    write(case/"compose.json",cfg)
    with os.fdopen(os.open(case/"private.env",os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"w") as f:
        f.write("WITNESS_APP_TOKEN="+secrets.token_urlsafe(32)+"\nWITNESS_DB_PASSWORD="+secrets.token_urlsafe(32)+"\n")
    write(case/"jar-checksums.json",plan["jars"])
    data={**row,"app":plan["app"],"integration":plan["integration"],"ledger_id":ledger_id,
          "kafka_cluster_id":b.cluster_id(ledger_id),"expected_stock":INITIAL,"target_customer":customer,
          "plan_sha256":sha(campaign/"readiness-plan.json"),"compose_sha256":sha(case/"compose.json"),
          "initial_snapshot_sha256":sha(case/"initial-witness-snapshot.json"),"formal_analysis_eligible":False}
    write(case/"case-manifest.json",data)
    return case,data,cfg

def verify_runtime(case,plan,data,cfg,report):
    for svc,r in report["containers"].items():
        need(r["image_id"]==plan["images"][svc]["image_id"],"Wrong deployed image: "+svc)
        if svc not in b.APP_SERVICES: continue
        env=dict(x.split("=",1) for x in json.loads(b.docker("inspect","-f","{{json .Config.Env}}",r["container_id"])) if "=" in x)
        need(json.loads(env["SPRING_APPLICATION_JSON"])==json.loads(cfg["services"][svc]["environment"]["SPRING_APPLICATION_JSON"]),"Fault setting differs: "+svc)
    return True

def patch_collectors(case,plan):
    root=Path(plan["research_root"]);files={};folder=case/"collector-source";folder.mkdir()
    for name in COLLECTORS:
        source=root/"experiments"/name; text=source.read_text()
        need(sha(source)==plan["frozen_source_verified"]["experiments/"+name],"Collector integrity changed")
        def rep(old,new):
            nonlocal text
            need(text.count(old)==1,f"Unexpected collector structure: {name} {old}")
            text=text.replace(old,new,1)
        rep("ROOT = Path(__file__).resolve().parents[1]",f"ROOT = Path({str(case)!r})")
        if name=="collect_operational.py":
            rep("http://localhost:9090","http://127.0.0.1:19090");rep("localhost:9092","localhost:19092")
            rep("http://localhost:16686","http://127.0.0.1:26686")
        elif name=="collect_kafka.py":
            rep("http://localhost:8085","http://127.0.0.1:18085");rep("localhost:9092","localhost:19092")
        else:
            rep('APP = Path.home() / "Research/order-saga"' if name=="collect_trace.py" else 'APP = Path.home() / "Research" / "order-saga"',f"APP = Path({str(case)!r})")
            rep('"docker", "compose", "exec", "-T",',
                f'"docker", "compose", "--project-name", {b.PROJECT!r}, "--env-file", {str(case/"private.env")!r}, "-f", {str(case/"compose.json")!r}, "exec", "-T",')
            if name=="collect_trace.py":rep("http://localhost:16686","http://127.0.0.1:26686")
        path=folder/name;compile(text,str(path),"exec");path.write_text(text)
        files[name]={"frozen_sha256":sha(source),"endpoint_adapter_sha256":sha(path)}
    write(case/"collector-provenance.json",files)

def collect(case,plan,name,runid,*args):
    path=case/"collector-source"/name; log=case/"collector-logs";log.mkdir(exist_ok=True)
    # Ensure no environment override can redirect Compose; paths and project explicit.
    env={k:v for k,v in os.environ.items() if not k.startswith("COMPOSE_") and k not in {"WITNESS_APP_TOKEN","WITNESS_DB_PASSWORD"}}
    with (log/(name+"-"+uuid.uuid4().hex[:8]+".log")).open("x") as f:
        proc=subprocess.run([str(Path(plan["research_root"])/".venv/bin/python"),"-B",str(path),"--run-id",runid,*args],
                            cwd=case,stdout=f,stderr=subprocess.STDOUT,env=env,timeout=240)
    return proc.returncode==0

def send(case,role,customer,qty,cents,carrier):
    d=case/role;d.mkdir()
    attempt=str(uuid.uuid4())
    intent={"attempt_id":attempt,"product_id":"P100","quantity":qty,"unit_price_cents":cents,
            "expected_carrier_outcome":"FAILED" if carrier=="FAIL" else "BOOKED"}
    # Construct exactly the intended decimal lexical value; no float math.
    body=('{"customerId":'+json.dumps(customer)+',"items":[{"productId":"P100","quantity":'+str(qty)+
          ',"unitPrice":'+f"{cents//100}.{cents%100:02d}"+'}]}').encode()
    write(d/"intent.json",intent)
    with (d/"request.json").open("xb") as f:f.write(body);f.flush();os.fsync(f.fileno())
    write(d/"submission-started.json",{"recorded_at":now(),"request_sha256":sha(d/"request.json")})
    req=urllib.request.Request("http://127.0.0.1:18081/orders",data=body,method="POST",headers={"Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=15) as resp:status=resp.status;raw=resp.read()
    start=time.monotonic()
    with (d/"response.json").open("xb") as f:f.write(raw);f.flush();os.fsync(f.fileno())
    oid=read(d/"response.json")["orderId"]
    need(status==201 and str(uuid.UUID(oid))==oid,"Uncertain submission; do not retry")
    write(d/"accepted.json",{"order_id":oid,"http_status":status,"accepted_at":now(),"response_sha256":sha(d/"response.json"),"request_sha256":sha(d/"request.json")})
    return intent,oid,start

def observed(case,role,oid,start,sec):
    time.sleep(max(0,start+sec-time.monotonic()))
    before=now(); elapsed=time.monotonic()-start
    order=b.get_json(f"http://127.0.0.1:18081/orders/{oid}")
    need(order.get("orderId")==oid,"Order correlation mismatch")
    rec={"started_at":before,"finished_at":now(),"sample_started_seconds":elapsed,
         "elapsed_seconds":time.monotonic()-start,"order":order}
    write(case/role/f"observation-{sec}.json",rec)
    return rec

def effects(snapshot,oid):
    rows=[]
    for entry in snapshot["entries"]:
        c,e=entry["command"],entry["effect"]
        if c["order_id"]!=oid:continue
        if e["decision"]!="APPLIED":
            rows.append((c["kind"],"REJECTED",e["reason"])); continue
        k=c["kind"]
        if k in {"AUTHORIZE","REFUND"}:rows.append((k,e["authorized_cents" if k=="AUTHORIZE" else "refunded_cents"]))
        elif k in {"RESERVE","RELEASE"}:rows.append((k,c["product_id"],e["reserved_quantity" if k=="RESERVE" else "released_quantity"]))
        else:rows.append((k,e["carrier_outcome"]))
    return collections.Counter(rows)

def contract(intent):
    n=intent["quantity"];price=intent["unit_price_cents"];amount=n*price
    failed=intent["expected_carrier_outcome"]=="FAILED"
    rows=[("AUTHORIZE",amount),("RESERVE","P100",n),("SHIP","FAILED" if failed else "BOOKED")]
    if failed:rows += [("REFUND",amount),("RELEASE","P100",n)]
    return collections.Counter(rows)

def fixture_effects(scenario,intent):
    # Readiness-only predicted effects from configured mutation, never ground truth.
    n=intent["quantity"]; price=intent["unit_price_cents"]; amount=n*price; reservation=n
    if scenario in {"PAY-01","PAY-03"}:amount+=DELTA_CENTS
    if scenario=="PAY-02":amount+=n*DELTA_CENTS
    if scenario=="INV-01":reservation+=QDELTA
    if scenario=="INV-02":reservation+=QDELTA;amount+=price*QDELTA
    failed=intent["expected_carrier_outcome"]=="FAILED"
    rows=[("AUTHORIZE",amount),("RESERVE","P100",reservation),("SHIP","FAILED" if failed else "BOOKED")]
    if failed:
        rows.append(("REFUND",amount))
        if scenario!="CMP-01":rows.append(("RELEASE","P100",reservation))
    return collections.Counter(rows)

def rows(counter):return [{"effect":list(k),"count":v} for k,v in sorted(counter.items(),key=lambda item:json.dumps(item[0]))]

def outbox_pending(case):
    return {db:int(b.sql(case,db,"SELECT count(*) FROM outbox WHERE published_at IS NULL")) for db in ("orders_db","payments_db","inventory_db","shipping_db")}

def activation(case,oid,scenario):
    logs=case/"application-logs";logs.mkdir()
    target=[]
    for svc in b.APP_SERVICES:
        text=b.compose(case,"logs","--no-color",svc)
        (logs/(svc+".log")).write_text(text)
        for line in text.splitlines():
            if "RESEARCH_FAULT_ACTIVATED" in line and f"orderId={oid}" in line:
                target.append({"service":svc,"line":line})
    matches=[x for x in target if f"scenario={scenario} " in x["line"]]
    return {"assigned":scenario,"markers":target,"matches_assignment":(len(matches)==1 and len(target)==1) if scenario in FAULTS else not target}

def seal(case):
    # Do not include secrets, private DB or SQLite sidecars in the shareable seal.
    files=sorted(p for p in case.rglob("*") if p.is_file() and p.name not in {"private.env","SHA256SUMS"} and "authority" not in p.relative_to(case).parts)
    with (case/"SHA256SUMS").open("x") as f:
        for p in files:f.write(f"{sha(p)}  {p.relative_to(case).as_posix()}\n")
        f.flush();os.fsync(f.fileno())

def check_groups(case, tag):
    # Save the raw CLI observations; parse numerical lag for readiness diagnostic only.
    raw=b.compose(case,"exec","-T","kafka","/opt/kafka/bin/kafka-consumer-groups.sh","--bootstrap-server","kafka:19092","--all-groups","--describe")
    path=case/f"consumer-groups-{tag}.txt";path.write_text(raw)
    # Columns (per group): GROUP TOPIC PARTITION CURRENT-OFFSET LOG-END-OFFSET LAG ...
    groups=set();lags=[]; empty=0
    expected=set(b.APP_SERVICES)
    for line in raw.splitlines():
        p=line.split()
        if len(p)>=6 and p[0] in expected and p[2].isdigit():
            groups.add(p[0])
            if p[5].isdigit():lags.append(int(p[5]))
            elif p[3]=="-" and p[4]=="0":empty+=1
            else:lags.append(None)
    return {"groups_seen":sorted(groups),"all_groups_seen":groups==expected,
            "all_numeric_lags_zero":bool(lags) and all(v==0 for v in lags),
            "unknown_lag_rows":sum(v is None for v in lags),"empty_uncommitted_rows":empty}

def run(args):
    campaign=Path(args.campaign).expanduser().resolve();need(args.authorize_readiness,"Explicit readiness authorization required")
    plan=verify_plan(campaign)
    row=next(r for r in plan["schedule"] if r["scenario"]==args.scenario)
    for prior in plan["schedule"][:row["position"]-1]:
        p=campaign/f"{prior['position']:02d}-{prior['scenario']}"/"readiness-summary.json"
        need(p.is_file() and read(p).get("readiness_passed") is True,"Preceding case incomplete or requires review")
        b.verify_sums(p.parent)
        need(read(p.parent/"case-manifest.json")["plan_sha256"]==sha(campaign/"readiness-plan.json"),"Prior case plan mismatch")
    no_other_witness()
    need(row["project"]==f"{BASE_PROJECT}-r{row['position']:02d}","Wrong corrected project")
    b.PROJECT=row["project"];b.project_empty()
    # Wait for released ports before a new case exists, never retry a transaction.
    for attempt in range(30):
        try:
            b.verify_ports(Path(plan["smoke_run"]));break
        except RuntimeError as exc:
            if "Host port unavailable" not in str(exc) or attempt==29:raise
            time.sleep(5)
    case,data,cfg=create_case(campaign,plan,row)
    try:
        b.verify_ports(case);b.resource(case);b.compose(case,"config","--quiet")
        write(case/"case-started.json",{"at":now(),"project":b.PROJECT,"formal_analysis_eligible":False})
        print(f"Starting fresh project {b.PROJECT} for {args.scenario}",flush=True)
        b.compose(case,"up","-d","--no-build","--pull","never",capture=False,timeout=600)
        pre=b.check_all(case,data);verify_runtime(case,plan,data,cfg,pre);write(case/"preflight.json",pre)
        patch_collectors(case,plan)
        Ledger=b.backend(Path(plan["integration"]));ledger=Ledger(case/"authority/ledger.sqlite")
        print("Submitting single warm-up order",flush=True)
        wi,wo,ws=send(case,"warmup",str(uuid.uuid4()),1,1000,row["carrier_policy"])
        warm=observed(case,"warmup",wo,ws,60);wss=ledger.snapshot();write(case/"warmup/witness-snapshot.json",wss)
        need(warm["order"]["status"]==("CANCELLED" if args.scenario in CANCEL else "CONFIRMED") and effects(wss,wo)==contract(wi) and len(wss["entries"])==sum(contract(wi).values()),"Warm-up failed; target not authorized")
        need(not any(outbox_pending(case).values()),"Warm-up outbox pending")
        # Allow a Prometheus scrape and avoid collecting the target baseline while warm-up still changes.
        time.sleep(20)
        baseline=ledger.snapshot();write(case/"witness-before.json",baseline)
        need(baseline==wss,"Warm-up witness changed during quiet window")
        bs=b.check_all(case,data,wait=False,pristine=False);verify_runtime(case,plan,data,cfg,bs)
        write(case/"environment-before-target.json",bs)
        from witness.ledger import verify_snapshot
        need(bs["stock"]==verify_snapshot(baseline)["stock"],"Baseline warehouse stock projection mismatch")
        attempt=str(uuid.uuid4())
        need(collect(case,plan,"collect_operational.py",attempt,"--phase","before"),"Operational baseline collector failed")
        print("Submitting readiness target exactly once",flush=True)
        ti,oid,start=send(case,"target",data["target_customer"],QUANTITY,PRICE_CENTS,row["carrier_policy"])
        write(case/"target-correlation.json",{"collector_run_id":attempt,"attempt_id":ti["attempt_id"],"order_id":oid})
        early=observed(case,"target",oid,start,15);final=observed(case,"target",oid,start,60)
        deadline=ledger.snapshot();write(case/"target/witness-at-deadline.json",deadline)
        checks={}
        for name,arguments in (("collect_operational.py",("--phase","after")),("collect_state.py",("--order-id",oid)),
                               ("collect_kafka.py",()),("collect_trace.py",("--order-id",oid))):
            checks[name]=collect(case,plan,name,attempt+("-kafka" if name=="collect_kafka.py" else ""),*arguments)
        write(case/"collector-status.json",checks)
        # Raw collection checks are separate from detection outcomes.
        k=case/"evidence"/(attempt+"-kafka")
        integrity_path=Path(plan["research_root"])/"experiments/kafka_integrity.py"
        need(sha(integrity_path)==plan["frozen_source_verified"]["experiments/kafka_integrity.py"],"Kafka integrity implementation changed")
        events=[json.loads(line) for line in (k/"events.jsonl").read_text().splitlines() if line.strip()]
        ki=runpy.run_path(str(integrity_path))["evaluate"](events,read(k/"summary.json"),read(k/"offset-boundaries.json"))
        write(case/"kafka-integrity.json",ki)
        tr=read(case/"evidence"/attempt/f"trace-{oid}.json")
        evidence_checks={"kafka_integrity_verified":ki["verified"],"target_events_present":any(e.get("order_id")==oid for e in events),
                         "trace_coverage_complete":tr["order_id"]==oid and tr["span_count"]>0 and not tr["missing_services"]}
        write(case/"collection-readiness.json",evidence_checks)
        ending=b.check_all(case,data,wait=False,pristine=False);verify_runtime(case,plan,data,cfg,ending);write(case/"environment-after-target.json",ending)
        pending=outbox_pending(case);write(case/"outbox-pending.json",pending)
        lag=check_groups(case,"after");write(case/"consumer-lag-summary.json",lag)
        act=activation(case,oid,args.scenario);write(case/"activation.json",act)
        settle=ledger.snapshot();write(case/"target/witness-before-close.json",settle)
        # Stop only this readiness project, and only after recording operational evidence.
        b.compose(case,"stop","-t","30",*b.APP_SERVICES,capture=False,timeout=240)
        b.compose(case,"stop","-t","15","witness",capture=False,timeout=120)
        closed=ledger.snapshot();write(case/"target/witness-closed.json",closed)
        # Capture all final container states without exposing environment credentials.
        b.compose(case,"stop","-t","20",capture=False,timeout=240)
        need(not b.docker("ps","-q","--filter",f"label=com.docker.compose.project={b.PROJECT}").strip(),"Project not stopped")
        stable=deadline==settle==closed
        no_foreign=all(x["command"]["order_id"] in {wo,oid} for x in closed["entries"])
        warm_unchanged=effects(closed,wo)==contract(wi)
        actual=effects(closed,oid);expected=contract(ti);predicted=fixture_effects(args.scenario,ti)
        terminal=final["order"]["status"]
        result={"scenario":args.scenario,"run_id":ti["attempt_id"],"order_id":oid,
                "observed_terminal_status":terminal,"early_status":early["order"]["status"],
                "reference_contract_effects":rows(expected),"observed_effects":rows(actual),
                "observed_effects_match_request_contract":actual==expected,
                "configured_fault_effect_pattern_matches":actual==predicted,
                "activation_matches_assignment":act["matches_assignment"],
                "witness_unchanged_from_deadline_to_shutdown":stable,"no_foreign_receipts":no_foreign,
                "warmup_effects_unchanged":warm_unchanged,
                "local_stock_matches_witness":ending["stock"]==verify_snapshot(closed)["stock"],
                "outbox_drained":not any(pending.values()),"consumer_lag":lag,
                "collectors_succeeded":checks,"collection_readiness":evidence_checks,"project_stopped":True,
                "formal_analysis_eligible":False,"reference_verdict":"NOT_ASSIGNED",
                "scope":"Readiness only. Contract comparison not a finalized reference label; live failure-path and full detector eligibility still pending."}
        result["readiness_passed"]=all(result[k] for k in ("configured_fault_effect_pattern_matches","activation_matches_assignment","witness_unchanged_from_deadline_to_shutdown","no_foreign_receipts","warmup_effects_unchanged","local_stock_matches_witness","outbox_drained")) and terminal==("CANCELLED" if args.scenario in CANCEL else "CONFIRMED") and (args.scenario!="CTRL-02" or early["order"]["status"] not in {"CONFIRMED","CANCELLED"}) and all(checks.values()) and all(evidence_checks.values()) and lag["all_groups_seen"] and lag["all_numeric_lags_zero"]
        write(case/"readiness-summary.json",result);seal(case)
        print(json.dumps(result,indent=2))
        if not result["readiness_passed"]:raise RuntimeError("Readiness issue retained; no rerun")
        print(f"{args.scenario} WITNESS READINESS: PASS — NOT A FORMAL TRIAL")
    except BaseException as e:
        if not (case/"readiness-summary.json").exists():
            write(case/"case-error.json",{"at":now(),"error_type":type(e).__name__,"message":str(e),
                                        "formal_analysis_eligible":False,"automatic_retry":False})
        raise

def main():
    p=argparse.ArgumentParser(description=__doc__);subs=p.add_subparsers(dest="action",required=True)
    a=subs.add_parser("prepare")
    for key in ["research-root","app","integration","smoke-run","campaign"]:a.add_argument("--"+key,required=True)
    a.set_defaults(func=prepare)
    a=subs.add_parser("run");a.add_argument("--campaign",required=True);a.add_argument("--scenario",choices=ORDER,required=True)
    a.add_argument("--authorize-readiness",action="store_true");a.set_defaults(func=run)
    args=p.parse_args()
    try:
        b.verify_sums(KIT)
        if args.action=="run":
            with (Path(args.campaign).expanduser().resolve()/".readiness.lock").open("a") as lock:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                args.func(args)
        else:args.func(args)
    except Exception as e:
        print("PAUSED:",str(e),file=sys.stderr);raise SystemExit(1)
if __name__=="__main__":main()
