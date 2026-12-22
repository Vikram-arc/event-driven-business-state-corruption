#!/usr/bin/env python3
"""One-case PAY-00 isolated deployment candidate. Never stops the original project."""
from __future__ import annotations
import argparse, base64, datetime as dt, hashlib, json, os, re, secrets, shutil, socket
import subprocess, sys, time, uuid, urllib.request
from pathlib import Path

KIT = Path(__file__).resolve().parent
PROJECT = "order-saga-witness-dlt"
BASE_PROJECT = PROJECT
LEGACY_WITNESS_PREFIX = "order-saga-witness"
INTEGRATION_SEAL = "f572dfc150a8c7c51cd9a4e740aebb0e7197fdef24a05bfd3335fae971780340"
ORIGINAL = "order-saga"
REV = "7898bd4e876ac85178de749de82da6489106a6dc"
APP_SERVICES = ("order-service", "payment-service", "inventory-service", "shipping-service", "order-view-service")
EFFECT_SERVICES = ("payment-service", "inventory-service", "shipping-service")
PORTS = dict(zip(APP_SERVICES, (18081, 18082, 18083, 18084, 18086)))
REQUIRED = set(APP_SERVICES) | {"kafka", "postgres", "schema-registry", "jaeger", "prometheus", "witness"}
STOCK = {"P100": 100, "P200": 5}

def need(ok, msg):
    if not ok:
        raise RuntimeError(msg)

def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()

def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def write(p, data):
    with Path(p).open("x", encoding="utf-8") as f:
        json.dump(data, f, indent=2, sort_keys=True)
        f.write("\n")
        f.flush(); os.fsync(f.fileno())

def call(cmd, cwd=None, env=None, capture=True, timeout=300):
    return subprocess.run([str(x) for x in cmd], cwd=cwd, env=env, text=True,
                          stdout=subprocess.PIPE if capture else None,
                          check=True, timeout=timeout).stdout

def docker(*args):
    return call(["docker", *args])

def git(root, *args):
    return call(["git", "-C", root, *args]).strip()

def verify_sums(root):
    for line in (root / "SHA256SUMS").read_text().splitlines():
        digest, rel = line.split("  ", 1)
        p = root / rel
        need(p.resolve().is_relative_to(root.resolve()) and p.is_file() and sha(p)==digest,
             f"Checksum failed: {rel}")

def verify_application(app, integration):
    need(sha(integration/"SHA256SUMS")==INTEGRATION_SEAL, "Unexpected original integration seal")
    verify_sums(integration)
    manifest = json.loads((integration/"patch-manifest.json").read_text())
    need(manifest["application_revision"] == REV, "Unexpected integration revision")
    need((app/".git").is_file() and Path(git(app,"rev-parse","--show-toplevel")).resolve()==app,
         "Must be dedicated linked worktree")
    need(git(app,"branch","--show-current")=="research/witness-validation-dlt-fix", "Wrong branch for corrected candidate")
    need(git(app,"rev-parse","HEAD")==REV, "Unexpected source revision; review before proceeding")
    touched = set(filter(None, git(app,"diff","HEAD","--name-only","-z").split("\0")))
    touched |= set(filter(None, git(app,"ls-files","--others","--exclude-standard","-z").split("\0")))
    dlt = json.loads((KIT/"dlt-fix-manifest.json").read_text())
    need(dlt["baseline_revision"]==REV and not (set(dlt["files"]) & set(manifest["files"])),
         "Unexpected DLT fix manifest")
    files = {**manifest["files"], **dlt["files"]}
    need(touched == set(files), "Unexpected working-tree changes; do not reset")
    for rel, entry in files.items():
        need(sha(app/rel)==entry["after"], f"Patched source digest mismatch: {rel}")
    for rel in ["docker-compose.yml","infra/postgres-init.sql","infra/prometheus.yml",
                "inventory-service/src/main/resources/db/migration/V1__init.sql"]:
        need((app/rel).is_file(), f"Missing {rel}")
    return {"baseline_revision":REV, "patch_files":{p:sha(app/p) for p in sorted(touched)},
            "original_compose_sha256":sha(app/"docker-compose.yml"),
            "migration_sha256":sha(app/"inventory-service/src/main/resources/db/migration/V1__init.sql"),
            "integration_manifest_sha256":sha(integration/"SHA256SUMS"),
            "dlt_fix_manifest_sha256":sha(KIT/"dlt-fix-manifest.json"),
            "qualification_kit_sha256":sha(KIT/"SHA256SUMS")}

def backend(integration):
    sys.path.insert(0, str(integration/"backend"))
    from witness.ledger import Ledger
    return Ledger

def cluster_id(ledger_id):
    return base64.urlsafe_b64encode(hashlib.sha256(ledger_id.encode()).digest()[:16]).decode().rstrip("=")

def render(app, integration, authority, ledger_id):
    t=json.loads((KIT/"compose-template.json").read_text())
    def sub(v):
        if isinstance(v,str):
            for a,b in (("__APP__",str(app)),("__BACKEND__",str(integration/"backend")),
                        ("__AUTHORITY__",str(authority)),("__LEDGER_ID__",ledger_id),("__KAFKA_CLUSTER_ID__",cluster_id(ledger_id))):
                v=v.replace(a,b)
            return v
        if isinstance(v,list): return [sub(x) for x in v]
        if isinstance(v,dict): return {k:sub(x) for k,x in v.items()}
        return v
    rendered=sub(t)
    for svc in APP_SERVICES:
        rendered["services"][svc]["image"]=f"{BASE_PROJECT}-{svc}:v0.7"
    return rendered

def prepare(args):
    app, integration, run=(Path(getattr(args,k)).expanduser().resolve() for k in ("app","integration","run"))
    need(not run.exists(), "Run directory already exists; no overwrite")
    need(not run.is_relative_to(app) and not run.is_relative_to(integration), "Run must be outside source trees")
    source=verify_application(app,integration)
    ledger_id="readiness-"+uuid.uuid4().hex
    run.mkdir(parents=True,mode=0o700)
    authority=run/"authority"; authority.mkdir(mode=0o700)
    Ledger=backend(integration)
    Ledger.create(authority/"ledger.sqlite",ledger_id,STOCK,"SUCCEED")
    write(run/"initial-witness-snapshot.json",Ledger(authority/"ledger.sqlite").snapshot())
    secret=run/"private.env"
    with os.fdopen(os.open(secret,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"w") as f:
        f.write("WITNESS_APP_TOKEN="+secrets.token_urlsafe(32)+"\n")
        f.write("WITNESS_DB_PASSWORD="+secrets.token_urlsafe(32)+"\n")
    write(run/"compose.json",render(app,integration,authority,ledger_id))
    write(run/"deployment.json",{"created_at":now(),"project":PROJECT,"app":str(app),
          "integration":str(integration),"ledger_id":ledger_id,"kafka_cluster_id":cluster_id(ledger_id),"expected_stock":STOCK,
          "scenario":"PAY-00","formal_analysis_eligible":False,"source":source,
          "compose_sha256":sha(run/"compose.json"),"initial_snapshot_sha256":sha(run/"initial-witness-snapshot.json")})
    print(json.dumps({"prepared":True,"project":PROJECT,"run":str(run),"ledger_id":ledger_id,
                      "stock_to_verify":STOCK,"containers_started":False,"transactions_submitted":0},indent=2))
    print("ISOLATED PREPARATION: PASS")

def load(run):
    run=Path(run).expanduser().resolve()
    data=json.loads((run/"deployment.json").read_text())
    need(data["project"]==PROJECT and data["scenario"]=="PAY-00","Unexpected run")
    need(sha(run/"compose.json")==data["compose_sha256"],"Compose file modified")
    need(sha(run/"initial-witness-snapshot.json")==data["initial_snapshot_sha256"],"Initial witness snapshot modified")
    need(verify_application(Path(data["app"]),Path(data["integration"]))==data["source"],"Source changed since preparation")
    need((run/"private.env").stat().st_mode & 0o077 == 0,"Private file must not be accessible to others")
    return run,data

def private_env(run):
    values=dict(line.split("=",1) for line in (run/"private.env").read_text().splitlines())
    need(set(values)=={"WITNESS_APP_TOKEN","WITNESS_DB_PASSWORD"} and
         all(re.fullmatch(r"[A-Za-z0-9_-]{32,128}",x) for x in values.values()),"Invalid private settings")
    return values

def compose(run,*args,capture=True,timeout=300):
    env={k:v for k,v in os.environ.items() if k not in {"COMPOSE_FILE","COMPOSE_PROJECT_NAME","COMPOSE_PROFILES","COMPOSE_ENV_FILES"}}
    env.update(private_env(run))
    # Explicit project, file, env file: never dispatch to original Compose project.
    return call(["docker","compose","--project-name",PROJECT,"--env-file",run/"private.env",
                 "-f",run/"compose.json",*args],cwd=run,env=env,capture=capture,timeout=timeout)

def original_stopped():
    need(not docker("ps","-q","--filter",f"label=com.docker.compose.project={ORIGINAL}").strip(),
         "Original order-saga is running. Stop only following your separate approval and preservation check.")
    running=docker("ps","--format",'{{.Label "com.docker.compose.project"}}').splitlines()
    need(not any((x==LEGACY_WITNESS_PREFIX or x.startswith(LEGACY_WITNESS_PREFIX+"-")) and x!=PROJECT for x in running),
         "Another witness project is running; preserve it and stop only after review.")

def project_empty():
    for kind, args in [("containers",("ps","-aq")),("volumes",("volume","ls","-q")),
                       ("networks",("network","ls","-q"))]:
        need(not docker(*args,"--filter",f"label=com.docker.compose.project={PROJECT}").strip(),
             f"Witness project already has {kind}; preserve and review, do not overwrite")

def to_bytes(text):
    m=re.fullmatch(r"([0-9.]+)\s*(B|kB|KB|MB|GB|TB|KiB|MiB|GiB|TiB)",text.strip())
    need(m,"Unrecognized Docker memory value: "+text)
    n,unit=m.groups()
    scales={"B":1,"kB":1000,"KB":1000,"MB":1000**2,"GB":1000**3,"TB":1000**4,
            "KiB":1024,"MiB":1024**2,"GiB":1024**3,"TiB":1024**4}
    return int(float(n)*scales[unit])

def resource(run):
    total=int(docker("info","--format","{{.MemTotal}}").strip())
    rows=[json.loads(line) for line in docker("stats","--no-stream","--format","{{json .}}").splitlines() if line]
    uses=[{"name":x["Name"],"used_bytes":to_bytes(x["MemUsage"].split("/")[0])} for x in rows]
    available=shutil.disk_usage(run).free
    fraction=sum(x["used_bytes"] for x in uses)/total
    need(fraction<0.8,f"Docker memory usage {fraction:.1%} exceeds 80% readiness threshold")
    need(available>=20*1024**3,"Less than 20 GiB available on host filesystem")
    return {"docker_memory_bytes":total,"aggregate_memory_percent":round(fraction*100,2),
            "host_free_gib":round(available/1024**3,2),"containers":uses}

def verify_ports(run):
    settings=json.loads((run/"compose.json").read_text())
    for name,service in settings["services"].items():
        if service.get("profiles"): continue
        for port in service.get("ports",[]):
            host,number,_=port.split(":")
            with socket.socket() as sock:
                try: sock.bind((host,int(number)))
                except OSError as e: raise RuntimeError(f"Host port unavailable for {name}: {number}") from e

def deploy(args):
    run,data=load(args.run)
    need(args.authorize_deploy,"Pass --authorize-deploy for starting isolated containers")
    original_stopped(); project_empty(); verify_ports(run); resources=resource(run)
    tags=set(docker("image","ls","--format","{{.Repository}}:{{.Tag}}").splitlines())
    need(not tags.intersection({f"{BASE_PROJECT}-{svc}:v0.7" for svc in APP_SERVICES}),
         "Corrected candidate image tag already exists; do not overwrite")
    Ledger=backend(Path(data["integration"]))
    need(Ledger(run/"authority/ledger.sqlite").snapshot()==json.loads((run/"initial-witness-snapshot.json").read_text()),
         "Witness ledger not pristine")
    # Config output can include private values; quiet validation only.
    compose(run,"config","--quiet")
    write(run/"deployment-started.json",{"recorded_at":now(),"resource_before":resources,"transactions_submitted":0})
    print("Building application JARs in the linked worktree",flush=True)
    call(["mvn","-pl",",".join(APP_SERVICES),"-am","clean","package","-DskipTests"],cwd=data["app"],capture=False,timeout=1800)
    hashes={}
    for name in APP_SERVICES:
        jars=list((Path(data["app"])/name/"target").glob("*.jar"))
        need(len(jars)==1,f"Expected one deployable JAR for {name}: {len(jars)}")
        hashes[name]={"file":jars[0].name,"sha256":sha(jars[0])}
    write(run/"jar-checksums.json",hashes)
    need(verify_application(Path(data["app"]),Path(data["integration"]))==data["source"],"Source changed during build")
    original_stopped(); project_empty()
    print("Building project-specific application images",flush=True)
    compose(run,"build",capture=False,timeout=1800)
    original_stopped(); project_empty(); resource(run)
    print("Starting isolated project (no order submission)",flush=True)
    compose(run,"up","-d","--no-build",capture=False,timeout=600)
    write(run/"deployment-started-containers.json",{"recorded_at":now(),"project":PROJECT})
    print("ISOLATED CONTAINERS STARTED — run check next")

def get_json(url,timeout=5):
    with urllib.request.urlopen(url,timeout=timeout) as response:
        return json.load(response)

def states():
    ids=docker("ps","-aq","--filter",f"label=com.docker.compose.project={PROJECT}").split()
    found={}
    for ident in ids:
        label=docker("inspect","-f",'{{index .Config.Labels "com.docker.compose.service"}}',ident).strip()
        state=json.loads(docker("inspect","-f","{{json .State}}",ident))
        image=docker("inspect","-f","{{.Image}}",ident).strip()
        restart=int(docker("inspect","-f","{{.RestartCount}}",ident).strip())
        need(label not in found,"More than one instance of service "+label)
        health=state.get("Health",{}).get("Status")
        need(state["Running"] and not state["OOMKilled"] and restart==0 and health in (None,"healthy"),
             f"{label} not healthy/stable: status={state['Status']} health={health} restart={restart}")
        found[label]={"container_id":ident,"image_id":image,"health":health,"restart_count":restart}
    need(set(found)==REQUIRED, f"Unexpected or missing project containers: {sorted(found)}")
    return found

def verify_settings(run,data,found):
    values=private_env(run)
    original_volume_names=set()
    for ident in docker("ps","-aq","--filter",f"label=com.docker.compose.project={ORIGINAL}").split():
        for m in json.loads(docker("inspect","-f","{{json .Mounts}}",ident)):
            if m["Type"]=="volume": original_volume_names.add(m["Name"])
    for name,record in found.items():
        ident=record["container_id"]
        mounts=json.loads(docker("inspect","-f","{{json .Mounts}}",ident))
        networks=json.loads(docker("inspect","-f","{{json .NetworkSettings.Networks}}",ident))
        need(set(networks)=={PROJECT+"_default"},f"Unexpected network membership: {name}")
        for m in mounts:
            if m["Type"]=="volume":
                need(m["Name"] not in original_volume_names and
                     (m["Name"].startswith(PROJECT+"_") or re.fullmatch(r"[0-9a-f]{64}",m["Name"])),
                     f"Unexpected shared volume: {name}")
            if name in APP_SERVICES:
                need(m["Destination"] not in ("/ledger","/opt/witness"),f"Witness authority mounted in {name}")
        record["mounts"]=[{"type":m["Type"],"destination":m["Destination"],
                          "volume_name":m.get("Name"),"read_write":m["RW"]} for m in mounts]
        record["networks"]=sorted(networks)
        if name in EFFECT_SERVICES:
            env=dict(x.split("=",1) for x in json.loads(docker("inspect","-f","{{json .Config.Env}}",ident)) if "=" in x)
            settings=json.loads(env["SPRING_APPLICATION_JSON"])
            need(settings["research"]["witness"]=={"enabled":True,"url":"http://witness:8765","ledger-id":data["ledger_id"]},
                 f"Wrong witness config: {name}")
            need(env["RESEARCH_WITNESS_TOKEN"]==values["WITNESS_APP_TOKEN"],f"Wrong witness token: {name}")
    return True

def sql(run,db,query):
    return compose(run,"exec","-T","postgres","psql","-X","-A","-t","-F","|","-U","postgres","-d",db,
                   "-v","ON_ERROR_STOP=1","-c",query).strip()

def db_stock(run):
    rows=sql(run,"inventory_db","SELECT product_id, available FROM stock ORDER BY product_id;")
    return {k:int(v) for k,v in (line.split("|") for line in rows.splitlines() if line)}

def check_all(run,data,wait=True,pristine=True):
    original_stopped()
    deadline=time.monotonic()+(300 if wait else 0)
    while True:
        try:
            found=states()
            health={n:get_json(f"http://127.0.0.1:{p}/actuator/health")["status"] for n,p in PORTS.items()}
            need(all(v=="UP" for v in health.values()),"Application health not UP")
            need(get_json("http://127.0.0.1:18765/health")["status"]=="UP","Witness not UP")
            need(isinstance(get_json("http://127.0.0.1:18085/subjects"),list),"Schema Registry not ready")
            need(isinstance(get_json("http://127.0.0.1:26686/api/services")["data"],list),"Jaeger not ready")
            targets=get_json("http://127.0.0.1:19090/api/v1/targets?state=active")["data"]["activeTargets"]
            target_health={n:any(t.get("health")=="up" and f":{p-10000}/" in t.get("scrapeUrl","") and n in t.get("scrapeUrl","") for t in targets) for n,p in PORTS.items()}
            need(all(target_health.values()),"Prometheus has missing/unhealthy application targets")
            break
        except (RuntimeError, OSError, KeyError, ValueError, subprocess.SubprocessError) as e:
            if time.monotonic()>=deadline: raise RuntimeError("Readiness health gate failed: "+str(e)) from e
            time.sleep(5)
    verify_settings(run,data,found)
    meta=compose(run,"exec","-T","kafka","cat","/var/lib/kafka/data/meta.properties")
    expected_cluster=data["kafka_cluster_id"]
    need("cluster.id="+expected_cluster in meta.splitlines(),"Unexpected actual Kafka cluster ID")
    topic_names=set(compose(run,"exec","-T","kafka","/opt/kafka/bin/kafka-topics.sh",
                            "--bootstrap-server","kafka:19092","--list").splitlines())
    need({"orders.events","payments.events","inventory.events","shipping.events"}<=topic_names,"Missing saga topics")
    jar_hashes=json.loads((run/"jar-checksums.json").read_text())
    for name in APP_SERVICES:
        observed=docker("exec",found[name]["container_id"],"sha256sum","/app.jar").split()[0]
        need(observed==jar_hashes[name]["sha256"],f"Deployed JAR digest mismatch: {name}")
        found[name]["jar_sha256"]=observed
    Ledger=backend(Path(data["integration"]))
    snap=Ledger(run/"authority/ledger.sqlite").snapshot()
    need(snap["configuration"]["ledger_id"]==data["ledger_id"] and snap["configuration"]["carrier_policy"]==data.get("carrier_policy","SUCCEED"),
         "Unexpected witness configuration")
    counts={}
    stock=db_stock(run)
    if pristine:
        for db,table in (("orders_db","orders"),("payments_db","payments"),
                         ("inventory_db","reservations"),("shipping_db","shipments")):
            counts[table]=int(sql(run,db,f"SELECT count(*) FROM {table}"))
        need(stock==data["expected_stock"],f"Initial stock differs: {stock}; no transaction authorized")
        need(not any(counts.values()),"Fresh fixture contains existing transactions")
        need(snap==json.loads((run/"initial-witness-snapshot.json").read_text()),"Witness ledger already changed")
    resources=resource(run)
    return {"recorded_at":now(),"project":PROJECT,"application_health":health,
            "prometheus_targets":target_health,"witness_config_verified":True,
            "kafka_cluster_id":expected_cluster,"topics":sorted(topic_names),
            "stock":stock,"db_counts":counts,"witness_snapshot_sha256":snap["snapshot_sha256"],
            "witness_entries":len(snap["entries"]),"containers":found,"resources":resources,
            "pristine":pristine,"formal_analysis_eligible":False}

def preflight(args):
    run,data=load(args.run)
    report=check_all(run,data)
    write(run/("preflight-"+uuid.uuid4().hex[:10]+".json"),report)
    print(json.dumps(report,indent=2))
    print("ISOLATED DEPLOYMENT PREFLIGHT: PASS — no orders submitted")

def smoke(args):
    run,data=load(args.run)
    need(args.authorize_smoke,"Pass --authorize-smoke for exactly one PAY-00 readiness order")
    need(not (run/"smoke").exists(),"Smoke attempt already exists; retain and review, no automatic retry")
    pre=check_all(run,data,wait=False)
    d=run/"smoke"; d.mkdir()
    write(d/"preflight.json",pre)
    intent={"attempt_id":uuid.uuid4().hex,"product_id":"P100","quantity":2,"unit_price_cents":5000,"expected_carrier_outcome":"BOOKED"}
    body=json.dumps({"customerId":str(uuid.uuid4()),"items":[{"productId":"P100","quantity":2,"unitPrice":50.00}]},separators=(",",":")).encode()
    write(d/"intent.json",intent)
    with (d/"request.json").open("xb") as f: f.write(body); f.flush(); os.fsync(f.fileno())
    write(d/"submission-started.json",{"recorded_at":now(),"request_sha256":sha(d/"request.json"),"formal_analysis_eligible":False})
    req=urllib.request.Request("http://127.0.0.1:18081/orders",data=body,method="POST",headers={"Content-Type":"application/json"})
    start=time.monotonic()
    with urllib.request.urlopen(req,timeout=10) as response:
        status=response.status; raw=response.read()
    with (d/"response.json").open("xb") as f: f.write(raw)
    parsed=json.loads(raw)
    need(status==201 and str(uuid.UUID(parsed["orderId"]))==parsed["orderId"],"Invalid order submission response; do not retry")
    oid=parsed["orderId"]
    write(d/"submission.json",{"timestamp":now(),"http_status":status,"order_id":oid,"response_sha256":sha(d/"response.json")})
    Ledger=backend(Path(data["integration"]))
    samples=[]
    for sec in (15,60):
        time.sleep(max(0,start+sec-time.monotonic()))
        observed=get_json(f"http://127.0.0.1:18081/orders/{oid}")
        sample={"at":now(),"elapsed_seconds":round(time.monotonic()-start,3),"order":observed}
        write(d/f"observation-{sec}.json",sample); samples.append(sample)
    # Smoke-only check. Not a reference verdict: the complete observation/
    # quiescence and detector evidence gates for the real study are still pending.
    snap=Ledger(run/"authority/ledger.sqlite").snapshot()
    write(d/"witness-snapshot.json",snap)
    final=check_all(run,data,wait=False,pristine=False)
    write(d/"environment-after.json",final)
    records=snap["entries"]
    effects=[(x["command"]["kind"],x["effect"]) for x in records if x["command"]["order_id"]==oid]
    expected=[("AUTHORIZE",{"decision":"APPLIED","authorized_cents":10000}),
              ("RESERVE",{"decision":"APPLIED","reserved_quantity":2}),
              ("SHIP",{"decision":"APPLIED","carrier_outcome":"BOOKED"})]
    result={"order_id":oid,"terminal_status":samples[-1]["order"]["status"],
            "three_expected_effects":effects==expected,"no_other_receipts":len(records)==len(effects),
            "reservation_product_matches":all(r["command"].get("product_id")=="P100" for r in records if r["command"]["kind"]=="RESERVE"),
            "stock_matches":final["stock"]=={**STOCK,"P100":98},
            "scope":"readiness transport and applied effects only; not campaign ground truth",
            "formal_analysis_eligible":False}
    result["smoke_passed"]=(result["terminal_status"]=="CONFIRMED" and all(result[k] for k in ("three_expected_effects","no_other_receipts","reservation_product_matches","stock_matches")))
    write(d/"smoke-summary.json",result)
    print(json.dumps(result,indent=2))
    need(result["smoke_passed"],"Smoke outcome differs; preserve evidence and review")
    print("PAY-00 WITNESS SMOKE: PASS — NOT A FORMAL TRIAL")

