# Fixed-field ECG codec

This is the code and evidence archive for *Preserving ECG Reference Precision through Rounding Ties in Fixed-Format Interfaces*. The export carries I, II, III and aVR as nearest quantized values. On admissible equal-gain limb-lead tuples, the enhanced receiver reconstructs I and II exactly. The one-native-LSB bound under auxiliary substitutions assumes intact coarse reference fields.

## Verify the packaged evidence

From the repository root, run the following with Python 3.11 or later.

~~~sh
python3 -B verify_release.py
~~~

This checks file hashes, verifies the residue-decoder certificate, and recalculates reported waveform and hardware statistics from the supplied tables. The two-recipient check and the integer-frame frontier enumerator are also available as standalone commands.

~~~sh
python3 -B proofs/receiver_certificate.py
python3 -B proofs/symmetry_certificate.py
python3 -B proofs/frontier_audit.py
~~~

These programs write their results beside the source. Use a scratch copy to preserve the release files.

## RTL and physical implementation

The `rtl/decoder/` directory contains the behavioral, seven-bit ROM, and four-LUT versions. With Yosys installed, run `sh rtl/verify_decoder.sh` for the 16-bit SAT checks. The original mapping statistics are in `results/decoder-mapping.json`. To run the mapping ablation, give `rtl/decoder/run_ablation.py` a fresh `--output` directory and the recorded SKY130HD TT Liberty file via `--liberty`.

The `physical/registered-eight/` directory contains the four word widths, both four-field implementations, clock constraints, and synthetic gate stimulus. The spatial integer Haar reference is in `physical/haar/`. The Haar port contract consists of two coefficients. Broadcast and sequential feedback retain the same four labeled values.

Configure an OpenROAD-flow-scripts installation with SKY130HD and Icarus Verilog. Tool and nominal library identities are in `physical/environment.txt`. The other PVT libraries are indexed in `physical/sky130hd-liberty.json`. Set `ORFS_FLOW` to the installation's flow directory.

~~~sh
python3 physical/run_registered_orfs.py --flow "$ORFS_FLOW" \
  --designs physical/registered-eight --work /path/to/route-work --cores 2
python3 physical/measure_registered_orfs.py --flow "$ORFS_FLOW" \
  --designs physical/registered-eight --work /path/to/route-work
~~~

The 16-bit sequential configuration sets the clock port to the left edge, as in the archived route. The files in `results/` report extracted timing and activity-based power estimates. `physical/capture_pvt.tcl` takes a routed ODB, SDC, SPEF, gate-level VCD, and one Liberty view per run. Its environment variables specify the paths and expected corner.

The two published 16-bit layout views use the top-level M1–M5 geometry of the GDS streams identified in `physical/gds-readback.json`. With KLayout 0.30.13, `physical/gds_routing_layers.py` verifies the original stream hashes before exporting geometry. A fresh route may differ at byte level across tool builds. `physical/environment.txt` gives the tool versions and input hashes of the reference implementation. `SHA256SUMS.txt` gives the hashes of the files in this release.

## Replay the public waveforms

Get the publisher ZIPs for [PTB-XL 1.0.3](https://physionet.org/content/ptb-xl/1.0.3/), [INCART 1.0.0](https://physionet.org/content/incartdb/1.0.0/), and [PTB Diagnostic 1.0.0](https://physionet.org/content/ptbdb/1.0.0/). Install NumPy in an isolated environment. Set `PTBXL_ZIP`, `INCART_ZIP`, and `PTBD_ZIP` to absolute paths. The PTB-XL catalogue reconciliation uses the archive and output names in the commands below.

~~~sh
mkdir replay-output
cd replay-output
ln -s "$PTBXL_ZIP" ptbxl-relay.zip
python3 ../replay/paired_waveform_replay_v3.py --mode release \
  --corpus ptbxl_500 ptbxl_100 --archive ptbxl-relay.zip --output waveforms-release-ptbxl.json
python3 ../replay/reconcile_ptbxl_catalogue.py
python3 ../replay/paired_waveform_replay_v3.py --mode release \
  --corpus incart --archive "$INCART_ZIP" --output incart.json
python3 ../replay/paired_waveform_replay_v3.py --mode release \
  --corpus ptbd --archive "$PTBD_ZIP" --output ptbd.json
~~~

Sum the `A4` frame counts for the reconciled PTB-XL 500 Hz view, INCART and PTB Diagnostic to obtain 203,309,455 primary samples. The 100 Hz view is a separate analysis. `results/qrs-audit.csv` and `results/qrs-avr-bit11.csv` contain aggregate XQRS outcomes. Fault agreement is relative to each method's own unfaulted detector output.

Original recordings, annotations, and dataset terms are available from PhysioNet. The MIT license covers the original reproduction code. The SKY130 libraries and external software retain their respective licenses.
