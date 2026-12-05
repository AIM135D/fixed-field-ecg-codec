"""Verify the archive and recompute the finite decoder and reported aggregates."""

from hashlib import sha256
import json
from pathlib import Path
import runpy


ROOT = Path(__file__).resolve().parent


def main():
    manifest = (ROOT / "SHA256SUMS.txt").read_text().splitlines()
    for line in manifest:
        digest, name = line.split("  ", 1)
        if sha256((ROOT / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Checksum mismatch: {name}")

    proof = runpy.run_path(str(ROOT / "proofs/verify_decoder.py"))
    lut_result = proof["verify_lut"]()
    assert lut_result == {"signatures": 80, "independently_checked_odd_cycles": {"r": 95, "s": 35}}
    proof["verify_rigidity"]()
    recalculate = runpy.run_path(str(ROOT / "scripts/recalculate.py"))
    actual = {name: recalculate[name]()[0]
              for name in ("waveform_replay", "pvt", "activity", "downstream", "faults")}
    expected = json.loads((ROOT / "results/recalculation.json").read_text())
    assert actual == expected
    print(f"Verified {len(manifest)} files, 80 residue states, 130 odd cycles, "
          f"and {actual['waveform_replay']['eligible_frames']:,} samples in the aggregate evidence.")


if __name__ == "__main__":
    main()
