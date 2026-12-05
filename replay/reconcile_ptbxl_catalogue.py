"""Complete the PTB-XL release replay against its metadata and waveform members."""

from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from time import monotonic
import csv
import gzip
import io
import json
import zipfile

from paired_waveform_replay_v3 import PTB_XL_VIEWS, SAMPLE_HZ, aggregate, parse_release_manifest, replay_one


def main():
    begin = monotonic()
    initial = Path("waveforms-release-ptbxl.json")
    result = json.loads(initial.read_bytes())
    status = {"initial_sha256": sha256(initial.read_bytes()).hexdigest(), "views": {}}
    with zipfile.ZipFile("ptbxl-relay.zip") as release:
        for view in PTB_XL_VIEWS:
            archive_stems, prefix, hashes, release_index_hash = parse_release_manifest(release, view)
            labels = release.read(prefix + "ptbxl_database.csv")
            extension = "hr" if view == "ptbxl_500" else "lr"
            expected = {entry["filename_" + extension] for entry in csv.DictReader(io.StringIO(labels.decode("utf-8")))}
            for ending in (".hea", ".dat"):
                members = {s[len(prefix):-len(ending)] for s in release.namelist()
                           if s.startswith(prefix + f"records{SAMPLE_HZ[view]}/") and s.endswith(ending)}
                if members != expected:
                    raise ValueError(f"{view} metadata and {ending} files differ")
            prior = result["corpora"][view]
            if prior["publisher_RECORDS_sha256"] != release_index_hash:
                raise ValueError("The official release RECORDS file changed during replay")
            with gzip.open(prior["record_log"], "rt") as pages:
                indexed = {row["record"]: row for row in map(json.loads, pages)}
            if set(indexed) != set(archive_stems):
                raise ValueError("Initial run per-record log is incomplete")
            added, removed = sorted(expected - set(indexed)), sorted(set(indexed) - expected)
            if len(added) + len(removed) > 4:
                raise ValueError(f"Unexpected change in PTB-XL release inventory for {view}")
            for name in added:
                record = replay_one((name, None), corpus=view, dataset_root=None, archive=release, prefix=prefix,
                                    expected_hashes=hashes, deadline=begin + 90)
                if record["status"] != "complete":
                    raise ValueError(f"Supplemental source read failed for {name}: {record}")
                indexed[name] = record
            records = [indexed[name] for name in sorted(expected)]
            log = Path(f"waveforms-release-ptbxl-reconciled-{view}-records.jsonl.gz")
            with gzip.open(log, "xt", compresslevel=3) as writer:
                for row in records:
                    writer.write(json.dumps(row, separators=(",", ":"), allow_nan=False) + "\n")
            status["views"][view] = {"metadata_csv_sha256": sha256(labels).hexdigest(),
                                      "completed_zip_members": len(expected), "metadata_members_missing_from_RECORDS": added,
                                      "RECORDS_paths_outside_metadata": removed,
                                      "initial_record_log": prior["record_log"],
                                      "excluded_inventory_rows_from_initial": [indexed[name] for name in removed]}
            result["corpora"][view] = {**prior, **aggregate(records), "record_log": str(log)}
            print(view, len(records), added, removed, flush=True)
    status["elapsed_seconds"] = monotonic() - begin
    status["updated_utc"] = datetime.now(timezone.utc).isoformat()
    result["catalogue_reconciliation"] = status
    with Path("waveforms-release-ptbxl-reconciled.json").open("x", encoding="utf-8") as out:
        json.dump(result, out, indent=2, allow_nan=False)
        out.write("\n")


if __name__ == "__main__":
    main()
