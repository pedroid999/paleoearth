"""Create a labelled modern-only control map from the verified native crop."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments/003_gebco"))
import channel

from ceda_opendap import package_crop
from reader import BOUNDS, load_crop


LAND_CONTROLS = {
    "Roussillon": (2.85, 42.55),
    "Languedoc": (3.75, 43.50),
    "Rhone_delta": (5.00, 43.50),
}
DEEP_SEEDS = {
    "western_open_water": (3.40, 42.00),
    "central_open_water": (4.00, 41.80),
    "eastern_open_water": (5.70, 42.80),
}
DELTA_CONTROL = (4.70, 43.40)
RADIUS_M = 6_371_008.8
STEP_DEG = 1 / 240


def _sample(arrays, point, name, role):
    lon, lat = point
    row = int(np.abs(arrays["lat"] - lat).argmin())
    col = int(np.abs(arrays["lon"] - lon).argmin())
    if arrays["elevation_mask"][row, col]:
        raise ValueError(f"{name} selects missing elevation")
    z = float(arrays["elevation"][row, col])
    tid = None if arrays["tid_mask"][row, col] else int(arrays["tid"][row, col])
    return {"name": name, "role": role, "requested_lon": lon, "requested_lat": lat,
            "row": row, "col": col, "lon": float(arrays["lon"][col]),
            "lat": float(arrays["lat"][row]), "elevation_m": z, "tid": tid}


def _wet_component(mask, seed):
    if not mask[seed]:
        raise ValueError(f"deep-water seed is not wet at 0 m: {seed}")
    rows, cols = mask.shape
    stack = [seed]
    seen = {seed}
    for row, col in stack:
        for dr, dc in ((0, 1), (1, 0), (0, -1), (-1, 0)):
            nxt = row + dr, col + dc
            if (0 <= nxt[0] < rows and 0 <= nxt[1] < cols
                    and mask[nxt] and nxt not in seen):
                seen.add(nxt)
                stack.append(nxt)
    touches_edge = any(row in (0, rows - 1) or col in (0, cols - 1)
                       for row, col in seen)
    return seen, touches_edge


def _scale_bar(ax, lat):
    km = 50.0
    degrees_lon = km * 1000 / (RADIUS_M * np.cos(np.radians(lat))) * (180 / np.pi)
    x0, y0 = 2.18, 41.70
    ax.plot([x0, x0 + degrees_lon], [y0, y0], color="black", linewidth=3,
            solid_capstyle="butt", zorder=10)
    ax.text(x0 + degrees_lon / 2, y0 + .045, "50 km · escala local", ha="center",
            va="bottom", fontsize=9, color="black",
            bbox={"facecolor": "white", "edgecolor": "none", "alpha": .8, "pad": 2})


def draw_control(arrays, controls, destination):
    lon, lat = arrays["lon"], arrays["lat"]
    z = np.ma.array(arrays["elevation"], mask=arrays["elevation_mask"])
    fig, ax = plt.subplots(figsize=(13, 8))
    fig.subplots_adjust(left=.08, right=.90, top=.90, bottom=.12)
    ratio = 1 / np.cos(np.radians(float((lat[0] + lat[-1]) / 2)))
    cmap = matplotlib.colors.LinearSegmentedColormap.from_list(
        "gulf_modern", ["#173e70", "#3989aa", "#93d1cb", "#efe7c7",
                        "#92a977", "#6e563c", "#f4eee5"], N=512)
    cmap.set_bad("#b8b8b8")
    image = ax.imshow(z, interpolation="nearest", origin="lower", aspect=ratio,
                      extent=(lon[0] - STEP_DEG / 2, lon[-1] + STEP_DEG / 2,
                              lat[0] - STEP_DEG / 2, lat[-1] + STEP_DEG / 2),
                      cmap=cmap, vmin=-2500, vmax=1800)
    if float(z.min()) < 0 < float(z.max()):
        ax.contour(lon, lat, z, levels=[0], colors="#172327", linewidths=.7)

    styles = {
        "anchor": {"marker": "o", "color": "#c21f30", "edgecolors": "white", "s": 75},
        "deep": {"marker": "*", "color": "#072b5c", "edgecolors": "white", "s": 145},
        "delta": {"marker": "D", "color": "#f5cb36", "edgecolors": "black", "s": 90},
    }
    label_config = {
        "Roussillon": ("Ancla · Rosellón", (8, 8), "left"),
        "Languedoc": ("Ancla · Languedoc", (-10, 22), "right"),
        "Rhone_delta": ("Ancla · delta del Ródano", (9, 8), "left"),
        "western_open_water": ("Semilla marina · oeste", (10, -20), "left"),
        "central_open_water": ("Semilla marina · central", (10, -28), "left"),
        "eastern_open_water": ("Semilla marina · este", (-10, -18), "right"),
        "Rhône_delta_shore_control": ("Control · delta, cota 0", (-12, -30), "right"),
    }
    for point in controls:
        style = styles[point["symbol"]]
        ax.scatter(point["lon"], point["lat"], **style, zorder=8)
        label_name, offset, align = label_config[point["name"]]
        label = f"{label_name}\n{point['elevation_m']:+g} m"
        ax.annotate(label, (point["lon"], point["lat"]), xytext=offset,
                    textcoords="offset points", ha=align, fontsize=8, color="#15222a",
                    bbox={"facecolor": "white", "edgecolor": "none", "alpha": .83, "pad": 2},
                    arrowprops={"arrowstyle": "-", "color": "#303030", "lw": .6})

    ax.annotate("N", xy=(5.68, 44.12), xytext=(5.68, 43.92), ha="center",
                fontsize=12, fontweight="bold",
                arrowprops={"arrowstyle": "-|>", "color": "black", "lw": 1.4})
    _scale_bar(ax, float(np.mean(lat)))
    ax.set(title="Golfo de León · control moderno a 0 m · GEBCO 2026",
           xlabel="Longitud (° E)", ylabel="Latitud (° N)",
           xlim=(BOUNDS[0], BOUNDS[1]), ylim=(BOUNDS[2], BOUNDS[3]))
    ax.grid(alpha=.18)
    ax.text(.015, .985, "● Ancla continental  ★ Semilla marina  ◆ Control del delta",
            transform=ax.transAxes, ha="left", va="top", fontsize=8,
            bbox={"facecolor": "white", "edgecolor": "none", "alpha": .86, "pad": 3})
    colorbar = fig.colorbar(image, ax=ax, shrink=.88, pad=.025)
    colorbar.set_label("Elevación (m) · 0 m moderno")
    fig.text(.085, .045,
             "Las semillas profundas identifican agua marina conectada por 4 vecinos; "
             "el agua que toca el borde no se clasifica automáticamente como mar.", fontsize=9)
    fig.savefig(destination, dpi=170)
    plt.close(fig)


def prepare(source_dir, run_dir):
    source_dir, run_dir = Path(source_dir), Path(run_dir)
    netcdf_dir = run_dir / "netcdf"
    netcdf_dir.mkdir(parents=True, exist_ok=True)
    source_products = package_crop(source_dir, netcdf_dir)
    arrays, layers, fingerprints = load_crop(netcdf_dir)

    controls = []
    for name, point in LAND_CONTROLS.items():
        record = _sample(arrays, point, name, "continental_anchor")
        if record["elevation_m"] <= 0:
            raise ValueError(f"Continental control must be strictly dry at 0 m: {name}")
        record.update(symbol="anchor", label_offset=(7, 7))
        controls.append(record)

    valid = ~arrays["elevation_mask"]
    wet = valid & (arrays["elevation"] <= 0)
    seeds = []
    for name, point in DEEP_SEEDS.items():
        record = _sample(arrays, point, name, "deep_marine_seed")
        if record["elevation_m"] >= -120:
            raise ValueError(f"Marine seed must be deeper than -120 m: {name}")
        component, touches_edge = _wet_component(wet, (record["row"], record["col"]))
        record.update(symbol="deep", touches_crop_edge=touches_edge,
                      connected_wet_cells_at_0m=len(component),
                      label_offset=(8, -18))
        seeds.append(record)
        controls.append(record)
    reference = (seeds[0]["row"], seeds[0]["col"])
    if any(not wet[(item["row"], item["col"])] for item in seeds):
        raise ValueError("Every deep seed must be valid water at 0 m")
    if any(not channel.path(wet, reference, (item["row"], item["col"]), 4)
           for item in seeds[1:]):
        raise ValueError("Selected deep seeds are not in one 4-neighbor water component at 0 m")

    delta = _sample(arrays, DELTA_CONTROL, "Rhône_delta_shore_control", "delta_control")
    if delta["elevation_m"] != 0:
        raise ValueError("Delta control must land on an exact 0 m center")
    delta.update(symbol="delta", label_offset=(-105, 10))
    controls.append(delta)

    run_dir.mkdir(parents=True, exist_ok=True)
    map_path = run_dir / "control_modern_0m.png"
    draw_control(arrays, controls, map_path)
    metadata = {name: layer["global_attributes"] for name, layer in layers.items()}
    tid_doi = metadata["tid"].get("identifier_product_doi", "")
    selection = {
        "status": "selection_only_partial",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "bounds_wesn": list(BOUNDS),
        "shape": list(arrays["elevation"].shape),
        "source_products": source_products,
        "array_fingerprints": fingerprints,
        "version_evidence": {name: layer["version_evidence"] for name, layer in layers.items()},
        "source_metadata_evidence": {
            "elevation_title": metadata["elevation"].get("title"),
            "elevation_doi": metadata["elevation"].get("identifier_product_doi"),
            "tid_title": metadata["tid"].get("title"),
            "tid_doi_as_published": tid_doi,
            "tid_doi_note": "CEDA HTML ends in ...036f; preserved verbatim (the surface record ends ...036fa).",
            "elevation_node_offset": metadata["elevation"].get("node_offset"),
            "tid_node_offset": metadata["tid"].get("node_offset"),
            "date_created": metadata["elevation"].get("date_created"),
            "elevation_units": layers["elevation"]["variables"]["elevation"]["attrs"].get("units"),
            "elevation_positive": layers["elevation"]["variables"]["elevation"]["attrs"].get("positive", "up (default)"),
            "tid_units": layers["tid"]["variables"]["tid"]["attrs"].get("units"),
            "tid_fill_value": layers["tid"]["variables"]["tid"]["attrs"].get("_FillValue"),
            "license": metadata["elevation"].get("license"),
        },
        "control_points": controls,
        "wet_edge_rule": "A 0 m wet component is not automatically marine; deep seeds must share its four-neighbor component.",
        "map": {"path": map_path.name, "sha256": sha256(map_path.read_bytes()).hexdigest()},
        "comparisons_performed": 0,
    }
    report_path = run_dir / "g1_selection_only.json"
    if report_path.exists():
        raise FileExistsError(f"Refusing to overwrite selection evidence: {report_path}")
    report_path.write_text(json.dumps(selection, indent=2, sort_keys=True, allow_nan=False) + "\n",
                           encoding="utf-8")
    return report_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, default=ROOT / "data/raw/gebco_2026/gulf_of_lion")
    parser.add_argument("--run-dir", type=Path, required=True)
    args = parser.parse_args()
    result = prepare(args.source_dir, args.run_dir)
    print(result)


if __name__ == "__main__":
    main()
