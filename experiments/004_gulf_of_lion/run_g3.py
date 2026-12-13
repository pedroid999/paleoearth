"""Reproduce the full unsealed G2+G3 route into a fresh UTC run directory."""
import argparse
import json
from pathlib import Path
import shutil
import sys
import time
from datetime import datetime, timezone

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(Path(__file__).parent))
sys.path.insert(0,str(ROOT/"experiments/003_gebco"))
from analysis import write_g2_run
from products import write_products
from reader import load_crop

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-run",type=Path,required=True,
        help="Existing frozen-selection G1 run with local NetCDF inputs; read-only.")
    parser.add_argument("--run-dir",type=Path,required=True,
        help="New output/004_gulf_of_lion/run_<UTC> directory; must not exist.")
    args=parser.parse_args()
    source=args.source_run.resolve(); target=args.run_dir.resolve()
    allowed=(ROOT/"output/004_gulf_of_lion").resolve()
    if allowed not in target.parents or not target.name.startswith("run_"):
        raise ValueError("run directory must be a new run_<UTC> child of output/004_gulf_of_lion")
    if target.exists():
        raise FileExistsError(target)
    if not (source/"selection_frozen.json").is_file() or not (source/"netcdf").is_dir():
        raise FileNotFoundError("source run must contain selection_frozen.json and netcdf/")
    target.mkdir(parents=True,exist_ok=False)
    started=time.perf_counter()
    shutil.copy2(source/"selection_frozen.json",target/"selection_frozen.json")
    shutil.copytree(source/"netcdf",target/"netcdf")
    selection=json.loads((target/"selection_frozen.json").read_text(encoding="utf-8"))
    arrays,layers,fingerprints=load_crop(target/"netcdf")
    g2_started=time.perf_counter()
    summary=write_g2_run(target,arrays,layers,fingerprints,selection)
    g2_seconds=time.perf_counter()-g2_started
    g3_started=time.perf_counter()
    evidence=write_products(target,arrays,layers,fingerprints)
    g3_seconds=time.perf_counter()-g3_started
    run={"status":"g3_partial_unsealed","created_utc":datetime.now(timezone.utc).isoformat(),
         "source_run":str(source.relative_to(ROOT)),"g2":summary,
         "timings_seconds":{"g2_analysis":g2_seconds,"g3_products":g3_seconds,
                             "total_run":time.perf_counter()-started},
         "science_sha256":evidence["science_sha256"],
         "figure_files_sha256":evidence["figure_files_sha256"],
         "note":"No manifest; independent audit, cross-run comparison and visual inspection pending."}
    path=target/"g3_partial.json"
    with path.open("x",encoding="utf-8") as handle:
        json.dump(run,handle,indent=2,sort_keys=True)
        handle.write("\n")
    print(json.dumps({"run_dir":str(target.relative_to(ROOT)),"status":run["status"],
                      "science_sha256":run["science_sha256"],
                      "figure_files_sha256":run["figure_files_sha256"]},indent=2,sort_keys=True))

if __name__=="__main__": main()
