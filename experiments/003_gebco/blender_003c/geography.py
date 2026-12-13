"""Native-grid geography and centre-registered terrain mesh helpers."""
import math

import numpy as np


EARTH_RADIUS_M = 6_371_008.8


def local_km(lon_deg, lat_deg, origin=(3.3, 39.65), radius_m=EARTH_RADIUS_M):
    """Project degrees to local east/north kilometres on the requested sphere."""
    lon, lat = np.broadcast_arrays(np.asarray(lon_deg, dtype=np.float64),
                                   np.asarray(lat_deg, dtype=np.float64))
    lon0, lat0 = map(math.radians, origin)
    x = radius_m * math.cos(lat0) * np.radians(lon - math.degrees(lon0)) / 1000
    y = radius_m * np.radians(lat - math.degrees(lat0)) / 1000
    return x, y


def inverse_local_km(x_km, y_km, origin=(3.3, 39.65), radius_m=EARTH_RADIUS_M):
    """Invert the local equirectangular projection used by ``local_km``."""
    x, y = np.broadcast_arrays(np.asarray(x_km, dtype=np.float64),
                               np.asarray(y_km, dtype=np.float64))
    lon0, lat0 = origin
    lat = lat0 + np.degrees(y * 1000 / radius_m)
    lon = lon0 + np.degrees(x * 1000 / (radius_m * math.cos(math.radians(lat0))))
    return lon, lat


def cell_extent(lon, lat, step_deg):
    """Return W,E,S,N outer bounds for centre-registered regular axes."""
    lon, lat = np.asarray(lon, dtype=float), np.asarray(lat, dtype=float)
    if lon.ndim != 1 or lat.ndim != 1 or not lon.size or not lat.size:
        raise ValueError("longitude and latitude must be non-empty 1D axes")
    if not math.isfinite(step_deg) or step_deg <= 0:
        raise ValueError("grid step must be positive and finite")
    half = step_deg / 2
    return [float(lon[0] - half), float(lon[-1] + half),
            float(lat[0] - half), float(lat[-1] + half)]


def dry_mask(elevation_m, valid_mask, level_m):
    """A cell is dry iff it is valid and strictly above the water level."""
    z, valid = np.asarray(elevation_m), np.asarray(valid_mask, dtype=bool)
    if z.shape != valid.shape or not math.isfinite(level_m):
        raise ValueError("elevation/mask shape mismatch or non-finite level")
    return valid & np.isfinite(z) & (z > level_m)


def build_mesh(lon, lat, elevation_m, origin=(3.3, 39.65)):
    """Build one vertex per native cell centre, quads and SW-to-NE triangles."""
    lon, lat = np.asarray(lon), np.asarray(lat)
    z = np.asarray(elevation_m, dtype=np.float64)
    if z.shape != (lat.size, lon.size) or lon.ndim != 1 or lat.ndim != 1:
        raise ValueError("elevation shape must be (latitude, longitude)")
    x, y = local_km(lon[None, :], lat[:, None], origin)
    xx, yy = np.broadcast_arrays(x, y)
    vertices = np.column_stack((xx.ravel(), yy.ravel(), (z / 1000).ravel()))
    rows, cols = z.shape
    sw = np.arange((rows - 1) * (cols - 1), dtype=np.int64)
    r = sw // (cols - 1)
    c = sw % (cols - 1)
    sw = r * cols + c
    se, nw, ne = sw + 1, sw + cols, sw + cols + 1
    quads = np.column_stack((sw, se, ne, nw)).astype(np.int32, copy=False)
    triangle_a = np.column_stack((sw, se, ne))
    triangle_b = np.column_stack((sw, ne, nw))
    triangles = np.stack((triangle_a, triangle_b), axis=1).reshape(-1, 3).astype(
        np.int32, copy=False)
    return vertices, quads, triangles


def scaled_vertices(vertices_km, horizontal_scale=1.0, vertical_exaggeration=1.0):
    """Scale display coordinates only; source elevation remains untouched."""
    values = np.asarray(vertices_km, dtype=np.float64)
    if values.ndim != 2 or values.shape[1] != 3:
        raise ValueError("vertices must be an N by 3 matrix")
    if not all(math.isfinite(v) and v > 0 for v in (horizontal_scale, vertical_exaggeration)):
        raise ValueError("display scales must be positive and finite")
    result = values.copy()
    result[:, :2] *= horizontal_scale
    result[:, 2] *= vertical_exaggeration
    return result


def spherical_row_areas_km2(lat_deg, step_deg):
    """Exact spherical area for native cells, by centre latitude."""
    phi, delta = np.radians(np.asarray(lat_deg, dtype=np.float64)), math.radians(step_deg)
    return (EARTH_RADIUS_M / 1000) ** 2 * delta * (
        np.sin(phi + delta / 2) - np.sin(phi - delta / 2))


def horizontal_scale_extremes_km(lat_deg, step_deg):
    """Return min/max east-west and north-south cell sizes on the sphere."""
    lat = np.asarray(lat_deg, dtype=np.float64)
    dlon = math.radians(step_deg)
    dlat = dlon
    east_west = EARTH_RADIUS_M * np.cos(np.radians(lat)) * dlon / 1000
    north_south = np.full(lat.shape, EARTH_RADIUS_M * dlat / 1000)
    return {
        "east_west_min_km": float(east_west.min()),
        "east_west_max_km": float(east_west.max()),
        "north_south_min_km": float(north_south.min()),
        "north_south_max_km": float(north_south.max()),
    }


def east_west_projection_distortion(lat_deg, step_deg, origin_lat_deg):
    """Quantify fixed-cos(origin) east-west scale error at grid south/north."""
    lat = np.asarray(lat_deg, dtype=np.float64)
    delta_lon = math.radians(step_deg)
    projected = EARTH_RADIUS_M * math.cos(math.radians(origin_lat_deg)) * delta_lon / 1000
    result = {}
    for label, value in (("south", lat[0]), ("north", lat[-1])):
        local = EARTH_RADIUS_M * math.cos(math.radians(float(value))) * delta_lon / 1000
        result[label] = {"latitude_deg": float(value), "projected_cell_width_km": projected,
                         "local_spherical_cell_width_km": local,
                         "relative_error_percent": (projected / local - 1) * 100}
    return result


def local_surface_coverage(elevation_m, valid_mask, center_rc, level_m,
                           radius_cells=2.5, samples_per_cell=32):
    """Compare nearest-cell and fixed-triangle classifications in a local window.

    Sampling is diagnostic only; neither result resamples or changes the terrain.
    The window stays inside the centre-lattice triangle domain.
    """
    z = np.asarray(elevation_m, dtype=np.float64)
    valid = np.asarray(valid_mask, dtype=bool)
    if z.ndim != 2 or z.shape != valid.shape or not np.isfinite(level_m):
        raise ValueError("invalid elevation matrix, mask or level")
    if radius_cells <= 0 or samples_per_cell < 1:
        raise ValueError("diagnostic sampling dimensions must be positive")
    row, col = map(int, center_rc)
    if (row - radius_cells < 0 or col - radius_cells < 0
            or row + radius_cells > z.shape[0] - 1
            or col + radius_cells > z.shape[1] - 1):
        raise ValueError("local sampling window exceeds the triangle domain")
    intervals = int(round(2 * radius_cells * samples_per_cell))
    rows = np.linspace(row - radius_cells, row + radius_cells, intervals + 1)
    cols = np.linspace(col - radius_cells, col + radius_cells, intervals + 1)
    rr, cc = np.meshgrid(rows, cols, indexing="ij")
    y0, x0 = np.floor(rr).astype(int), np.floor(cc).astype(int)
    fy, fx = rr - y0, cc - x0
    sw, se = z[y0, x0], z[y0, x0 + 1]
    nw, ne = z[y0 + 1, x0], z[y0 + 1, x0 + 1]
    triangle_a = fx >= fy
    surface = np.where(triangle_a,
                       sw * (1 - fx) + se * (fx - fy) + ne * fy,
                       sw * (1 - fy) + ne * fx + nw * (fy - fx))
    nearest_y, nearest_x = np.floor(rr + 0.5).astype(int), np.floor(cc + 0.5).astype(int)
    triangle_valid = (valid[y0, x0] & valid[y0, x0 + 1]
                      & valid[y0 + 1, x0] & valid[y0 + 1, x0 + 1])
    nearest_valid = valid[nearest_y, nearest_x]
    triangle_dry = triangle_valid & (surface > level_m)
    nearest_dry = nearest_valid & (z[nearest_y, nearest_x] > level_m)
    total = int(triangle_dry.size)
    return {
        "samples_per_axis": int(intervals + 1), "sample_count": total,
        "triangle_dry_fraction": float(triangle_dry.mean()),
        "nearest_cell_dry_fraction": float(nearest_dry.mean()),
        "disagreement_fraction": float(np.count_nonzero(triangle_dry != nearest_dry) / total),
        "triangle_only_dry_fraction": float(np.count_nonzero(triangle_dry & ~nearest_dry) / total),
        "nearest_only_dry_fraction": float(np.count_nonzero(nearest_dry & ~triangle_dry) / total),
    }


def diagonal_corner_diagnostics(elevation_m, valid_mask, center_rc, level_m, radius_cells=4):
    """Count local SW-NE-only dry corner links and exact-level corner vertices."""
    z = np.asarray(elevation_m, dtype=np.float64)
    valid = np.asarray(valid_mask, dtype=bool)
    if z.ndim != 2 or z.shape != valid.shape:
        raise ValueError("invalid elevation matrix or mask")
    row, col = map(int, center_rc)
    row_start, row_stop = max(0, row - radius_cells), min(z.shape[0] - 1, row + radius_cells + 1)
    col_start, col_stop = max(0, col - radius_cells), min(z.shape[1] - 1, col + radius_cells + 1)
    sw_z = z[row_start:row_stop, col_start:col_stop]
    se_z = z[row_start:row_stop, col_start + 1:col_stop + 1]
    nw_z = z[row_start + 1:row_stop + 1, col_start:col_stop]
    ne_z = z[row_start + 1:row_stop + 1, col_start + 1:col_stop + 1]
    sw = valid[row_start:row_stop, col_start:col_stop] & (sw_z > level_m)
    se = valid[row_start:row_stop, col_start + 1:col_stop + 1] & (se_z > level_m)
    nw = valid[row_start + 1:row_stop + 1, col_start:col_stop] & (nw_z > level_m)
    ne = valid[row_start + 1:row_stop + 1, col_start + 1:col_stop + 1] & (ne_z > level_m)
    corner_only = sw & ne & ~se & ~nw
    exact_level = ((sw_z == level_m) | (se_z == level_m)
                   | (nw_z == level_m) | (ne_z == level_m))
    return {"radius_cells": radius_cells,
            "quads_examined": int(corner_only.size),
            "fixed_diagonal_corner_links": int(corner_only.sum()),
            "quads_with_exact_level_corner": int(exact_level.sum()),
            "corner_only_examples_row_col": [
                [int(row_start + r), int(col_start + c)]
                for r, c in np.argwhere(corner_only)[:5]],
            "strict_rule": "height > level; equality is water"}


def cell_reachable(mask, start, neighbors=4):
    """Independent four/eight-neighbour BFS; never wraps across raster boundaries."""
    from collections import deque

    dry = np.asarray(mask, dtype=bool)
    row, col = map(int, start)
    if neighbors not in (4, 8):
        raise ValueError("cell connectivity must use four or eight neighbours")
    if dry.ndim != 2 or not (0 <= row < dry.shape[0] and 0 <= col < dry.shape[1]):
        raise ValueError("start cell is outside the grid")
    if not dry[row, col]:
        return set()
    seen, queue = {(row, col)}, deque([(row, col)])
    height, width = dry.shape
    while queue:
        y, x = queue.popleft()
        directions = ((y, x + 1), (y + 1, x), (y, x - 1), (y - 1, x))
        if neighbors == 8:
            directions += ((y + 1, x + 1), (y + 1, x - 1),
                           (y - 1, x - 1), (y - 1, x + 1))
        for ny, nx in directions:
            if 0 <= ny < height and 0 <= nx < width and dry[ny, nx] and (ny, nx) not in seen:
                seen.add((ny, nx))
                queue.append((ny, nx))
    return seen


def orthogonal_reachable(mask, start):
    """Compatibility wrapper for an independent four-neighbour BFS."""
    return cell_reachable(mask, start, neighbors=4)


def triangulated_reachable(mask, start):
    """BFS across dry terrain in a piecewise-linear mesh with fixed SW-NE splits.

    Within each triangle, the portion above a level is connected. Therefore two
    dry triangle vertices connect even when the third vertex is wet; the fixed
    SW-NE diagonal can create a corner-only link absent from cell BFS.
    """
    from collections import deque

    dry = np.asarray(mask, dtype=bool)
    row, col = map(int, start)
    height, width = dry.shape
    if dry.ndim != 2 or not (0 <= row < height and 0 <= col < width):
        raise ValueError("start cell is outside the grid")
    if not dry[row, col]:
        return set()

    # Triangulated terrain includes the only diagonal SW-NE. All four
    # orthogonal raster edges remain available on a regular 2D mesh.
    diagonal = dry[:-1, :-1] & dry[1:, 1:]
    seen, queue = {(row, col)}, deque([(row, col)])
    while queue:
        y, x = queue.popleft()
        candidates = []
        if x + 1 < width and dry[y, x + 1]:
            candidates.append((y, x + 1))
        if x > 0 and dry[y, x - 1]:
            candidates.append((y, x - 1))
        if y + 1 < height and dry[y + 1, x]:
            candidates.append((y + 1, x))
        if y > 0 and dry[y - 1, x]:
            candidates.append((y - 1, x))
        # A dry diagonal segment is a continuous piece of the terrain surface,
        # even when both orthogonal corner cells are below the water plane.
        if y + 1 < height and x + 1 < width and diagonal[y, x]:
            candidates.append((y + 1, x + 1))
        if y > 0 and x > 0 and diagonal[y - 1, x - 1]:
            candidates.append((y - 1, x - 1))
        for nxt in candidates:
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    return seen


def surface_normals_z(vertices, triangles):
    """Return signed z components, useful for checking upward face winding."""
    points = np.asarray(vertices)[np.asarray(triangles, dtype=np.int64)]
    return np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0])[:, 2]
