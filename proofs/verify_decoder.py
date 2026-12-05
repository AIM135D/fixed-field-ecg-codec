"""Cross-check the LUT minimality certificate and periodic parity necessity."""
from collections import Counter
from itertools import combinations, product
from pathlib import Path
from fractions import Fraction
from math import ceil, floor
import json


HERE = Path(__file__).resolve().parent


def native_cases():
    for x,y,i_low,j_low in product(range(-2,3),range(-2,3),range(2),range(2)):
        i,j = 2*x+i_low,2*y+j_low
        expected = Fraction(-i-j,2)
        for a in sorted({floor(expected),ceil(expected)}):
            yield x,y,i,j,j-i,a


def verify_rigidity():
    cases = list(native_cases())
    leading = []
    failures = 0
    for sender,third,avr in product(range(16),repeat=3):
        seen = {}
        for x,y,i,j,k,a in cases:
            message = (sender >> (i % 4)) & 1
            z = k//2+(k%2)*((third >> (2*((k%4)//2)+message)) & 1)
            u = a//2+(a%2)*((avr >> (2*((a%4)//2)+message)) & 1)
            label = x,y,z,u
            if label in seen and seen[label] != (i,j):
                failures += 1
                break
            seen[label] = i,j
        else:
            leading.append({"i_message_mask":sender,"iii_rounding_mask":third,"avr_rounding_mask":avr})
    if leading != [
        {"i_message_mask":5,"iii_rounding_mask":10,"avr_rounding_mask":10},
        {"i_message_mask":10,"iii_rounding_mask":5,"avr_rounding_mask":5},
    ]:
        raise ValueError("The periodic cases disagree with the parity uniqueness theorem")
    return {"coarse_ref_boxes":25,"native_cases":len(cases),"tested":16**3,"collision_cases":failures,
            "surviving_rules":leading}


def verify_lut():
    doc=json.loads((HERE/"results/decoder-certificate.json").read_bytes())
    labels=tuple(doc["input_labels"])
    table={tuple(row["slots"]):tuple(row["suffix"]) for row in doc["table"]}
    # Recreate signatures from literal floors and ceils of signed source
    # coordinates without using the graph or the circuit constructor.
    generated={}
    for x,y,i,j,k,a in native_cases():
        use_up = (i % 2)==0
        z=ceil(Fraction(k,2)) if use_up else floor(Fraction(k,2))
        u=ceil(Fraction(a,2)) if use_up else floor(Fraction(a,2))
        key=(x%2,(x//2)%2,y%2,(y//2)%2,z%2,(z//2)%2,u%2)
        q=(i%2,j%2)
        if key in generated and generated[key]!=q:
            raise ValueError("Different labels meet on a reachable signature")
        generated[key]=q
    if generated!=table or len(table)!=80 or len({tuple(v) for v in table.values()})!=4:
        raise ValueError("The archived reachable table is not the full signed table")
    certs=Counter()
    for index,name in enumerate(("r","s")):
        essential=set()
        for label,pair in doc["essential_variable_witnesses"][name].items():
            if pair is None:
                continue
            a,b=map(tuple,pair)
            changes={labels[n] for n in range(7) if a[n]!=b[n]}
            assert changes=={label} and table[a][index]!=table[b][index]
            essential.add(label)
        valid_support_combinations={(a,b) for a in combinations(labels,4) for b in combinations(labels,3)
                                    if essential<=(set(a)|set(b))}
        assert len(essential)>4
        for row in doc["decompositions"][name]:
            inner,shown=tuple(row["inner_bits"]),tuple(row["visible_bits"])
            valid_support_combinations.remove((inner,shown))
            ii,oo=([labels.index(k) for k in group] for group in (inner,shown))
            cycle=row["odd_cycle"]
            assert cycle[0]==cycle[-1] and len(cycle)%2==0 and len(cycle)>=4
            for left,right,given in zip(cycle[:-1],cycle[1:],row["outer_assignments"],strict=True):
                pair=set()
                for pattern in (left,right):
                    possible={out[index] for bits,out in table.items() if [bits[j] for j in oo]==given
                              and [bits[j] for j in ii]==pattern}
                    assert len(possible)==1
                    pair |= possible
                assert pair=={0,1}
            certs[name]+=1
        assert not valid_support_combinations
    assert dict(certs)=={"r":95,"s":35}
    return {"signatures":len(table),"independently_checked_odd_cycles":dict(certs)}


if __name__=="__main__":
    result={"lut4_recalculation":verify_lut(),"periodic_necessity":verify_rigidity()}
    out=HERE/"results/decoder-verification.json"
    out.write_text(json.dumps(result,indent=2)+"\n")
    print(result)
