"""Cover every three-scalar-encoder table by explicit finite Hall obstructions."""
from collections import defaultdict
from itertools import combinations,product
from pathlib import Path
import csv,json

ROOT=Path(__file__).resolve().parent


def nearest(n):
    return sorted({n//2,(n+1)//2})


def leads(i,j):
    def round_even(n):
        low,high=n//2,(n+1)//2
        return low if low%2==0 else high
    return (i,j,j-i,*(round_even(n) for n in (-i-j,2*i-j,2*j-i)))


def variables(points,local):
    return sorted({(c,v[c]) for xy in points for v in [leads(*xy)] for c in local if v[c]%2})


def bit_universe(keys):
    size=1<<len(keys)
    all_bits=(1<<size)-1
    # bit m names local assignment m. For a variable at index p the
    # blocks of zero and one each have length 2**p in this integer.
    up={key: (all_bits//((1<<(1<<p))+1))<<(1<<p) for p,key in enumerate(keys)}
    return all_bits,up


def witness_cube(witness,receiver,local,all_bits,up):
    xy_list=[tuple(p) for p in witness['states']]
    assert len(set(xy_list))==len(xy_list)
    word=witness['local_word']
    possible=set()
    active=all_bits
    for xy in xy_list:
        raw=leads(*xy)
        possible.update(nearest(raw[receiver]))
        for c,q in zip(local,word):
            z=raw[c]
            assert q in nearest(z)
            if z%2:
                mask=up[c,z]
                active &= mask if q==z//2+1 else all_bits^mask
    assert len(possible)<len(xy_list)
    return active


def collect(points,local,receiver,all_bits,up):
    buckets=defaultdict(list)
    for xy in points:
        raw=leads(*xy)
        for word in product(*(nearest(raw[c]) for c in local)):
            buckets[word].append((xy,min(nearest(raw[receiver])),max(nearest(raw[receiver]))))
    obstructions={}
    for word,group in buckets.items():
        levels=sorted({k for _,lo,hi in group for k in (lo,hi)})
        for lo in levels:
            for hi in levels:
                needed=hi-lo+2
                if needed<2 or needed>6:continue
                candidates=[xy for xy,a,b in group if a>=lo and b<=hi]
                for selection in combinations(candidates,needed):
                    witness={'states':selection,'local_word':word}
                    cube=witness_cube(witness,receiver,local,all_bits,up)
                    if cube and (cube not in obstructions or len(selection)<len(obstructions[cube]['states'])):
                        obstructions[cube]=witness
    return obstructions


def make_proof(subset,receiver,radius):
    points=list(product(range(-radius,radius+1),repeat=2))
    local=tuple(c for c in subset if c!=receiver)
    keys=variables(points,local)
    full,up=bit_universe(keys)
    obs=collect(points,local,receiver,full,up)
    covered=0;selected=[]
    while covered!=full:
        avail=max(obs,key=lambda x:((x&(full^covered)).bit_count(),-len(obs[x]['states'])))
        if not avail & ~covered:
            return None
        covered|=avail
        selected.append(obs[avail]);del obs[avail]
        if not obs and covered!=full:return None
    return {'subset':subset,'receiver':receiver,'radius':radius,'obstructions':selected}


def verify(rows):
    checked=set();stats=[]
    for row in rows:
        bad_points=row['obstructions']
        subset=tuple(row['subset']);receiver=row['receiver']
        local=tuple(c for c in subset if c!=receiver)
        assert len(local)==3 and len(set(subset))==4 and set(subset)<=set(range(6))
        points={tuple(p) for o in bad_points for p in o['states']}
        assert all(max(map(abs,p))<=row['radius'] for p in points)
        keys=variables(points,local)
        full,up=bit_universe(keys);covered=0
        for w in bad_points:
            assert len(w['local_word'])==3
            covered|=witness_cube(w,receiver,local,full,up)
        assert covered==full
        checked.add((subset,receiver))
        stats.append(dict(quartet=''.join(map(str,subset)),receiver=receiver,radius=row['radius'],witness_states=len(points),
                          local_variables=len(keys),assignments=1<<len(keys),hall_obstructions=len(bad_points),
                          max_witness=max(len(w['states']) for w in bad_points)))
    assert checked=={(q,r) for q in combinations(range(6),4) for r in q}
    return stats


def main():
    proofs=[]
    for q in combinations(range(6),4):
        for r in q:
            proof=make_proof(q,r,2)
            if proof is None:proof=make_proof(q,r,3)
            if proof is None:raise ValueError(('no finite cover',q,r))
            proofs.append(proof)
    path=ROOT/'receiver-hall-proof.json'
    path.write_text(json.dumps(proofs,separators=(',',':'))+'\n')
    rows=verify(json.loads(path.read_text()))
    with (ROOT/'receiver-hall-summary.csv').open('w') as f:
        w=csv.DictWriter(f,rows[0]);w.writeheader();w.writerows(rows)
    print('proofs',len(rows),'total obstructions',sum(r['hall_obstructions'] for r in rows),
          'largest Hall witness',max(r['max_witness'] for r in rows),'bytes',path.stat().st_size)

if __name__=='__main__':main()
