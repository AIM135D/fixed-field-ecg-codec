"""Paired ECG reference-word replay for the frozen subset and publisher releases."""

from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from fractions import Fraction
from functools import partial
from hashlib import sha256
from itertools import product
from pathlib import Path, PurePosixPath
from time import monotonic
from urllib.request import Request, urlopen
import gzip
import json
import math
import platform
import re
import sys
import zipfile

import numpy as np


MIN_I16, MAX_I16 = -32768, 32767
LEADS = ("i", "ii", "iii", "avr")
METHODS = ("broadcast", "central_exact_selection", "ties_to_even_direct", "matched_full_word",
           "matched_borrow_prefix", "matched_full_word_clamped")
PTB_XL_VIEWS = ("ptbxl_500", "ptbxl_100")
CORPORA = (*PTB_XL_VIEWS, "incart", "ptbd")
SAMPLE_HZ = dict(zip(CORPORA, (500, 100, 257, 1000), strict=True))
STAMP = "EXPLORATORY / NOVELTY UNVERIFIED: existing ECG repeat and coverage extension"
FORMAT = re.compile(r"16(?:x(?P<spf>\d+))?(?::(?P<skew>-?\d+))?(?:\+(?P<offset>\d+))?")
SCALE = re.compile(r"(?P<gain>[+-]?\d+(?:\.\d+)?)(?:\((?P<base>[+-]?\d+)\))?(?:/(?P<unit>[^/]+))?")
UNIT_TO_GAIN_PER_MV = {"mv": Fraction(1), "uv": Fraction(1000), "v": Fraction(1, 1000)}
STRATA = ("A4", "A4_in_D4", "A4_outside_D4", "controlled_D4_from_A2")
CONTRACT = "91647b52424ef0028b99910c7133a17b74d76685240ce0135715dc77875698d7"


class RejectedRecord(ValueError):
    """Track file errors independently from scientific invariants."""

    def __init__(self, category, description, frames=0):
        super().__init__(description)
        self.category, self.frames = category, frames


def local_hash(data):
    return sha256(data).hexdigest()


def fit(a):
    return (a >= MIN_I16) & (a <= MAX_I16)


def int16_word(a):
    return (a + 32768) % 65536 - 32768


def quantize(a, up):
    return (a >> 1) + ((a & 1) & up)


def broadcast_decoder(x, y, z, u):
    # expanded_rtl.sv bus_factor; the four LUT4 receiver frozen by the prior replay.
    x0, y0, z0 = x & 1, y & 1, z & 1
    g = x0 ^ y0 ^ z0
    b = ((x >> 1) & 1) ^ ((y >> 1) & 1) ^ (y0 & (1 - z0))
    r = b ^ np.where(g, (z >> 1) & 1, u & 1)
    return 2 * x + r, 2 * y + (r ^ g)


def nearest_or_raise(words, native):
    if any(np.any(np.abs(2 * coarse - raw) > 1) for coarse, raw in zip(words, native, strict=True)):
        raise AssertionError("Illegal nearest-neighbor export")


def simultaneous_decode(i, j, k, a):
    # export.sv encoder(PREFIX=0), with downward reference ports.
    x, y = i >> 1, j >> 1
    z, u = quantize(k, 1 - (i & 1)), quantize(a, 1 - (i & 1))
    native = i, j, k, a
    nearest_or_raise((x, y, z, u), native)
    b_i, b_j = broadcast_decoder(x, y, z, u)
    # The older export.sv bus_low has an OR on its d[1] branch.
    d = (z + x - y) & 3
    equal_parity = (((1 - x - y) & 3) >> 1) ^ (u & 1)
    older_r = (d >> 1) | ((1 - (d & 1)) & equal_parity)
    old_r_differs = older_r != (b_i & 1)
    if np.any(old_r_differs & (k == j - i) & (np.abs(2 * a + i + j) <= 1)):
        raise AssertionError("The historical two bus decoders must coincide on D4")

    # Exact selection in the same order as the verified exhaustive chooser.
    selected_z, selected_u = z.copy(), u.copy()
    alternate_z = (k >> 1) + ((k + 1) >> 1) - z
    alternate_u = (a >> 1) + ((a + 1) >> 1) - u
    exact_b = (b_i == i) & (b_j == j)
    resolved = exact_b.copy()
    for try_z, try_u in ((z, alternate_u), (alternate_z, u), (alternate_z, alternate_u)):
        ti, tj = broadcast_decoder(x, y, try_z, try_u)
        use = ~resolved & (ti == i) & (tj == j)
        selected_z[use], selected_u[use] = try_z[use], try_u[use]
        resolved |= use
    nearest_or_raise((x, y, selected_z, selected_u), native)
    c_i, c_j = broadcast_decoder(x, y, selected_z, selected_u)
    if not np.array_equal((c_i == i) & (c_j == j), resolved):
        raise AssertionError("Exact-selection resolution differs from selected wire word")
    if np.any(~resolved & ((c_i != b_i) | (c_j != b_j))):
        raise AssertionError("Unresolved frames must retain the broadcast result")

    tx, ty = quantize(i, (i >> 1) & 1), quantize(j, (j >> 1) & 1)
    nearest_or_raise((tx, ty), (i, j))

    # matched.sv matched_encoder(REFLECT=0) and both matched_decoder branches.
    v, w = quantize(i, 1 - (a & 1)), quantize(j, 1 - (a & 1))
    t, h = quantize(k, (a ^ i) & 1), a >> 1
    nearest_or_raise((v, w, t, h), native)
    wide_i, wide_j = v - h - ((t + 1) >> 1), w - h + (t >> 1)
    di = (-v - h - ((t + 1) >> 1)) & 3
    dj = (-w - h + (t >> 1)) & 3
    pre_i, pre_j = 2 * (v - (di >> 1)) + (di & 1), 2 * (w - (dj >> 1)) + (dj & 1)
    guarded_i = np.clip(wide_i, np.maximum(2 * v - 1, MIN_I16), np.minimum(2 * v + 1, MAX_I16))
    guarded_j = np.clip(wide_j, np.maximum(2 * w - 1, MIN_I16), np.minimum(2 * w + 1, MAX_I16))
    if np.any(np.maximum(np.abs(guarded_i - i), np.abs(guarded_j - j)) > 2):
        raise AssertionError("Reference-nearest input implies the clamped output error is at most two counts")
    diagnostics = {"broadcast_to_central_promoted": int((~exact_b & resolved).sum()),
                   "central_changed_wire": int(((selected_z != z) | (selected_u != u)).sum()),
                   "older_or_decoder_disagrees": int(old_r_differs.sum()),
                   "full_word_wrap_frames": int((~fit(wide_i) | ~fit(wide_j)).sum()),
                   "borrow_prefix_wrap_frames": int((~fit(pre_i) | ~fit(pre_j)).sum()),
                   "ties_to_even_widened_outside_int16": int((~fit(2 * tx) | ~fit(2 * ty)).sum()),
                   "clamped_modified_wide_inverse": int(((guarded_i != wide_i) | (guarded_j != wide_j)).sum())}
    results = ((b_i, b_j), (c_i, c_j), (2 * tx, 2 * ty), (int16_word(wide_i), int16_word(wide_j)),
               (int16_word(pre_i), int16_word(pre_j)), (guarded_i, guarded_j))
    return results, diagnostics


def checked_geometry(native, decoded):
    i, j, k, a = native
    good = (k == j - i) & (np.abs(2 * a + i + j) <= 1)
    for name, (rec_i, rec_j) in zip(METHODS, decoded, strict=True):
        if name != "ties_to_even_direct" and np.any(good & ((rec_i != i) | (rec_j != j))):
            raise AssertionError(f"{name} is inexact on an input in D4")
    return good


def arithmetic_self_check():
    points = (-32768, -32767, -4, -3, -2, -1, 0, 1, 2, 3, 32766, 32767)
    native = np.asarray(list(product(points, repeat=4)), dtype=np.int32).T
    results, diag = simultaneous_decode(*native)
    good = checked_geometry(native, results)
    assert good.any() and diag["borrow_prefix_wrap_frames"] > 0
    counterexample = np.array([[1], [0], [6], [1]], dtype=np.int32)
    results, _ = simultaneous_decode(*counterexample)
    assert results[4][0].item() == -2
    assert results[5][0].item() == -1
    return {"signed_tuples": int(native.shape[1]), "D4_tuples": int(good.sum()),
            "model_outside_borrow_3_lsb_witness": [1, 0, 6, 1], **diag}


def lead_scale(token, adc_zero, frames):
    match = SCALE.fullmatch(token)
    if not match:
        raise RejectedRecord("malformed_calibration", token, frames)
    gain, baseline, unit = match.group("gain", "base", "unit")
    factor = UNIT_TO_GAIN_PER_MV.get((unit or "mV").casefold().replace("µ", "u").replace("μ", "u"))
    gain = Fraction(gain)
    return int(baseline) if baseline is not None else adc_zero, (gain * factor if factor and gain > 0 else None)


def read_header(blob, stem, hertz):
    # Comments, including accented names in legacy recordings, carry no sample metadata.
    lines = [line for line in blob.decode("latin1").splitlines() if line.strip() and not line.lstrip().startswith("#")]
    try:
        head = lines[0].split()
        base, count, rate, frames = head[:4]
        count, rate, frames = int(count), Fraction(rate.split("/")[0]), int(frames)
    except (ValueError, IndexError, ZeroDivisionError) as exc:
        raise RejectedRecord("malformed_header", str(exc)) from exc
    if base != PurePosixPath(stem).name or not 0 < count <= 64 or len(lines) != count + 1:
        raise RejectedRecord("unsupported_layout", "Expected an ordinary record of synchronous signals", frames)
    if rate != hertz or not 0 < frames <= 10_000_000:
        raise RejectedRecord("unsupported_alignment", f"Unexpected sampling rate or length: {rate}, {frames}", frames)

    metadata, offsets = [], set()
    dat_name = PurePosixPath(stem).name + ".dat"
    for line in lines[1:]:
        fields = line.split(maxsplit=8)
        if len(fields) != 9:
            raise RejectedRecord("malformed_header", "Expected nine WFDB fields in each signal description", frames)
        if fields[0] != dat_name:
            if fields[8].strip().casefold() in LEADS:
                raise RejectedRecord("unsupported_layout", "Required port appears outside the primary data group", frames)
            # PTB Diagnostic stores its three orthogonal Frank leads in separate .xyz files.
            continue
        match = FORMAT.fullmatch(fields[1])
        if not match:
            raise RejectedRecord("unsupported_format", fields[1], frames)
        if int(match["spf"] or "1") != 1 or int(match["skew"] or "0") != 0:
            raise RejectedRecord("unsupported_alignment", fields[1], frames)
        offsets.add(int(match["offset"] or "0"))
        try:
            resolution, zero, initial, checksum, block = map(int, fields[3:8])
        except ValueError as exc:
            raise RejectedRecord("malformed_header", str(exc), frames) from exc
        if not 0 <= resolution <= 16 or block != 0:
            raise RejectedRecord("unsupported_layout", "Unsupported ADC resolution or block size", frames)
        baseline, gain = lead_scale(fields[2], zero, frames)
        metadata.append((fields[8].strip().casefold(), baseline, gain, resolution, zero, checksum, initial))
    if not metadata or len(offsets) != 1:
        raise RejectedRecord("unsupported_alignment", "Byte offset differs across leads", frames)
    return frames, offsets.pop(), metadata


def measurement(i, j, decoded, uv_per_lsb):
    # Binary words use counts; each record/lead's sufficient statistics are converted before pooling.
    signal_lsb2 = [int(np.square(lead, dtype=np.int64).sum()) for lead in (i, j)]
    signal_uv2 = [s * scale**2 for s, scale in zip(signal_lsb2, uv_per_lsb, strict=True)]
    methods = {}
    for name, (ri, rj) in zip(METHODS, decoded, strict=True):
        ei, ej = ri - i, rj - j
        error_lsb2 = [int(np.square(e, dtype=np.int64).sum()) for e in (ei, ej)]
        peak_lsb = [int(np.abs(e).max(initial=0)) for e in (ei, ej)]
        methods[name] = {"exact_pairs": int(((ei == 0) & (ej == 0)).sum()), "error_lsb2": error_lsb2,
                         "error_uv2": [e * s**2 for e, s in zip(error_lsb2, uv_per_lsb, strict=True)],
                         "peak_lsb": peak_lsb, "peak_uv": [e * s for e, s in zip(peak_lsb, uv_per_lsb, strict=True)]}
    return {"frames": len(i), "signal_lsb2": signal_lsb2, "signal_uv2": signal_uv2, "methods": methods}


def select(mask, decoded):
    return [(ri[mask], rj[mask]) for ri, rj in decoded]


def gain_status(columns, metadata):
    if None in columns:
        return "missing_or_duplicate_lead"
    gains = {metadata[column][2] for column in columns}
    if None in gains:
        return "missing_or_unsupported_gain"
    return "equal_exact_gain" if len(gains) == 1 else "unequal_exact_gain"


def summarize_record(raw, metadata):
    columns = []
    for name in LEADS:
        ids = [idx for idx, meta in enumerate(metadata) if meta[0] == name]
        columns.append(ids[0] if len(ids) == 1 else None)
    header_A2, header_A4 = (gain_status(columns[:width], metadata) for width in (2, 4))
    results = {"A2_header": header_A2, "A4_header": header_A4, "available_frames": len(raw)}
    if header_A2 != "equal_exact_gain":
        return results

    raw_ports = np.zeros((4, len(raw)), dtype=np.int32)
    centered = np.zeros_like(raw_ports)
    possible_rail = np.zeros_like(raw_ports, dtype=bool)
    for p, col in enumerate(columns):
        if col is not None:
            _, baseline, _, adc_resolution, adc_zero, _, _ = metadata[col]
            raw_ports[p] = raw[:, col]
            # Widen before baseline subtraction to avoid wrap on badly scaled records.
            channel = raw_ports[p].astype(np.int64) - baseline
            centered[p] = np.clip(channel, MIN_I16 - 1, MAX_I16 + 1)
            if adc_resolution:
                half = 1 << (adc_resolution - 1)
                possible_rail[p] = ((raw_ports[p] == adc_zero - half) | (raw_ports[p] == adc_zero + half - 1))
    invalid = raw_ports == MIN_I16
    width = ~fit(centered) & ~invalid
    active = ~invalid & ~width
    valid_A2 = np.all(active[:2], axis=0)
    results.update({"A2_valid_frames": int(valid_A2.sum()), "A2_wfdb_missing_frames": int(invalid[:2].any(0).sum()),
                    "A2_width_rejected_frames": int((~invalid[:2].any(0) & width[:2].any(0)).sum()),
                    "A2_possible_rail_frames": int((valid_A2 & possible_rail[:2].any(0)).sum())})
    uv_per_lsb = [float(Fraction(1000) / metadata[col][2]) for col in columns[:2]]
    results["reference_counts_per_mV"] = [str(metadata[col][2]) for col in columns[:2]]
    if header_A4 == "equal_exact_gain":
        valid_A4 = np.all(active, axis=0)
        i, j, k, a = centered[:, valid_A4]
        decoded, diagnostics = simultaneous_decode(i, j, k, a)
        good = checked_geometry((i, j, k, a), decoded)
        results.update({"A4_wfdb_missing_frames": int(invalid.any(0).sum()),
                        "A4_width_rejected_frames": int((~invalid.any(0) & width.any(0)).sum()),
                        "A4_possible_rail_frames": int((valid_A4 & possible_rail.any(0)).sum()),
                        "A4_III_inconsistent_frames": int((k != j - i).sum()),
                        "A4_aVR_inconsistent_frames": int((np.abs(2 * a + i + j) > 1).sum()),
                        "A4_diagnostics": diagnostics, "A4": measurement(i, j, decoded, uv_per_lsb),
                        "A4_in_D4": measurement(i[good], j[good], select(good, decoded), uv_per_lsb),
                        "A4_outside_D4": measurement(i[~good], j[~good], select(~good, decoded), uv_per_lsb)})

    # Reconstruct the two legal native aVR branches from eligible reference data.
    # Integer aVR has one branch, while a half-integer contributes both distinct branches.
    i, j = centered[:2, valid_A2]
    k = j - i
    numerator = -i - j
    branches = []
    for up in (0, 1):
        a = (numerator >> 1) + up
        valid = fit(k) & fit(a) & ((numerator & 1) == 1 if up else True)
        ti, tj, tk, ta = i[valid], j[valid], k[valid], a[valid]
        decoded, _ = simultaneous_decode(ti, tj, tk, ta)
        if not checked_geometry((ti, tj, tk, ta), decoded).all():
            raise AssertionError("Controlled source generation left D4")
        branches.append(measurement(ti, tj, decoded, uv_per_lsb))
    results["controlled_D4_from_A2"] = combined_measurement(branches)
    results["controlled_lower_branch_frames"] = branches[0]["frames"]
    results["controlled_upper_only_at_half_tie_frames"] = branches[1]["frames"]
    results["controlled_width_excluded_branches"] = len(i) + int((numerator & 1).sum()) - sum(
        branch["frames"] for branch in branches)
    return results


def combined_measurement(rows):
    result = {"frames": sum(row["frames"] for row in rows), "methods": {}}
    for field in ("signal_lsb2", "signal_uv2"):
        combine = math.fsum if field.endswith("uv2") else sum
        result[field] = [combine(row[field][n] for row in rows) for n in range(2)]
    for name in METHODS:
        values = [row["methods"][name] for row in rows]
        method = {"exact_pairs": sum(row["exact_pairs"] for row in values)}
        method["error_lsb2"] = [sum(row["error_lsb2"][n] for row in values) for n in range(2)]
        method["error_uv2"] = [math.fsum(row["error_uv2"][n] for row in values) for n in range(2)]
        for field in ("peak_lsb", "peak_uv"):
            method[field] = [max((row[field][n] for row in values), default=0) for n in range(2)]
        result["methods"][name] = method
    return result


def format_totals(rows):
    s = combined_measurement(rows)
    n, signal = s["frames"], sum(s["signal_uv2"])
    for row in s["methods"].values():
        error = sum(row["error_uv2"])
        row["exact_rate"] = row["exact_pairs"] / n if n else None
        row["PRD_percent"] = 100 * math.sqrt(error / signal) if signal else None
        row["SNR_dB"] = ((10 * math.log10(signal / error) if error else "+inf") if signal
                         else ("-inf" if error else None))
        row["max_abs_error_native_lsb"] = max(row["peak_lsb"]) if n else None
        row["max_abs_error_uV"] = max(row["peak_uv"]) if n else None
    return s


def read_waveform(header, blob, stem, hertz, freeze):
    frames, offset, metadata = read_header(header, stem, hertz)
    limit = freeze.get("prefix_bytes") if freeze else None
    use_frames = freeze["sampled_frames"] if limit is not None else frames
    if limit is not None and (use_frames > frames or limit != len(blob)):
        raise RejectedRecord("frozen_window_length", "Frozen prefix bytes or frames differ from source", use_frames)
    if len(blob) != offset + use_frames * 2 * len(metadata):
        raise RejectedRecord("length_mismatch", "Published data length differs from header geometry", use_frames)
    raw = np.frombuffer(blob, dtype="<i2", offset=offset).reshape(use_frames, len(metadata))
    if limit is None:
        stored = np.asarray([m[5] for m in metadata], dtype=np.int64)
        if not np.array_equal(raw.sum(axis=0, dtype=np.int64) & 65535, stored & 65535):
            raise RejectedRecord("checksum_mismatch", "A declared per-lead WFDB checksum differs", use_frames)
    return {"declared_frames": frames, **summarize_record(raw, metadata)}


def verify_prior(result, old):
    assert result["A4"]["frames"] == old["frames"]
    assert result["A4_in_D4"]["frames"] == old["D4"]
    assert result["A4_diagnostics"]["central_changed_wire"] == old["changed"]
    now = result["A4_outside_D4"]
    for method, old_method in ((METHODS[0], "broadcast"), (METHODS[1], "exact_selection")):
        previous = old["outside_D4"][old_method]
        actual = now["methods"][method]
        assert now["frames"] == previous["frames"]
        assert actual["exact_pairs"] == previous["exact_pairs"], (method, actual["exact_pairs"], previous["exact_pairs"])
        assert actual["error_lsb2"] == [previous["sse_I"], previous["sse_II"]]
        assert now["signal_lsb2"] == [previous["signal_energy_I"], previous["signal_energy_II"]]
        assert max(actual["peak_lsb"]) == previous["max_abs_error"]


def parse_release_manifest(archive, corpus):
    members = set(archive.namelist())
    inventories = [name for name in members if PurePosixPath(name).name == "RECORDS"]
    if len(inventories) != 1:
        raise ValueError("Expected exactly one published RECORDS inventory")
    inventory = inventories[0]
    prefix = str(PurePosixPath(inventory).parent)
    prefix = "" if prefix == "." else prefix + "/"
    raw = archive.read(inventory)
    stems = [s.removeprefix("./") for s in raw.decode("ascii").split()]
    if len(stems) != len(set(stems)) or not all(re.fullmatch(r"[A-Za-z0-9_./-]+", s) for s in stems):
        raise ValueError("Release manifest contains a duplicate or unexpected record path")
    if corpus in PTB_XL_VIEWS:
        folder = "records" + str(SAMPLE_HZ[corpus]) + "/"
        stems = [stem for stem in stems if stem.startswith(folder)]
    if not stems:
        raise ValueError(f"No release records for {corpus}")
    hashes = {}
    checksum_file = prefix + "SHA256SUMS.txt"
    if checksum_file in members:
        for line in archive.read(checksum_file).decode("ascii").splitlines():
            digest, name = line.split(maxsplit=1)
            hashes[name.removeprefix("*").removeprefix("./")] = digest
    return stems, prefix, hashes, local_hash(raw)


def source_bytes(stem, freeze, dataset_root, archive, prefix, expected_hashes):
    h_name, d_name = stem + ".hea", stem + ".dat"
    try:
        if freeze and freeze.get("prefix_bytes") and archive is None:
            with urlopen(freeze["header_url"], timeout=25) as response:
                header = response.read(32769)
            count = freeze["prefix_bytes"]
            request = Request(freeze["data_url"], headers={"Range": f"bytes=0-{count - 1}"})
            with urlopen(request, timeout=25) as response:
                data = response.read(count)
        elif archive is not None:
            header = archive.read(prefix + h_name)
            if freeze and freeze.get("prefix_bytes"):
                with archive.open(prefix + d_name) as recorded:
                    data = recorded.read(freeze["prefix_bytes"])
            else:
                data = archive.read(prefix + d_name)
        else:
            header = (dataset_root / h_name).read_bytes()
            data = (dataset_root / d_name).read_bytes()
    except (KeyError, OSError, zipfile.BadZipFile) as exc:
        raise RejectedRecord("missing_or_unreadable_file", str(exc)) from exc
    if len(header) > 32768:
        raise RejectedRecord("malformed_header", "Header exceeds bounded reader size")
    hh, dh = local_hash(header), local_hash(data)
    if freeze and (hh != freeze["header_sha256"] or dh != freeze["data_sha256"]):
        raise RejectedRecord("frozen_source_hash_mismatch", "The frozen header or waveform bytes differ")
    checks = ((h_name, hh),) if freeze and freeze.get("prefix_bytes") else ((h_name, hh), (d_name, dh))
    for name, actual in checks:
        if name in expected_hashes and actual != expected_hashes[name]:
            raise RejectedRecord("published_sha256_mismatch", name)
    return header, data, {"header_sha256": hh, "data_or_prefix_sha256": dh,
                          "publisher_sha256_fields_verified": sum(name in expected_hashes for name, _ in checks)}


def replay_one(item, *, corpus, dataset_root, archive, prefix, expected_hashes, deadline):
    stem, frozen = item
    if monotonic() > deadline:
        return {"record": stem, "status": "time_budget_exceeded"}
    try:
        header, data, hashes = source_bytes(stem, frozen, dataset_root, archive, prefix, expected_hashes)
        results = read_waveform(header, data, stem, SAMPLE_HZ[corpus], frozen)
        if frozen is not None:
            try:
                verify_prior(results, frozen["prior"])
            except AssertionError as exc:
                raise AssertionError(f"{stem} differs from its frozen replay: {exc}") from exc
        return {"record": stem, "status": "complete", **hashes, **results}
    except RejectedRecord as exc:
        return {"record": stem, "status": exc.category, "why": str(exc), "declared_frames": exc.frames}


def aggregate(rows):
    spectra = {section: format_totals([row[section] for row in rows if section in row]) for section in STRATA}
    frame_accounting, diagnostics = Counter(), Counter()
    for row in rows:
        if row["status"] == "complete":
            frame_accounting.update({k: v for k, v in row.items() if isinstance(v, int) and k.endswith("_frames")})
            for scope in ("A2", "A4"):
                frame_accounting[f"{scope}_{row[scope + '_header']}_available_frames"] += row["available_frames"]
        else:
            frame_accounting[f"rejected_declared_frames_{row['status']}"] += row.get("declared_frames", 0)
        diagnostics.update(row.get("A4_diagnostics", {}))
    return {"records_planned": len(rows), "record_status": Counter(row["status"] for row in rows),
            "header_A2": Counter(row["A2_header"] for row in rows if "A2_header" in row),
            "header_A4": Counter(row["A4_header"] for row in rows if "A4_header" in row),
            "publisher_sha256_fields_verified": sum(row.get("publisher_sha256_fields_verified", 0) for row in rows),
            "frame_accounting": frame_accounting, "native_diagnostics": diagnostics, "strata": spectra}


def run_corpus(corpus, args, freeze, deadline):
    started = monotonic()
    archive = zipfile.ZipFile(args.archive) if args.archive else None
    try:
        if archive and args.mode == "release":
            stems, prefix, hashes, manifest_hash = parse_release_manifest(archive, corpus)
            inputs = [(stem, None) for stem in stems]
        elif args.mode == "frozen":
            inputs = [(row["record"], row) for row in freeze[corpus]]
            prefix, hashes, manifest_hash = "", {}, None
            if archive:
                _, prefix, hashes, manifest_hash = parse_release_manifest(archive, corpus)
        else:
            raise ValueError("A release archive is required for complete enumeration")

        print(f"start {corpus} {args.mode}: {len(inputs)} records", flush=True)
        case = partial(replay_one, corpus=corpus, dataset_root=args.dataset_root, archive=archive, prefix=prefix,
                       expected_hashes=hashes, deadline=deadline)
        rows = []
        raw_path = args.output.with_name(f"{args.output.stem}-{corpus}-records.jsonl.gz")
        with ThreadPoolExecutor(max_workers=args.workers) as pool, gzip.open(raw_path, "xt", compresslevel=3) as output:
            for row in pool.map(case, inputs):
                rows.append(row)
                output.write(json.dumps(row, separators=(",", ":"), allow_nan=False) + "\n")
                if len(rows) % (1000 if corpus in PTB_XL_VIEWS else 50) == 0:
                    print(f"progress {corpus}: {len(rows)}/{len(inputs)} records, {monotonic() - started:.1f} s", flush=True)
        return {"frequency_hz": SAMPLE_HZ[corpus], "publisher_RECORDS_sha256": manifest_hash,
                "source_archive": str(args.archive) if archive else None,
                "elapsed_seconds": monotonic() - started, "record_log": str(raw_path), **aggregate(rows)}
    finally:
        if archive:
            archive.close()


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("frozen", "release"), required=True)
    parser.add_argument("--corpus", choices=CORPORA, nargs="+", required=True)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--dataset-root", type=Path)
    parser.add_argument("--freeze", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, choices=range(1, 7), default=5)
    parser.add_argument("--max-seconds", type=int, default=2400)
    args = parser.parse_args()
    if args.output.exists() or not 0 < args.max_seconds <= 2700:
        parser.error("Use a new output path and a positive budget of at most 2700 seconds")
    start = monotonic()
    freeze = json.loads(args.freeze.read_bytes())["corpora"] if args.freeze else {}
    result = {"scope": STAMP, "job_id": "ecg-1205-waveforms", "stage": "G4", "candidate_sha256": CONTRACT,
              "started_utc": datetime.now(timezone.utc).isoformat(), "command_argv": sys.argv,
              "python": sys.version, "numpy": np.__version__, "hardware": platform.platform(),
              "processor": platform.processor(), "script_sha256": local_hash(Path(__file__).read_bytes()),
              "frozen_manifest_sha256": local_hash(args.freeze.read_bytes()) if args.freeze else None,
              "waveform_metric": "Pooled reference-lead energy after ADC baseline subtraction and individual uV/LSB calibration. "
              "PRD = 100 sqrt(SSE/E); SNR = 10 log10(E/SSE). Use actual W=16 matched result; direct 2x/2y is widened.",
              "random_seed": None, "self_check": arithmetic_self_check(), "corpora": {}}
    for corpus in args.corpus:
        result["corpora"][corpus] = run_corpus(corpus, args, freeze, start + args.max_seconds)
        result["elapsed_seconds"] = monotonic() - start
        result["updated_utc"] = datetime.now(timezone.utc).isoformat()
        args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        c = result["corpora"][corpus]
        print(f"finished {corpus}: {c['record_status']}; {c['strata']['A4']['frames']} A4 frames", flush=True)


if __name__ == "__main__":
    main()
