"""Planar cell measurements on an immutable Experiment 001 DEM. No Blender imports."""

import csv
from hashlib import sha256
from pathlib import Path
import runpy
import struct
import zlib

import numpy as np


SOURCE = Path(__file__).resolve().parents[1] / "001_mediterranean_island" / "generate.py"
LEVELS = (0, -30, -60, -90, -120)
DX, DY = 12_000 / 512, 10_000 / 512
CUTOFF_KM2 = 0.01


def digest(field):
    return sha256(np.ascontiguousarray(field).tobytes()).hexdigest()


def reference():
    original = runpy.run_path(str(SOURCE))
    cfg = original["config"]
    if (cfg.SEED, cfg.WIDTH_METERS, cfg.HEIGHT_METERS, cfg.RESOLUTION) != (34179, 12000, 10000, 513):
        raise ValueError("Unexpected Experiment 001 configuration")
    field = original["generate_heightfield"]()
    original["validate"](field, cfg)
    field.flags.writeable = False
    return original, field


def cells(field):
    z = np.asarray(field, dtype=np.float64)
    return (z[:-1, :-1] + z[1:, :-1] + z[:-1, 1:] + z[1:, 1:]) / 4


def components(mask):
    """Flood each component iteratively; a false rim removes neighbour bounds checks."""
    width = mask.shape[1] + 2
    todo = np.pad(mask, 1).ravel().tolist()
    labels = [0] * len(todo)
    sizes = [0]  # 0 is background, not a component.
    for seed, available in enumerate(todo):
        if not available:
            continue
        label = len(sizes)
        stack = [seed]
        todo[seed] = False
        count = 0
        while stack:
            i = stack.pop()
            labels[i] = label
            count += 1
            for j in (i - width, i - 1, i + 1, i + width):
                if todo[j]:
                    todo[j] = False
                    stack.append(j)
        sizes.append(count)
    return np.array(labels, np.int32).reshape(-1, width)[1:-1, 1:-1], np.array(sizes)


def enclosed(wet):
    labels, sizes = components(wet)
    boundary = np.concatenate((labels[0], labels[-1], labels[:, 0], labels[:, -1]))
    sizes[boundary] = 0
    return int(sizes.sum())


def anchors(z, labels, sizes, unit):
    # Labels follow row-major seed order. argmax also resolves peak ties row-major.
    order = sorted(range(1, len(sizes)), key=lambda k: (-sizes[k], k))
    result = {}
    for i, k in enumerate(order):
        if i and sizes[k] * unit < CUTOFF_KM2:
            break
        peak = np.where(labels == k, z, -np.inf).argmax()
        result[f"I{i:02}" if i else "main"] = tuple(map(int, np.unravel_index(peak, z.shape)))
    return result


def measure(z, level, dx, dy, initial=None, refs=None):
    unit = dx * dy / 1e6
    dry = z > level
    labels, sizes = components(dry)
    count = int(sizes.sum())
    if not count:
        raise ValueError("No mainland above the waterline")
    if refs is None:
        refs = anchors(z, labels, sizes, unit)
    area = count * unit
    if initial is None:
        initial = area
    trapped = enclosed(~dry)
    stats = dict(level_m=level, dry_km2=area, gain_km2=area - initial,
                 gain_pct=100 * (area - initial) / initial,
                 largest_km2=float(sizes.max() * unit), components=len(sizes) - 1,
                 components_ge_001=int(np.sum(sizes[1:] * unit >= CUTOFF_KM2)),
                 submerged_km2=int((~dry).sum()) * unit, enclosed_cells=trapped,
                 enclosed_km2=trapped * unit)
    mainland = labels[refs["main"]]
    for name, pos in refs.items():
        if name != "main":
            stats[name] = bool(labels[pos] == mainland)
    return stats, refs


def bracket(z, mainland, islet, separate, joined):
    """Bisect in whole metres, using connectivity rather than elevation at the anchors."""
    def connected(level):
        labels, _ = components(z > level)
        return labels[mainland] != 0 and labels[mainland] == labels[islet]

    if connected(separate) or not connected(joined):
        raise ValueError("Invalid merger bracket")
    while separate - joined > 1:
        mid = (separate + joined) // 2
        if connected(mid):
            joined = mid
        else:
            separate = mid
    return separate, joined


def analyze(field):
    before = digest(field)
    z = cells(field)
    if z.shape != (512, 512) or z.size * DX * DY != 120_000_000:
        raise ValueError("Unexpected cell grid")
    rows, tracks = [], []
    initial, refs = measure(z, 0, DX, DY)
    previous = z > 0
    for level in LEVELS:
        row = initial if level == 0 else measure(z, level, DX, DY, initial["dry_km2"], refs)[0]
        if (np.any(previous & (z <= level)) or not 0 < row["dry_km2"] <= 120
                or row["dry_km2"] + row["submerged_km2"] != 120):
            raise ValueError("Invalid nested masks or area budget")
        rows.append(row)
        previous = z > level

    for name, (y, x) in refs.items():
        first = sep = join = None
        if name != "main":
            for i, row in enumerate(rows):
                if row[name]:
                    first = row["level_m"]
                    sep, join = bracket(z, refs["main"], (y, x), LEVELS[i - 1], first)
                    break
        tracks.append(dict(id=name, row=y, col=x, x_m=(x + 0.5) * DX - 6000,
                           y_m=(y + 0.5) * DY - 5000, first_sample_m=first,
                           disconnected_m=sep, connected_m=join))

    if digest(field) != before or measure(cells(field), 0, DX, DY) != (initial, refs):
        raise ValueError("Zero-level measurements or field changed")
    return rows, tracks


def plan(path, z, tracks):
    """North-up nearest-cell map (10 m per pixel) with a ring at each original islet."""
    x = (np.arange(1200) + 0.5) * 10
    y = (np.arange(1000)[::-1] + 0.5) * 10
    h = z[(y[:, None] / DY).astype(int), (x / DX).astype(int)]
    colors = np.array([[19, 57, 82], [235, 184, 98], [55, 125, 99]], np.uint8)
    rgb = colors[(h > -120).astype(int) + (h > 0)]
    for item in tracks[1:]:
        r2 = (x - 6000 - item["x_m"]) ** 2 + (y[:, None] - 5000 - item["y_m"]) ** 2
        rgb[(r2 >= 65 ** 2) & (r2 < 100 ** 2)] = (255, 255, 255)

    def chunk(key, data):
        return struct.pack(">I", len(data)) + key + data + struct.pack(">I", zlib.crc32(key + data))

    header = struct.pack(">2I5B", 1200, 1000, 8, 2, 0, 0, 0)
    pixels = b"".join(b"\0" + row.tobytes() for row in rgb)
    with path.open("xb") as out:
        out.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
                  + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b""))


def export(folder, field, rows, tracks):
    for filename, records in (("measurements.csv", rows), ("anchors.csv", tracks)):
        with (folder / filename).open("x", newline="", encoding="utf-8") as out:
            writer = csv.DictWriter(out, fieldnames=records[0].keys())
            writer.writeheader()
            writer.writerows(records)
    plan(folder / "plan.png", cells(field), tracks)
