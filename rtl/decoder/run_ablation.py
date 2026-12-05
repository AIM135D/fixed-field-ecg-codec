"""Compare fixed-interface W16 decoder descriptions with independently replayable maps."""

from argparse import ArgumentParser
from collections import Counter
from datetime import datetime, timezone
from functools import lru_cache
from hashlib import sha256
from itertools import product
from pathlib import Path
import json
import platform
import re
import subprocess
import time

HERE = Path(__file__).resolve().parent
LEGACY = HERE.parent / "legacy/export.sv"
SKY = Path("sky130_fd_sc_hd__tt_025C_1v80.lib")
FACTOR = HERE.parent / "legacy/expanded_rtl.sv"
TOPS = ("decoder_full", "decoder_rom", "decoder_explicit")
FLOWS = ("lut-default", "lut-aggressive", "sky-default", "sky-aggressive", "xilinx-seven")
BANNED_CELLS = "-dont_use sky130_fd_sc_hd__lpflow_* -dont_use sky130_fd_sc_hd__probe*"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def yosys(output, tag, script):
    path = output / f"{tag}.ys"
    log = path.with_suffix(".log")
    path.write_text("\n".join(script) + "\n")
    cmd = ["yosys", "-Q", "-T", "-s", str(path)]
    start = time.monotonic()
    with log.open("wb") as stream:
        run = subprocess.run(cmd, stdout=stream, stderr=subprocess.STDOUT, timeout=90)
    if run.returncode:
        raise RuntimeError(f"{log} (exit {run.returncode})")
    return log, time.monotonic() - start


def cell_depth(module, cells):
    producers = {
        bit: key
        for key, cell in cells.items()
        for port, bits in cell["connections"].items()
        if cell["port_directions"][port] == "output"
        for bit in bits
        if isinstance(bit, int)
    }

    @lru_cache(maxsize=None)
    def depth(key):
        cell = cells[key]
        parent_depths = [
            depth(producers[bit])
            for port, bits in cell["connections"].items()
            if cell["port_directions"][port] == "input"
            for bit in bits
            if bit in producers
        ]
        return 1 + max(parent_depths, default=0)

    output_depths = {
        port: max((depth(producers[bit]) for bit in info["bits"] if bit in producers), default=0)
        for port, info in module["ports"].items()
        if info["direction"] == "output"
    }
    return max(output_depths.values()), output_depths


def map_design(args, flow, top):
    out = args.output
    tag = f"{flow}-{top}"
    json_path = out / f"{tag}.json"
    netlist = out / f"{tag}.v"
    sources = f"read_verilog -sv {args.legacy} {HERE/'decoder.sv'} {HERE/'decoder_rom.sv'}"
    modules = [sources]
    if flow == "xilinx-seven":
        modules += [f"synth_xilinx -family xc7 -top {top} -flatten -noiopad -noclkbuf",
                    "stat"]
    else:
        modules += [f"synth -top {top} -flatten -noabc"]
        target = f"abc -liberty {args.liberty} {BANNED_CELLS}" if flow.startswith("sky-") else "abc -lut 4"
        if flow.endswith("-aggressive"):
            script = "aggressive-sky.abc" if flow.startswith("sky-") else "aggressive-lut.abc"
            target += f" -script {HERE / script}"
        modules += [target, "clean"]
        modules += [f"stat -liberty {args.liberty}" if flow.startswith("sky-") else "stat"]
    modules += [f"write_json {json_path}", f"write_verilog -noattr -noexpr {netlist}"]
    log, elapsed = yosys(out, tag, modules)
    net = json.loads(json_path.read_text())["modules"][top]
    cells = {key: cell for key, cell in net["cells"].items() if cell["type"] != "$scopeinfo"}
    tally = Counter(cell["type"] for cell in cells.values())
    row = {
        "flow": flow, "top": top, "cells": dict(tally), "cell_count": sum(tally.values()),
        "seconds": elapsed, "netlist_sha256": digest(json_path), "mapping_log": log.name,
    }
    if flow.startswith("lut-"):
        if set(tally) != {"$lut"}:
            raise ValueError(f"Unexpected generic primitive mix in {json_path}: {tally}")
        widths = Counter(int(cell["parameters"]["WIDTH"], 2) for cell in cells.values())
        if max(widths) > 4:
            raise ValueError(f"Generic LUT uses over four inputs: {json_path}")
        row.update(lut4_area=row["cell_count"], lut_depth=cell_depth(net, cells)[0],
                   lut_input_counts=dict(sorted(widths.items())))
    elif flow.startswith("sky-"):
        assert all(name.startswith("sky130_fd_sc_hd__") for name in tally)
        area = re.findall(r"Chip area for .*?:\s*([\d.]+)", log.read_text())
        row["comb_stdcell_area_um2"] = float(area[-1])
    else:
        row["xilinx_primitive_depth"] = cell_depth(net, cells)[0]
        row["xilinx_lut_primitive_count"] = sum(
            count for cell, count in tally.items() if re.fullmatch(r"LUT[1-6]", cell)
        )
    (out / f"{tag}.row.json").write_text(json.dumps(row, indent=2) + "\n")

    # The CEC domain is each mapped implementation's own RTL, with all 64 input
    # word bits unconstrained for that implementation.
    verification = [
        sources, f"hierarchy -top {top}", "proc", "flatten", "memory_map", "opt",
        f"rename {top} gold", "select -clear", "design -stash rtl",
        f"read_json {json_path}", "design -stash gate",
        "design -copy-from rtl -as gold gold",
        f"design -copy-from gate -as impl {top}",
    ]
    if flow.startswith("sky-"):
        verification += [f"read_liberty -ignore_miss_func -ignore_miss_dir -ignore_miss_data_latch {args.liberty}"]
    elif flow == "xilinx-seven":
        verification += ["read_verilog +/xilinx/cells_sim.v"]
    verification += [
        "miter -equiv gold impl verify_map", "hierarchy -top verify_map",
        "proc", "opt", "flatten", "opt",
        "sat -verify -set-def-inputs -prove trigger 0",
    ]
    check, equivalent_s = yosys(out, f"{tag}-equiv", verification)
    row.update(mapped_equivalent=True, equivalence_seconds=equivalent_s, proof_log=check.name)
    (out / f"{tag}.row.json").write_text(json.dumps(row, indent=2) + "\n")
    return row


def check_source(args):
    maps = [f"read_verilog -sv {args.legacy} {args.factor} {HERE/'decoder.sv'} "
            f"{HERE/'decoder_rom.sv'} {HERE/'domain_proof.sv'}"]
    normalize = ["memory_map", "opt"]
    yosys(args.output, "proof-total", maps + ["prep -top decoder_total_proof -flatten", *normalize,
          "sat -verify -set-def-inputs -prove equal 1 -prove old_factored_equal 1"])
    yosys(args.output, "proof-d4", maps + ["prep -top decoder_domain_proof -flatten", *normalize,
          "sat -verify -set-def-inputs -prove pass 1", "sat -set valid_d4 1 -show-ports"])
    struct = args.output / "four-lut-structure.json"
    yosys(args.output, "proof-structure", maps + ["hierarchy -top decoder_explicit",
          "proc", "opt_clean", f"write_json {struct}"])
    top = json.loads(struct.read_text())["modules"]["decoder_explicit"]
    assert len(top["cells"]) == 4 and all("\\ecg_lut4" in data["type"]
                                          for data in top["cells"].values())
    return {"lut4_instances": len(top["cells"]), "logic_depth": cell_depth(top, top["cells"])[0]}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--legacy", type=Path, default=LEGACY)
    parser.add_argument("--factor", type=Path, default=FACTOR)
    parser.add_argument("--liberty", type=Path, default=SKY)
    args = parser.parse_args()
    for name in ("output", "legacy", "factor", "liberty"):
        setattr(args, name, getattr(args, name).resolve())
    args.output.mkdir(parents=True)
    pin = "ec0e1067a35c8bf20b11e58d1e8ac53326067e4dac84a125cc1b917a3518d0d9"
    assert digest(args.liberty) == pin, "Unexpected SKY130HD TT library"
    result = {
        "status": "EXPLORATORY / NOVELTY UNVERIFIED",
        "case": "W16 pure combinational broadcast decoder",
        "scope": "ROM and 4-LUT4 verified over all 128 residues. Behavioral inverse shares correctness on D4.",
        "toolchain": {
            "yosys": subprocess.check_output(["yosys", "-V"], text=True).strip(),
            "abc": subprocess.check_output(["yosys-abc", "-c", "version"], text=True).splitlines()[-1],
            "platform": platform.platform(),
            "python": platform.python_version(),
        },
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "source_sha256": {path.name: digest(path) for path in [
            Path(__file__), args.legacy, args.factor, args.liberty,
            *(HERE / name for name in ("decoder.sv", "decoder_rom.sv", "domain_proof.sv",
              "aggressive-lut.abc", "aggressive-sky.abc", "truth-table.csv", "make_truth_table.py")),
        ]},
        "explicit_structure": check_source(args),
        "results": [],
    }
    summary = args.output / "results.json"
    for flow, top in product(FLOWS, TOPS):
        try:
            row = map_design(args, flow, top)
        except (ValueError, RuntimeError, AssertionError, IndexError, subprocess.TimeoutExpired) as error:
            rowfile = args.output / f"{flow}-{top}.row.json"
            row = json.loads(rowfile.read_text()) if rowfile.is_file() else {"flow": flow, "top": top}
            row.update(error=str(error), mapped_equivalent=False)
        result["results"].append(row)
        print(json.dumps(row), flush=True)
        summary.write_text(json.dumps(result, indent=2) + "\n")
    if not all(row["mapped_equivalent"] for row in result["results"]):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
