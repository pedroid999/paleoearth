"""Compare all CSV byte hashes and NPZ array hashes for two fresh G3 routes."""
import argparse
import json
from pathlib import Path
from products import CSV_FILES, science_hashes

def compare_runs(run_a,run_b):
    for path in (run_a,run_b):
        root=Path(path)
        missing=[name for name in (*CSV_FILES,"grid.npz") if not (root/name).is_file()]
        if missing: raise FileNotFoundError(f"incomplete run {root}: missing {', '.join(missing)}")
    a,b=science_hashes(run_a),science_hashes(run_b)
    keys=sorted(set(a)|set(b)); mismatches=[k for k in keys if a.get(k)!=b.get(k)]
    return {"status":"passed" if not mismatches else "failed","hash_items":len(keys),
            "matching_items":len(keys)-len(mismatches),"mismatches":mismatches,
            "run_a":str(run_a),"run_b":str(run_b)}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run-a",type=Path,required=True); p.add_argument("--run-b",type=Path,required=True)
    args=p.parse_args()
    result=compare_runs(args.run_a,args.run_b)
    print(json.dumps(result,indent=2,sort_keys=True))
    if result["mismatches"]: raise SystemExit(1)

if __name__=="__main__": main()
