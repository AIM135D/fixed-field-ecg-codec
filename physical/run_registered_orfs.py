"""Run the eight frozen SKY130HD cases with an installed ORFS toolkit."""

from argparse import ArgumentParser
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import json
import subprocess
import time


WIDTHS=(12,16,24,32)
FAMILIES=("broadcast","sequential")
ARTIFACTS=("6_final.odb","6_final.v","6_final.sdc","6_final.spef")


def load_designs(design_root):
    manifest=design_root/"manifest.json"
    digest=sha256(manifest.read_bytes()).hexdigest()
    rows=json.loads(manifest.read_bytes())["runs"]
    expected={(width,family) for width in WIDTHS for family in FAMILIES}
    identities={(row["width"],row["family"]) for row in rows}
    if len(rows)!=8 or identities!=expected:
        raise ValueError("Expected the eight authorized designs")
    for row in rows:
        top=row["top"]
        if top!=f'ecg_pair_w{row["width"]}_{row["family"]}' or row["rtl_test"]!="passed":
            raise ValueError("Unexpected design ID or missing RTL check")
        config=design_root/row["config"]
        if config!=design_root/top/"config.mk" or not config.is_file():
            raise ValueError("The frozen design configuration is missing")
        stimulus=config.with_name("stimulus.hex")
        if sha256(stimulus.read_bytes()).hexdigest()!=row["stimulus_sha256"]:
            raise ValueError("The frozen source trace changed")
    return rows,digest


def run_case(flow, design_root, work, row, cores, timeout):
    top=row["top"]
    logfile=work/f"{top}.make.log"
    out=work/"results"/"sky130hd"/top/"base"
    emitted={name:str(out/name) for name in ARTIFACTS if (out/name).is_file()}
    route_metadata=work/f"{top}.route.json"
    if route_metadata.is_file() and len(emitted)==len(ARTIFACTS):
        old=json.loads(route_metadata.read_text())
        if old["status"]=="routed":
            return old
    if logfile.exists():
        logfile=work/f"{top}.make.retry-{int(time.time())}.log"
    command=["make","--no-print-directory","-C",str(flow),
             f'DESIGN_CONFIG={design_root/row["config"]}',f"WORK_HOME={work}",
             "FLOW_VARIANT=base",f"NUM_CORES={cores}","finish"]
    begin=datetime.now(timezone.utc).isoformat()
    begin_tick=time.monotonic()
    with logfile.open("xb") as log:
        try:
            rc=subprocess.run(command,stdout=log,stderr=subprocess.STDOUT,timeout=timeout).returncode
        except subprocess.TimeoutExpired:
            rc=124
    emitted={name:str(out/name) for name in ARTIFACTS if (out/name).is_file()}
    status="routed" if rc==0 and len(emitted)==len(ARTIFACTS) else "incomplete"
    answer={"case":top,"status":status,"return_code":rc,"start_utc":begin,
            "elapsed_s":time.monotonic()-begin_tick,"command":command,"log":str(logfile),
            "results":emitted,"expected_routes":list(ARTIFACTS)}
    route_metadata.write_text(json.dumps(answer,indent=2)+"\n")
    return answer


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--flow",type=Path,required=True)
    parser.add_argument("--designs",type=Path,required=True)
    parser.add_argument("--work",type=Path,required=True)
    parser.add_argument("--cores",type=int,default=2)
    parser.add_argument("--timeout",type=int,default=1500)
    parser.add_argument("--plan-only",action="store_true")
    args=parser.parse_args()
    flow,designs,work=args.flow.resolve(),args.designs.resolve(),args.work.resolve()
    rows,stamp=load_designs(designs)
    if args.plan_only:
        print(json.dumps({"manifest_sha256":stamp,"cases":[x["top"] for x in rows]},indent=2))
        return
    if not (flow/"Makefile").is_file() or not (flow/"platforms/sky130hd/config.mk").is_file():
        raise ValueError("ORFS and SKY130HD must be installed together")
    if min(args.cores,args.timeout)<=0:
        raise ValueError("Invalid core or wall-time budget")
    subprocess.run(["make","--no-print-directory","-C",str(flow),
                    f'DESIGN_CONFIG={designs/rows[0]["config"]}',"check-openroad","check-yosys"],check=True)
    work.mkdir(parents=True,exist_ok=True)
    pin=work/"input-manifest.sha256"
    if pin.exists() and pin.read_text().strip()!=stamp:
        raise ValueError("The work folder belongs to different design inputs")
    pin.write_text(stamp+"\n")
    results=[]
    for row in rows:
        print("Starting",row["top"],flush=True)
        r=run_case(flow,designs,work,row,args.cores,args.timeout)
        results.append(r)
        (work/"registered-flow-results.json").write_text(json.dumps(results,indent=2)+"\n")
        print(r["case"],r["status"],f'{r["elapsed_s"]:.1f}s',flush=True)
    if any(item["status"]!="routed" for item in results):
        raise SystemExit(1)


if __name__=="__main__":
    main()
