"""Freeze section coordinates using only the verified modern 0 m raster."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil

from reader import load_crop
from transects import freeze_sections


def freeze(run_dir, source_netcdf):
    run_dir, source_netcdf = Path(run_dir), Path(source_netcdf)
    netcdf_dir = run_dir / "netcdf"
    netcdf_dir.mkdir(parents=True, exist_ok=False)
    for source in sorted(source_netcdf.glob("*.nc")):
        shutil.copy2(source, netcdf_dir / source.name)
    if len(list(netcdf_dir.glob("*.nc"))) != 2:
        raise ValueError("Expected the two verified source NetCDF layers")
    arrays, _, fingerprints = load_crop(netcdf_dir)
    evidence_path = run_dir / "selection_frozen.json"
    record = freeze_sections(arrays, fingerprints, evidence_path)
    config = {
        "status": record["status"],
        "source_fingerprints": record["source_fingerprints"],
        "offset_policy": record["offset_policy"],
        "sections": record["sections"],
    }
    config_path = Path(__file__).with_name("transects.json")
    if config_path.exists():
        raise FileExistsError(config_path)
    config_path.write_text(json.dumps(config, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    return evidence_path, config_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--source-netcdf", type=Path, required=True)
    args = parser.parse_args()
    evidence, config = freeze(args.run_dir, args.source_netcdf)
    print(f"selection evidence: {evidence}")
    print(f"frozen config: {config}")


if __name__ == "__main__":
    main()
