"""Extract register timing and activity-based dynamic power after routing."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from shutil import which
import json
import os
import re
import subprocess
import time


NUMBER=r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"


def shell(cmd, directory, logfile, env=None, timeout=360):
    with logfile.open("wb") as stream:
        run=subprocess.run(cmd,cwd=directory,env=env,stdout=stream,
                           stderr=subprocess.STDOUT,timeout=timeout)
    if run.returncode:
        raise RuntimeError(f"Command exited {run.returncode}: {logfile}")
    return logfile.read_text(errors="replace")


def run_openroad(commands, case_dir, files, stage):
    script=case_dir/f"{stage}.tcl"
    script.write_text(commands+"\n")
    env={**os.environ,**{f"EDA_{name.upper()}":str(path) for name,path in files.items()}}
    return shell(["openroad","-exit",str(script)],case_dir,case_dir/f"{stage}.log",env)


LOAD=r"""
read_liberty $::env(EDA_LIB)
read_db $::env(EDA_ODB)
read_sdc $::env(EDA_SDC)
read_spef $::env(EDA_SPEF)
"""

REG_TIMING=LOAD+r"""
set launch [all_registers -output_pins]
set capture [all_registers -data_pins]
if {[llength $launch] == 0 || [llength $capture] == 0} {
  error "Missing register endpoint pins"
}
puts "SCI_TIMING_SETUP"
report_checks -from $launch -to $capture -path_delay max -group_path_count 1 -digits 6
puts "SCI_TIMING_HOLD"
report_checks -from $launch -to $capture -path_delay min -group_path_count 1 -digits 6
puts "SCI_TIMING_END"
"""

POWER=LOAD+r"""
create_clock -name core_clock -period $::env(EDA_PERIOD) [get_ports clk]
read_vcd -scope tb/dut $::env(EDA_VCD)
report_activity_annotation
report_power -digits 6
"""


def first_slack(text):
    results=re.findall(rf"({NUMBER})\s+slack\s+\((?:MET|VIOLATED)\)",text)
    if not results:
        raise ValueError("No explicitly reported reg-to-reg slack")
    return min(map(float,results))


def measure_timing(files, case_dir):
    sdc=files["sdc"].read_text()
    periods=re.findall(rf"create_clock[^\n]*-period\s+\{{?({NUMBER})",sdc)
    if len(periods)!=1:
        raise ValueError("Expected one clock in the final constraint file")
    period=float(periods[0])
    log=run_openroad(REG_TIMING,case_dir,files,"timing")
    setup=first_slack(log.split("SCI_TIMING_SETUP")[-1].split("SCI_TIMING_HOLD")[0])
    hold=first_slack(log.split("SCI_TIMING_HOLD")[-1].split("SCI_TIMING_END")[0])
    minimum=period-setup
    if minimum<=0:
        raise ValueError("Nonpositive reg-to-reg clock bound")
    return {"period_ns":period,"worst_setup_slack_ns":setup,"worst_hold_slack_ns":hold,
            "minimum_reg_period_ns":minimum,"setup_limited_fmax_mhz":1000/minimum}


def measure_power(files, case_dir, bench_dir, models, period):
    source=(bench_dir/"tb.sv").read_text()
    ports=("clk","i","j","k","a","x","y","z","u","recovered_i","recovered_j")
    instance=f"{bench_dir.name} dut({','.join(ports)});"
    named_ports=", ".join(f".{port}({port})" for port in ports)
    if source.count(instance)!=1:
        raise ValueError("Expected the frozen testbench DUT instance")
    # Synthesis may reorder the top-level ports in the routed Verilog netlist.
    source=source.replace(instance,f"{bench_dir.name} dut({named_ports});")
    source,n=re.subn(r"always #12\.5 clk=~clk;",f"always #{period/2:g} clk=~clk;",source)
    if n!=1:
        raise ValueError("Expected the frozen testbench clock statement")
    bench=case_dir/"power_tb.sv"
    bench.write_text(source)
    for name in ("stimulus.hex","expected-wire.hex"):
        (case_dir/name).write_bytes((bench_dir/name).read_bytes())
    binary=case_dir/"power.vvp"
    shell(["iverilog","-g2012","-DECG_DUMP_WAVE","-s","tb","-o",str(binary),
           str(models),str(files["netlist"]),str(bench)],case_dir,case_dir/"gate_compile.log")
    tested=shell(["vvp",str(binary)],case_dir,case_dir/"gate_activity.log",timeout=600)
    if "PASS: 512 reference pairs and 512 four-wire words" not in tested:
        raise ValueError("The routed gate netlist did not pass the recorded stimulus")
    vcd=case_dir/"activity.vcd"
    if not vcd.is_file() or vcd.stat().st_size==0:
        raise ValueError("Gate simulation did not produce VCD")
    report=run_openroad(POWER,case_dir,{**files,"period":period,"vcd":vcd},"power")
    activity=re.findall(r"Annotated\s+(\d+)\s+pin activities",report,re.IGNORECASE)
    if not activity or max(map(int,activity))<=0:
        raise ValueError("No positive VCD pin-activity annotation in the report")
    lines=re.findall(rf"^\s*Total\s+({NUMBER})\s+({NUMBER})\s+({NUMBER})\s+({NUMBER})",
                     report,re.MULTILINE)
    if not lines or not re.search(r"Power\s*\(\s*Watts\s*\)",report,re.IGNORECASE):
        raise ValueError("No explicit power total in watts")
    internal,switching,leakage,total=map(float,lines[-1])
    dynamic=internal+switching
    return {"common_period_ns":period,"samples_per_second":1e9/period,
            "annotated_pin_count":max(map(int,activity)),
            "internal_w":internal,"switching_w":switching,"leakage_w":leakage,
            "total_w":total,"dynamic_w":dynamic,"dynamic_pj_per_sample":dynamic*period*1e3,
            "validated_frames":512}


def route_evidence(work, name):
    route_metadata=work/f"{name}.route.json"
    if not route_metadata.is_file():
        return None
    try:
        result=json.loads(route_metadata.read_text())
    except json.JSONDecodeError:
        return None
    recovered=work/f"{name}.gds-recovery.json"
    if result["status"]!="routed" and not recovered.is_file():
        return None
    recovery=json.loads(recovered.read_text()) if recovered.is_file() else None
    if recovery and (recovery["case"]!=name or recovery["finish_return_code"]!=0):
        raise ValueError(f"GDS recovery did not complete for {name}")
    result_dir=work/"results"/"sky130hd"/name/"base"
    artifacts={suffix:result_dir/f"6_final.{suffix}" for suffix in
               ("odb","def","v","sdc","spef","gds")}
    for path in artifacts.values():
        if not path.is_file() or path.stat().st_size==0:
            raise ValueError(f"Missing final artifact {path}")
    logs=work/"logs"/"sky130hd"/name/"base"
    detail=json.loads((logs/"5_2_route.json").read_text())
    finish=json.loads((logs/"6_report.json").read_text())
    metrics={
        "routed_stdcell_area_um2":finish["finish__design__instance__area__stdcell"],
        "core_area_um2":finish["finish__design__core__area"],
        "sequential_cell_count":finish["finish__design__instance__count__class:sequential_cell"],
        "route_wirelength_um":detail["detailedroute__route__wirelength"],
        "route_drc_errors":detail["detailedroute__route__drc_errors"],
        "io_constrained_setup_slack_ns":finish["finish__timing__setup__ws"],
        "io_constrained_hold_slack_ns":finish["finish__timing__hold__ws"],
        "io_constrained_fmax_mhz":finish["finish__timing__fmax"]/1e6,
        "original_flow_status":result["status"],
        "recovered_gds":recovery is not None,
        "artifact_sha256":{suffix:sha256(path.read_bytes()).hexdigest()
                            for suffix,path in artifacts.items()},
    }
    return artifacts,metrics


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--flow",type=Path,required=True)
    parser.add_argument("--work",type=Path,required=True)
    parser.add_argument("--designs",type=Path,required=True)
    parser.add_argument("--watch-seconds",type=int,default=0)
    args=parser.parse_args()
    work=args.work.resolve()
    designs=args.designs.resolve()
    manifest=designs/"manifest.json"
    if sha256(manifest.read_bytes()).hexdigest()!=(work/"input-manifest.sha256").read_text().strip():
        raise ValueError("The source manifest differs from the routed set")
    data=json.loads(manifest.read_text())["runs"]
    period,=set(item["clock_target_ns"] for item in data)
    expected={f"ecg_pair_w{width}_{family}" for width in (12,16,24,32)
              for family in ("broadcast","sequential")}
    if len(data)!=8 or {item["top"] for item in data}!=expected or period<=0:
        raise ValueError("Expected the eight frozen designs with a shared clock")
    lib=args.flow.resolve()/"platforms/sky130hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib"
    out=work/"postroute"
    out.mkdir(exist_ok=True)
    if not all(map(which,("iverilog","vvp"))):
        raise RuntimeError("The installed image needs Icarus for activity-based power")
    models=out/"sky130-functional.v"
    shell(["yosys","-Q","-T","-p",
           f"read_liberty -ignore_miss_func -ignore_miss_dir -ignore_miss_data_latch {lib}; "
           f"write_verilog -noattr {models}"],out,out/"write_cell_models.log")
    rows={}
    deadline=time.monotonic()+args.watch_seconds
    while len(rows)<len(data):
        for item in data:
            name=item["top"]
            if name in rows:
                continue
            ready=route_evidence(work,name)
            if ready is None:
                continue
            paths,metrics=ready
            bench=designs/name
            if sha256((bench/"stimulus.hex").read_bytes()).hexdigest()!=item["stimulus_sha256"]:
                raise ValueError(f"The stimulus changed for {name}")
            report_dir=out/name
            report_dir.mkdir(exist_ok=True)
            files={"lib":lib,"odb":paths["odb"],"sdc":paths["sdc"],"spef":paths["spef"],
                   "netlist":paths["v"]}
            timing=measure_timing(files,report_dir)
            power=measure_power(files,report_dir,bench,models,period)
            row={"case":name,"width":item["width"],"family":item["family"],
                 "stimulus_sha256":item["stimulus_sha256"],"physical":metrics,
                 "timing":timing,"power":power}
            rows[name]=row
            ordered=[rows[entry["top"]] for entry in data if entry["top"] in rows]
            pending=out/"results.json.pending"
            pending.write_text(json.dumps(ordered,indent=2)+"\n")
            pending.replace(out/"results.json")
            print(name,timing,power,flush=True)
        if len(rows)<len(data):
            if time.monotonic()>=deadline:
                raise TimeoutError(f"Pending physical evidence: {sorted(expected-rows.keys())}")
            time.sleep(min(20,max(0,deadline-time.monotonic())))


if __name__=="__main__":
    main()
