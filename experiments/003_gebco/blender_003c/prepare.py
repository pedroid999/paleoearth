"""Prepare verified, native-resolution GEBCO geometry and scenario masks."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import platform
import sys
from time import perf_counter

import numpy as np

try:
    from .geography import (
        build_mesh,
        cell_reachable,
        cell_extent,
        diagonal_corner_diagnostics,
        dry_mask,
        east_west_projection_distortion,
        horizontal_scale_extremes_km,
        local_surface_coverage,
        orthogonal_reachable,
        scaled_vertices,
        spherical_row_areas_km2,
        surface_normals_z,
        triangulated_reachable,
    )
    from .integrity import load_inputs, strict_json
except ImportError:  # direct script execution by the standalone locked interpreter
    from geography import (
        build_mesh,
        cell_reachable,
        cell_extent,
        diagonal_corner_diagnostics,
        dry_mask,
        east_west_projection_distortion,
        horizontal_scale_extremes_km,
        local_surface_coverage,
        orthogonal_reachable,
        scaled_vertices,
        spherical_row_areas_km2,
        surface_normals_z,
        triangulated_reachable,
    )
    from integrity import load_inputs, strict_json


DEFAULT_LEVELS = (0, -38, -39, -77, -78, -120)
DEFAULT_ORIGIN = (3.3, 39.65)
ISLANDS = ("mallorca", "menorca", "cabrera")
PAIRS = ((0, 1, "mallorca_menorca"), (0, 2, "mallorca_cabrera"),
         (1, 2, "menorca_cabrera"))


def _bool(value):
    if value == "True":
        return True
    if value == "False":
        return False
    raise ValueError(f"expected CSV boolean, got {value!r}")


def _level_row(rows, level):
    matches = [row for row in rows if float(row["level_m"]) == float(level)]
    if len(matches) != 1:
        raise ValueError(f"expected one analysis row for level {level}")
    return matches[0]


def _anchors(tables, arrays):
    rows = tables["anchors"]
    by_name = {row["island"]: row for row in rows}
    if set(by_name) != set(ISLANDS):
        raise ValueError("analysis anchors must name Mallorca, Menorca and Cabrera")
    result = []
    z, valid = arrays["elevation"], arrays["valid_mask"]
    lon_axis, lat_axis = arrays["lon"], arrays["lat"]
    for name in ISLANDS:
        record = by_name[name]
        row, col = int(record["row"]), int(record["col"])
        if not (0 <= row < z.shape[0] and 0 <= col < z.shape[1]):
            raise ValueError(f"anchor outside grid: {name}")
        if (abs(float(record["lon"]) - float(lon_axis[col])) > 1e-10
                or abs(float(record["lat"]) - float(lat_axis[row])) > 1e-10
                or not valid[row, col]
                or float(record["elevation_m"]) != float(z[row, col])
                or int(record["tid"]) != int(arrays["tid"][row, col])):
            raise ValueError(f"anchor CSV does not match the selected source grid: {name}")
        result.append((row, col))
    return result


def _validate_route(tables, arrays, anchors, limiting_height):
    route = tables["route"]
    connection_rows = [r for r in tables["connections"] if r["neighbors"] == "4"]
    ordered = sorted(route, key=lambda row: int(row["index"]))
    if [int(row["index"]) for row in ordered] != list(range(len(ordered))):
        raise ValueError("route indices must be unique and contiguous from zero")
    cells = [(int(row["row"]), int(row["col"])) for row in ordered]
    if len(set(cells)) != len(cells):
        raise ValueError("route repeats a grid cell")
    if not cells or cells[0] != anchors[0] or cells[-1] != anchors[1]:
        raise ValueError("route endpoints do not match Mallorca and Menorca anchors")
    lon, lat = arrays["lon"], arrays["lat"]
    elevation, valid = arrays["elevation"], arrays["valid_mask"]
    tid, tid_mask = arrays["tid"], arrays["tid_mask"]
    expected_distances = [0.0]
    dy = 6_371_008.8 * np.radians(1 / 240)
    for index, (row, col) in enumerate(cells):
        record = ordered[index]
        if (not (0 <= row < elevation.shape[0] and 0 <= col < elevation.shape[1])
                or not valid[row, col]
                or abs(float(record["lon"]) - float(lon[col])) > 1e-10
                or abs(float(record["lat"]) - float(lat[row])) > 1e-10
                or float(record["elevation_m"]) != float(elevation[row, col])
                or (record["tid"] != "" and (tid_mask[row, col]
                    or int(record["tid"]) != int(tid[row, col])))):
            raise ValueError(f"route record does not match source grid at index {index}")
        if index:
            prev_row, prev_col = cells[index - 1]
            delta_row, delta_col = row - prev_row, col - prev_col
            if abs(delta_row) + abs(delta_col) != 1:
                raise ValueError(f"route is not orthogonally adjacent at index {index}")
            dx = dy * np.cos(np.radians((lat[row] + lat[prev_row]) / 2))
            expected_distances.append(expected_distances[-1] + float(
                np.hypot(delta_col * dx, delta_row * dy)))
        expected_limiting = float(elevation[row, col]) == limiting_height
        if _bool(record["limiting"]) != expected_limiting:
            raise ValueError(f"route limiting flag disagrees with H at index {index}")
        if abs(float(record["distance_m"]) - expected_distances[index]) > 1e-6:
            raise ValueError(f"route cumulative distance disagrees at index {index}")
    actual_minimum = min(float(elevation[row, col]) for row, col in cells)
    if actual_minimum != limiting_height:
        raise ValueError("route witness minimum does not equal connection H")
    neck_rows = [row for row in ordered if _bool(row["neck"])]
    if len(neck_rows) != 1:
        raise ValueError("route must identify exactly one neck cell")
    neck_row = neck_rows[0]
    neck_index = int(neck_row["index"])
    neck_rc = (int(neck_row["row"]), int(neck_row["col"]))
    if float(neck_row["elevation_m"]) != limiting_height:
        raise ValueError("route neck cell does not lie at connection H")
    route_location = [float(neck_row["lon"]), float(neck_row["lat"])]
    limiting_count = sum(_bool(row["limiting"]) for row in ordered)
    connection = next((r for r in connection_rows if r["pair"] == "mallorca_menorca"), None)
    if connection is None or int(connection["limiting_cells"]) != limiting_count:
        raise ValueError("limiting route cells disagree with the connection witness")
    return {"route_neck_index": neck_index, "route_neck_row": neck_rc[0],
            "route_neck_col": neck_rc[1], "route_neck_lonlat": route_location,
            "limiting_route_cells": limiting_count, "connection_H_m": limiting_height}


def _csv_evidence(tables, arrays, level_results, anchors):
    level_rows = tables["levels"]
    result_by_level = {float(row["level_m"]): row for row in level_results}
    for result in level_results:
        csv_row = _level_row(level_rows, result["level_m"])
        for _, _, pair in PAIRS:
            if _bool(csv_row[pair]) != result["orthogonal_pairs"][pair]:
                raise ValueError(f"independent BFS disagrees with analysis CSV at {result['level_m']} m")
    thresholds = []
    seen_thresholds = set()
    for connection in tables["connections"]:
        pair_name = connection["pair"]
        pair = next((value for value in PAIRS if value[2] == pair_name), None)
        if pair is None or not _bool(connection["verified_bfs"]):
            raise ValueError(f"invalid connection witness row: {pair_name}")
        neighbors = int(connection["neighbors"])
        if neighbors not in (4, 8) or (pair_name, neighbors) in seen_thresholds:
            raise ValueError(f"duplicate or invalid connectivity rule: {pair_name}/{neighbors}")
        seen_thresholds.add((pair_name, neighbors))
        height = float(connection["h_m"])
        disconnected, connected = int(connection["disconnected_m"]), int(connection["connected_m"])
        if disconnected != int(np.ceil(height)) or connected != disconnected - 1:
            raise ValueError(f"connection bracket does not match H for {pair_name}/{neighbors}")
        if disconnected not in result_by_level or connected not in result_by_level:
            raise ValueError(f"six requested levels do not bracket H for {pair_name}/{neighbors}")
        field = "orthogonal_pairs" if neighbors == 4 else "eight_neighbor_pairs"
        _, _, label = pair
        if (result_by_level[float(disconnected)][field][label]
                or not result_by_level[float(connected)][field][label]):
            raise ValueError(f"independent {neighbors}-neighbor BFS disagrees with H for {pair_name}")
        thresholds.append({"pair": pair_name, "neighbors": neighbors, "H_m": height,
                           "disconnected_m": disconnected, "connected_m": connected,
                           "threshold_verified_against_six_levels": True,
                           "limiting_cells": int(connection["limiting_cells"])})
    expected_thresholds = {(pair, neighbors) for _, _, pair in PAIRS for neighbors in (4, 8)}
    if seen_thresholds != expected_thresholds:
        raise ValueError("connection CSV does not contain all six island-pair thresholds")

    mm = next(row for row in tables["connections"]
              if row["pair"] == "mallorca_menorca" and row["neighbors"] == "4")
    route_evidence = _validate_route(tables, arrays, anchors, float(mm["h_m"]))
    corridor = tables["corridor"]
    widths = {}
    for level in (-78, -120):
        rows = [r for r in corridor if float(r["level_m"]) == level
                and float(r["offset_m"]) == 0 and float(r["angle_delta_deg"]) == 0]
        if len(rows) != 1 or not rows[0]["width_m"]:
            raise ValueError(f"missing central corridor width at {level} m")
        row = rows[0]
        if (int(row["route_index"]) != route_evidence["route_neck_index"]
                or abs(float(row["lon"]) - route_evidence["route_neck_lonlat"][0]) > 1e-10
                or abs(float(row["lat"]) - route_evidence["route_neck_lonlat"][1]) > 1e-10):
            raise ValueError(f"corridor at {level} m is not located at the route neck")
        widths[str(level)] = {
            "width_km": float(row["width_m"]) / 1000,
            "observed_km": float(row["observed_m"]) / 1000,
            "cells": int(row["cells"]),
            "censored": _bool(row["censored"]),
            "endpoints_lonlat": [[float(row["lon0"]), float(row["lat0"])],
                                 [float(row["lon1"]), float(row["lat1"])]],
        }
    route_evidence.update(central_corridor=widths, connection_thresholds=thresholds,
                          four_neighbor_connection_rows=sum(int(r["neighbors"]) == 4 for r in thresholds))
    return route_evidence


def analyze(arrays, import_meta, tables, levels, origin, horizontal_scale,
            vertical_exaggeration):
    elevation = arrays["elevation"].astype(np.float64, copy=False)
    valid = arrays["valid_mask"]
    lon, lat = arrays["lon"], arrays["lat"]
    if len(set(levels)) != len(levels) or not levels:
        raise ValueError("levels must be non-empty and unique")
    if any(not np.isfinite(level) for level in levels):
        raise ValueError("levels must be finite")
    anchors = _anchors(tables, arrays)
    vertices, quads, triangles = build_mesh(lon, lat, elevation, origin)
    normals_z = surface_normals_z(vertices, triangles)
    if not np.all(normals_z > 0):
        raise ArithmeticError("mesh triangle winding does not face upward")
    scaled = scaled_vertices(vertices, horizontal_scale, vertical_exaggeration)
    weights = spherical_row_areas_km2(lat, float(import_meta["step_degrees"]))
    level_masks, triangle_masks, level_results = [], [], []

    for level in levels:
        mask = dry_mask(elevation, valid, level)
        triangle_dry = np.stack((mask[:-1, :-1] | mask[:-1, 1:] | mask[1:, 1:],
                                 mask[:-1, :-1] | mask[1:, 1:] | mask[1:, :-1]))
        reachable = [cell_reachable(mask, anchor, neighbors=4) for anchor in anchors]
        eight_neighbor = [cell_reachable(mask, anchor, neighbors=8) for anchor in anchors]
        mesh_reachable = [triangulated_reachable(mask, anchor) for anchor in anchors]
        pairs = {}
        eight_pairs = {}
        mesh_pairs = {}
        for i, j, name in PAIRS:
            pairs[name] = bool(reachable[i] and anchors[j] in reachable[i])
            eight_pairs[name] = bool(eight_neighbor[i] and anchors[j] in eight_neighbor[i])
            mesh_pairs[name] = bool(mesh_reachable[i] and anchors[j] in mesh_reachable[i])
        area = float(np.sum(mask.sum(axis=1) * weights))
        csv_row = _level_row(tables["levels"], level)
        csv_area = float(csv_row["dry_km2"])
        if abs(area - csv_area) > 1e-7:
            raise ValueError(f"spherical area disagrees at {level} m: {area} vs {csv_area}")
        level_masks.append(mask)
        triangle_masks.append(triangle_dry)
        level_results.append({
            "level_m": float(level),
            "valid_dry_cells": int(mask.sum()),
            "dry_area_km2": area,
            "analysis_area_km2": csv_area,
            "orthogonal_pairs": pairs,
            "eight_neighbor_pairs": eight_pairs,
            "mesh_triangle_pairs": mesh_pairs,
            "diagonal_only_pairs": {name: mesh_pairs[name] and not pairs[name]
                                    for _, _, name in PAIRS},
            "land_intersecting_triangle_count": int(triangle_dry.sum()),
            "anchor_component_cells": [len(component) for component in reachable],
            "mesh_anchor_component_vertices": [len(component) for component in mesh_reachable],
        })

    csv_report = _csv_evidence(tables, arrays, level_results, anchors)
    # The -77/-78 pair makes strict threshold equality and raster/triangle
    # topology visible without treating mesh-only diagonal contact as a cell route.
    by_level = {int(row["level_m"]): row for row in level_results}
    if -77 in by_level and -78 in by_level:
        neck_rc = (int(csv_report["route_neck_row"]), int(csv_report["route_neck_col"]))
        near_saddle = {
            "at_minus_77_m": {**by_level[-77],
                               "corner_diagnostics": diagonal_corner_diagnostics(
                                   elevation, valid, neck_rc, -77),
                               "local_surface_coverage": local_surface_coverage(
                                   elevation, valid, neck_rc, -77)},
            "at_minus_78_m": {**by_level[-78],
                               "corner_diagnostics": diagonal_corner_diagnostics(
                                   elevation, valid, neck_rc, -78),
                               "local_surface_coverage": local_surface_coverage(
                                   elevation, valid, neck_rc, -78)},
            "interpretation": "four-neighbour BFS is the cell-connectivity result; mesh-only diagonal links are visual topology, not a raster route",
        }
    else:
        near_saddle = None
    expected_shape = tuple(import_meta["shape"])
    if vertices.shape != (expected_shape[0] * expected_shape[1], 3):
        raise ArithmeticError("one-vertex-per-cell mesh count mismatch")
    if quads.shape != ((expected_shape[0] - 1) * (expected_shape[1] - 1), 4):
        raise ArithmeticError("quad mesh count mismatch")
    if int(triangles.min()) < 0 or int(triangles.max()) >= len(vertices):
        raise ArithmeticError("mesh face index outside the vertex array")

    output_arrays = {
        "lon_deg": lon.astype(np.float64, copy=True),
        "lat_deg": lat.astype(np.float64, copy=True),
        "elevation_m": elevation.astype(np.float64, copy=True),
        "valid_mask": valid.astype(np.bool_, copy=True),
        "elevation_mask": arrays["elevation_mask"].astype(np.bool_, copy=True),
        "tid": arrays["tid"].astype(np.int32, copy=True),
        "tid_mask": arrays["tid_mask"].astype(np.bool_, copy=True),
        "vertices_km": vertices.astype(np.float32),
        "display_vertices": scaled.astype(np.float32),
        "quads": quads,
        "triangles_sw_ne": triangles,
        "levels_m": np.asarray(levels, dtype=np.float64),
        "dry_masks": np.stack(level_masks).astype(np.bool_),
        "dry_triangle_masks": np.stack(triangle_masks).astype(np.bool_),
        "anchors_rc": np.asarray(anchors, dtype=np.int32),
    }
    report = {
        "status": "prepared",
        "grid": {"shape": list(elevation.shape), "step_degrees": import_meta["step_degrees"],
                 "outer_extent_wesn": cell_extent(lon, lat, import_meta["step_degrees"]),
                 "registration": import_meta["orientation"],
                 "missing_cells": int((~valid).sum()), "valid_zero_elevations": int(
                     np.count_nonzero(valid & (elevation == 0)))},
        "projection": {"name": "local equirectangular", "radius_m": 6_371_008.8,
                       "origin_lonlat": list(origin),
                       "formula": "x=R*cos(phi0)*(lon-lon0); y=R*(lat-lat0), radians; km",
                       "horizontal_cell_scale_km": horizontal_scale_extremes_km(
                           lat, import_meta["step_degrees"]),
                       "east_west_distortion_at_edges": east_west_projection_distortion(
                           lat, import_meta["step_degrees"], origin[1])},
        "display": {"horizontal_scale": horizontal_scale,
                    "vertical_exaggeration": vertical_exaggeration,
                    "height_source": "original elevation in metres converted to kilometres; no resampling or height edits"},
        "mesh": {"vertices": len(vertices), "quads": len(quads),
                 "triangles": len(triangles), "fixed_diagonal": "southwest-to-northeast",
                 "face_indices_min": int(triangles.min()), "face_indices_max": int(triangles.max()),
                 "upward_normal_z_min": float(normals_z.min()),
                 "upward_normal_z_max": float(normals_z.max()),
                 "land_triangle_rule": "triangle has at least one valid vertex strictly above level; its planar dry portion is connected"},
        "levels": level_results,
        "near_saddle_comparison": near_saddle,
        "analysis_csv_evidence": csv_report,
        "input_arrays_unchanged": True,
    }
    return report, output_arrays


def parse_levels(text):
    try:
        values = tuple(float(part.strip()) for part in text.split(",") if part.strip())
    except ValueError as exc:
        raise argparse.ArgumentTypeError("levels must be comma-separated numbers") from exc
    if not values or len(set(values)) != len(values) or any(not np.isfinite(v) for v in values):
        raise argparse.ArgumentTypeError("levels must be finite, non-empty and unique")
    return values


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", required=True, type=Path)
    parser.add_argument("--import-dir", required=True, help="repository-relative 003A import run")
    parser.add_argument("--analysis-dir", required=True, help="repository-relative 003B analysis run")
    parser.add_argument("--output-root", required=True, help="repository-relative new-run parent")
    parser.add_argument("--levels", type=parse_levels, default=DEFAULT_LEVELS,
                        help="comma-separated sea levels in metres")
    parser.add_argument("--origin-lon", type=float, default=DEFAULT_ORIGIN[0])
    parser.add_argument("--origin-lat", type=float, default=DEFAULT_ORIGIN[1])
    parser.add_argument("--horizontal-scale", type=float, default=1.0)
    parser.add_argument("--vertical-exaggeration", type=float, default=1.0)
    args = parser.parse_args(argv)
    root = args.repo_root.resolve(strict=True)
    output_root = (root / args.output_root).resolve(strict=True)
    if not output_root.is_relative_to(root):
        parser.error("--output-root must remain inside the repository")
    started = perf_counter()
    arrays, import_meta, analysis_meta, tables, input_hashes = load_inputs(
        root, args.import_dir, args.analysis_dir)
    loaded = perf_counter()
    report, output_arrays = analyze(arrays, import_meta, tables, args.levels,
                                    (args.origin_lon, args.origin_lat), args.horizontal_scale,
                                    args.vertical_exaggeration)
    computed = perf_counter()
    now = datetime.now(timezone.utc)
    run_dir = output_root / now.strftime("scene_%Y%m%dT%H%M%S_%fZ")
    run_dir.mkdir(exist_ok=False)
    npz_path = run_dir / "prepared_scene.npz"
    with npz_path.open("xb") as stream:
        np.savez_compressed(stream, **output_arrays)
    with np.load(npz_path, allow_pickle=False) as archive:
        if set(archive.files) != set(output_arrays):
            raise ArithmeticError("prepared NPZ inventory failed read-back")
        for key, expected in output_arrays.items():
            actual = archive[key]
            if actual.dtype.hasobject or actual.shape != expected.shape or not np.array_equal(actual, expected):
                raise ArithmeticError(f"prepared NPZ read-back mismatch: {key}")
    report.update({
        "created_utc": now.isoformat(),
        "inputs": input_hashes,
        "analysis_scientific_sha256": analysis_meta["scientific_sha256"],
        "parameters": {"levels_m": list(args.levels), "origin_lonlat": [args.origin_lon, args.origin_lat],
                       "horizontal_scale": args.horizontal_scale,
                       "vertical_exaggeration": args.vertical_exaggeration},
        "artifacts": {"prepared_npz": npz_path.relative_to(root).as_posix(),
                      "prepared_npz_sha256": sha256(npz_path.read_bytes()).hexdigest()},
        "runtime": {"python": platform.python_version(), "numpy": np.__version__,
                    "platform": platform.platform(), "executable": sys.executable},
        "timings_seconds": {"input_validation": loaded - started,
                            "geometry_and_analysis": computed - loaded,
                            "total_before_report": perf_counter() - started},
    })
    report_path = run_dir / "prepare.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n",
                           encoding="utf-8")
    if strict_json(report_path) != report:
        raise ArithmeticError("prepare report failed strict JSON read-back")
    print(f"prepared {run_dir.relative_to(root)}; {len(output_arrays)} arrays; "
          f"{len(report['levels'])} levels; {report['timings_seconds']['total_before_report']:.3f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
