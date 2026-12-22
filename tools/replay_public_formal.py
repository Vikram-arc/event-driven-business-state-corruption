#!/usr/bin/env python3
"""Read-only computational replay of the sealed formal campaign."""
import argparse, hashlib, json, sys
from pathlib import Path
from collections import Counter
from datetime import datetime, timezone

def sha(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--evidence',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    root=a.evidence.resolve()/'formal-001/research'
    output=a.output.resolve()
    if output.is_relative_to(a.evidence.resolve()) or output.exists():
        p.error('Output must be new and outside evidence')
    sys.dont_write_bytecode=True
    sys.path.insert(0,str(root))
    source=root/'experiments/replay_final_v3.py'
    rec=root/'analysis/formal-001/pipeline/reconcile_campaign.py'
    assert sha(source)=='4278fd22ac0924a86cd249790866448d0a62d57ff0ac5682efe0b9a7c5c7ef99'
    assert sha(rec)=='d25b908947e3af79a316362e3a7eae1be877d10916c24174e7b62ec629bae9c8'
    from experiments import replay_final_v3 as replay
    sys.path.insert(0,str(rec.parent))
    import reconcile_campaign as reconcile
    assert replay.ROOT==root
    output.mkdir(parents=True)
    checks=Counter(); verdicts=Counter(); failures=[]; passed=0
    with reconcile.campaign_lock(root):
        rows, receipt=reconcile.reconcile(root)
        assert len(rows)==540
        with (output/'trial-replay-results.jsonl').open('x') as f:
            for row in rows:
                run=row['record']['run_ids'][0]
                result=replay.replay(run)
                f.write(json.dumps(result,default=str)+'\n')
                checks.update(k for k,v in result['checks'].items() if v)
                verdicts.update(k for k,v in result['comparisons'].items() if v['match'])
                if result['all_checks_passed']: passed+=1
                else: failures.append(run)
    receipt.update(recorded_at=datetime.now(timezone.utc).isoformat(),passed=passed,failures=failures,checks=dict(checks),verdict_matches=dict(verdicts),independent_replication_claimed=False,clean_machine_reproduction_claimed=False)
    (output/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
    assert passed==540 and len(checks)==11 and set(checks.values())=={540}
    assert set(verdicts)=={'D1','D2','D3','D4','D5','ORACLE'} and set(verdicts.values())=={540}
    print('FORMAL COMPUTATIONAL REPLAY: PASS')
if __name__=='__main__': main()
