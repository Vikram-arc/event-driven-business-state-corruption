#!/usr/bin/env python3
"""Prepare, freeze and acquire only. Never evaluate detector/reference verdicts live."""
import argparse, fcntl, importlib, json, os, secrets, shutil, sys, tempfile, time, uuid
from pathlib import Path
import core as c

need=c.need;read=c.read;sha=c.sha;write=c.write

def load_module(name,root):
    root=Path(root).resolve()
    sys.path.insert(0,str(root))
    mod=importlib.import_module(name)
    need(Path(mod.__file__).resolve().parent==root,'Unexpected source for '+name)
    return mod

def modules(paths):
    for field,digest in [('qualified_kit',c.QUAL_SEAL),('recovery_kit',c.RECOVERY_SEAL),('replay_kit',c.REPLAY_SEAL)]:
        c.verify_seal(Path(paths[field]),digest)
    r=load_module('readiness',paths['qualified_kit'])
    b=load_module('deployment_base',paths['qualified_kit'])
    boundary=load_module('boundary',paths['qualified_kit'])
    rec=load_module('recovery',paths['recovery_kit'])
    replay=load_module('replay',paths['replay_kit'])
    return r,b,boundary,rec,replay

def qualification(paths,mods):
    r,b,boundary,rec,replay=mods
    recovered=Path(paths['recovered']);rep=Path(paths['replay']);bound=Path(paths['boundary'])
    plan,record,recovery_digest=rec.validate(recovered,r,b)
    need(recovery_digest==c.RECOVERY_RECORD,'Recovery record differs from reviewed record')
    completed=rec.audit_prefix(recovered,plan,record,recovery_digest,require_all=True)
    audit=read(recovered/'recovery-audit.json')
    need(audit['audit_passed'] is True and audit['cases']==completed and audit['recovery_record_sha256']==recovery_digest and audit['reference_labels_assigned']==0,'Recovery audit differs')
    need(boundary.verify_qualification_inputs(recovered,rep,r,b)==plan,'Qualification input plan differs')
    bp=bound/'boundary-plan.json';spec=read(bp)
    need(sha(bp)==c.BOUNDARY_PLAN==(bound/'boundary-plan.sha256').read_text().strip(),'Unexpected boundary plan')
    need(spec['readiness_campaign']==str(recovered) and spec['replay']==str(rep) and spec['readiness_plan_sha256']==sha(recovered/'readiness-plan.json') and spec['replay_summary_sha256']==sha(rep/'replay-summary.json'),'Boundary input binding mismatch')
    need(spec['phase']=='boundary-qualification-only' and spec['formal_analysis_eligible'] is False and spec['kit_sha256']==c.QUAL_SEAL and spec['readiness_kit_sha256']==c.QUAL_SEAL,'Boundary plan kit/phase mismatch')
    need([x['name'] for x in spec['cases']]==list(c.BOUNDARY_SEALS),'Boundary case order differs')
    ids=set();records={};total=0
    for row in spec['cases']:
        name=row['name'];case=bound/f"{row['position']:02d}-{name}"
        seal=c.verify_seal(case,c.BOUNDARY_SEALS[name]);total+=len(seal)
        s=c.get(case,seal,'boundary-summary.json');m=c.get(case,seal,'case-manifest.json')
        need(m['boundary_plan_sha256']==c.BOUNDARY_PLAN and s['case']==name and s['mode']==row['mode'] and s['blocked_operation']==row['kind'],'Boundary correlation differs')
        need(s['qualification_passed'] is True and s['formal_analysis_eligible'] is False and s['reference_label_assigned'] is False and len(s['checks'])==22 and all(x is True for x in s['checks'].values()),'Boundary not qualified')
        need(s['denial_count']>0 and s['observed_http_503_count']>=s['denial_count'] and s['committed_blocked_operation_receipts']==int(row['mode']=='AFTER_COMMIT') and s['order_id'] not in ids,'Boundary outcome or identity differs')
        ids.add(s['order_id']);records[name]={'seal_sha256':c.BOUNDARY_SEALS[name],'files':len(seal)}
    need(total==317,'Unexpected boundary file count')
    # Verify all original implementation files, not only live collectors.
    root=Path(plan['research_root'])
    with tempfile.TemporaryDirectory(prefix='witness-freeze-') as temp:
        frozen=replay.verify_frozen(root,Path(temp).resolve())
    need(len(frozen)==81,'Unexpected original frozen file count')
    return plan,{'readiness_plan_sha256':sha(recovered/'readiness-plan.json'),
       'recovery_record_sha256':recovery_digest,'recovery_audit_sha256':sha(recovered/'recovery-audit.json'),
       'readiness_case_seals':{n:sha(recovered/n/'SHA256SUMS') for n in completed},
       'replay_summary_sha256':sha(rep/'replay-summary.json'),
       'replay_detail_sha256':{n:sha(rep/(n+'.json')) for n in completed},
       'boundary_plan_sha256':c.BOUNDARY_PLAN,'boundary_cases':records,'boundary_files':total,
       'frozen_original_files':frozen}

def environment_identity(plan,b):
    python=Path(plan['research_root'])/'.venv/bin/python'
    # Record both the host orchestration runtime and exact detector/collector runtime.
    return {'orchestrator_python':sys.version,
            'research_python':b.call([python,'-c','import sys,platform,json; print(json.dumps({"version":sys.version,"platform":platform.platform()}))']).strip(),
            'research_packages':b.call([python,'-m','pip','freeze']).splitlines(),
            'docker_server_version':b.docker('version','--format','{{.Server.Version}}').strip(),
            'compose_version':b.docker('compose','version','--short').strip()}

def probe_detector_adapter(plan, paths, replay):
    """Re-evaluate existing readiness detector inputs only, never assign reference labels."""
    from analyze import run_worker
    ready_path=Path(paths['recovered'])
    rep=read(Path(paths['replay'])/'replay-summary.json')
    root=Path(plan['research_root']);python=root/'.venv/bin/python'
    with tempfile.TemporaryDirectory(prefix='witness-probe-') as tmp:
        temp=Path(tmp).resolve();src=temp/'source';src.mkdir()
        replay.verify_frozen(root,src)
        for i,row in enumerate(rep['rows'],1):
            case=replay.Sealed(ready_path/f"{i:02d}-{row['scenario']}")
            m=case.read('case-manifest.json')
            t=replay.intent_and_observation(case,'target',m['target_customer'])
            ev=replay.detector_inputs(case,t)
            payload={**ev,'order_id':t['oid'],'request':t['request'],
                     'expected_outcome':'SHIPMENT_FAILED' if t['intent']['expected_carrier_outcome']=='FAILED' else 'SUCCESS',
                     'status':t['observation']['order']['status']}
            d=temp/f'probe-{i:02d}';d.mkdir()
            result=run_worker(python,'detectors',src,d,payload)
            need(result['detector_verdicts']==row['detectors'] and result['kafka_integrity']['verified'] is True and
                 all(result['detector_eligibility'][x]['complete_evidence_eligible'] is True for x in c.D) and
                 not {k:v for k,v in result['evaluation_errors'].items() if k!='ORACLE'},'Offline adapter probe differs at '+row['scenario'])
    return {'readiness_cases_replayed':9,'detector_verdict_matches':45,'reference_labels_assigned':0,'formal_analysis_eligible':False}

def prepare(args):
    paths={k:str(Path(getattr(args,k)).expanduser().resolve()) for k in ('qualified_kit','recovery_kit','replay_kit','recovered','replay','boundary')}
    out=args.output.expanduser().resolve()
    need(out.name==c.CAMPAIGN and not out.exists() and out.parent.is_dir(),'Use a new witness-001 directory under runs')
    mods=modules(paths);r,b,*_=mods
    ready,binding=qualification(paths,mods)
    forbidden=[Path(p) for p in paths.values()]+[Path(ready[k]) for k in ('app','research_root','integration','smoke_run')]+[c.KIT]
    need(not any(out.is_relative_to(p.resolve()) or p.resolve().is_relative_to(out) for p in forbidden),'Output intersects existing evidence/source')
    r.no_other_witness(); resources=b.resource(out.parent)
    rows=c.schedule()
    probe=probe_detector_adapter(ready,paths,mods[-1])
    # Verify all new projects are pristine by labels, without creating them.
    for row in rows:
        b.PROJECT=row['project'];b.project_empty()
    b.PROJECT=b.BASE_PROJECT
    b.verify_ports(Path(ready['smoke_run']))
    out.mkdir(mode=0o700)
    plan={'phase':'supplemental-protocol-draft','campaign_id':c.CAMPAIGN,'seed':c.SEED,
          'blocks':10,'trials_per_block':9,'schedule':rows,'paths':paths,'qualification':binding,
          'qualified_deployment':ready,'detector_adapter_probe':probe,'kit_sha256':sha(c.KIT/'SHA256SUMS'),
          'methodology_sha256':sha(c.KIT/'PROTOCOL.md'),'environment':environment_identity(ready,b),
          'observation':{'early_seconds':15,'final_seconds':60,'warmup_seconds':60,'quiet_seconds':20},
          'formal_analysis_eligible':False,'execution_authorized':False}
    write(out/'draft-protocol.json',plan)
    write_hash= c.write_hash
    write_hash(out/'draft-protocol.sha256',sha(out/'draft-protocol.json'))
    write(out/'preparation-resources.json',resources)
    print(json.dumps({'preparation_passed':True,'campaign':str(out),'draft_protocol_sha256':sha(out/'draft-protocol.json'),
       'blocks':10,'scheduled_targets':len(rows),'first_block':rows[:9],'boundary_checks_verified':132,
       'boundary_evidence_files_verified':binding['boundary_files'],'frozen_original_files_verified':len(binding['frozen_original_files']),
       'detector_adapter_probe':probe,'available_disk_gib':resources['host_free_gib'],'docker_memory_percent':resources['aggregate_memory_percent'],
       'execution_authorized':False,'transactions_submitted':0},indent=2))
    print('SUPPLEMENTAL PROTOCOL PREPARATION: PASS — NO ORDERS SUBMITTED')

def verify_plan(out,require_frozen=False):
    p=out/'draft-protocol.json';digest=sha(p);plan=read(p)
    need(digest==(out/'draft-protocol.sha256').read_text().strip(),'Draft changed')
    need(plan['campaign_id']==c.CAMPAIGN and plan['phase']=='supplemental-protocol-draft' and plan['schedule']==c.schedule() and plan['kit_sha256']==sha(c.KIT/'SHA256SUMS') and plan['methodology_sha256']==sha(c.KIT/'PROTOCOL.md'),'Plan/kit mismatch')
    c.verify_seal(c.KIT,plan['kit_sha256'])
    if require_frozen:
        f=out/'frozen-protocol.json';m=read(f)
        need(sha(f)==(out/'frozen-protocol.sha256').read_text().strip() and m['draft_protocol_sha256']==digest and m['kit_sha256']==plan['kit_sha256'] and m['status']=='FROZEN' and m['campaign_id']==c.CAMPAIGN,'Protocol not frozen or changed')
    mods=modules(plan['paths']);r,b,*_=mods
    ready,binding=qualification(plan['paths'],mods)
    need(ready==plan['qualified_deployment'] and binding==plan['qualification'],'Qualified inputs changed')
    need(environment_identity(ready,b)==plan['environment'],'Runtime changed; review, no automatic retry')
    return plan,mods

def freeze(args):
    out=args.output.resolve()
    need(args.authorize_freeze,'Explicit freeze approval required')
    need(sha(out/'draft-protocol.json')==args.reviewed_sha256,'Reviewed plan differs')
    plan,mods=verify_plan(out);r,b,*_=mods
    need(not any((out/c.case_name(row)).exists() for row in plan['schedule']),'Trials exist before freeze')
    r.no_other_witness();resources=b.resource(out)
    p=out/'frozen-protocol.json'
    write(p,{'status':'FROZEN','campaign_id':c.CAMPAIGN,'draft_protocol_sha256':args.reviewed_sha256,'kit_sha256':plan['kit_sha256'],'frozen_at':b.now(),'execution_authorized_per_trial_only':True,'formal_analysis_eligible':False,'resources':resources})
    c.write_hash(out/'frozen-protocol.sha256',sha(p))
    print(json.dumps({'frozen':True,'frozen_protocol_sha256':sha(p),'targets':90,'transactions_submitted':0},indent=2))
    print('SUPPLEMENTAL PROTOCOL FREEZE: PASS — NO ORDERS SUBMITTED')

def previous(out,plan,n):
    ids=set()
    for row in plan['schedule'][:n-1]:
        case=out/c.case_name(row);seal=c.verify_seal(case)
        if c.invalid_disposition(out,row,case,seal):
            identities=[c.get(case,seal,k)['order_id'] for k in ('warmup/accepted.json','target/accepted.json') if k in seal]
        else:
            s=c.get(case,seal,'acquisition-summary.json')
            m=c.get(case,seal,'case-manifest.json')
            need(s['acquisition_completed'] is True and s['execution_valid'] is True and m['row']==row and m['frozen_protocol_sha256']==sha(out/'frozen-protocol.json'),'Prior attempt requires manual review (no automatic replacement)')
            identities=[s['order_id'],s['warmup_order_id']]
        for oid in identities:
            need(oid not in ids,'Duplicate order ID');ids.add(oid)
    need(not any((out/c.case_name(x)).exists() for x in plan['schedule'][n-1:]),'Existing attempt at or after requested slot; never overwrite')
    return ids

def create(out,plan,row,r,b):
    ready=plan['qualified_deployment'];case=out/c.case_name(row);case.mkdir(mode=0o700)
    authority=case/'authority';authority.mkdir(mode=0o700)
    integration=Path(ready['integration']);Ledger=b.backend(integration)
    from witness import ledger as lm
    need(Path(lm.__file__).resolve()==integration/'backend/witness/ledger.py','Incorrect host ledger source')
    lid='formal-'+uuid.uuid4().hex
    Ledger.create(authority/'ledger.sqlite',lid,c.INITIAL,row['carrier_policy']);ledger=Ledger(authority/'ledger.sqlite')
    write(case/'initial-witness-snapshot.json',ledger.snapshot())
    customer=str(uuid.uuid4())
    cfg=c.settings(b.render(Path(ready['app']),integration,authority,lid),row,customer,b.APP_SERVICES)
    cfg['name']=row['project']
    for svc,rec in ready['images'].items():
        s=cfg['services'][svc];s.pop('build',None);s['image']=rec['image'];s['pull_policy']='never'
    write(case/'compose.json',cfg)
    with os.fdopen(os.open(case/'private.env',os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as f:
        f.write('WITNESS_APP_TOKEN='+secrets.token_urlsafe(32)+'\nWITNESS_DB_PASSWORD='+secrets.token_urlsafe(32)+'\n')
    write(case/'jar-checksums.json',ready['jars'])
    data={**row,'row':row,'campaign_id':c.CAMPAIGN,'app':ready['app'],'integration':ready['integration'],
          'ledger_id':lid,'kafka_cluster_id':b.cluster_id(lid),'expected_stock':c.INITIAL,'target_customer':customer,
          'frozen_protocol_sha256':sha(out/'frozen-protocol.json'),'compose_sha256':sha(case/'compose.json'),
          'initial_snapshot_sha256':sha(case/'initial-witness-snapshot.json'),'formal_analysis_eligible':False}
    write(case/'case-manifest.json',data)
    return case,data,cfg,ledger

def runtime(case,ready,data,cfg,ledger,r,b,pristine=False,wait=False):
    # Confirm same authoritative backend actually mounted, normal command (not test failure gate),
    # and same ledger visible within container and to separate local custody process.
    rep=b.check_all(case,data,wait=wait,pristine=pristine);r.verify_runtime(case,ready,data,cfg,rep)
    w=rep['containers']['witness'];wid=w['container_id']
    need(json.loads(b.docker('inspect','-f','{{json .Config.Cmd}}',wid))==cfg['services']['witness']['command'],'Unexpected witness server command')
    need({m['destination']:(m['type'],m['read_write']) for m in w['mounts']}=={'/ledger':('bind',True),'/opt/witness':('bind',False)},'Unexpected witness mounts')
    integration=Path(ready['integration'])
    hashes={}
    for name in ('__init__.py','ledger.py','server.py','reference.py'):
        h=b.docker('exec',wid,'sha256sum','/opt/witness/witness/'+name).split()[0]
        need(h==sha(integration/'backend/witness'/name),'Mounted witness source differs');hashes[name]=h
    actual=json.loads(b.docker('exec',wid,'python','-B','-c',
        'import json; from witness.ledger import Ledger; print(json.dumps(Ledger("/ledger/ledger.sqlite").snapshot()))'))
    host=ledger.snapshot()
    need(actual['configuration']==host['configuration'] and actual['configuration']['ledger_id']==data['ledger_id'],'Different host/container witness ledger')
    matches=actual==host
    rep['witness_runtime_proof']={'normal_command_verified':True,'mounted_source_sha256':hashes,'container_host_snapshot_matches':matches,'snapshot_sha256':actual['snapshot_sha256']}
    return rep

def run(args):
    out=args.output.resolve();n=args.trial
    need(args.authorize_trial and 1<=n<=90,'Explicit authorization and scheduled trial required')
    plan,mods=verify_plan(out,True);r,b,*_=mods;ready=plan['qualified_deployment'];row=plan['schedule'][n-1]
    ids=previous(out,plan,n)
    r.no_other_witness();b.PROJECT=row['project'];b.project_empty()
    for a in range(30):
        try:b.verify_ports(Path(ready['smoke_run']));break
        except RuntimeError as e:
            if 'Host port unavailable' not in str(e) or a==29:raise
            time.sleep(5)
    b.resource(out)
    # Case directory creation is the attempt boundary. No replacement after it exists.
    case=out/c.case_name(row)
    try:
        case,data,cfg,ledger=create(out,plan,row,r,b)
        write(case/'case-started.json',{'at':b.now(),'trial_number':n,'formal_analysis_eligible':False})
        b.compose(case,'config','--quiet')
        b.compose(case,'up','-d','--no-build','--pull','never',capture=False,timeout=600)
        pre=runtime(case,ready,data,cfg,ledger,r,b,True,True);write(case/'preflight.json',pre)
        r.patch_collectors(case,ready)
        wi,wo,ws=r.send(case,'warmup',str(uuid.uuid4()),1,1000,row['carrier_policy'])
        warm=r.observed(case,'warmup',wo,ws,60);wss=ledger.snapshot();write(case/'warmup/witness-snapshot.json',wss)
        need(wo not in ids and warm['order']['status']==('CANCELLED' if row['carrier_policy']=='FAIL' else 'CONFIRMED') and r.effects(wss,wo)==r.contract(wi) and len(wss['entries'])==sum(r.contract(wi).values()),'Warmup failed; no target authorized')
        need(not any(r.outbox_pending(case).values()),'Warmup outbox not drained')
        time.sleep(20);base=ledger.snapshot();write(case/'witness-before.json',base)
        need(base==wss,'Warmup changed during quiet window')
        bs=runtime(case,ready,data,cfg,ledger,r,b);write(case/'environment-before-target.json',bs)
        from witness.ledger import verify_snapshot
        need(bs['stock']==verify_snapshot(base)['stock'],'Warmup stock mismatch')
        need(c.continuity([pre,bs],ready['images'],ready['jars']) and pre['witness_runtime_proof']['container_host_snapshot_matches'] and bs['witness_runtime_proof']['container_host_snapshot_matches'],'Runtime continuity or witness identity lost before target')
        # Missing baseline telemetry is retained as detector incompleteness, not fabricated normal.
        runid=str(uuid.uuid4());collects={'operational_before':r.collect(case,ready,'collect_operational.py',runid,'--phase','before')}
        print(f"Submitting {n}/90 {row['scenario']} exactly once",flush=True)
        ti,oid,start=r.send(case,'target',data['target_customer'],row['quantity'],row['unit_price_cents'],row['carrier_policy'])
        need(oid not in ids|{wo},'Duplicate target order ID')
        write(case/'target-correlation.json',{'collector_run_id':runid,'attempt_id':ti['attempt_id'],'order_id':oid})
        r.observed(case,'target',oid,start,15);final=r.observed(case,'target',oid,start,60)
        deadline=ledger.snapshot();write(case/'target/witness-at-deadline.json',deadline)
        for label,file,subid,opts in [
            ('operational_after','collect_operational.py',runid,('--phase','after')),
            ('state','collect_state.py',runid,('--order-id',oid)),
            ('kafka','collect_kafka.py',runid+'-kafka',()),
            ('trace','collect_trace.py',runid,('--order-id',oid))]:
            collects[label]=r.collect(case,ready,file,subid,*opts)
        write(case/'collector-status.json',collects)
        # Check runtime identity after acquisition. No comparison to target expected effects or status.
        ending=runtime(case,ready,data,cfg,ledger,r,b);write(case/'environment-after-target.json',ending)
        need(c.continuity([pre,bs,ending],ready['images'],ready['jars']),'Runtime continuity lost after target')
        pending=r.outbox_pending(case);write(case/'outbox-pending.json',pending)
        lag=r.check_groups(case,'after');write(case/'consumer-lag-summary.json',lag)
        act=r.activation(case,oid,row['scenario']);write(case/'activation.json',act)
        # Never use activation or observed business effects as validity gates.
        settle=ledger.snapshot();write(case/'target/witness-before-close.json',settle)
        b.compose(case,'stop','-t','30',*b.APP_SERVICES,capture=False,timeout=240)
        b.compose(case,'stop','-t','15','witness',capture=False,timeout=120)
        closed=ledger.snapshot();write(case/'target/witness-closed.json',closed)
        b.compose(case,'stop','-t','20',capture=False,timeout=240)
        need(not b.docker('ps','-q','--filter',f'label=com.docker.compose.project={b.PROJECT}').strip(),'Project not stopped')
        # Only technical/custody facts; reference verdict and collector evaluation deferred.
        summary={'phase':'supplemental-acquisition','trial_number':n,'scenario':row['scenario'],'order_id':oid,'attempt_id':ti['attempt_id'],'warmup_order_id':wo,
                 'observed_status':final['order']['status'],'sample_started_seconds':final['sample_started_seconds'],
                 'activation_matches_assignment':act['matches_assignment'],'collector_status':collects,
                 'witness_window_stable':deadline==settle==closed,'outbox_drained':not any(pending.values()),
                 'consumer_groups_drained':lag['all_groups_seen'] and lag['all_numeric_lags_zero'],
                 'project_stopped':True,'execution_valid':True,'acquisition_completed':True,
                 'reference_label_assigned':False,'formal_analysis_eligible':False}
        write(case/'acquisition-summary.json',summary);r.seal(case);c.verify_seal(case)
        print(json.dumps(summary,indent=2));print('SUPPLEMENTAL ACQUISITION COMPLETE — VERDICTS DEFERRED')
    except BaseException as e:
        if case.exists() and not (case/'SHA256SUMS').exists():
            write(case/'case-error.json',{'type':type(e).__name__,'message':str(e),'recorded_at':b.now(),'automatic_retry':False,'formal_analysis_eligible':False})
            r.seal(case)
        raise

def record_invalid(args):
    """Do not act on detector outcomes. Incomplete technical attempts only, after manual review."""
    out=args.output.resolve();n=args.trial
    need(args.authorize_invalid and 1<=n<=90 and args.reason.strip(),'Explicit manual technical disposition and reason required')
    plan,mods=verify_plan(out,True);r,b,*_=mods;row=plan['schedule'][n-1]
    case=out/c.case_name(row);seal=c.verify_seal(case)
    need('case-error.json' in seal and 'acquisition-summary.json' not in seal,'No eligible incomplete technical attempt')
    err=c.get(case,seal,'case-error.json')
    need(err['automatic_retry'] is False,'Unexpected attempt error record')
    need(not any((out/c.case_name(x)).exists() for x in plan['schedule'][n:]),'Later attempts exist; review')
    r.no_other_witness()
    need(not b.docker('ps','-q','--filter',f'label=com.docker.compose.project={row["project"]}').strip(),'Project still running')
    # User must review submission outcome, effects, stop and preservation before this command.
    # No automatic replacement, restarts, cleanup, or new transactions.
    path=out/f'disposition-{n:03d}.json'
    rec={'row':row,'disposition':'INVALID_TECHNICAL','manual_review':True,'project_stopped':True,'reason':args.reason,
         'replacement_authorized':False,'error_sha256':seal['case-error.json'],'case_seal_sha256':sha(case/'SHA256SUMS'),
         'frozen_protocol_sha256':sha(out/'frozen-protocol.json'),'recorded_at':b.now(),
         'target_submission_started':'target/submission-started.json' in seal,'target_accepted':'target/accepted.json' in seal}
    write(path,rec);c.write_hash(path.with_suffix('.sha256'),sha(path))
    print(json.dumps(rec,indent=2));print('TECHNICAL DISPOSITION RECORDED — NO REPLACEMENT')

def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='action',required=True)
    a=sub.add_parser('prepare')
    for name in ('qualified-kit','recovery-kit','replay-kit','recovered','replay','boundary','output'):a.add_argument('--'+name,required=True,type=Path)
    a=sub.add_parser('freeze');a.add_argument('--output',required=True,type=Path);a.add_argument('--reviewed-sha256',required=True);a.add_argument('--authorize-freeze',action='store_true')
    a=sub.add_parser('run');a.add_argument('--output',required=True,type=Path);a.add_argument('--trial',required=True,type=int);a.add_argument('--authorize-trial',action='store_true')
    a=sub.add_parser('record-invalid');a.add_argument('--output',required=True,type=Path);a.add_argument('--trial',required=True,type=int);a.add_argument('--reason',required=True);a.add_argument('--authorize-invalid',action='store_true')
    args=p.parse_args()
    try:
        c.verify_seal(c.KIT)
        if args.action=='prepare':prepare(args)
        else:
            with (args.output.resolve()/'.campaign.lock').open('a') as lock:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                {'freeze':freeze,'run':run,'record-invalid':record_invalid}[args.action](args)
    except Exception as e:
        print('PAUSED:',e,file=sys.stderr);raise SystemExit(1)
if __name__=='__main__':main()
