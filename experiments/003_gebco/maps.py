"""Diagnostic geographic figures. Native pixel edges, no interpolated heights."""
import math
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
import numpy as np

from channel import R
from gebco import CREDIT, DOI, BOUNDS, TID

WATER, NEW, LAND, NODATA = "#c2e2f2", "#e7b369", "#21685b", "#9f97a8"
NECK, ROUTE, CUT = "#fb345a", "#583394", "#15283e"
CLASSES = ["Agua", "Tierra nueva", "Tierra a 0 m", "Ausente"]
COLORS = [WATER, NEW, LAND, NODATA]


def finish(fig, folder, name, handles=(), columns=4):
    if handles:
        fig.legend(handles=handles, loc="lower center", bbox_to_anchor=(.5, .069),
                   ncol=columns, frameon=False, fontsize=9)
    fig.text(.5, .023, f"{CREDIT}\nDOI: {DOI}   ·   Escenarios geométricos, sin fechas   ·   No apto para navegación",
             fontsize=8, ha="center", color="#3a5164")
    fig.savefig(folder / (name + ".png"), dpi=145)
    plt.close(fig)


def raster(ax, a, level, title, extent=BOUNDS, km=25, categorical=None):
    if categorical is None:
        z = a["elevation"]
        codes = np.select([a["elevation_mask"], z > 0, z > level], [3, 2, 1], 0)
        palette = COLORS
    else:
        codes, palette = categorical
    w, e, s, n = extent
    cosine = math.cos(math.radians((s+n)/2))
    ax.imshow(codes, origin="lower", extent=BOUNDS, interpolation="nearest",
              aspect=1/cosine, cmap=ListedColormap(palette), vmin=0, vmax=len(palette)-1)
    ax.set(xlim=(w, e), ylim=(s, n))
    ax.set_title(title, fontsize=11, loc="left", weight="bold", color=CUT)
    ax.tick_params(labelsize=8, length=2)
    ax.locator_params(axis="both", nbins=5)
    x = w + .045*(e-w)
    y = s + .065*(n-s)
    width = math.degrees(km*1000/(R*cosine))
    ax.plot([x, x+width], [y, y], color="white", lw=4)
    ax.plot([x, x+width], [y, y], color=CUT, lw=2)
    label = dict(fontsize=8, ha="center", bbox=dict(fc="white", ec="none", alpha=.85, pad=1))
    ax.text(x+width/2, y+.018*(n-s), f"{km} km", **label)
    ax.text(.95, .91, "N ↑", transform=ax.transAxes, **label)


def line(color, text, marker=None, style="-"):
    return Line2D([], [], linewidth=2, marker=marker, color=color, linestyle=style, label=text)


def comparison(a, data, folder):
    fig, axs = plt.subplots(2, 3, figsize=(14, 8))
    fig.suptitle("Mallorca y Menorca   /   Superficie seca a distintas cotas (m) · ° E, ° N", fontsize=16)
    fig.subplots_adjust(left=.05, right=.985, bottom=.16, top=.9, wspace=.18, hspace=.23)
    event = data["connections"][0]
    for ax, level in zip(axs.flat, [0, event["disconnected_m"], event["connected_m"], -120, -140]):
        raster(ax, a, level, f"{level} m")
        for p in data["anchors"]:
            ax.plot(p["lon"], p["lat"], "o", ms=5, mfc="white", mec=CUT)
    ax = axs.flat[-1]
    raster(ax, a, 0, "Cabrera Gran · detalle a 0 m", (2.86, 3.04, 39.09, 39.185), 2)
    p = data["anchors"][2]
    ax.plot(p["lon"], p["lat"], "o", ms=7, mfc="white", mec=CUT)
    legend = [Patch(color=c, label=l) for c, l in zip(COLORS, CLASSES)]
    finish(fig, folder, "comparison", legend+[line(CUT, "Ancla", "o", "None")], 5)


def corridor(a, data, folder):
    fig, axs = plt.subplots(1, 2, figsize=(13, 7))
    fig.subplots_adjust(left=.06, right=.98, bottom=.19, top=.87, wspace=.2)
    fig.suptitle("Sección local fija   /   Canal de Menorca · ° E, ° N", fontsize=16)
    route = data["route"]
    p = next(v for v in route if v["neck"])
    for ax, level, span in zip(axs, (data["connections"][0]["connected_m"], -120), (.10, .31)):
        box = (p["lon"]-span, p["lon"]+span, p["lat"]-.65*span, p["lat"]+.65*span)
        cuts = [v for v in data["corridor"] if v["level_m"] == level]
        width = cuts[0]["width_m"]
        text = f"{width/1000:.2f} km" if width is not None else "sin anchura cerrada"
        raster(ax, a, level, f"{level} m · {text}", box, 2 if span < .2 else 10)
        ax.plot([v["lon"] for v in route], [v["lat"] for v in route], color=ROUTE, lw=1.6)
        for v in reversed(cuts):
            main = v["offset_m"] == v["angle_delta_deg"] == 0
            if v["observed_m"] is not None:
                ax.plot([v["lon0"], v["lon1"]], [v["lat0"], v["lat1"]],
                        "o-" if main else "--", color=CUT, markerfacecolor="white",
                        markersize=6, lw=2.2 if main else 1, alpha=1 if main else .65)
        ax.plot(p["lon"], p["lat"], "o", mfc=NECK, mec="white", ms=8)
    finish(fig, folder, "corridor", [line(ROUTE, "Ruta testigo"),
           line(CUT, "Sección y extremos", "o"), line(NECK, "Cuello", "o", "None"),
           line(CUT, "Variantes", style="--")])


def tid(a, data, folder):
    p = next(v for v in data["route"] if v["neck"])
    extent = (3.26, 4.04, 39.56, 40.12)
    values, codes = np.unique(a["tid"][~a["tid_mask"]], return_inverse=True)
    colors = list(plt.get_cmap("tab20")(np.linspace(0, .95, len(values))))
    image = np.full(a["tid"].shape, len(values))
    image[~a["tid_mask"]] = codes.ravel()
    fig, ax = plt.subplots(figsize=(11, 8))
    fig.subplots_adjust(left=.07, right=.7, top=.92, bottom=.13)
    raster(ax, a, 0, "Procedencia GEBCO · TID   /   ° E, ° N", extent, 10, (image, colors+[NODATA]))
    ax.contour(a["lon"], a["lat"], np.ma.array(a["elevation"], mask=a["elevation_mask"], copy=True),
               levels=[0], colors="white", linewidths=.9)
    ax.plot([v["lon"] for v in data["route"]], [v["lat"] for v in data["route"]], color=CUT, lw=2)
    ax.plot(p["lon"], p["lat"], "o", ms=8, mfc=NECK, mec="white")
    legend = [Patch(color=c, label=f"{k} · {TID.get(k,'Sin catalogar')}") for k,c in zip(values, colors)]
    legend.extend([Patch(color=NODATA, label="TID ausente"), line(CUT, "Ruta"),
                   line(NECK, "Cuello", "o", "None"), line("#aaa", "Costa 0 m (blanca)")])
    ax.legend(handles=legend, loc="center left", bbox_to_anchor=(1, .5), frameon=False, fontsize=9)
    finish(fig, folder, "tid")


def curve(data, folder):
    fig, ax = plt.subplots(figsize=(11, 6))
    fig.subplots_adjust(left=.11, right=.96, bottom=.25, top=.89)
    rows = data["levels"]
    x = [r["level_m"] for r in rows]
    ax.plot(x, [r["dry_km2"] for r in rows], lw=2.5, color=LAND, label="Total del recorte")
    ax.plot(x, [r["union_km2"] for r in rows], lw=1.6, color=NEW, ls="--", label="Unión de anclas")
    for item, name in zip(data["connections"][:2], ("Mallorca–Menorca y Menorca–Cabrera", "Mallorca–Cabrera")):
        v = item["connected_m"]
        ax.axvline(v, ls=":", color=CUT)
        ax.text(v, .97, f"{name}\n{v} m", ha="center", va="top", fontsize=9,
                transform=ax.get_xaxis_transform(), bbox=dict(fc="white", ec="none", alpha=.9))
    ax.set(xlim=(0, x[-1]), xlabel="Nivel relativo (m) · descenso →", ylabel="Área horizontal (km²)",
           title="Área emergida y primer nivel entero conectado · 4 vecinos")
    ax.grid(alpha=.22)
    ax.legend(loc="lower right")
    finish(fig, folder, "area_curve")


def plot_all(a, data, folder):
    comparison(a, data, folder)
    corridor(a, data, folder)
    tid(a, data, folder)
    curve(data, folder)
