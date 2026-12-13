"""Numerical G2 analysis for fixed Gulf of Lion raster sections."""
from collections import deque
import csv
import json
import math
from pathlib import Path

import numpy as np

RADIUS_M = 6_371_008.8
DEFAULT_LEVELS = tuple(range(0, -121, -1))
SENSITIVITY_LEVELS = (0, -60, -90, -120)
TID_NODATA = -1
OUTPUT_REQUIRED_COLUMNS = {
    "levels.csv": ("level_m", "total_dry_gain_km2", "dry_area_delta_km2", "marine_exposed_P_km2",
                   "mainland_attached_A_km2", "attached_fraction_of_P",
                   "insular_exposed_marine_km2", "interior_wet_gain_km2"),
    "transects.csv": ("section_id", "level_m", "front_distance_from_start_m",
                      "front_displacement_vs_0m_m", "continuous_dry_from_start_m",
                      "front_tid_land", "front_tid_ocean", "front_reason",
                      "start_lon", "start_lat", "end_lon", "end_lat"),
    "profiles.csv": ("section_id", "level_m", "neighbors", "sequence", "row", "col",
                     "elevation_m", "tid", "distance_start_m", "distance_end_m",
                     "interval_class"),
    "sensitivity.csv": ("level_m", "neighbors", "section_id", "total_dry_gain_km2",
                        "dry_area_delta_km2",
                        "marine_exposed_P_km2", "mainland_attached_A_km2",
                        "attached_fraction_of_P", "insular_exposed_marine_km2",
                        "interior_wet_gain_km2", "front_shift_vs_4n_m",
                        "front_shift_vs_center_profile_m"),
}


def dry_mask(z, valid, level):
    z = np.asarray(z, dtype=float)
    valid = np.asarray(valid, dtype=bool)
    if z.shape != valid.shape:
        raise ValueError("elevation and valid mask must have equal shape")
    return valid & np.isfinite(z) & (z > level)


def label_components(mask, neighbors=4):
    mask = np.asarray(mask, dtype=bool)
    if mask.ndim != 2 or neighbors not in (4, 8):
        raise ValueError("expected a 2D mask and 4 or 8 neighbors")
    h, w = mask.shape
    labels = np.full((h, w), -1, dtype=np.int32)
    directions = [(0, 1), (1, 0), (0, -1), (-1, 0)]
    if neighbors == 8:
        directions += [(1, 1), (1, -1), (-1, -1), (-1, 1)]
    components = []
    for row, col in zip(*np.nonzero(mask)):
        if labels[row, col] >= 0:
            continue
        label = len(components)
        labels[row, col] = label
        queue = deque([(int(row), int(col))])
        cells = 0
        edge = False
        while queue:
            y, x = queue.popleft()
            cells += 1
            edge |= y in (0, h - 1) or x in (0, w - 1)
            for dy, dx in directions:
                yy, xx = y + dy, x + dx
                if 0 <= yy < h and 0 <= xx < w and mask[yy, xx] and labels[yy, xx] < 0:
                    labels[yy, xx] = label
                    queue.append((yy, xx))
        components.append({"label": label, "cells": cells, "touches_edge": edge,
                           "censored": edge})
    return labels, components


def row_areas_km2(lat, step_degrees=1 / 240):
    lat = np.asarray(lat, dtype=float)
    if lat.ndim != 1 or step_degrees <= 0:
        raise ValueError("latitudes must be 1D and cell step positive")
    d = math.radians(step_degrees)
    phi = np.radians(lat)
    return (RADIUS_M / 1000) ** 2 * d * (np.sin(phi + d / 2) - np.sin(phi - d / 2))


def cell_extent(lon, lat, step_degrees):
    lon, lat = np.asarray(lon, dtype=float), np.asarray(lat, dtype=float)
    if lon.size == 0 or lat.size == 0 or step_degrees <= 0:
        raise ValueError("coordinates must be nonempty and step positive")
    return (float(lon.min() - step_degrees / 2), float(lon.max() + step_degrees / 2),
            float(lat.min() - step_degrees / 2), float(lat.max() + step_degrees / 2))


def _line_samples(shape, center, direction, spacing):
    """Yield (row, col, t0, t1) for cell intervals on an infinite pixel-space line."""
    h, w = shape
    y0, x0 = map(float, center)
    dx_m, dy_m = map(float, spacing)
    vx, vy = map(float, direction)
    norm = math.hypot(vx, vy)
    if norm == 0 or dx_m <= 0 or dy_m <= 0:
        raise ValueError("line direction and spacing must be nonzero/positive")
    vx, vy = vx / norm / dx_m, vy / norm / dy_m
    times = []
    if abs(vx) > 1e-14:
        times.extend(((np.arange(w + 1) - x0 - .5) / vx).tolist())
    if abs(vy) > 1e-14:
        times.extend(((np.arange(h + 1) - y0 - .5) / vy).tolist())
    times = np.asarray(times, dtype=float)
    times.sort()
    times = times[np.r_[True, np.diff(times) > 1e-9]]
    samples = []
    for t0, t1 in zip(times[:-1], times[1:]):
        if t1 - t0 <= 1e-12:
            continue
        t = (t0 + t1) / 2
        row, col = math.floor(y0 + vy * t + .5), math.floor(x0 + vx * t + .5)
        if 0 <= row < h and 0 <= col < w:
            samples.append((row, col, float(t0), float(t1)))
    return samples


def section_crossings(z, valid, center, direction, level, spacing):
    """Return every dry line interval across a raster; a center is not a seed."""
    z, valid = np.asarray(z, float), np.asarray(valid, bool)
    if z.ndim != 2 or z.shape != valid.shape:
        raise ValueError("elevation and valid mask must be matching 2D arrays")
    if not (0 <= int(center[0]) < z.shape[0] and 0 <= int(center[1]) < z.shape[1]):
        raise ValueError("line center lies outside the raster")
    if not valid[center] or not np.isfinite(z[center]):
        return []
    samples = _line_samples(z.shape, center, direction, spacing)
    runs = []
    current = None
    for row, col, t0, t1 in samples:
        is_valid = valid[row, col] and np.isfinite(z[row, col])
        is_dry = bool(is_valid and z[row, col] > level)
        if is_dry:
            if current is None:
                current = {"cells": [], "t0": t0, "t1": t1}
                runs.append(current)
            current["cells"].append((row, col))
            current["t1"] = t1
        else:
            current = None
    vx, vy = map(float, direction)
    norm = math.hypot(vx, vy)
    for run in runs:
        run["length_m"] = float(run["t1"] - run["t0"])
        run["cell_count"] = len(run["cells"])
    return runs


def _distance_m(lon1, lat1, lon2, lat2):
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = phi2 - phi1
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * RADIUS_M * math.asin(min(1., math.sqrt(a)))


def _finite_section_samples(section, lon, lat):
    start, end = section["start"], section["end"]
    x0, y0 = float(lon[start["col"]]), float(lat[start["row"]])
    x1, y1 = float(lon[end["col"]]), float(lat[end["row"]])
    if (x0, y0) == (x1, y1):
        raise ValueError("section endpoints snap to the same cell centre")
    times = [0., 1.]
    dx, dy = x1 - x0, y1 - y0
    if abs(dx) > 1e-14:
        left, right = sorted((x0, x1))
        for boundary in lon[(lon > left) & (lon < right)] + np.sign(dx) * (lon[1] - lon[0]) / 2:
            t = (boundary - x0) / dx
            if 0 < t < 1:
                times.append(float(t))
    if abs(dy) > 1e-14:
        low, high = sorted((y0, y1))
        for boundary in lat[(lat > low) & (lat < high)] + np.sign(dy) * (lat[1] - lat[0]) / 2:
            t = (boundary - y0) / dy
            if 0 < t < 1:
                times.append(float(t))
    times = np.asarray(sorted(times), dtype=float)
    times = times[np.r_[True, np.diff(times) > 1e-10]]
    samples = []
    for t0, t1 in zip(times[:-1], times[1:]):
        tm = (t0 + t1) / 2
        x, y = x0 + tm * dx, y0 + tm * dy
        col = int(np.abs(lon - x).argmin())
        row = int(np.abs(lat - y).argmin())
        xa, ya, xb, yb = x0 + t0 * dx, y0 + t0 * dy, x0 + t1 * dx, y0 + t1 * dy
        samples.append({"row": row, "col": col, "t0": float(t0), "t1": float(t1),
                        "lon0": xa, "lat0": ya, "lon1": xb, "lat1": yb,
                        "length_m": _distance_m(xa, ya, xb, yb)})
    return samples


def profile_section(section, z, valid, lon, lat, level, tid=None, tid_valid=None,
                    marine_mask=None, marine_cells=None, mainland_cells=None):
    """Measure ordered cell-edge intervals and the outer seeded-ocean-facing land front."""
    z, valid = np.asarray(z, float), np.asarray(valid, bool)
    samples = _finite_section_samples(section, lon, lat)
    distances, cumulative = [], 0.
    intervals, missing = [], []
    dry, cells = [], []
    for sequence, sample in enumerate(samples):
        row, col = sample["row"], sample["col"]
        present = bool(valid[row, col] and np.isfinite(z[row, col]))
        is_dry = bool(present and z[row, col] > level)
        cell = (row, col)
        if not present:
            missing.append(cell)
            cell_class = "missing_elevation"
        elif is_dry:
            cell_class = "dry_mainland_connected" if mainland_cells is not None and cell in mainland_cells else "dry_unconnected"
        elif ((marine_cells is not None and cell in marine_cells)
              or (marine_mask is not None and marine_mask[cell])):
            cell_class = "wet_seeded_ocean"
        elif row in (0, z.shape[0] - 1) or col in (0, z.shape[1] - 1):
            cell_class = "wet_unseeded_edge"
        else:
            cell_class = "wet_interior_unseeded"
        start_distance = cumulative
        cumulative += sample["length_m"]
        distances.append((start_distance, cumulative))
        tidal = (None if tid is None or tid_valid is not None and not tid_valid[row, col]
                 else int(tid[row, col]))
        intervals.append({
            "section_id": section["id"], "sequence": sequence,
            "row": row, "col": col, "lon": float(lon[col]), "lat": float(lat[row]),
            "elevation_m": float(z[row, col]) if present else None,
            "valid_elevation": present, "tid": tidal, "interval_class": cell_class,
            "is_dry": is_dry, "distance_start_m": start_distance,
            "distance_end_m": cumulative, "interval_length_m": sample["length_m"],
            "cell_edge_lon0": sample["lon0"], "cell_edge_lat0": sample["lat0"],
            "cell_edge_lon1": sample["lon1"], "cell_edge_lat1": sample["lat1"],
            "t_start": sample["t0"], "t_end": sample["t1"],
        })
        dry.append(is_dry)
        cells.append(cell)
    if missing:
        return {"section_id": section["id"], "usable": False,
                "reason": "missing_elevation_on_section", "missing_row": missing[0][0],
                "missing_col": missing[0][1], "crossings": [], "intervals": intervals,
                "outer_front": None, "continuous_dry_from_start_m": None,
                "outer_front_observed": False}

    runs, current = [], None
    for index, (sample, is_dry) in enumerate(zip(samples, dry)):
        if is_dry:
            if current is None:
                current = {"sample_indexes": [], "from_start": sample["t0"] <= 1e-10}
                runs.append(current)
            current["sample_indexes"].append(index)
        else:
            current = None
    start_run = runs[0] if runs and runs[0]["from_start"] else None
    continuous_start = (sum(samples[i]["length_m"] for i in start_run["sample_indexes"])
                        if start_run is not None else 0.)
    front_indexes = []
    for run_index, run in enumerate(runs):
        run_cells = [cells[i] for i in run["sample_indexes"]]
        anchored = (any(cell in mainland_cells for cell in run_cells)
                    if mainland_cells is not None else run["from_start"])
        next_index = run["sample_indexes"][-1] + 1
        if not anchored or next_index >= len(samples) or dry[next_index]:
            continue
        next_cell = cells[next_index]
        sea = (next_cell in marine_cells if marine_cells is not None else
               bool(marine_mask[next_cell]) if marine_mask is not None else False)
        if sea:
            front_indexes.append(run_index)
    outer_index = front_indexes[-1] if front_indexes else None
    crossings, outer_front = [], None
    for run_index, run in enumerate(runs):
        indexes = run["sample_indexes"]
        first_i, last_i = indexes[0], indexes[-1]
        length = sum(samples[i]["length_m"] for i in indexes)
        categories = sorted({intervals[i]["tid"] for i in indexes if intervals[i]["tid"] is not None})
        crossing = {
            "section_id": section["id"], "run_index": run_index,
            "length_m": length, "cell_count": len(indexes), "from_start": run["from_start"],
            "mainland_connected": bool(mainland_cells is not None and any(cell in mainland_cells for cell in [cells[i] for i in indexes])),
            "outer_continental_front": run_index == outer_index,
            "start_attached_dry_m": continuous_start if run["from_start"] else 0.,
            "start_lon": samples[first_i]["lon0"], "start_lat": samples[first_i]["lat0"],
            "end_lon": samples[last_i]["lon1"], "end_lat": samples[last_i]["lat1"],
            "tid_categories": ";".join(map(str, categories)),
        }
        crossings.append(crossing)
        if run_index == outer_index:
            land_i, sea_i = last_i, last_i + 1
            tid_land = intervals[land_i]["tid"]
            tid_water = intervals[sea_i]["tid"]
            outer_front = {
                "run_index": run_index,
                "distance_from_start_m": distances[land_i][1],
                "run_length_m": length,
                "land_row": cells[land_i][0], "land_col": cells[land_i][1],
                "sea_row": cells[sea_i][0], "sea_col": cells[sea_i][1],
                "land_interval_index": land_i, "sea_interval_index": sea_i,
                "land_lon": float(lon[cells[land_i][1]]), "land_lat": float(lat[cells[land_i][0]]),
                "sea_lon": float(lon[cells[sea_i][1]]), "sea_lat": float(lat[cells[sea_i][0]]),
                "tid_land": tid_land, "tid_water": tid_water, "tid_ocean": tid_water,
                "reason": "" if tid_land is not None and tid_water is not None else "tid_missing_at_front",
            }
    for run_index, run in enumerate(runs):
        for i in run["sample_indexes"]:
            intervals[i]["dry_run_index"] = run_index
            intervals[i]["is_mainland_connected"] = cells[i] in mainland_cells if mainland_cells is not None else run["from_start"]
    for i, interval in enumerate(intervals):
        interval.setdefault("dry_run_index", None)
        interval.setdefault("is_mainland_connected", False)
        interval["is_outer_front_land_side"] = bool(outer_front and i == outer_front["land_interval_index"])
        interval["is_outer_front_ocean_side"] = bool(outer_front and i == outer_front["sea_interval_index"])
    return {"section_id": section["id"], "usable": True, "reason": "",
            "crossings": crossings, "intervals": intervals,
            "dry_run_count": len(crossings), "start_attached_dry_m": continuous_start,
            "continuous_dry_from_start_m": continuous_start,
            "outer_front_observed": outer_front is not None,
            "outer_front": outer_front,
            "outer_front_reason": "" if outer_front else "no_seeded_ocean_facing_continental_front"}


class _UnionSweep:
    """Incremental weighted components with edge, anchor and marine-seed flags."""
    def __init__(self, z, valid, row_weights, neighbors, wet=False, anchors=(), seeds=(),
                 baseline_mask=None):
        h, w = z.shape
        self.shape = (h, w)
        self.width = w + 2
        n = (h + 2) * self.width
        self.parent = np.full(n, -1, dtype=np.int32)
        self.area = np.zeros(n, dtype=np.float64)
        self.baseline_area = np.zeros(n, dtype=np.float64)
        self.edge = np.zeros(n, dtype=bool)
        self.anchored = np.zeros(n, dtype=bool)
        self.seeded = np.zeros(n, dtype=bool)
        self.components = self.anchored_components = 0
        self.anchored_area = self.seeded_area = self.edge_area = self.total_area = 0.
        self.baseline_total_area = self.anchored_baseline_area = 0.
        self.row_weights = np.asarray(row_weights, float)
        self.wet = wet
        self.offsets = [1, -1, self.width, -self.width]
        if neighbors == 8:
            self.offsets += [self.width + 1, self.width - 1, -self.width + 1, -self.width - 1]
        padded_z = np.full((h + 2, w + 2), np.nan, dtype=float)
        padded_z[1:-1, 1:-1] = z
        padded_valid = np.zeros((h + 2, w + 2), dtype=bool)
        padded_valid[1:-1, 1:-1] = valid
        ids = np.flatnonzero(padded_valid.ravel())
        values = padded_z.ravel()
        order = np.argsort(values[ids], kind="stable")
        if not wet:
            order = order[::-1]
        self.indices = ids[order]
        self.values = values
        self.position = 0
        self.anchors = {(int(r), int(c)) for r, c in anchors}
        self.seeds = {(int(r), int(c)) for r, c in seeds}
        self.baseline_mask = np.zeros((h, w), dtype=bool) if baseline_mask is None else np.asarray(baseline_mask, bool)
        if self.baseline_mask.shape != (h, w):
            raise ValueError("baseline mask shape must match the elevation raster")

    def find(self, cell_id):
        parent = self.parent
        root = cell_id
        while parent[root] != root:
            root = int(parent[root])
        while parent[cell_id] != cell_id:
            nxt = int(parent[cell_id])
            parent[cell_id] = root
            cell_id = nxt
        return root

    def _activate(self, k):
        row_pad, col_pad = divmod(int(k), self.width)
        row, col = row_pad - 1, col_pad - 1
        parent, area, edge = self.parent, self.area, self.edge
        parent[k] = k
        area[k] = self.row_weights[row]
        is_baseline = self.baseline_mask[row, col]
        self.baseline_area[k] = area[k] if is_baseline else 0.
        edge[k] = row in (0, self.shape[0] - 1) or col in (0, self.shape[1] - 1)
        is_anchor = (row, col) in self.anchors
        is_seed = (row, col) in self.seeds
        self.anchored[k], self.seeded[k] = is_anchor, is_seed
        self.components += 1
        self.anchored_components += int(is_anchor)
        self.anchored_area += area[k] if is_anchor else 0.
        self.seeded_area += area[k] if is_seed else 0.
        self.baseline_total_area += area[k] if is_baseline else 0.
        self.anchored_baseline_area += area[k] if is_anchor and is_baseline else 0.
        self.edge_area += area[k] if edge[k] else 0.
        self.total_area += area[k]
        for delta in self.offsets:
            neighbor = k + delta
            if parent[neighbor] < 0:
                continue
            a, b = self.find(k), self.find(neighbor)
            if a == b:
                continue
            if area[a] < area[b]:
                a, b = b, a
            self.anchored_components -= int(self.anchored[a] and self.anchored[b])
            if self.anchored[a] and not self.anchored[b]:
                self.anchored_area += area[b]
            elif self.anchored[b] and not self.anchored[a]:
                self.anchored_area += area[a]
            if self.anchored[a] and not self.anchored[b]:
                self.anchored_baseline_area += self.baseline_area[b]
            elif self.anchored[b] and not self.anchored[a]:
                self.anchored_baseline_area += self.baseline_area[a]
            if self.seeded[a] and not self.seeded[b]:
                self.seeded_area += area[b]
            elif self.seeded[b] and not self.seeded[a]:
                self.seeded_area += area[a]
            if self.edge[a] and not self.edge[b]:
                self.edge_area += area[b]
            elif self.edge[b] and not self.edge[a]:
                self.edge_area += area[a]
            self.edge[a] |= self.edge[b]
            self.anchored[a] |= self.anchored[b]
            self.seeded[a] |= self.seeded[b]
            area[a] += area[b]
            self.baseline_area[a] += self.baseline_area[b]
            parent[b] = a
            self.components -= 1

    def _roots(self):
        return np.flatnonzero((self.parent == np.arange(len(self.parent))) & (self.parent >= 0))

    def advance(self, level):
        while self.position < len(self.indices):
            k = int(self.indices[self.position])
            value = self.values[k]
            active = value <= level if self.wet else value > level
            if not active:
                break
            self.position += 1
            self._activate(k)

    def _cell_id(self, row, col):
        return (int(row) + 1) * self.width + int(col) + 1

    def roots_for(self, points):
        result = []
        for row, col in points:
            k = self._cell_id(row, col)
            result.append(self.find(k) if self.parent[k] >= 0 else None)
        return result

    def marine_query(self, query_cells):
        marine = set()
        for cell in query_cells:
            k = self._cell_id(*cell)
            if self.parent[k] >= 0 and self.seeded[self.find(k)]:
                marine.add(tuple(map(int, cell)))
        return marine

    def membership_mask(self, attribute):
        flags = getattr(self, attribute)
        active = np.flatnonzero(self.parent >= 0)
        roots = active.copy()
        while True:
            next_roots = self.parent[roots]
            if np.array_equal(next_roots, roots):
                break
            roots = next_roots
        padded = np.zeros_like(self.parent, dtype=bool)
        padded[active] = flags[roots]
        h, w = self.shape
        return padded.reshape(h + 2, w + 2)[1:-1, 1:-1]

    def anchored_query(self, query_cells):
        mainland = set()
        for cell in query_cells:
            k = self._cell_id(*cell)
            if self.parent[k] >= 0 and self.anchored[self.find(k)]:
                mainland.add(tuple(map(int, cell)))
        return mainland

    def edge_component_count(self):
        roots = self._roots()
        return int(np.count_nonzero(self.edge[roots]))

    def anchored_component_count(self):
        roots = self._roots()
        return int(np.count_nonzero(self.anchored[roots]))

    def seeded_component_count(self):
        roots = self._roots()
        return int(np.count_nonzero(self.seeded[roots]))

    def unseeded_edge_component_count(self):
        roots = self._roots()
        return int(np.count_nonzero(self.edge[roots] & ~self.seeded[roots]))

    def unseeded_edge_area(self):
        roots = self._roots()
        return float(self.area[roots[self.edge[roots] & ~self.seeded[roots]]].sum())

    def seeded_edge_area(self):
        roots = self._roots()
        return float(self.area[roots[self.edge[roots] & self.seeded[roots]]].sum())

    def point_area(self, points):
        roots = set(root for root in self.roots_for(points) if root is not None)
        return sum(float(self.area[root]) for root in roots)


def _tid_stats(active, tid, tid_valid, weights):
    values = np.asarray(tid)
    mask = np.asarray(tid_valid, bool) & active
    present, counts = np.unique(values[mask], return_counts=True)
    by_id = {}
    for category in present:
        rows = np.nonzero(mask & (values == category))[0]
        by_id[int(category)] = float(np.sum(weights[rows]))
    missing_rows = np.nonzero(active & ~np.asarray(tid_valid, bool))
    return by_id, float(np.sum(weights[missing_rows[0]]))


def _weighted_area(mask, row_weights):
    mask = np.asarray(mask, dtype=bool)
    return float(np.sum(row_weights[np.nonzero(mask)[0]]))


def _pack_mask(mask):
    return np.packbits(np.asarray(mask, dtype=bool), axis=1, bitorder="big")


def _stack_packed(masks):
    return np.stack(masks, axis=0).astype(np.uint8, copy=False)


def _same_component(sweep, points, label):
    roots = sweep.roots_for(points)
    if any(root is None for root in roots) or len(set(roots)) != 1:
        raise ValueError(f"{label} are not a single connected component")
    return roots


def _baseline_sea(z, valid, row_weights, seeds, neighbors):
    sweep = _UnionSweep(z, valid, row_weights, neighbors, wet=True, seeds=seeds)
    sweep.advance(0)
    roots = sweep.roots_for(seeds)
    if any(root is None for root in roots) or len(set(roots)) != 1:
        raise ValueError(f"Deep marine seeds are not one connected 0 m component under {neighbors}-neighbor rule")
    return sweep.membership_mask("seeded")


def _area_metrics(dry_mask_now, row_weights, baseline_sea, interior_wet, initially_wet,
                  connected_land, dry_area, dry_baseline_area):
    exposed_marine = baseline_sea & dry_mask_now
    attached_marine = exposed_marine & connected_land
    interior_gain = interior_wet & dry_mask_now
    p_area = _weighted_area(exposed_marine, row_weights)
    a_area = _weighted_area(attached_marine, row_weights)
    i_area = _weighted_area(interior_gain, row_weights)
    total_gain_area = _weighted_area(initially_wet & dry_mask_now, row_weights)
    if a_area > p_area + 1e-8:
        raise ArithmeticError("mainland-attached marine area exceeds exposed marine area")
    return {
        "total_dry_gain_km2": total_gain_area,
        "dry_area_delta_km2": dry_area - dry_baseline_area,
        "marine_exposed_P_km2": p_area,
        "mainland_attached_A_km2": a_area,
        "attached_fraction_of_P": None if p_area == 0 else a_area / p_area,
        "insular_exposed_marine_km2": p_area - a_area,
        "interior_wet_gain_km2": i_area,
        "exposed_marine_mask": exposed_marine,
        "mainland_attached_marine_mask": attached_marine,
        "interior_gain_mask": interior_gain,
    }


def analyze_grid(z, valid, lat, anchors, ocean_seeds, tid, tid_valid,
                 levels=DEFAULT_LEVELS, sensitivity_levels=SENSITIVITY_LEVELS,
                 query_cells=()):
    z = np.asarray(z, dtype=float)
    valid = np.asarray(valid, dtype=bool) & np.isfinite(z)
    lat, tid, tid_valid = np.asarray(lat, dtype=float), np.asarray(tid), np.asarray(tid_valid, dtype=bool)
    if z.ndim != 2 or any(a.shape != z.shape for a in (valid, tid, tid_valid)):
        raise ValueError("elevation, masks and TID arrays must have matching 2D shapes")
    if lat.shape != (z.shape[0],):
        raise ValueError("latitude vector length must match raster rows")
    levels, sensitivity_levels = tuple(map(int, levels)), tuple(map(int, sensitivity_levels))
    if not levels or levels[0] != 0 or tuple(sorted(set(levels), reverse=True)) != levels:
        raise ValueError("levels must be unique integers ordered from 0 m downward")
    if (not sensitivity_levels or sensitivity_levels[0] != 0
            or tuple(sorted(set(sensitivity_levels), reverse=True)) != sensitivity_levels
            or any(level not in levels for level in sensitivity_levels)):
        raise ValueError("sensitivity levels must be unique, descending, and included in levels")
    anchors = [tuple(map(int, p)) for p in anchors]
    ocean_seeds = [tuple(map(int, p)) for p in ocean_seeds]
    if not anchors or not ocean_seeds:
        raise ValueError("at least one mainland anchor and one deep marine seed are required")
    if any(not (0 <= r < z.shape[0] and 0 <= c < z.shape[1]) or not valid[r, c] or z[r, c] <= 0
           for r, c in anchors):
        raise ValueError("mainland anchors must be valid and strictly dry at 0 m")
    if any(not (0 <= r < z.shape[0] and 0 <= c < z.shape[1]) or not valid[r, c] or z[r, c] > levels[-1]
           for r, c in ocean_seeds):
        raise ValueError("deep marine seeds must remain wet at every requested level")

    weights = row_areas_km2(lat)
    valid_area = _weighted_area(valid, weights)
    if valid_area <= 0:
        raise ValueError("analysis crop has no valid elevation area")
    valid_count, tid_good = int(valid.sum()), tid_valid & valid
    query_cells = {tuple(map(int, p)) for p in query_cells}
    s0 = {4: _baseline_sea(z, valid, weights, ocean_seeds, 4),
          8: _baseline_sea(z, valid, weights, ocean_seeds, 8)}
    wet0 = valid & (z <= 0)
    i0 = {n: wet0 & ~s0[n] for n in (4, 8)}
    baseline_dry = _weighted_area(valid & (z > 0), weights)

    levels_by_value, components_by_value = {}, {}
    metrics_by_neighbors = {4: {}, 8: {}}
    mainland_by_level, marine_by_level = {}, {}
    dry_pack, connected_pack, p_pack, a_pack, interior_pack = [], [], [], [], []
    dry_sweep = _UnionSweep(z, valid, weights, 4, anchors=anchors, baseline_mask=s0[4])
    for level in levels:
        dry_sweep.advance(level)
        roots = _same_component(dry_sweep, anchors, f"Mainland anchors at {level} m, 4-neighbor")
        anchor_union = sum(float(dry_sweep.area[root]) for root in set(roots))
        dry_now = valid & (z > level)
        connected = dry_sweep.membership_mask("anchored")
        metrics = _area_metrics(dry_now, weights, s0[4], i0[4], wet0, connected,
                                dry_sweep.total_area, baseline_dry)
        if abs(metrics["mainland_attached_A_km2"] - dry_sweep.anchored_baseline_area) > 1e-6:
            raise ArithmeticError(f"A(L) disagrees with anchored S0 at {level} m")
        if abs(metrics["total_dry_gain_km2"] - metrics["marine_exposed_P_km2"]
               - metrics["interior_wet_gain_km2"]) > 1e-6:
            raise ArithmeticError(f"P and I0 do not partition total dry gain at {level} m")
        if abs(metrics["total_dry_gain_km2"] - metrics["dry_area_delta_km2"]) > 1e-6:
            raise ArithmeticError(f"initially-wet gain disagrees with dry-area delta at {level} m")
        metrics_by_neighbors[4][level] = metrics
        mainland_by_level[level] = dry_sweep.anchored_query(query_cells)
        dry_pack.append(_pack_mask(dry_now))
        connected_pack.append(_pack_mask(connected))
        p_pack.append(_pack_mask(metrics["exposed_marine_mask"]))
        a_pack.append(_pack_mask(metrics["mainland_attached_marine_mask"]))
        interior_pack.append(_pack_mask(metrics["interior_gain_mask"]))
        by_tid, tid_missing = _tid_stats(dry_now, tid, tid_good, weights)
        row = {
            "level_m": level, "valid_cells": valid_count, "valid_domain_km2": valid_area,
            "dry_km2": dry_sweep.total_area, "wet_km2": valid_area - dry_sweep.total_area,
            "dry_fraction": dry_sweep.total_area / valid_area,
            "wet_fraction": (valid_area - dry_sweep.total_area) / valid_area,
            "baseline_dry_km2": baseline_dry,
            "newly_exposed_km2": metrics["total_dry_gain_km2"],
            "newly_exposed_fraction_of_domain": metrics["total_dry_gain_km2"] / valid_area,
            "anchor_union_km2": anchor_union, "components_4n": dry_sweep.components,
            "edge_dry_components_4n": dry_sweep.edge_component_count(),
            "edge_dry_censored_km2": dry_sweep.edge_area,
            "edge_dry_fraction_of_dry": dry_sweep.edge_area / dry_sweep.total_area,
            "anchor_components_4n": dry_sweep.anchored_component_count(),
            "tid_area_sum_km2": sum(by_tid.values()), "tid_missing_area_km2": tid_missing,
            **{key: value for key, value in metrics.items() if not key.endswith("_mask")},
        }
        for i, root in enumerate(roots):
            row[f"anchor_{i}_km2"] = float(dry_sweep.area[root])
        for category, area in by_tid.items():
            row[f"tid_{category}_dry_km2"] = area
        levels_by_value[level] = row
        components_by_value[level] = {
            "level_m": level, "dry_components_4n": dry_sweep.components,
            "edge_dry_components_4n": dry_sweep.edge_component_count(),
            "edge_dry_censored_km2": dry_sweep.edge_area,
            "anchor_dry_components_4n": dry_sweep.anchored_component_count(),
            "anchor_union_km2": anchor_union,
            "anchor_pairs_connected_4n": ";".join(f"{i}-{j}" for i in range(len(roots))
                                                   for j in range(i + 1, len(roots))
                                                   if roots[i] == roots[j]),
        }

    seeded_pack = {}
    wet_sweep = _UnionSweep(z, valid, weights, 4, wet=True, seeds=ocean_seeds)
    for level in reversed(levels):
        wet_sweep.advance(level)
        _same_component(wet_sweep, ocean_seeds, f"Deep marine seeds at {level} m, 4-neighbor")
        sea_mask = wet_sweep.membership_mask("seeded")
        seeded_pack[level] = _pack_mask(sea_mask)
        if level == 0 and not np.array_equal(sea_mask, s0[4]):
            raise ArithmeticError("S0 differs from the 4-neighbor marine sweep")
        marine_by_level[level] = wet_sweep.marine_query(query_cells)
        row, c = levels_by_value[level], components_by_value[level]
        wet_area = wet_sweep.total_area
        error = row["dry_km2"] + wet_area - valid_area
        row.update({
            "wet_km2": wet_area, "wet_fraction": wet_area / valid_area,
            "marine_km2": wet_sweep.seeded_area,
            "unseeded_wet_km2": wet_area - wet_sweep.seeded_area,
            "marine_fraction_of_domain": wet_sweep.seeded_area / valid_area,
            "edge_wet_components": wet_sweep.edge_component_count(),
            "edge_wet_censored_km2": wet_sweep.edge_area,
            "edge_wet_fraction_of_wet": wet_sweep.edge_area / wet_area if wet_area else 0.,
            "edge_marine_km2": wet_sweep.seeded_edge_area(),
            "edge_unseeded_wet_km2": wet_sweep.unseeded_edge_area(),
            "marine_wet_components": wet_sweep.seeded_component_count(),
            "edge_wet_components_unseeded": wet_sweep.unseeded_edge_component_count(),
            "wet_area_budget_error_km2": error, "dry_area_budget_error_km2": error,
        })
        c.update({
            "wet_components_4n": wet_sweep.components,
            "edge_wet_components_4n": wet_sweep.edge_component_count(),
            "edge_wet_censored_km2": wet_sweep.edge_area,
            "edge_marine_km2": wet_sweep.seeded_edge_area(),
            "edge_unseeded_wet_km2": wet_sweep.unseeded_edge_area(),
            "marine_wet_components_4n": wet_sweep.seeded_component_count(),
            "edge_unseeded_wet_components_4n": wet_sweep.unseeded_edge_component_count(),
            "marine_km2": wet_sweep.seeded_area,
            "unseeded_wet_km2": wet_area - wet_sweep.seeded_area,
        })

    # Sensitivity has independent 4-neighbor and 8-neighbor S0/I0 masks.
    dry8 = _UnionSweep(z, valid, weights, 8, anchors=anchors, baseline_mask=s0[8])
    wet8 = _UnionSweep(z, valid, weights, 8, wet=True, seeds=ocean_seeds)
    metrics_by_neighbors[8] = {}
    components8, wet_components8 = {}, {}
    mainland8_by_level, marine8_by_level = {}, {}
    exposed8_pack, attached8_pack, interior8_pack, seeded8_pack = {}, {}, {}, {}
    for level in sensitivity_levels:
        dry8.advance(level)
        roots = _same_component(dry8, anchors, f"Mainland anchors at {level} m, 8-neighbor")
        connected = dry8.membership_mask("anchored")
        metrics8 = _area_metrics(valid & (z > level), weights, s0[8], i0[8], wet0, connected,
                                 dry8.total_area, baseline_dry)
        if abs(metrics8["mainland_attached_A_km2"] - dry8.anchored_baseline_area) > 1e-6:
            raise ArithmeticError(f"8-neighbor A(L) disagrees with S0 at {level} m")
        if abs(metrics8["total_dry_gain_km2"] - metrics8["marine_exposed_P_km2"]
               - metrics8["interior_wet_gain_km2"]) > 1e-6:
            raise ArithmeticError(f"8-neighbor P and I0 do not partition total gain at {level} m")
        if abs(metrics8["total_dry_gain_km2"] - metrics8["dry_area_delta_km2"]) > 1e-6:
            raise ArithmeticError(f"8-neighbor initially-wet gain disagrees with dry delta at {level} m")
        metrics_by_neighbors[8][level] = metrics8
        mainland8_by_level[level] = dry8.anchored_query(query_cells)
        exposed8_pack[level] = _pack_mask(metrics8["exposed_marine_mask"])
        attached8_pack[level] = _pack_mask(metrics8["mainland_attached_marine_mask"])
        interior8_pack[level] = _pack_mask(metrics8["interior_gain_mask"])
        components8[level] = {
            "dry_components": dry8.components, "edge_dry_components": dry8.edge_component_count(),
            "edge_dry_censored_km2": dry8.edge_area,
            "anchor_components": dry8.anchored_component_count(),
            "anchor_union_km2": sum(float(dry8.area[root]) for root in set(roots)),
            "anchor_pairs_connected": ";".join(f"{i}-{j}" for i in range(len(roots))
                                                 for j in range(i + 1, len(roots))
                                                 if roots[i] == roots[j]),
        }
    for level in reversed(sensitivity_levels):
        wet8.advance(level)
        _same_component(wet8, ocean_seeds, f"Deep marine seeds at {level} m, 8-neighbor")
        marine8_by_level[level] = wet8.marine_query(query_cells)
        seeded_mask = wet8.membership_mask("seeded")
        seeded8_pack[level] = _pack_mask(seeded_mask)
        wet_components8[level] = {
            "wet_components": wet8.components, "edge_wet_components": wet8.edge_component_count(),
            "edge_wet_censored_km2": wet8.edge_area, "edge_marine_km2": wet8.seeded_edge_area(),
            "edge_unseeded_wet_km2": wet8.unseeded_edge_area(),
            "marine_components": wet8.seeded_component_count(), "marine_km2": wet8.seeded_area,
            "unseeded_wet_km2": wet8.total_area - wet8.seeded_area,
            "edge_unseeded_wet_components": wet8.unseeded_edge_component_count(),
        }

    sensitivity = []
    for level in sensitivity_levels:
        for neighbors in (4, 8):
            if neighbors == 4:
                dry_stats, wet_stats = components_by_value[level], components_by_value[level]
                dry_values = {
                    "dry_components": dry_stats["dry_components_4n"],
                    "edge_dry_components": dry_stats["edge_dry_components_4n"],
                    "edge_dry_censored_km2": dry_stats["edge_dry_censored_km2"],
                    "anchor_components": dry_stats["anchor_dry_components_4n"],
                    "anchor_union_km2": dry_stats["anchor_union_km2"],
                    "anchor_pairs_connected": dry_stats["anchor_pairs_connected_4n"],
                }
                wet_values = {"wet_components": wet_stats["wet_components_4n"],
                              "edge_wet_components": wet_stats["edge_wet_components_4n"],
                              "edge_wet_censored_km2": wet_stats["edge_wet_censored_km2"],
                              "edge_marine_km2": wet_stats["edge_marine_km2"],
                              "edge_unseeded_wet_km2": wet_stats["edge_unseeded_wet_km2"],
                              "marine_components": wet_stats["marine_wet_components_4n"],
                              "marine_km2": wet_stats["marine_km2"],
                              "unseeded_wet_km2": wet_stats["unseeded_wet_km2"],
                              "edge_unseeded_wet_components": wet_stats["edge_unseeded_wet_components_4n"]}
            else:
                dry_values, wet_values = components8[level], wet_components8[level]
            metrics = metrics_by_neighbors[neighbors][level]
            sensitivity.append({
                "level_m": level, "neighbors": neighbors, "valid_domain_km2": valid_area,
                "dry_km2": metrics["dry_area_delta_km2"] + baseline_dry,
                "total_dry_gain_km2": metrics["total_dry_gain_km2"],
                "dry_area_delta_km2": metrics["dry_area_delta_km2"],
                "marine_exposed_P_km2": metrics["marine_exposed_P_km2"],
                "mainland_attached_A_km2": metrics["mainland_attached_A_km2"],
                "attached_fraction_of_P": metrics["attached_fraction_of_P"],
                "insular_exposed_marine_km2": metrics["insular_exposed_marine_km2"],
                "interior_wet_gain_km2": metrics["interior_wet_gain_km2"],
                **dry_values, **wet_values,
            })

    g3_masks = {
        "baseline_sea_4n": s0[4].astype(np.uint8), "interior_water_4n": i0[4].astype(np.uint8),
        "baseline_sea_8n": s0[8].astype(np.uint8), "interior_water_8n": i0[8].astype(np.uint8),
        "levels_m": np.asarray(levels, dtype=np.int16),
        "key_levels_m": np.asarray(sensitivity_levels, dtype=np.int16),
        "dry_masks_4n_packed": _stack_packed(dry_pack),
        "mainland_connected_masks_4n_packed": _stack_packed(connected_pack),
        "seeded_marine_masks_4n_packed": _stack_packed([seeded_pack[level] for level in levels]),
        "exposed_marine_masks_4n_packed": _stack_packed(p_pack),
        "mainland_attached_marine_masks_4n_packed": _stack_packed(a_pack),
        "interior_gain_masks_4n_packed": _stack_packed(interior_pack),
        "seeded_marine_masks_8n_key_packed": _stack_packed([seeded8_pack[level] for level in sensitivity_levels]),
        "exposed_marine_masks_8n_key_packed": _stack_packed([exposed8_pack[level] for level in sensitivity_levels]),
        "mainland_attached_marine_masks_8n_key_packed": _stack_packed([attached8_pack[level] for level in sensitivity_levels]),
        "interior_gain_masks_8n_key_packed": _stack_packed([interior8_pack[level] for level in sensitivity_levels]),
        "mask_metadata_json": np.asarray(json.dumps({
            "encoding": "numpy.packbits along longitude axis; bitorder=big",
            "original_shape": list(z.shape), "packed_axis": 1,
            "unpack": "np.unpackbits(mask, axis=-1, count=original_shape[1], bitorder='big').astype(bool)",
        }, sort_keys=True)),
    }
    return {
        "levels": [levels_by_value[level] for level in levels],
        "components": [components_by_value[level] for level in levels],
        "sensitivity": sensitivity, "marine_by_level": marine_by_level,
        "mainland_by_level": mainland_by_level, "marine8_by_level": marine8_by_level,
        "mainland8_by_level": mainland8_by_level, "query_cells": query_cells,
        "masks": {"baseline_sea_4n": s0[4], "interior_water_4n": i0[4],
                  "baseline_sea_8n": s0[8], "interior_water_8n": i0[8],
                  "mainland_connected_4n": mainland_by_level},
        "g3_masks": g3_masks, "metrics_by_neighbors": metrics_by_neighbors,
        "row_areas_km2": weights, "valid_domain_km2": valid_area,
    }


def run_fixed_sections(z, valid, lon, lat, tid, tid_valid, selection, analysis):
    return run_fixed_sections_for_rule(z, valid, lon, lat, tid, tid_valid, selection, analysis,
                                      neighbors=4, levels=[row["level_m"] for row in analysis["levels"]])


def run_fixed_sections_for_rule(z, valid, lon, lat, tid, tid_valid, selection, analysis,
                                neighbors=4, levels=None):
    marine_map = analysis["marine_by_level"] if neighbors == 4 else analysis["marine8_by_level"]
    mainland_map = analysis["mainland_by_level"] if neighbors == 4 else analysis["mainland8_by_level"]
    transect_rows, profile_rows = [], []
    query_union = set()
    for section in selection["sections"]:
        # Every cell traversed by the segment is queried at each level for seed connectivity.
        samples = _finite_section_samples(section, lon, lat)
        cells = {(s["row"], s["col"]) for s in samples}
        query_union.update(cells)
    # `analyze_grid` must have included these cells; re-run the seed-only sweeps if callers omit them.
    if not query_union.issubset(analysis["query_cells"]):
        raise ValueError("section membership queries are missing fixed-profile cells")
    levels = list(levels) if levels is not None else sorted(marine_map, reverse=True)
    for level in levels:
        marine_cells = marine_map[level]
        for section in selection["sections"]:
            profile = profile_section(section, z, valid, lon, lat, level,
                                      tid=tid, tid_valid=tid_valid,
                                      marine_cells=marine_cells,
                                      mainland_cells=mainland_map[level])
            endpoint_start, endpoint_end = section["start"], section["end"]
            front = profile.get("outer_front")
            transect_rows.append({
                "section_id": section["id"], "parent": section["parent"],
                "offset_m": section["offset_m"], "neighbors": neighbors, "level_m": level,
                "usable": profile["usable"], "reason": profile.get("reason", ""),
                "front_reason": profile.get("outer_front_reason", ""),
                "front_distance_from_start_m": None if front is None else front["distance_from_start_m"],
                "front_run_length_m": None if front is None else front["run_length_m"],
                "continuous_dry_from_start_m": profile.get("continuous_dry_from_start_m"),
                "front_displacement_vs_0m_m": None,
                "front_tid_land": None if front is None else front["tid_land"],
                "front_tid_ocean": None if front is None else front["tid_ocean"],
                "front_land_row": None if front is None else front["land_row"],
                "front_land_col": None if front is None else front["land_col"],
                "front_ocean_row": None if front is None else front["sea_row"],
                "front_ocean_col": None if front is None else front["sea_col"],
                "start_row": endpoint_start["row"], "start_col": endpoint_start["col"],
                "start_lon": endpoint_start["lon"], "start_lat": endpoint_start["lat"],
                "start_elevation_m": endpoint_start["elevation_m"],
                "end_row": endpoint_end["row"], "end_col": endpoint_end["col"],
                "end_lon": endpoint_end["lon"], "end_lat": endpoint_end["lat"],
                "end_elevation_m": endpoint_end["elevation_m"],
                "dry_crossing_count": profile.get("dry_run_count", 0),
            })
            for interval in profile["intervals"]:
                profile_rows.append({"level_m": level, "neighbors": neighbors,
                                     "parent": section["parent"], "offset_m": section["offset_m"],
                                     **interval})
    by_section = {(row["section_id"], row["level_m"]): row for row in transect_rows}
    for section in selection["sections"]:
        baseline = by_section[(section["id"], 0)]["front_distance_from_start_m"]
        for level in levels:
            row = by_section[(section["id"], level)]
            distance = row["front_distance_from_start_m"]
            row["front_displacement_vs_0m_m"] = (
                None if distance is None or baseline is None else distance - baseline)
            if distance is None and not row["front_reason"]:
                row["front_reason"] = "no_seeded_ocean_facing_continental_front"
    return transect_rows, profile_rows


def build_sensitivity_rows(area_rows, transects4, transects8):
    by_section_level = {
        (row["neighbors"], row["section_id"], row["level_m"]): row
        for row in [*transects4, *transects8]
    }
    area_by_rule = {(row["neighbors"], row["level_m"]): row for row in area_rows}
    results = []
    for level in SENSITIVITY_LEVELS:
        for neighbors in (4, 8):
            regional = area_by_rule[(neighbors, level)]
            profiles = transects4 if neighbors == 4 else transects8
            same_rule_center = {}
            other_rule_fronts = {}
            for row in profiles:
                if row["level_m"] != level:
                    continue
                if row["section_id"].endswith("_center"):
                    same_rule_center[row["parent"]] = row["front_distance_from_start_m"]
                if neighbors == 8:
                    other_rule = by_section_level.get((4, row["section_id"], level))
                    other_rule_fronts[row["section_id"]] = None if other_rule is None else other_rule["front_distance_from_start_m"]
            for row in profiles:
                if row["level_m"] != level:
                    continue
                distance = row["front_distance_from_start_m"]
                center_distance = same_rule_center.get(row["parent"])
                if neighbors == 4:
                    shift4 = 0. if distance is not None else None
                else:
                    other = other_rule_fronts.get(row["section_id"])
                    shift4 = None if distance is None or other is None else distance - other
                center_shift = (None if distance is None or center_distance is None
                                else distance - center_distance)
                results.append({
                    **{key: regional[key] for key in (
                        "level_m", "neighbors", "total_dry_gain_km2", "marine_exposed_P_km2",
                        "mainland_attached_A_km2", "attached_fraction_of_P",
                        "insular_exposed_marine_km2", "interior_wet_gain_km2",
                        "dry_km2", "dry_area_delta_km2", "valid_domain_km2",
                        "marine_km2", "unseeded_wet_km2",
                        "dry_components", "wet_components", "edge_dry_censored_km2",
                        "edge_wet_censored_km2")},
                    "section_id": row["section_id"], "parent": row["parent"],
                    "offset_m": row["offset_m"], "usable": row["usable"],
                    "front_reason": row["front_reason"],
                    "front_distance_from_start_m": distance,
                    "front_displacement_vs_0m_m": row["front_displacement_vs_0m_m"],
                    "front_shift_vs_4n_m": shift4,
                    "front_shift_vs_center_profile_m": center_shift,
                })
    return results


def _write_csv(path, rows, required_columns=()):
    rows = list(rows)
    if not rows:
        raise ValueError(f"refusing to write an empty CSV: {path}")
    columns = csv_columns(Path(path).name, rows, required_columns)
    with Path(path).open("x", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="raise")
        writer.writeheader()
        writer.writerows(rows)


def csv_columns(name, rows, required_columns=()):
    rows = list(rows)
    required = tuple(required_columns) or OUTPUT_REQUIRED_COLUMNS.get(name, ())
    return list(dict.fromkeys([*required, *(key for row in rows for key in row)]))


def write_g2_run(run_dir, arrays, layers, fingerprints, selection):
    """Write corrected G2 budgets, all fixed-section intervals, and reusable masks."""
    run_dir = Path(run_dir)
    if selection.get("status") != "frozen_before_level_comparison":
        raise ValueError("section selection was not frozen before level comparisons")
    if selection.get("source_fingerprints") != fingerprints:
        raise ValueError("selection source fingerprints differ from analysis input")
    if len(selection.get("sections", [])) != 9:
        raise ValueError("G2 requires exactly three primary transects and six offsets")
    valid = ~arrays["elevation_mask"]
    z = np.where(valid, arrays["elevation"], np.nan)
    query_cells = {(sample["row"], sample["col"])
                   for section in selection["sections"]
                   for sample in _finite_section_samples(section, arrays["lon"], arrays["lat"])}
    from prepare_g1 import DEEP_SEEDS, LAND_CONTROLS
    anchor_points = [(int(np.abs(arrays["lat"] - point[1]).argmin()),
                      int(np.abs(arrays["lon"] - point[0]).argmin()))
                     for point in LAND_CONTROLS.values()]
    seed_points = [(int(np.abs(arrays["lat"] - point[1]).argmin()),
                    int(np.abs(arrays["lon"] - point[0]).argmin()))
                   for point in DEEP_SEEDS.values()]
    result = analyze_grid(z, valid, arrays["lat"], anchor_points, seed_points,
                          arrays["tid"], ~arrays["tid_mask"], query_cells=query_cells)
    if [row["level_m"] for row in result["levels"]] != list(DEFAULT_LEVELS):
        raise ArithmeticError("G2 must evaluate the complete integer 0 through -120 m range")
    if sorted({row["level_m"] for row in result["sensitivity"]}) != list(SENSITIVITY_LEVELS)[::-1]:
        raise ArithmeticError("G2 sensitivity table must use exactly 0, -60, -90 and -120 m")

    transects4, profiles4 = run_fixed_sections_for_rule(
        z, valid, arrays["lon"], arrays["lat"], arrays["tid"], ~arrays["tid_mask"],
        selection, result, neighbors=4, levels=DEFAULT_LEVELS)
    transects8, profiles8 = run_fixed_sections_for_rule(
        z, valid, arrays["lon"], arrays["lat"], arrays["tid"], ~arrays["tid_mask"],
        selection, result, neighbors=8, levels=SENSITIVITY_LEVELS)
    sensitivity = build_sensitivity_rows(result["sensitivity"], transects4, transects8)
    profile_rows = [*profiles4, *profiles8]
    outputs = {
        "levels.csv": result["levels"],
        "components.csv": result["components"],
        "transects.csv": transects4,
        "profiles.csv": profile_rows,
        "sensitivity.csv": sensitivity,
    }
    for name, rows in outputs.items():
        _write_csv(run_dir / name, rows, OUTPUT_REQUIRED_COLUMNS.get(name, ()))

    npz_path = run_dir / "grid.npz"
    if npz_path.exists():
        raise FileExistsError(npz_path)
    reusable = {f"g3_{name}": value for name, value in result["g3_masks"].items()
                if name != "levels_m"}
    np.savez_compressed(
        npz_path,
        elevation_m=arrays["elevation"], elevation_mask=arrays["elevation_mask"],
        tid=arrays["tid"], tid_mask=arrays["tid_mask"], longitude=arrays["lon"],
        latitude=arrays["lat"], levels_m=np.array(DEFAULT_LEVELS, dtype=np.int16),
        key_levels_m=np.array(SENSITIVITY_LEVELS, dtype=np.int16),
        row_areas_km2=result["row_areas_km2"],
        source_fingerprints_json=np.array(json.dumps(fingerprints, sort_keys=True)),
        **reusable,
    )
    with np.load(npz_path, allow_pickle=False) as archive:
        for key, expected in (("elevation_m", arrays["elevation"]),
                              ("elevation_mask", arrays["elevation_mask"]),
                              ("tid", arrays["tid"]), ("tid_mask", arrays["tid_mask"]),
                              ("longitude", arrays["lon"]), ("latitude", arrays["lat"])):
            if not np.array_equal(archive[key], expected):
                raise ArithmeticError(f"NPZ {key} readback mismatch")
        if not np.array_equal(archive["levels_m"], np.array(DEFAULT_LEVELS, dtype=np.int16)):
            raise ArithmeticError("NPZ level vector readback mismatch")
        if not np.array_equal(archive["key_levels_m"], np.array(SENSITIVITY_LEVELS, dtype=np.int16)):
            raise ArithmeticError("NPZ key-level vector readback mismatch")
        if not np.allclose(archive["row_areas_km2"], result["row_areas_km2"], rtol=0, atol=0):
            raise ArithmeticError("NPZ spherical row-area readback mismatch")
        if str(archive["source_fingerprints_json"]) != json.dumps(fingerprints, sort_keys=True):
            raise ArithmeticError("NPZ source fingerprint readback mismatch")
        if not np.array_equal(archive["g3_baseline_sea_4n"], result["masks"]["baseline_sea_4n"].astype(np.uint8)):
            raise ArithmeticError("NPZ S0 mask readback mismatch")
        packed_p = archive["g3_exposed_marine_masks_4n_packed"]
        unpacked_p = np.unpackbits(packed_p, axis=-1, count=z.shape[1], bitorder="big").astype(bool)
        for i, level in enumerate(DEFAULT_LEVELS):
            expected_p = result["masks"]["baseline_sea_4n"] & valid & (z > level)
            if not np.array_equal(unpacked_p[i], expected_p):
                raise ArithmeticError(f"NPZ exposed-marine mask mismatch at {level} m")

    summary = {
        "status": "g2_partial_unsealed",
        "source_fingerprints": fingerprints,
        "source_layers": {name: {"version_evidence": layer["version_evidence"],
                                  "title": layer["global_attributes"].get("title"),
                                  "doi": layer["global_attributes"].get("identifier_product_doi")}
                          for name, layer in layers.items()},
        "selection_status": selection["status"],
        "selection_section_count": len(selection["sections"]),
        "levels_count": len(result["levels"]),
        "levels_range_m": [result["levels"][0]["level_m"], result["levels"][-1]["level_m"]],
        "sensitivity_levels_m": list(SENSITIVITY_LEVELS),
        "tables": {name: len(rows) for name, rows in outputs.items()},
        "npz_verified": True,
        "mask_encoding": "longitude-axis packbits, big bit order; metadata embedded in NPZ",
        "comparisons_status": "G2 numerical tables complete; G3 products generated by run_g3.py; independent audit, cross-run check and sealing remain pending",
    }
    summary_path = run_dir / "g2_partial.json"
    if summary_path.exists():
        raise FileExistsError(summary_path)
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return summary
