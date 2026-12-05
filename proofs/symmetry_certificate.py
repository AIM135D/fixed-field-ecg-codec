"""Transport twelve witness sets across all permutations of the three electrode readings."""
from collections import defaultdict
from itertools import permutations
from pathlib import Path
import json
from receiver_certificate import leads, verify

ROOT=Path(__file__).resolve().parent
ELECTRODE_WEIGHTS=(
    (-2,2,0),(-2,0,2),(0,-2,2),(2,-1,-1),(-1,2,-1),(-1,-1,2)
)
LOOKUP={a:(c,1) for c,a in enumerate(ELECTRODE_WEIGHTS)}
LOOKUP.update({tuple(-v for v in a):(c,-1) for c,a in enumerate(ELECTRODE_WEIGHTS)})


def signed_order(order):
    """old index -> (new index, sign)"""
    table={}
    for new,weight in enumerate(ELECTRODE_WEIGHTS):
        old_weight=tuple(weight[order.index(k)] for k in range(3))
        old,sign=LOOKUP[old_weight]
        table[old]=(new,sign)
    return table


def permute_source(state,order):
    old=(0,*state)
    p0,p1,p2=(old[pos] for pos in order)
    result=(p1-p0,p2-p0)
    x=leads(*state)
    y=leads(*result)
    assert all(y[c]==sign*x[k] for k,(c,sign) in signed_order(order).items())
    return result


def transport(row,order):
    transf=signed_order(order)
    receiver=transf[row['receiver']][0]
    subset=sorted(transf[c][0] for c in row['subset'])
    old_local=[c for c in row['subset'] if c!=row['receiver']]
    obstructions=[]
    for old in row['obstructions']:
        blocks=sorted((transf[c][0],q*transf[c][1]) for c,q in zip(old_local,old['local_word']))
        obstructions.append({'states':[permute_source(state,order) for state in old['states']],
                             'local_word':[q for _,q in blocks]})
    radius=max(abs(k) for h in obstructions for v in h['states'] for k in v)
    return dict(subset=subset,receiver=receiver,radius=radius,obstructions=obstructions)


def key(row):
    return tuple(row['subset']),row['receiver']


def main():
    rows=json.loads((ROOT/'receiver-hall-proof.json').read_bytes())
    orders=list(permutations(range(3)))
    groups=defaultdict(list)
    for row in rows:
        row_orbit=tuple(sorted({key(transport(row,p)) for p in orders}))
        groups[row_orbit].append(row)
    representatives=[]
    expansion={}
    for group,items in sorted(groups.items()):
        assert len(group)==len(items)
        rep=min(items,key=lambda r:(r['radius'],len(r['obstructions']),key(r)))
        representatives.append(rep)
        for order in orders:
            proof=transport(rep,order)
            expansion[key(proof)]=proof
    report=verify(list(expansion.values()))
    summary={'native_ties':'nearest with ties to even, odd under sign reflection',
             'transformation':'permute three electrode values then use their two differences from the first',
             'orbits':len(representatives),'topologies_reconstructed_and_checked':len(report),
             'witness_patterns':sum(len(r['obstructions']) for r in representatives),
             'representatives':representatives}
    (ROOT/'receiver-symmetry-certificate.json').write_text(json.dumps(summary,separators=(',',':'))+'\n')
    print(summary['orbits'],summary['witness_patterns'],len(report))

if __name__=='__main__':main()
