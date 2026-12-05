"""Read the top-level routed metal geometry from the archived GDS pair."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

import klayout.db as db


METALS = {f"M{index}": (67 + index, 20) for index in range(1, 6)}


def polygon_path(polygon, center_x, center_y, dbu):
    def ring(points):
        coordinates = "L".join(f"{(point.x - center_x) * dbu:.3f},{(center_y - point.y) * dbu:.3f}"
                                for point in points)
        return f"M{coordinates}Z"

    return ring(polygon.each_point_hull()) + "".join(
        ring(polygon.each_point_hole(index)) for index in range(polygon.holes())
    )


def read_routing(path, metadata):
    data = path.read_bytes()
    digest = sha256(data).hexdigest()
    if digest != metadata["gds_sha256"] or len(data) != metadata["gds_bytes"]:
        raise ValueError(f"Archived GDS identity differs for {metadata['case']}")
    layout = db.Layout()
    layout.read(str(path))
    top = layout.top_cell()
    bounds = top.bbox()
    assert [bounds.left, bounds.bottom, bounds.right, bounds.top] == metadata["gds_box"]
    center_x = (bounds.left + bounds.right) / 2
    center_y = (bounds.bottom + bounds.top) / 2
    layers = {}
    for name, (number, purpose) in METALS.items():
        index = layout.find_layer(number, purpose)
        if index is None:
            layers[name] = {"polygons": 0, "path": ""}
            continue
        polygons = list(db.Region(top.shapes(index)).each())
        layers[name] = {
            "polygons": len(polygons),
            "path": "".join(polygon_path(polygon, center_x, center_y, layout.dbu) for polygon in polygons),
        }
    assert sum(layer["polygons"] for layer in layers.values()) > 100
    return {
        "gds_sha256": digest,
        "cell": top.name,
        "die_um": [bounds.width() * layout.dbu, bounds.height() * layout.dbu],
        "layers": layers,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path, help="Directory containing the two OpenROAD design directories.")
    parser.add_argument("metadata", type=Path, help="JSON readback metadata identifying the original layouts.")
    args = parser.parse_args()
    archive = {entry["case"]: entry for entry in json.loads(args.metadata.read_text())}
    result = {}
    for name in ("broadcast", "sequential"):
        case = f"ecg_pair_w16_{name}"
        result[name] = read_routing(args.results / case / "base/6_final.gds", archive[case])
    print(json.dumps(result, separators=(",", ":")))


if __name__ == "__main__":
    main()
