"""Run the frozen G2 numerical analysis into its unsealed partial directory."""
import argparse
import json
from pathlib import Path

from analysis import write_g2_run
from reader import load_crop


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    args = parser.parse_args()
    selection_path = args.run_dir / "selection_frozen.json"
    if not selection_path.is_file():
        raise FileNotFoundError(f"Missing pre-comparison selection evidence: {selection_path}")
    selection = json.loads(selection_path.read_text(encoding="utf-8"))
    arrays, layers, fingerprints = load_crop(args.run_dir / "netcdf")
    summary = write_g2_run(args.run_dir, arrays, layers, fingerprints, selection)
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
