"""Static raster scenarios. z in metres: positive up, NaN excludes a cell."""
from collections import deque
from itertools import combinations
import math

import numpy as np


R = 6371008.8  # metres, mean sphere
STEP = 1 / 240
ISLANDS = ("mallorca", "menorca", "cabrera")
PAIRS = tuple(combinations(range(3), 2))


def pair(i, j):
    return ISLANDS[i] + "_" + ISLANDS[j]


def row_areas(lat, step=STEP):
    phi, d = np.radians(lat), math.radians(step)
    return (R/1000)**2 * d * (np.sin(phi + d/2) - np.sin(phi - d/2))


def path(mask, start, end, neighbors=4):
    """Independent BFS. Ties: east, north, west, south, then diagonals."""
    rows, cols = mask.shape
    if not mask[start] or not mask[end]:
        return None
    directions = [(0, 1), (1, 0), (0, -1), (-1, 0)]
    if neighbors == 8:
        directions += [(1, 1), (1, -1), (-1, -1), (-1, 1)]
    queue, prev = deque([start]), {start: None}
    while queue:
        cell = queue.popleft()
        if cell == end:
            route = []
            while cell is not None:
                route.append(cell)
                cell = prev[cell]
            return route[::-1]
        y, x = cell
        for dy, dx in directions:
            nxt = i, j = y + dy, x + dx
            if 0 <= i < rows and 0 <= j < cols and mask[nxt] and nxt not in prev:
                prev[nxt] = cell
                queue.append(nxt)
    return None


def select_anchors(z, lon, lat, points):
    """Use controls and highest cell in largest dry patch inside the Cabrera box."""
    anchors = []
    for prefix in ("Inca", "Alaior"):
        p, = [p for p in points if p["name"].startswith(prefix)]
        x, y = p["center"]
        cell = int(abs(lat - y).argmin()), int(abs(lon - x).argmin())
        if not (z[cell] == p["elevation_m"] and z[cell] > 0):
            raise ValueError(f"Invalid control: {prefix}")
        anchors.append(cell)
    dry = (z > 0) & ((lon >= 2.90) & (lon <= 3.00))[None, :]
    dry &= ((lat >= 39.10) & (lat <= 39.18))[:, None]
    patches = []
    weights = row_areas(lat)
    while dry.any():
        queue = [tuple(map(int, np.argwhere(dry)[0]))]
        dry[queue[0]] = False
        for y, x in queue:
            for p in ((y, x+1), (y+1, x), (y, x-1), (y-1, x)):
                if 0 <= p[0] < len(lat) and 0 <= p[1] < len(lon) and dry[p]:
                    queue.append(p)
                    dry[p] = False
        patches.append((sum(weights[y] for y, x in queue), len(queue),
                        max(sorted(queue), key=lambda p: z[p])))
    patches.sort(key=lambda t: -t[0])
    anchors.append(patches[0][2])
    if any(path(z > 0, anchors[i], anchors[j]) for i, j in PAIRS):
        raise ValueError("Anchors must be on three separate islands at zero")
    return anchors, patches


class Sweep:
    """Incremental components on a padded grid; each valid cell activates at most once."""
    def __init__(self, z, neighbors=4, weights=None, wet=False):
        h, w = z.shape
        self.w = w + 2
        n = (h + 2) * self.w
        self.parent = [-1] * n
        self.area = [0.] * n
        self.edges = [False] * n
        self.count = self.edge_count = 0
        self.total = self.enclosed = 0.
        self.weights = [1.] * h if weights is None else list(map(float, weights))
        self.wet = wet
        self.offset = [1, -1, self.w, -self.w]
        if neighbors == 8:
            self.offset += [self.w+1, self.w-1, -self.w+1, -self.w-1]
        values = np.pad(np.asarray(z, float), 1, constant_values=np.nan).ravel()
        ids = np.flatnonzero(np.isfinite(values))
        self.order = ids[np.argsort(values[ids] if wet else -values[ids], kind="stable")].tolist()
        self.z = values.tolist()
        self.pos = 0

    def find(self, i):
        p = self.parent
        while p[i] != i:
            p[i] = p[p[i]]
            i = p[i]
        return i

    def roots(self, anchors):
        ids = [(y + 1)*self.w + x + 1 for y, x in anchors]
        return [self.find(i) if self.parent[i] >= 0 else None for i in ids]

    def advance(self, level):
        # A caller observes a group only once all cells at that height are included.
        p, area, edge = self.parent, self.area, self.edges
        while self.pos < len(self.order):
            k = self.order[self.pos]
            if (self.z[k] > level) == self.wet:
                break
            self.pos += 1
            r, c = divmod(k, self.w)
            edge[k] = r in (1, len(self.weights)) or c in (1, self.w - 2)
            p[k] = k
            self.count += 1
            self.edge_count += edge[k]
            area[k] = self.weights[r - 1]
            self.total += area[k]
            if not edge[k]:
                self.enclosed += area[k]
            a = k
            for delta in self.offset:
                if p[k+delta] == -1:
                    continue
                b = self.find(k + delta)
                if a == b:
                    continue
                if area[a] < area[b]:
                    a, b = b, a
                if edge[a] != edge[b]:
                    self.enclosed -= area[b] if edge[a] else area[a]
                self.edge_count -= int(edge[a] and edge[b])
                edge[a] |= edge[b]
                area[a] += area[b]
                p[b] = a
                self.count -= 1


def thresholds(z, anchors, neighbors=4):
    pairs = list(combinations(range(len(anchors)), 2))
    sweep = Sweep(z, neighbors)
    h = {}
    while sweep.pos < len(sweep.order) and len(h) < len(pairs):
        height = sweep.z[sweep.order[sweep.pos]]
        sweep.advance(math.nextafter(height, -math.inf))
        roots = sweep.roots(anchors)
        for i, j in pairs:
            if roots[i] is not None and roots[i] == roots[j]:
                h.setdefault((i, j), height)
    return h


def bracket(h):
    return math.ceil(h), math.ceil(h) - 1


def areas(z, anchors, levels, weights):
    """Four-neighbor dry (descending) and wet (ascending) sweeps."""
    levels = sorted(set(levels), reverse=True)
    if levels[0] != 0 or not all(z[p] > 0 for p in anchors):
        raise ValueError("Reference must start dry at 0")
    domain = float(np.dot(np.isfinite(z).sum(1), weights))
    dry = Sweep(z, weights=weights)
    rows = []
    for level in levels:
        dry.advance(level)
        roots = dry.roots(anchors)
        union = sum(dry.area[k] for k in set(roots))
        ref = rows[0]["dry_km2"] if rows else dry.total
        gain = dry.total - ref
        row = dict(level_m=level, dry_km2=dry.total, gain_km2=gain, gain_pct=100*gain/ref,
                   union_km2=union, components=dry.count, components_touch_edge=dry.edge_count)
        for name, root in zip(ISLANDS, roots):
            row[name + "_km2"] = dry.area[root]
            row[name + "_edge"] = dry.edges[root]
        for i, j in PAIRS:
            row[pair(i, j)] = roots[i] == roots[j]
        if union > dry.total + 1e-7 or (rows and (rows[-1]["dry_km2"] > dry.total
                or any(rows[-1][pair(*p)] and not row[pair(*p)] for p in PAIRS))):
            raise ArithmeticError("Non-nested dry metrics")
        rows.append(row)
    wet = Sweep(z, weights=weights, wet=True)
    for row in reversed(rows):
        wet.advance(row["level_m"])
        row["enclosed_km2"] = max(0., wet.enclosed)
        row["open_km2"] = wet.total - row["enclosed_km2"]
        if abs(row["dry_km2"] + wet.total - domain) > 1e-6:
            raise ArithmeticError("Area budget failed")
    return rows

def crossing(dry, valid, center, direction, spacing):
    """Intersect the infinite line through a cell centre with the grid in metres.

    Split at every horizontal and vertical boundary. Only positive-length intervals
    count, so a corner contact does not add either adjacent cell's length.
    """
    y, x = center
    rows, cols = dry.shape
    vector = np.array(direction, dtype=float)
    velocity = vector / np.linalg.norm(vector) / spacing
    distances = []
    for start, n, speed in zip((x, y), (cols, rows), velocity):
        if abs(speed) > 1e-14:
            distances.extend((np.arange(n+1) - start - 0.5) / speed)
    # Stream outward from t=0. The first grid exit censors that side.
    result = dict(width_m=None, observed_m=None, cells=0, censored=False, reason="",
                  x0=None, y0=None, x1=None, y1=None)
    if not valid[center] or not dry[center]:
        result["reason"] = "missing_center" if not valid[center] else "wet_center"
        return result
    times = np.sort(distances)
    times = times[np.r_[True, np.diff(times) > 1e-7]]
    reasons, ends = [], []
    result["cells"] = 1
    for side in (-1, 1):
        ray = times[times*side > 0][::side]
        for k, t in enumerate(ray):
            if k + 1 == len(ray):
                reasons.append("edge")
                break
            u, v = velocity * ((t + ray[k+1])/2)
            i, j = math.floor(y + .5 + v), math.floor(x + .5 + u)
            if not (0 <= i < rows and 0 <= j < cols):
                reasons.append("edge")
                break
            if not valid[i, j]:
                reasons.append("missing")
                break
            if not dry[i, j]:
                break
            result["cells"] += 1
        ends.append(float(t))
    length = ends[1] - ends[0]
    result.update(observed_m=length, censored=bool(reasons), reason="+".join(sorted(set(reasons))))
    if not reasons:
        result["width_m"] = length
    for k, t in enumerate(ends):
        result[f"x{k}"] = float(x + t * velocity[0])
        result[f"y{k}"] = float(y + t * velocity[1])
    return result


def sections(z, route, lon, lat, h, levels, span_m=3000., offset_m=1000.):
    """Fixed transects at the saddle and two nearby positions of the same route."""
    if span_m <= 0 or offset_m <= 0:
        raise ValueError("Section distances must be positive")
    y, x = np.asarray(route).T
    profile = z[y, x]
    limiting = np.flatnonzero(profile == h)
    first, last = limiting[0], limiting[-1]
    # Last land before the limiting cells, first land afterwards.
    left = int(np.flatnonzero(profile[:first] > 0)[-1])
    right = int(last + np.flatnonzero(profile[last:] > 0)[0])
    dy = R * math.radians(STEP)
    dx = dy * np.cos(np.radians((lat[y[1:]] + lat[y[:-1]]) / 2))
    distance = np.r_[0., np.cumsum(np.hypot(np.diff(x)*dx, np.diff(y)*dy))]
    mid = (distance[left] + distance[right]) / 2
    neck = int(limiting[np.argmin(abs(distance[limiting] - mid))])
    nearest = lambda d: int(np.argmin(abs(distance - d)))
    valid = np.isfinite(z)
    rows = []
    for offset in (0., -offset_m, offset_m):
        index = nearest(distance[neck] + offset)
        p = i, j = route[index]
        a, b = [nearest(distance[index] + d) for d in (-span_m, span_m)]
        step = (dy * math.cos(math.radians(lat[i])), dy)
        if a == b or route[a] == route[b]:
            raise ValueError("Degenerate direction; increase half-span")
        along = math.atan2((y[b] - y[a]) * dy, (x[b] - x[a]) * step[0])
        for angle in ((0, -15, 15) if not offset else (0,)):
            theta = along + math.radians(90 + angle)
            direction = math.cos(theta), math.sin(theta)
            for level in levels:
                r = crossing(z > level, valid, p, direction, step)
                if level >= h:
                    r.update(width_m=None, observed_m=None, cells=0, censored=False,
                             reason="disconnected", x0=None, y0=None, x1=None, y1=None)
                for k in (0, 1):
                    xi, yi = r.pop(f"x{k}"), r.pop(f"y{k}")
                    r[f"lon{k}"] = None if xi is None else float(lon[j]+(xi-j)*STEP)
                    r[f"lat{k}"] = None if yi is None else float(lat[i]+(yi-i)*STEP)
                rows.append(dict(level_m=level, route_index=index, lon=float(lon[j]), lat=float(lat[i]),
                                 offset_m=offset, actual_offset_m=float(distance[index]-distance[neck]),
                                 angle_delta_deg=angle, azimuth_deg=(90-math.degrees(theta)) % 360,
                                 direction_from=a, direction_to=b, **r))
    return rows, neck, left, right, distance


def check_connections(z, anchors, neighbors, heights):
    """Verify both integer states and build a shortest witness for each pair."""
    verified = {}
    for i, j in PAIRS:
        h = heights[i, j]
        separate, joined = bracket(h)
        a, b = anchors[i], anchors[j]
        if path(z > separate, a, b, neighbors):
            raise ArithmeticError("Flood connected too soon")
        witness = path(z > joined, a, b, neighbors)
        if not witness or min(z[p] for p in witness) != h:
            raise ArithmeticError("Witness not at measured sill (integer DEM expected)")
        verified[i, j] = witness
    return verified


def edge(p, shape):
    return any(i in (0, n-1) for i, n in zip(p, shape))


def zero_labels(z, anchors, neighbors):
    """Label anchored modern land only, to distinguish a via-island witness."""
    sweep = Sweep(z, neighbors)
    sweep.advance(0)
    roots = sweep.roots(anchors)
    labels = np.full(z.shape, -1, dtype=np.int8)
    for i, j in zip(*np.nonzero(z > 0)):
        root = sweep.find((int(i) + 1)*sweep.w + int(j) + 1)
        if root in roots:
            labels[i, j] = roots.index(root)
    return labels


def study(a, points, span_m=3000., offset_m=1000.):
    """Produce tables of native metric observations; never mutate source arrays."""
    z = np.where(a["elevation_mask"], np.nan, a["elevation"])
    lat, lon = a["lat"], a["lon"]
    anchors, patches = select_anchors(z, lon, lat, points)

    def locate(p):
        i, j = p
        return dict(row=int(i), col=int(j), lat=float(lat[i]), lon=float(lon[j]),
                    elevation_m=float(z[p]), tid=None if a["tid_mask"][p] else int(a["tid"][p]))

    results = dict(anchors=[dict(island=name, **locate(p)) for name, p in zip(ISLANDS, anchors)],
                   patches=[dict(km2=float(area), cells=n, **locate(p)) for area, n, p in patches],
                   connections=[], sensitivity=[])
    levels = set(range(0, -141, -1))
    for n in (4, 8):
        heights = thresholds(z, anchors, n)
        witnesses = check_connections(z, anchors, n, heights)
        labels = zero_labels(z, anchors, n)
        if n == 4:
            primary = heights
            route = witnesses[0, 1]
        for (i, j), cells in witnesses.items():
            h = heights[i, j]
            separate, joined = bracket(h)
            levels.update((separate, joined))
            # The third anchor may already be part of an endpoint's component.
            k = 3 - i - j
            through = any(heights[tuple(sorted((u, k)))] > h for u in (i, j))
            via = any(labels[p] == k for p in cells)
            bypass = not via or bool(path((z > joined) & (labels != k), anchors[i], anchors[j], n))
            results["connections"].append(dict(
                pair=pair(i, j), neighbors=n, h_m=h, disconnected_m=separate, connected_m=joined,
                third_prejoined=ISLANDS[k] if through else None,
                witness_via=ISLANDS[k] if via else None, bypass_modern_third=bypass,
                witness_edge=any(edge(p, z.shape) for p in cells),
                limiting_cells=sum(1 for p in cells if z[p] == h), verified_bfs=True))
            for shift in (-10, -5, -1, 0, 1, 5, 10):
                sep, join = bracket(h + shift)
                results["sensitivity"].append(dict(
                    pair=pair(i, j), neighbors=n, delta_z_m=shift, h_m=h+shift,
                    disconnected_m=sep, connected_m=join))

    results["levels"] = areas(z, anchors, levels, row_areas(lat))
    for row in results["levels"]:
        if any(row[pair(*p)] != (row["level_m"] < primary[p]) for p in PAIRS):
            raise ArithmeticError("Threshold and area series disagree")
    h = primary[0, 1]
    transects, neck, left, right, dist = sections(
        z, route, lon, lat, h, sorted(levels, reverse=True), span_m, offset_m)
    results["corridor"] = transects
    results["route"] = [
        dict(index=k, **locate(p), distance_m=float(dist[k]), limiting=bool(z[p] == h),
             neck=k == neck, interisland=left < k < right, edge=edge(p, z.shape))
        for k, p in enumerate(route)]
    return results
