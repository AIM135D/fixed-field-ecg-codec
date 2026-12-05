"""Recalculate the reported results from the archived tables."""

import csv
from hashlib import sha256
import json
from math import isclose
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def load_json(path):
    return json.loads(path.read_bytes())


def load_csv(path):
    with path.open(newline="", encoding="utf-8-sig") as stream:
        return list(csv.DictReader(stream))


def compute_f1(tp, fp, fn):
    return (2 * tp) / (2 * tp + fp + fn)


def waveform_replay():
    source = ROOT / "results/waveforms-primary.json"
    corpora = load_json(source)["corpora"]
    assert len(corpora) == 3
    outcomes = {}
    for name, cohort in corpora.items():
        frames = cohort["strata"]["A4"]
        outside = cohort["strata"]["A4_outside_D4"]
        assert all(frames["methods"][key]["max_abs_error_native_lsb"] == 1
                   for key in ("broadcast", "central_exact_selection"))
        assert outside["methods"]["central_exact_selection"]["exact_rate"] >= outside["methods"]["broadcast"]["exact_rate"]
        outcomes[name] = {"records": cohort["records_planned"], "frames": frames["frames"],
                          "outside_model": outside["frames"]}
    total = sum(row["frames"] for row in outcomes.values())
    assert total == 203_309_455
    return {"eligible_frames": total, "cohorts": outcomes}, source


def pvt():
    source = ROOT / "results/pvt-results.json"
    rows = load_json(source)
    assert len(rows) == 36
    assert load_json(ROOT / "results/pvt-verification.json")["verified_measured_case_views"] == 45
    setup, hold, periods = [], [], {}
    for row in rows:
        clock = row["clock_ns"]
        register = clock - row["paths"]["register_setup"]["slack_ns"]
        decoder = clock - row["paths"]["decoder_setup"]["slack_ns"]
        assert isclose(1000 / register, row["rates"]["register_fmax_mhz"], abs_tol=1e-9)
        assert isclose(decoder, row["rates"]["decoder_min_period_ns"], abs_tol=1e-9)
        periods[row["corner"], row["case"]] = decoder
        setup.append(row["rates"]["all_setup_slack_ns"])
        hold.append(row["rates"]["all_hold_slack_ns"])
    reductions = [100 * (1 - periods[view, f"ecg_pair_w{w}_broadcast"] / periods[view, f"ecg_pair_w{w}_sequential"])
                  for view in sorted({view for view, _ in periods}) for w in (12, 16, 24, 32)]
    assert len(reductions) == 16 and min(reductions) > 0 and min(hold) > 0 and min(setup) > 0
    return {"decoder_period_reduction_percent": [min(reductions), max(reductions)],
            "worst_setup_ns": min(setup), "worst_hold_ns": min(hold), "independent_case_views": len(rows)}, source


def activity():
    source = ROOT / "results/power-comparison.csv"
    rows = load_csv(source)
    results = {}
    assert len(rows) == 9
    for row in rows:
        assert int(row["frames"]) == 512 and int(row["D4_frames"]) == 408
        assert row["gate_replay"].lower() in {"pass", "passed", "true"}
        clock_ns = float(row["clock_ns"])
        native = float(row["native_dynamic_nw"]) * clock_ns / 1_000_000
        synthetic = float(row["synthetic_dynamic_nw"]) * clock_ns / 1_000_000
        assert isclose(native, float(row["native_dynamic_pj_per_reference_pair"]), abs_tol=1e-7)
        assert isclose(synthetic, float(row["synthetic_dynamic_pj_per_reference_pair"]), abs_tol=1e-7)
        results[row["case"]] = {"native_pj": native, "synthetic_pj": synthetic,
                               "reduction_percent": 100 * (1 - native / synthetic)}
    return results, source


def downstream():
    source = ROOT / "results/qrs-audit.csv"
    audited = load_csv(source)
    results = {}
    assert len(audited) == 14
    for row in audited:
        tp, fp, fn = (int(row[key]) for key in ("tp", "fp", "fn"))
        assert tp + fn == 175_900 and int(row["records"]) == 75
        value = compute_f1(tp, fp, fn)
        assert isclose(value, float(row["f1"]), abs_tol=1e-12)
        results.setdefault(row["lead"], {})[row["method"]] = 100 * value
    return results, source


def faults():
    source = ROOT / "results/qrs-avr-bit11.csv"
    rows = load_csv(source)
    assert len(rows) == 6
    results = {}
    for row in rows:
        tp, fp, fn = (int(row[key]) for key in ("fault_TP", "fault_FP", "fault_FN"))
        assert tp + fn == 175_900 and int(row["scheduled_pulses"]) == 13_500
        f1 = compute_f1(tp, fp, fn)
        delta = f1 - float(row["clean_F1"])
        assert isclose(delta, float(row["fault_delta_F1"]), abs_tol=1e-12)
        results[row["method"]] = {"F1_percent": 100 * f1, "F1_delta_pp": 100 * delta,
                                  "identical_sequences": int(row["identical_sequences"]),
                                  "max_reference_jump_lsb": int(row["Lead_II_max_jump_lsb"])}
    return results, source


def main():
    evidence = {}
    for check in (waveform_replay, pvt, activity, downstream, faults):
        results, source = check()
        evidence[check.__name__] = {"results": results, "source": source.relative_to(ROOT).as_posix(),
                                   "sha256": sha256(source.read_bytes()).hexdigest()}
    print(json.dumps(evidence, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
