"""One explicitly authorized replacement of interrupted nonformal PAY-02.
Original v0.7 runner is preserved; only the effective project and provenance
of the replacement differ. All original readiness gates remain unchanged.
"""
from readiness import *

def run(args):
    campaign=Path(args.campaign).expanduser().resolve();need(args.authorize_readiness,"Explicit readiness authorization required")
    plan=verify_plan(campaign)
    row=next(r for r in plan["schedule"] if r["scenario"]==args.scenario)
    need(args.scenario=="PAY-02" and row["position"]==3,"Only interrupted PAY-02 is authorized")
    need(row["project"]==f"{BASE_PROJECT}-r03","Unexpected original project")
    row={**row,"original_project":row["project"],
         "project":row["project"]+"-a02",
         "recovery_record_sha256":args.recovery_digest}
    for prior in plan["schedule"][:row["position"]-1]:
        p=campaign/f"{prior['position']:02d}-{prior['scenario']}"/"readiness-summary.json"
        need(p.is_file() and read(p).get("readiness_passed") is True,"Preceding case incomplete or requires review")
        b.verify_sums(p.parent)
        need(read(p.parent/"case-manifest.json")["plan_sha256"]==sha(campaign/"readiness-plan.json"),"Prior case plan mismatch")
    no_other_witness()
    need(row["project"]==f"{BASE_PROJECT}-r03-a02","Wrong replacement project")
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

