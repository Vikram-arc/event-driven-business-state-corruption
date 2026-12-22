"""Paired block-level estimands from the frozen SAP. Descriptive by default."""
from itertools import product
import random
from performance_metrics import ratio

def quantile(values, p):
    if not values: return None
    a=sorted(values)
    i=(len(a)-1)*p
    lo=int(i); hi=min(lo+1,len(a)-1)
    return a[lo]+(a[hi]-a[lo])*(i-lo)

def paired_blocks(trials, detectors, a,b, blocks=60):
    lookup={(r["run_id"],r["detector"]):r["verdict"] for r in detectors}
    result=[[0,0] for _ in range(blocks)]
    for r in trials:
        if r["ground_truth_eligible"] and r["oracle"]=="CORRUPTED":
            i=r["block"]-1
            result[i][0]+=int(lookup[r["run_id"],a]=="ALERT")-int(lookup[r["run_id"],b]=="ALERT")
            result[i][1]+=1
    return result

def bootstrap(pairs, replicates=10000):
    rng=random.Random(20261218)
    samples=[]; omitted=0
    for _ in range(replicates):
        selected=rng.choices(pairs,k=len(pairs))
        n=sum(x[1] for x in selected)
        if n: samples.append(100*sum(x[0] for x in selected)/n)
        else: omitted+=1
    lo,hi=quantile(samples,.025),quantile(samples,.975)
    return {"ci_lower_pp":lo,"ci_upper_pp":hi,"bootstrap_replicates":replicates,
            "undefined_replicates":omitted,"degenerate_interval":lo is not None and lo==hi,
            "bootstrap_seed":20261218}

def sign_flip(pairs, replicates=100000):
    vals=[x[0] for x in pairs if x[0]]
    observed=abs(sum(vals))
    if len(vals)<=16:
        n=2**len(vals)
        extreme=sum(abs(sum(s*v for s,v in zip(signs,vals)))>=observed for signs in product((-1,1),repeat=len(vals)))
        return extreme/n,"exact two-sided",n
    rng=random.Random(20261219)
    extreme=sum(abs(sum(v if rng.getrandbits(1) else -v for v in vals))>=observed for _ in range(replicates))
    return (extreme+1)/(replicates+1),"Monte Carlo two-sided",replicates

def holm(pvalues):
    ordered=sorted(enumerate(pvalues),key=lambda x:x[1])
    out=[None]*len(ordered); previous=0
    for i,(j,p) in enumerate(ordered):
        previous=max(previous,min(1,(len(ordered)-i)*p)); out[j]=previous
    return out

def comparisons(trials,detectors,assumptions=None,blocks=60):
    results=[]
    for a,b in (("D4","D1"),("D5","D4")):
        pairs=paired_blocks(trials,detectors,a,b,blocks)
        num=sum(x[0] for x in pairs); den=sum(x[1] for x in pairs)
        delta=ratio(100*num,den)
        row={"comparison":f"{a} - {b}","corrupted_transactions":den,"blocks":blocks,
             "blocks_with_corruption":sum(x[1]>0 for x in pairs),"paired_difference_pp":delta,
             **bootstrap(pairs),"p_value":None,"holm_adjusted_p":None,"test_method":"not performed",
             "assumption_note":assumptions or "Exchangeability not established; descriptive effects and conditional bootstrap intervals only."}
        if assumptions and den:
            row["p_value"],row["test_method"],row["permutations"]=sign_flip(pairs)
        results.append(row)
    if all(r["p_value"] is not None for r in results):
        for r,p in zip(results,holm([r["p_value"] for r in results])):
            r["holm_adjusted_p"]=p
    return results
