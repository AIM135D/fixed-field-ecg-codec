"""Independently check tight bounds and fixed-reference-port feasibility."""

from itertools import combinations, product
from pathlib import Path
import json


NAMES = ("I", "II", "III", "aVR", "aVL", "aVF")
TWICE_NATIVE = ((2, 0), (0, 2), (-2, 2), (-1, -1), (2, -1), (-1, 2))


def words(row, sample):
    numerator = row[0] * sample[0] + row[1] * sample[1]
    return {numerator // 2, (numerator + 1) // 2}


def allowed(native, step, radius):
    return set(range((native - radius + step - 1) // step, (native + radius) // step + 1))


def quotient_projection(rows):
    for i, j in combinations(range(len(rows)), 2):
        a, b = rows[i]
        c, d = rows[j]
        determinant = a * d - b * c
        if determinant:
            def project(y):
                r = (d*y[i] - b*y[j]) // determinant
                s = (a*y[j] - c*y[i]) // determinant
                return tuple(value - x*r - z*s for value,(x,z) in zip(y, rows, strict=True))
            return project
    raise ValueError("rows do not span the source space")


def construct_graph(indices, step, radius, common, fixed=()):
    rows = [TWICE_NATIVE[i] for i in indices]
    project = quotient_projection(rows)
    graph = {}
    for sample in product(range(2*step), repeat=2):
        options = []
        for index, row in zip(indices, rows, strict=True):
            values = words(row, sample)
            if index in fixed:
                (native,) = values
                choice = native // step
                outputs = {choice} & allowed(native, step, radius)
            else:
                allowable = [allowed(word, step, radius) for word in values]
                outputs = set.intersection(*allowable) if common else set.union(*allowable)
            options.append(sorted(outputs))
        edges = {}
        for y in product(*options):
            edges.setdefault(project(y), y)
        graph[sample] = edges
    return graph


def verify_maximum(graph):
    """Basic augmenting paths plus a dual cover certificate."""
    owners = {}

    def visit(left, visited):
        for word in graph[left]:
            if word not in visited:
                visited.add(word)
                if word not in owners or visit(owners[word], visited):
                    owners[word] = left
                    return True
        return False

    for left in graph:
        visit(left, set())
    matching = {left: word for word, left in owners.items()}
    assert len(owners) == len(matching)
    reached = set(graph) - set(matching)
    pending = list(reached)
    neighbours = set()
    while pending:
        node = pending.pop()
        for edge in graph[node]:
            if edge not in neighbours:
                neighbours.add(edge)
                rival = owners[edge]
                if rival not in reached:
                    reached.add(rival)
                    pending.append(rival)
    dual = (set(graph) - reached, neighbours)
    assert sum(map(len, dual)) == len(matching)
    assert all(left in dual[0] or set(edges) <= dual[1] for left, edges in graph.items())
    return matching, reached, neighbours


def evaluate(indices, step, radius, common, fixed=(), include_codebook=False):
    graph = construct_graph(indices, step, radius, common, fixed)
    match, reached, neighbours = verify_maximum(graph)
    result = {
        "ports": [NAMES[i] for i in indices],
        "step": step, "max_native_count_error":radius,
        "branch_intersection":common, "fixed_floor":[NAMES[i] for i in fixed],
        "source_residues": len(graph), "matched":len(match),
        "hall_left_residues":sorted(reached), "hall_neighbour_cosets":sorted(neighbours),
    }
    if include_codebook and len(match)==len(graph):
        result["codebook"]=[graph[point][match[point]] for point in sorted(graph)]
        for point,y in zip(sorted(graph),result["codebook"],strict=True):
            for coordinate,index in zip(y,indices,strict=True):
                assert all(abs(step*coordinate-native)<=radius for native in words(TWICE_NATIVE[index], point))
                if index in fixed:
                    assert coordinate==point[index]//step
    return result


def main():
    lower = [evaluate(indices,4,3,False) for indices in combinations(range(6),4)]
    assert max(r["matched"] for r in lower)==54
    assert all(len(r["hall_left_residues"])>len(r["hall_neighbour_cosets"]) for r in lower)
    achievable = [
        evaluate(indices,step,radius,True,include_codebook=True)
        for step,radius,indices in ((4,4,(0,1,2,3)),(4,3,(0,1,2,3,4)),(8,7,tuple(range(6))))
    ]
    assert all(r["matched"]==r["source_residues"] for r in achievable)
    analytic_collision = []
    for step in (2,4,8,16,32):
        reference = (0,0),(1,0)
        radius = step-2
        choices = [
            [sorted(set.union(*(allowed(word,step,radius) for word in words(row,source))))
             for row in TWICE_NATIVE] for source in reference]
        assert all(all(set(y)<= {0} for y in item) for item in choices)
        analytic_collision.append({"step":step,"radius":radius,"two_sources":reference,"outputs":choices})
    floors = [
        evaluate((0,1,*others),4,4,common,fixed,include_codebook=common)
        for others in combinations(range(2,6),2)
        for fixed in ((0,), (1,), (0,1))
        for common in (False,True)
    ]
    assert all(r["matched"]<r["source_residues"] for r in floors if len(r["fixed_floor"])==2)
    result={"epistemic_scope":"Integer-domain certificates for ECG geometry, audit of mathematical constraints",
            "four_ports_delta4_lower":lower, "constructive_cases":achievable,
            "universal_collision_below_delta_minus_one":analytic_collision,
            "reference_port_tests":floors}
    target=Path(__file__).with_name("frontier-audit.json")
    target.write_text(json.dumps(result,indent=2)+"\n")
    print("four-port lower bound:",max(x["matched"] for x in lower),"/ 64")
    for x in floors:
        if x["ports"]==["I","II","III","aVR"]:
            print(x["fixed_floor"],"intersection" if x["branch_intersection"] else "union", x["matched"],"/ 64")
    print("single fixed reference full cases:",[(x["ports"],x["fixed_floor"]) for x in floors
         if len(x["fixed_floor"])==1 and x["branch_intersection"] and x["matched"]==64])


if __name__=="__main__":
    main()
