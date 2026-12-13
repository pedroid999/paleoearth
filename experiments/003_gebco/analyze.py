"""003B: offline analysis of an explicitly selected and verified 003A import."""
import argparse
import csv
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import platform
import subprocess
from time import perf_counter

import matplotlib
import netCDF4
import numpy as np

import channel
import gebco as g
import maps
import report


ZIP_SHA = "6223b041b4e689aca8f0f911e549845ef282f79a35293baf606e1da00fdb98c1"
HERE = Path(__file__).resolve().parent


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def verified(folder):
    m = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    with np.load(folder / "grid.npz", allow_pickle=False) as archive:
        arrays = dict(archive)
    if (m["version"] != "2026" or m["synthetic"] is not False or m["doi"] != g.DOI
            or m["tid_status"] != "present" or m["cells"] != 194688
            or m["shape"] != [312, 624] or tuple(m["requested_wesn"]) != g.BOUNDS
            or not np.allclose(m["effective_wesn"], g.BOUNDS, atol=g.TOL, rtol=0)
            or m["step_degrees"] != g.STEP or m["arrays"] != g.fingerprints(arrays)):
        raise ValueError("Wrong product, grid or import hashes")
    original, layers = g.read(g.RAW)
    if (json.loads(json.dumps(layers)) != m["layers"]
            or any(v["sha256"] != ZIP_SHA for v in layers.values())
            or g.fingerprints(original) != m["arrays"]):
        raise ValueError("Sources disagree with the 003A import")
    if (g.control_points(arrays) != m["point_checks"]
            or [p["elevation_m"] for p in m["point_checks"]] != [127, -68, 123]):
        raise ValueError("Incorrect controls")
    for arr in arrays.values():
        arr.flags.writeable = False
    return arrays, m


def git(*args):
    return subprocess.check_output(["git", *args], cwd=g.ROOT, text=True).strip()


def metadata(folder, m, args):
    source = sorted([*HERE.glob("*.py"), HERE/"uv.lock", HERE/"pyproject.toml", HERE/"README_003B.md"])
    return dict(
        base_003a=git("rev-parse", "experiment-003a^{commit}"), head=git("rev-parse", "HEAD"),
        status=git("status", "--short", "-uall", "--", str(HERE)).splitlines(),
        code_sha256={f.name: digest(f) for f in source},
        versions=dict(python=platform.python_version(), numpy=np.__version__,
                      matplotlib=matplotlib.__version__, netCDF4=netCDF4.__version__),
        source=folder.name, zip_sha256=ZIP_SHA, attribution=g.CREDIT, doi=g.DOI,
        input_sha256={f: digest(folder / f) for f in ("manifest.json", "grid.npz")},
        input_arrays=m["arrays"], bounds=g.BOUNDS, step_deg=g.STEP,
        rules=dict(dry="valid and z > L", neighbors=[4, 8], levels_m=[0, -140, -1],
                   H="max(path minima)", first_integer="ceil(H)-1", shifts_m=[-10,-5,-1,0,1,5,10],
                   area_km2="(R/1000)^2 * dlon * (sin(north) - sin(south)); radians",
                   radius_m=channel.R, width_m="dry chord through neck; local tangent dx=R*cos(phi)*dlon, dy=R*dlat",
                   half_span_m=args.half_span_m, offset_m=args.offset_m, rotations_deg=[-15,0,15],
                   tid_window_radius_cells=report.WINDOW))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", required=True, type=Path)
    parser.add_argument("--half-span-m", type=float, default=3000.)
    parser.add_argument("--offset-m", type=float, default=1000.)
    args = parser.parse_args()
    start = perf_counter()
    a, m = verified(args.input_dir)
    meta = metadata(args.input_dir, m, args)
    read = perf_counter()
    data = channel.study(a, m["point_checks"], args.half_span_m, args.offset_m)
    data["tid_counts"] = report.distributions(a, data["route"])
    if g.fingerprints(a) != m["arrays"]:
        raise ArithmeticError("Input drift")
    computed = perf_counter()
    now = datetime.now(timezone.utc)
    folder = g.OUT / now.strftime("analysis_%Y%m%dT%H%M%S_%fZ")
    folder.mkdir(exist_ok=False)
    for name, rows in data.items():
        with (folder / f"{name}.csv").open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    report.write(folder, a, data, meta)
    tables = perf_counter()
    maps.plot_all(a, data, folder)
    plotted = perf_counter()
    normalized = json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    meta.update(utc=now.isoformat(), scientific_sha256=sha256(normalized).hexdigest(),
                files_sha256={f.name: digest(f) for f in sorted(folder.iterdir())},
                seconds=dict(validation=read-start, analysis=computed-read, tables=tables-computed,
                             maps=plotted-tables, total_before_manifest=perf_counter()-start))
    (folder / "manifest.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False,
                                                     allow_nan=False)+"\n", encoding="utf-8")
    print(folder.relative_to(g.ROOT), meta["scientific_sha256"], meta["seconds"])


if __name__ == "__main__":
    main()
