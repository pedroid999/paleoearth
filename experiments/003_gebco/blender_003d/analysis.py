"""Independent 4-neighbour audit of every integer sea-level state."""

from collections import deque
import importlib.util
import math
from pathlib import Path

import numpy as np

try:
    from .source_validation import verify_reference
except ImportError:
    from source_validation import verify_reference


IMPORT_REL = "output/003_gebco/import_20261212T232747_160946Z"
ANALYSIS_REL = "output/003_gebco/analysis_20261212T235959_696623Z"
EARTH_RADIUS_M = 6_371_008.8
PAIR_NAMES = ("mallorca_menorca", "mallorca_cabrera", "menorca_cabrera")
ISLANDS = ("mallorca", "menorca", "cabrera")


def _load_inputs(repo_root):
    module_path = Path(repo_root) / "experiments/003_gebco/blender_003c/integrity.py"
    spec = importlib.util.spec_from_file_location("gebco_003c_integrity_for_003d", module_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.load_inputs(repo_root, IMPORT_REL, ANALYSIS_REL)


def _csv_bool(value):
    if value == "True":
        return True
    if value == "False":
        return False
    raise ValueError(f"invalid analysis boolean {value!r}")


def _bfs(mask, start):
    if not mask[start]:
        return set()
    rows, cols = mask.shape
    reached = {start}
    queue = deque([start])
    # Native axes are south-to-north/east; this order makes witness paths stable.
    directions = ((0, 1), (1, 0), (0, -1), (-1, 0))
    while queue:
        row, col = queue.popleft()
        for dr, dc in directions:
            nxt = row + dr, col + dc
            if (0 <= nxt[0] < rows and 0 <= nxt[1] < cols
                    and mask[nxt] and nxt not in reached):
                reached.add(nxt)
                queue.append(nxt)
    return reached


def _bfs_path(mask, start, end):
    if not mask[start] or not mask[end]:
        return None
    rows, cols = mask.shape
    directions = ((0, 1), (1, 0), (0, -1), (-1, 0))
    queue, previous = deque([start]), {start: None}
    while queue:
        row, col = queue.popleft()
        cell = row, col
        if cell == end:
            path = []
            while cell is not None:
                path.append(cell)
                cell = previous[cell]
            return path[::-1]
        for dr, dc in directions:
            nxt = row + dr, col + dc
            if (0 <= nxt[0] < rows and 0 <= nxt[1] < cols
                    and mask[nxt] and nxt not in previous):
                previous[nxt] = (row, col)
                queue.append(nxt)
    return None


def _row_cell_areas_km2(lat, step_deg):
    delta = math.radians(step_deg)
    phi = np.radians(np.asarray(lat, dtype=np.float64))
    return (EARTH_RADIUS_M / 1000) ** 2 * delta * (
        np.sin(phi + delta / 2) - np.sin(phi - delta / 2))


def analyze_reference(repo_root):
    """Load sealed inputs, recompute 121 areas/states, and locate both sills."""
    root = Path(repo_root).resolve()
    provenance = verify_reference(root)
    arrays, import_meta, analysis_meta, tables, _ = _load_inputs(root)
    elevation = arrays["elevation"].astype(np.float64, copy=False)
    valid = arrays["valid_mask"]
    lat, lon = arrays["lat"], arrays["lon"]
    anchor_by_name = {row["island"]: (int(row["row"]), int(row["col"]))
                      for row in tables["anchors"]}
    if set(anchor_by_name) != set(ISLANDS):
        raise ValueError("expected exactly three verified island anchors")
    csv_levels = {int(float(row["level_m"])): row for row in tables["levels"]
                  if -120 <= int(float(row["level_m"])) <= 0}
    levels = list(range(0, -121, -1))
    if set(csv_levels) != set(levels):
        raise ValueError("levels.csv must cover all 121 integer levels from 0 to -120 m")
    weights = _row_cell_areas_km2(lat, float(import_meta["step_degrees"]))
    anchors = [anchor_by_name[name] for name in ISLANDS]
    baseline = None
    results = []
    for level in levels:
        dry = valid & (elevation > level)
        area = float(np.sum(dry.sum(axis=1, dtype=np.int64) * weights))
        if baseline is None:
            baseline = area
        gain = area - baseline
        csv_row = csv_levels[level]
        if not math.isclose(area, float(csv_row["dry_km2"]), rel_tol=0.0, abs_tol=1e-8):
            raise ValueError(f"independent spherical area differs from levels.csv at {level} m")
        if not math.isclose(gain, float(csv_row["gain_km2"]), rel_tol=0.0, abs_tol=1e-8):
            raise ValueError(f"independent area gain differs from levels.csv at {level} m")
        reached = [_bfs(dry, anchor) for anchor in anchors]
        states = {
            "mallorca_menorca": anchors[1] in reached[0],
            "mallorca_cabrera": anchors[2] in reached[0],
            "menorca_cabrera": anchors[2] in reached[1],
        }
        if any(states[pair] != _csv_bool(csv_row[pair]) for pair in PAIR_NAMES):
            raise ValueError(f"independent 4-neighbour BFS differs from levels.csv at {level} m")
        results.append({"level_m": level,
                        "area_km2": float(csv_row["dry_km2"]),
                        "area_gain_km2": float(csv_row["gain_km2"]),
                        "pair_states": states,
                        "valid_dry_cells": int(dry.sum())})

    connection_rows = [row for row in tables["connections"] if int(row["neighbors"]) == 4]
    if len(connection_rows) != 3:
        raise ValueError("expected three 4-neighbour connection thresholds")
    for row in connection_rows:
        pair = row["pair"]
        connected_level = int(row["connected_m"])
        disconnected_level = int(row["disconnected_m"])
        if (results[-connected_level]["pair_states"][pair] is not True
                or results[-disconnected_level]["pair_states"][pair] is not False):
            raise ValueError(f"independent BFS does not bracket {pair} at its connection threshold")

    route = tables["route"]
    neck = [row for row in route if _csv_bool(row["neck"])]
    if len(neck) != 1:
        raise ValueError("Mallorca–Menorca route must identify exactly one neck cell")
    mm = neck[0]
    mm_point = {"name": "collado_mallorca_menorca", "row": int(mm["row"]),
                "col": int(mm["col"]), "lon": float(mm["lon"]), "lat": float(mm["lat"]),
                "elevation_m": float(mm["elevation_m"]), "source": "route.csv neck flag"}

    mc = next(row for row in connection_rows if row["pair"] == "mallorca_cabrera")
    h = float(mc["h_m"])
    connected_level = int(mc["connected_m"])
    path = _bfs_path(valid & (elevation > connected_level), anchor_by_name["mallorca"],
                     anchor_by_name["cabrera"])
    if not path:
        raise ValueError("no independent 4-neighbour witness path at Mallorca–Cabrera threshold")
    sill_cells = [cell for cell in path if float(elevation[cell]) == h]
    expected_sill_cells = int(mc["limiting_cells"])
    if len(sill_cells) != expected_sill_cells or expected_sill_cells != 5:
        raise ValueError("Mallorca–Cabrera witness path does not contain its five limiting sill cells")
    sill_row, sill_col = sill_cells[len(sill_cells) // 2]
    mc_point = {"name": "collado_mallorca_cabrera", "row": int(sill_row),
                "col": int(sill_col), "lon": float(lon[sill_col]), "lat": float(lat[sill_row]),
                "elevation_m": float(elevation[sill_row, sill_col]),
                "source": "middle of five limiting cells on independent -39 m 4-neighbour witness"}

    return {
        "provenance": provenance,
        "scientific_sha256": analysis_meta["scientific_sha256"],
        "grid_shape": list(elevation.shape),
        "step_degrees": float(import_meta["step_degrees"]),
        "origin_lonlat": [3.3, 39.65],
        "vertical_exaggeration": 3.0,
        "levels": results,
        "geographic_points": [
            *[{"name": name, "row": anchor_by_name[name][0], "col": anchor_by_name[name][1],
               "lon": float(lon[anchor_by_name[name][1]]),
               "lat": float(lat[anchor_by_name[name][0]]),
               "elevation_m": float(elevation[anchor_by_name[name]]), "source": "anchors.csv"}
              for name in ISLANDS],
            mm_point, mc_point,
        ],
        "witnesses": {
            "mallorca_menorca_neck": mm_point,
            "mallorca_cabrera_sill_cells": len(sill_cells),
            "mallorca_cabrera_witness_path_cells": len(path),
            "mallorca_cabrera_sill_middle": mc_point,
        },
        "thresholds_4_neighbor": [
            {"pair": row["pair"], "H_m": float(row["h_m"]),
             "disconnected_m": int(row["disconnected_m"]),
             "connected_m": int(row["connected_m"]),
             "limiting_cells": int(row["limiting_cells"])}
            for row in connection_rows
        ],
    }
