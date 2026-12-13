"""Independent flood-fill and area audit for unsealed G3 outputs."""
from collections import deque
import argparse
import csv
import json
from pathlib import Path
import sys

import numpy as np

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(Path(__file__).parent))
sys.path.insert(0,str(ROOT/"experiments/003_gebco"))
from prepare_g1 import LAND_CONTROLS,DEEP_SEEDS

RADIUS_M=6_371_008.8
KEY_LEVELS=(0,-60,-90,-120)

def _points(lon,lat,coords):
    return [(int(np.abs(lat-y).argmin()),int(np.abs(lon-x).argmin())) for x,y in coords.values()]

def _flood(mask,seeds,neighbors):
    rows,cols=mask.shape
    dirs=[(0,1),(1,0),(0,-1),(-1,0)]
    if neighbors==8: dirs += [(-1,-1),(-1,1),(1,-1),(1,1)]
    seen=np.zeros(mask.shape,dtype=bool); q=deque()
    for r,c in seeds:
        if not mask[r,c]: raise ValueError(f"seed is not in candidate component: {(r,c)}")
        if not seen[r,c]: seen[r,c]=True; q.append((r,c))
    while q:
        r,c=q.popleft()
        for dr,dc in dirs:
            rr,cc=r+dr,c+dc
            if 0<=rr<rows and 0<=cc<cols and mask[rr,cc] and not seen[rr,cc]:
                seen[rr,cc]=True; q.append((rr,cc))
    return seen

def _area(mask,weights):
    return float(np.sum(np.count_nonzero(mask,axis=1)*weights))

def _independent_weights(lat,step):
    half=np.radians(step/2); center=np.radians(lat)
    north=np.sin(center+half); south=np.sin(center-half)
    return RADIUS_M**2*np.radians(step)*(north-south)/1e6

def verify_run(run_dir):
    root=Path(run_dir)
    with np.load(root/"grid.npz",allow_pickle=False) as a:
        z=a["elevation_m"]; valid=~a["elevation_mask"].astype(bool)
        lat,lon=a["latitude"],a["longitude"]
        weights=_independent_weights(lat,float(np.diff(lon).mean()))
        if not np.allclose(weights,a["row_areas_km2"],rtol=0,atol=1e-12):
            raise AssertionError("independently calculated spherical row areas differ")
        seeds=_points(lon,lat,DEEP_SEEDS); anchors=_points(lon,lat,LAND_CONTROLS)
        baseline=valid&(z<=0); interiors={}
        seas={}
        for n in (4,8):
            seas[n]=_flood(baseline,seeds,n)
            interiors[n]=baseline&~seas[n]
        with (root/"levels.csv").open(newline="",encoding="utf-8") as f:
            level_rows={int(r["level_m"]):r for r in csv.DictReader(f)}
        with (root/"sensitivity.csv").open(newline="",encoding="utf-8") as f:
            sensitivity=list(csv.DictReader(f))
        checks=[]
        for n in (4,8):
            expected_levels=KEY_LEVELS
            for level in expected_levels:
                dry=valid&(z>level)
                connected=_flood(dry,anchors,n)
                p=seas[n]&dry; attached=p&connected; interior=interiors[n]&dry
                vals={"total_dry_gain_km2":_area(baseline&dry,weights),
                      "dry_area_delta_km2":_area(dry,weights)-_area(valid&(z>0),weights),
                      "marine_exposed_P_km2":_area(p,weights),
                      "mainland_attached_A_km2":_area(attached,weights),
                      "insular_exposed_marine_km2":_area(p&~connected,weights),
                      "interior_wet_gain_km2":_area(interior,weights)}
                if n==4:
                    row=level_rows[level]
                else:
                    row=next(r for r in sensitivity if int(r["level_m"])==level
                             and int(r["neighbors"])==8 and r["section_id"]=="roussillon_east_center")
                for key,value in vals.items():
                    actual=float(row[key])
                    if not np.isclose(value,actual,rtol=0,atol=1e-6):
                        raise AssertionError(f"{n}N {level}m {key}: CSV {actual} vs independent {value}")
                if not np.isclose(vals["total_dry_gain_km2"],
                    vals["marine_exposed_P_km2"]+vals["interior_wet_gain_km2"],rtol=0,atol=1e-6):
                    raise AssertionError(f"{n}N {level}m dry budget does not partition")
                checks.append({"neighbors":n,"level_m":level,"metrics":vals})
        if level_rows[0]["total_dry_gain_km2"]!="0.0" and float(level_rows[0]["total_dry_gain_km2"])!=0:
            raise AssertionError("modern level gain must be exactly zero")
        with (root/"transects.csv").open(newline="",encoding="utf-8") as f:
            transects=list(csv.DictReader(f))
        with (root/"profiles.csv").open(newline="",encoding="utf-8") as f:
            profiles=list(csv.DictReader(f))
        if len(transects)!=1089 or len(profiles)!=475250:
            raise AssertionError("transect/profile row counts differ from fixed-section contract")
        if len({r["section_id"] for r in transects})!=9:
            raise AssertionError("fixed section count is not nine")
        return {"status":"passed","independent_method":"separate deque flood-fill plus analytic spherical row areas",
                "checks_count":len(checks),"checks":checks,"transect_rows":len(transects),
                "profile_interval_rows":len(profiles),"modern_gain_exact_zero":True}

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("--run-dir",type=Path,required=True)
    args=p.parse_args(); print(json.dumps(verify_run(args.run_dir),indent=2,sort_keys=True))

if __name__=="__main__": main()
