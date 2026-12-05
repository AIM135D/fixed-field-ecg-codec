"""Build a finite independently checkable obstruction to arbitrary separable nearest rounding."""
from itertools import combinations,product
from pathlib import Path
import json
from local_table_challenge import dpll
from phase_probe import native_leads

OUT=Path(__file__).resolve().parent


def clauses_for_square():
    points=list(product(range(-4,5),repeat=2))
    ids={}
    witnesses={}
    for l,r in combinations(points,2):
        needed={}
        for c,(x,y) in enumerate(zip(native_leads(*l,1),native_leads(*r,1))):
            if x==y:continue
            candidate_low=max(x//2,y//2)
            candidate_high=min((x+1)//2,(y+1)//2)
            if candidate_low>candidate_high:break
            assert candidate_low==candidate_high
            for v in (x,y):
                if v%2:
                    variable=(c,v)
                    if variable not in ids:ids[variable]=len(ids)+1
                    needed[ids[variable]]=candidate_low-v//2
        else:
            clause=tuple(sorted((v if bit==0 else -v for v,bit in needed.items()),key=abs))
            if clause not in witnesses:witnesses[clause]=(l,r)
    return ids,witnesses


def make_proof(clauses,assignment):
    assignment=dict(assignment);units=[]
    while True:
        unresolved=[]
        for k,c in enumerate(clauses):
            if any(assignment.get(abs(t))==(t>0) for t in c):continue
            avail=[t for t in c if abs(t) not in assignment]
            if not avail:return {'units':units,'clash':k}
            if len(avail)==1:
                u=avail[0];assignment[abs(u)]=u>0;units.append(k);break
            unresolved.extend(abs(t) for t in avail)
        else:
            assert unresolved,'Found a satisfying assignment instead of a refutation'
            v=max(set(unresolved),key=lambda i:(unresolved.count(i),-i))
            return {'units':units,'split':v,'false':make_proof(clauses,assignment|{v:False}),
                    'true':make_proof(clauses,assignment|{v:True})}


def main():
    ids,witnesses=clauses_for_square()
    core=sorted(witnesses,key=lambda x:(len(x),tuple(map(abs,x)),x))
    original=len(core)
    for c in reversed(core.copy()):
        trial=[a for a in core if a!=c]
        status,_,_=dpll(tuple(trial),50000,.6)
        if status=='unsatisfiable':core=trial
    used=sorted({abs(t) for c in core for t in c})
    compact={v:k+1 for k,v in enumerate(used)}
    new_clauses=[tuple(compact[abs(t)]*(1 if t>0 else -1) for t in c) for c in core]
    rev={v:k for k,v in ids.items()}
    certificate={'stage':'exploratory finite proof artifact; external review pending','native_rule':1,'gain':'1/2',
                 'domain':'two integers in [-4,4]^2','variables':[{'id':compact[v],'channel_zero_based':rev[v][0],'odd_native':rev[v][1]} for v in used],
                 'clauses':[{'avoid':new,'source_pair':witnesses[old]} for old,new in zip(core,new_clauses)],
                 'proof':make_proof(new_clauses,{})}
    (OUT/'finite-separability-certificate.json').write_text(json.dumps(certificate,indent=2)+'\n')
    print(original,'original clauses;',len(core),'retained clauses;',len(used),'variables;',len({p for c in core for p in witnesses[c]}),'distinct source points')


if __name__=='__main__':main()
