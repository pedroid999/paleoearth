"""Render categorical, cell-faithful Spanish atlases for the 003C scenarios."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patheffects as path_effects
from matplotlib.colors import BoundaryNorm, ListedColormap
from matplotlib.patches import Patch
import numpy as np

try:
    from .geography import EARTH_RADIUS_M, local_km
    from .integrity import strict_json
except ImportError:
    from geography import EARTH_RADIUS_M, local_km
    from integrity import strict_json


PAPER = "#f6f0e3"
INK = "#172a38"
MUTED = "#52636d"
WATER = "#12324b"
EMERGED = "#4e9a91"
LAND = "#d5a65f"
MISSING = "#c7c7c1"
PALETTE = ListedColormap((WATER, EMERGED, LAND, MISSING))
NORM = BoundaryNorm((-0.5, 0.5, 1.5, 2.5, 3.5), PALETTE.N)
LEVELS = (0, -38, -39, -77, -78, -120)


def _decimal_km(value):
    return f"{float(value):.2f} km".replace(".", ",")


def _plate_label(level):
    return f"Ráster GEBCO · {float(level):g} m".replace("-", "−")


def _categorical(z, valid, level):
    state = np.full(z.shape, 3, dtype=np.uint8)
    state[valid & (z <= level)] = 0
    state[valid & (z > level) & (z <= 0)] = 1
    state[valid & (z > 0)] = 2
    return state


def _map_geometry(lon, lat, origin):
    x, _ = local_km(lon, np.full(lon.shape, origin[1]), origin)
    _, y = local_km(np.full(lat.shape, origin[0]), lat, origin)
    dx = EARTH_RADIUS_M * np.cos(np.radians(origin[1])) * np.radians(float(np.diff(lon).mean())) / 1000
    dy = EARTH_RADIUS_M * np.radians(float(np.diff(lat).mean())) / 1000
    extent = (float(x[0] - dx / 2), float(x[-1] + dx / 2),
              float(y[0] - dy / 2), float(y[-1] + dy / 2))
    return extent, dx, dy


def _project_points(points, origin):
    if not points:
        return []
    lon = np.asarray([point[0] for point in points], dtype=float)
    lat = np.asarray([point[1] for point in points], dtype=float)
    x, y = local_km(lon, lat, origin)
    return list(zip(x.tolist(), y.tolist()))


def _decorate(ax, extent, dx, dy, *, scale_km=50):
    ax.set_facecolor(PAPER)
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlim(extent[0], extent[1])
    ax.set_ylim(extent[2], extent[3])
    ax.tick_params(colors=MUTED, labelsize=7, length=2)
    ax.set_xlabel("Este · km", color=MUTED, fontsize=8, labelpad=3)
    ax.set_ylabel("Norte · km", color=MUTED, fontsize=8, labelpad=3)
    for spine in ax.spines.values():
        spine.set_color("#9a9b91")
        spine.set_linewidth(.65)
    span = extent[1] - extent[0]
    bar = min(scale_km, span * .32)
    x0 = extent[0] + span * .055
    y0 = extent[2] + (extent[3] - extent[2]) * .075
    ax.plot([x0, x0 + bar], [y0, y0], color=PAPER, linewidth=4.2, solid_capstyle="butt", zorder=10)
    ax.plot([x0, x0 + bar], [y0, y0], color=INK, linewidth=1.6, solid_capstyle="butt", zorder=11)
    ax.text(x0 + bar / 2, y0 + (extent[3] - extent[2]) * .025,
            f"{bar:g} km", color=PAPER, fontsize=7, ha="center", va="bottom",
            weight="bold", zorder=12)
    north = ax.annotate("N", xy=(.95, .88), xytext=(.95, .78), xycoords="axes fraction",
                        textcoords="axes fraction", color=PAPER, fontsize=8, weight="bold",
                        ha="center", arrowprops={"arrowstyle": "-|>", "color": PAPER,
                                                  "linewidth": 1.6}, zorder=12)
    halo = [path_effects.Stroke(linewidth=2.6, foreground=INK), path_effects.Normal()]
    north.set_path_effects(halo)
    north.arrow_patch.set_path_effects(halo)


def _overlay(ax, origin, anchors, neck, endpoints, *, show_anchors=True,
             show_endpoints=True, show_section=False, panel_note=None):
    if show_anchors:
        for label, point in anchors:
            px, py = _project_points([point], origin)[0]
            ax.scatter(px, py, s=28, marker="o", c=INK, edgecolors=PAPER,
                       linewidths=.9, zorder=9)
            ax.annotate(label, (px, py), xytext=(4, 4), textcoords="offset points",
                        color=INK, fontsize=7, weight="bold", zorder=10,
                        bbox={"boxstyle": "round,pad=.18", "fc": PAPER, "ec": "none", "alpha": .88})
    nx, ny = _project_points([neck], origin)[0]
    ax.scatter(nx, ny, s=54, marker="D", facecolors=PAPER, edgecolors="#a84331",
               linewidths=1.2, zorder=11)
    ax.annotate("Collado · −77 m", (nx, ny), xytext=(6, -12), textcoords="offset points",
                color="#8d3728", fontsize=7, weight="bold", zorder=12,
                bbox={"boxstyle": "round,pad=.16", "fc": PAPER, "ec": "none", "alpha": .9})
    endpoint_xy = _project_points(endpoints, origin)
    if show_endpoints:
        for px, py in endpoint_xy:
            ax.scatter(px, py, s=24, marker="s", facecolors=PAPER, edgecolors=INK,
                       linewidths=.85, zorder=10)
    if show_section:
        (x0, y0), (x1, y1) = endpoint_xy
        ax.plot([x0, x1], [y0, y1], color="#f7ead0", linewidth=3.0, zorder=9)
        ax.plot([x0, x1], [y0, y1], color="#b44f38", linewidth=1.1,
                linestyle=(0, (3, 2)), zorder=10)
        ax.annotate("Sección −78 m", ((x0 + x1) / 2, (y0 + y1) / 2),
                    xytext=(-8, 14), textcoords="offset points", color="#8d3728",
                    fontsize=7, weight="bold", zorder=12,
                    bbox={"boxstyle": "round,pad=.16", "fc": PAPER, "ec": "none", "alpha": .9})
    if panel_note:
        ax.text(.985, .035, panel_note, transform=ax.transAxes, ha="right", va="bottom",
                color=PAPER, fontsize=7, weight="bold", zorder=13,
                bbox={"boxstyle": "round,pad=.35", "fc": INK, "ec": "none", "alpha": .93})


def _legend(fig, loc=(.5, .012)):
    handles = [Patch(color=WATER, label="Agua"),
               Patch(color=EMERGED, label="Terreno emergido"),
               Patch(color=LAND, label="Tierra actual"),
               Patch(color=MISSING, label="Sin datos")]
    fig.legend(handles=handles, loc="lower center", bbox_to_anchor=loc,
               ncol=4, frameon=False, fontsize=9, labelcolor=INK)


def render_atlas(prepared_npz, prepare_json, analysis_dir, output_dir):
    """Write overview and two focused comparisons to one new scene run."""
    prepare = strict_json(prepare_json)
    source = strict_json(Path(analysis_dir) / "manifest.json")
    if source.get("scientific_sha256") != prepare.get("analysis_scientific_sha256"):
        raise ValueError("prepared scene and analysis manifest do not match")
    with np.load(prepared_npz, allow_pickle=False) as archive:
        z = archive["elevation_m"].astype(np.float64, copy=False)
        valid = archive["valid_mask"].astype(bool, copy=False)
        lon, lat = archive["lon_deg"], archive["lat_deg"]
    if z.shape != valid.shape or z.shape != (len(lat), len(lon)):
        raise ValueError("prepared grid arrays are not aligned")
    if np.any(~valid):
        raise ValueError("the atlas requires complete valid cell coverage")

    with (Path(analysis_dir) / "anchors.csv").open(encoding="utf-8", newline="") as stream:
        import csv
        anchor_rows = list(csv.DictReader(stream))
    anchors = [(row["island"].title(), (float(row["lon"]), float(row["lat"])))
               for row in anchor_rows]
    with (Path(analysis_dir) / "route.csv").open(encoding="utf-8", newline="") as stream:
        import csv
        route_rows = list(csv.DictReader(stream))
    neck_rows = [row for row in route_rows if row["neck"] == "True"]
    if len(neck_rows) != 1:
        raise ValueError("expected one source route neck flag")
    neck_row = neck_rows[0]
    neck = (float(neck_row["lon"]), float(neck_row["lat"]))
    corridors = prepare["analysis_csv_evidence"]["central_corridor"]
    base_endpoints = corridors["-78"]["endpoints_lonlat"]
    endpoints = [tuple(point) for point in base_endpoints]
    origin = tuple(prepare["projection"]["origin_lonlat"])
    extent, dx, dy = _map_geometry(lon, lat, origin)
    state_by_level = {level: _categorical(z, valid, level) for level in LEVELS}
    plt.rcParams.update({"font.family": "DejaVu Sans", "axes.titlecolor": INK,
                         "figure.facecolor": PAPER, "axes.facecolor": PAPER,
                         "text.color": INK, "savefig.facecolor": PAPER})

    fig, axes = plt.subplots(2, 3, figsize=(15, 8.0), constrained_layout=False)
    fig.subplots_adjust(left=.055, right=.985, top=.87, bottom=.125, hspace=.25, wspace=.15)
    fig.suptitle("BALEARES · EMERGENCIA SOBRE LA REJILLA GEBCO", x=.055, y=.965,
                 ha="left", fontsize=18, weight="bold", color=INK)
    fig.text(.055, .925, "Seis escenarios estáticos · centros nativos de 15″ · z válida > nivel",
             ha="left", fontsize=10, color=MUTED)
    for ax, level in zip(axes.flat, LEVELS):
        ax.imshow(state_by_level[level], cmap=PALETTE, norm=NORM, origin="lower",
                  interpolation="nearest", extent=extent, aspect="equal", zorder=1)
        _decorate(ax, extent, dx, dy, scale_km=50)
        _overlay(ax, origin, anchors, neck, endpoints, show_anchors=True,
                 show_endpoints=False, show_section=False)
        ax.set_title(f"Nivel del mar · {level:+g} m", loc="left", fontsize=10,
                     pad=6, weight="bold")
    _legend(fig)
    fig.text(.055, .047,
             "◇ Collado rasterizado · Anchura central a −120 m: "
             f"{_decimal_km(corridors['-120']['width_km'])}",
             ha="left", fontsize=8.5, color=INK)
    fig.text(.985, .047, "Norte arriba · escala física local · sin interpolación cromática",
             ha="right", fontsize=8, color=MUTED)
    overview = Path(output_dir) / "comparativa.png"
    fig.savefig(overview, dpi=145, bbox_inches="tight")
    plt.close(fig)

    nx, ny = _project_points([neck], origin)[0]
    canal_extent = (nx - 12, nx + 12, ny - 12, ny + 12)
    fig, axes = plt.subplots(1, 2, figsize=(12, 6.8), constrained_layout=False)
    fig.subplots_adjust(left=.075, right=.985, top=.84, bottom=.14, wspace=.18)
    fig.suptitle("EL COLLADO · LA IGUALDAD NO ES TIERRA", x=.075, y=.96,
                 ha="left", fontsize=16, weight="bold", color=INK)
    for ax, level in zip(axes, (-77, -78)):
        ax.imshow(state_by_level[level], cmap=PALETTE, norm=NORM, origin="lower",
                  interpolation="nearest", extent=extent, aspect="equal", zorder=1)
        _decorate(ax, canal_extent, dx, dy, scale_km=5)
        _overlay(ax, origin, [], neck, endpoints, show_anchors=False,
                 show_endpoints=(level == -78), show_section=(level == -78),
                 panel_note=f"{_plate_label(level)} · " +
                 ("SIN CONTINUIDAD ORTOGONAL" if level == -77 else "CONECTADO EN RÁSTER"))
        ax.set_title(f"{level:+g} m · {'desconectado' if level == -77 else 'conectado'}",
                     loc="left", fontsize=10, weight="bold", pad=6)
    _legend(fig, (.5, .058))
    fig.text(.075, .027,
             "Anchura central: " + _decimal_km(corridors["-78"]["width_km"]) + " a −78 m · " +
             _decimal_km(corridors["-120"]["width_km"]) + " a −120 m. "
             "A −77 m el collado vale −77 m: no supera el umbral; la sección solo aparece a −78 m.",
             ha="left", fontsize=8.3, color=INK)
    canal = Path(output_dir) / "canal.png"
    fig.savefig(canal, dpi=165, bbox_inches="tight")
    plt.close(fig)

    cabrera_extent = (
        float(local_km(np.asarray([2.79]), np.asarray([origin[1]]), origin)[0][0]),
        float(local_km(np.asarray([3.17]), np.asarray([origin[1]]), origin)[0][0]),
        float(local_km(np.asarray([origin[0]]), np.asarray([39.02]), origin)[1][0]),
        float(local_km(np.asarray([origin[0]]), np.asarray([39.40]), origin)[1][0]),
    )
    fig, axes = plt.subplots(1, 2, figsize=(12, 6.8), constrained_layout=False)
    fig.subplots_adjust(left=.075, right=.985, top=.84, bottom=.14, wspace=.18)
    fig.suptitle("CABRERA GRAN · UMBRAL DE CONEXIÓN", x=.075, y=.96,
                 ha="left", fontsize=16, weight="bold", color=INK)
    for ax, level in zip(axes, (-38, -39)):
        ax.imshow(state_by_level[level], cmap=PALETTE, norm=NORM, origin="lower",
                  interpolation="nearest", extent=extent, aspect="equal", zorder=1)
        _decorate(ax, cabrera_extent, dx, dy, scale_km=5)
        cabrera_anchor = [item for item in anchors if item[0].lower() == "cabrera"][0]
        _overlay(ax, origin, [cabrera_anchor], neck, endpoints,
                 show_endpoints=False, show_section=False,
                 panel_note=f"{_plate_label(level)} · " +
                 ("SEPARADA" if level == -38 else "UNIDA CON MALLORCA"))
        ax.set_title(f"{level:+g} m · {'separada' if level == -38 else 'unida'}",
                     loc="left", fontsize=10, weight="bold", pad=6)
    _legend(fig, (.5, .058))
    fig.text(.075, .027,
             "Tierra preexistente y celdas que emergen se distinguen por categoría; "
             "los contornos conservan los centros y límites originales de celda.",
             ha="left", fontsize=8.3, color=INK)
    cabrera = Path(output_dir) / "cabrera.png"
    fig.savefig(cabrera, dpi=165, bbox_inches="tight")
    plt.close(fig)
    return {"comparativa": overview, "canal": canal, "cabrera": cabrera}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepared", required=True, type=Path)
    parser.add_argument("--prepare-report", required=True, type=Path)
    parser.add_argument("--analysis-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args(argv)
    for value in (args.prepared, args.prepare_report, args.analysis_dir, args.output_dir):
        if not value.exists():
            parser.error(f"path does not exist: {value}")
    started = perf_counter()
    rendered = render_atlas(args.prepared, args.prepare_report, args.analysis_dir,
                            args.output_dir)
    duration = perf_counter() - started
    atlas_report = {"status": "rendered", "outputs": [path.name for path in rendered.values()],
                    "timing_seconds": duration, "levels_m": list(LEVELS),
                    "scientific_sha256": strict_json(args.prepare_report)["analysis_scientific_sha256"]}
    (args.output_dir / "atlas_report.json").write_text(json.dumps(
        atlas_report, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    print("rendered " + ", ".join(path.name for path in rendered.values()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
