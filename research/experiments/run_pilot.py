import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import fcntl
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAMPAIGN = ROOT / 'experiments/campaigns/pilot-001'
SCENARIOS = {'PAY-00','PAY-01','PAY-02','PAY-03','INV-01','INV-02','CMP-01','CTRL-01','CTRL-02'}
REVISION = '338acca1f2a4a9f326f99591eed372d121e6102d'

def now():
    return datetime.now(timezone.utc).isoformat()

def write(path, data):
    with path.open('x') as f:
        json.dump(data, f, indent=2)
        f.write('\n'); f.flush(); os.fsync(f.fileno())

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--block', type=int, choices=range(1,6), required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT))
    from experiments import environment
    with (CAMPAIGN / '.campaign.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        manifest_path = CAMPAIGN / 'campaign-manifest.json'
        raw = manifest_path.read_bytes()
        manifest = json.loads(raw)
        schedule = manifest['schedule']
        assert manifest['application_revision'] == REVISION
        assert len(schedule) == 45
        assert [x['trial_number'] for x in schedule] == list(range(1,46))
        for b in range(1,6):
            rows = [x for x in schedule if x['block'] == b]
            assert len(rows) == 9 and {x['scenario'] for x in rows} == SCENARIOS
            assert [x['position'] for x in rows] == list(range(1,10))
        for b in range(1,args.block):
            prior = json.loads((CAMPAIGN / f'block-{b}-summary.json').read_text())
            if not prior['block_passed']:
                raise RuntimeError('Previous block requires review')
        environment.verify_clean_configuration()
        environment.wait_healthy()
        snap = environment.snapshot()
        assert snap['git']['revision'] == REVISION and snap['git']['working_tree_clean']
        assert snap['stock']['P100'] >= 25
        directory = CAMPAIGN / f'block-{args.block}'
        directory.mkdir(exist_ok=False)
        write(directory / 'start.json', {'started_at':now(), 'manifest_sha256':hashlib.sha256(raw).hexdigest(), 'environment':snap})
        results=[]
        for row in [x for x in schedule if x['block']==args.block]:
            n=row['trial_number']; scenario=row['scenario']; started=time.monotonic()
            prefix=directory / f'trial-{n:02d}'
            write(prefix.with_suffix('.start.json'), {**row,'started_at':now()})
            print(f'\n=== Trial {n:02d}/45: {scenario} ===',flush=True)
            run_ids=set(); rc=None; error=None; summary=None
            try:
                with prefix.with_suffix('.log').open('x') as log:
                    proc=subprocess.Popen([sys.executable,'-u','-m','experiments.run_trial_v2','--scenario',scenario],cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
                    try:
                        for line in proc.stdout:
                            log.write(line); log.flush()
                            print(line,end='',flush=True)
                            match=re.match(r'^Run ID:\s*([0-9a-f-]{36})\s*$',line)
                            if match: run_ids.add(match.group(1))
                        rc=proc.wait()
                    except KeyboardInterrupt:
                        # Terminal Ctrl-C normally reaches both processes. Wait for cleanup.
                        proc.wait()
                        raise
                if len(run_ids)!=1: raise RuntimeError(f'Expected one run ID: {run_ids}')
                run_id=next(iter(run_ids))
                evidence=ROOT/'evidence'/run_id
                summary=json.loads((evidence/'final-summary.json').read_text())
                if summary['run_id']!=run_id or summary['scenario']!=scenario: raise RuntimeError('Summary correlation mismatch')
                subprocess.run(['shasum','-a','256','-c',str(evidence/'SHA256SUMS')],cwd=ROOT,check=True,stdout=subprocess.DEVNULL)
                environment.verify_clean_configuration()
                environment.wait_healthy()
            except (Exception,KeyboardInterrupt) as exc:
                error=repr(exc)
            result={**row,'run_ids':sorted(run_ids),'exit_code':rc,'error':error,'elapsed_seconds':time.monotonic()-started,'finished_at':now(),'summary':summary,'formal_analysis_eligible':False}
            result['passed']=error is None and rc==0 and bool(summary and summary['automation_validation_passed'] and summary['restoration_verified'])
            write(prefix.with_suffix('.result.json'),result)
            results.append(result)
            if not result['passed']:
                print('BLOCK PAUSED: review retained evidence; no automatic retry.',flush=True)
                break
        report={'block':args.block,'scheduled':9,'attempted':len(results),'passed':sum(x['passed'] for x in results),'block_passed':len(results)==9 and all(x['passed'] for x in results),'results':results,'finished_at':now()}
        write(CAMPAIGN/f'block-{args.block}-summary.json',report)
        print(json.dumps({k:v for k,v in report.items() if k!='results'},indent=2))
        return 0 if report['block_passed'] else 1

if __name__=='__main__':
    raise SystemExit(main())
