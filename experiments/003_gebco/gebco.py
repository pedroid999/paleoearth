"""003A: local, centre-registered GEBCO subset import. No download code."""
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path, PureWindowsPath
import re
import stat
from zipfile import ZipFile

import numpy as np
from netCDF4 import Dataset

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data/raw/gebco_2026/mallorca_menorca"
OUT = ROOT / "output/003_gebco"
BOUNDS = (2.0, 4.6, 39.0, 40.3)  # west, east, south, north
STEP = 1 / 240
TOL = 3e-6  # degrees, just above half a float32 ULP at 40° N
DOI = "10.5285/4f68d5c7-45eb-f999-e063-7086abc036fa"
CREDIT = "GEBCO Bathymetric Compilation Group 2026 · GEBCO_2026 Grid · NERC EDS British Oceanographic Data Centre NOC"
DOC = "https://www.gebco.net/data-products-gridded-bathymetry-data/gebco2026-grid"
TID = {
    0: "Tierra", 10: "Monohaz", 11: "Multihaz", 12: "Sísmica", 13: "Sonda aislada",
    14: "Sonda ENC", 15: "LiDAR", 16: "Sensor óptico", 17: "Métodos directos combinados",
    40: "Gravimetría satelital", 41: "Interpolación algorítmica", 42: "Isóbatas de cartas",
    43: "Isóbatas ENC", 44: "Fuentes mixtas con gravimetría satelital",
    45: "Gravimetría aérea", 46: "Calado de iceberg varado", 47: "Flotador Argo varado",
    48: "Registrador en animal", 70: "Rejilla previa mixta", 71: "Fuente desconocida",
    72: "Punto de control de interpolación",
}
CHECKS = [
    ("Inca · Mallorca", 2.91093, 39.72110, 1, "https://mapcarta.com/es/17378582"),
    ("Canal", 3.60810833, 39.7312, -1, "https://www.boe.es/buscar/pdf/2016/BOE-A-2016-8512-consolidado.pdf#page=4"),
    ("Alaior · Menorca", 4.13977, 39.93371, 1, "https://mapcarta.com/es/17390196"),
]
EXT = {".nc", ".nc4", ".netcdf"}
LIMIT = 64 * 1024**2


def sources(folder):
    """No extraction. Only bounded NetCDF byte buffers reach libnetcdf."""
    for path in sorted(folder.rglob("*")):
        ext = path.suffix.lower()
        if ext not in EXT | {".zip"} or not path.is_file():
            continue
        if not path.resolve().is_relative_to(folder.resolve()) or path.stat().st_size > LIMIT:
            raise ValueError(f"Ruta externa o fichero >64 MiB: {path.name}")
        buf = path.read_bytes()
        source = dict(file=str(path.relative_to(folder)), sha256=sha256(buf).hexdigest())
        if ext in EXT:
            yield source, buf
            continue
        with ZipFile(BytesIO(buf)) as archive:
            members = []
            for item in archive.infolist():
                name = PureWindowsPath(item.filename)
                if name.anchor or ".." in name.parts or stat.S_ISLNK(item.external_attr >> 16):
                    raise ValueError(f"Ruta ZIP no segura: {item.filename}")
                if name.suffix.lower() in EXT and not item.is_dir():
                    members.append(item)
            if sum(item.file_size for item in members) > LIMIT:
                raise ValueError("ZIP demasiado grande para este recorte")
            for item in members:
                payload = archive.read(item)
                yield dict(source, member=item.filename, member_sha256=sha256(payload).hexdigest()), payload


def attrs(obj):
    return {k: str(obj.getncattr(k)) for k in obj.ncattrs()}


def axis(var, low, high):
    values = np.ma.asarray(var[:], dtype=np.float64)
    if np.ma.is_masked(values) or not np.isfinite(values).all():
        raise ValueError(f"{var.name}: coordenadas ausentes")
    values = values.data
    d = np.diff(values)
    if not (np.all(d > 0) or np.all(d < 0)) or not np.allclose(abs(d), STEP, atol=2*TOL, rtol=0):
        raise ValueError(f"{var.name}: paso o monotonía")
    indices = np.flatnonzero((values > low) & (values < high))
    if len(d) and d[0] < 0:
        indices = indices[::-1]
    expected = low + (np.arange(round((high-low)/STEP)) + 0.5) * STEP
    centers = values[indices]
    if centers.shape != expected.shape or not np.allclose(centers, expected, atol=TOL, rtol=0):
        raise ValueError(f"{var.name}: cobertura o registro de centros incorrecto")
    return centers, indices


def classify(var):
    text = " ".join((var.name, getattr(var, "standard_name", ""), getattr(var, "long_name", "")))
    text = text.lower().replace("_", " ")
    if re.search(r"\btid\b|type identifi|source type", text):
        return "tid"
    if re.search(r"elevation|altitude|height|topograph", text):
        if str(getattr(var, "units", "")).lower() not in ("m", "meter", "meters", "metre", "metres"):
            raise ValueError("No se acredita elevación en metros")
        if getattr(var, "positive", "up").lower() != "up":
            raise ValueError("Sentido vertical incompatible")
        return "elevation"
    return None


def read(folder, bounds=BOUNDS):
    arrays, layers = {}, {}
    west, east, south, north = bounds
    for source, payload in sources(folder):
        with Dataset("subset.nc", memory=payload) as ds:
            info = attrs(ds)
            inventory = {k: dict(dimensions=v.dimensions, shape=v.shape, dtype=str(v.dtype),
                                 attrs=attrs(v)) for k, v in ds.variables.items()}
            summary = " ".join(v for k, v in info.items() if k.lower() in
                               {"title", "id", "product", "source", "doi", "version", "dataset_version"})
            evidence = summary + " " + source.get("member", source["file"])
            years = set(re.findall(r"gebco[ _-]?(20\d\d)", evidence, re.I))
            for name in ("version", "dataset_version"):
                years.update(re.findall(r"\b20\d\d\b", info.get(name, "")))
            if years - {"2026"} or re.search(r"sub[_ -]?ice|under[_ -]?ice|ice[_ -]?base", evidence, re.I):
                raise ValueError(f"Producto incompatible: {evidence}")
            if str(info.get("node_offset", "1")) != "1":
                raise ValueError("Registro no centrado")
            version = ("metadata" if DOI in summary or re.search(r"gebco[ _-]?2026", summary, re.I)
                       else "filename only" if years else "unverified")
            coords = {}
            for v in ds.variables.values():
                if v.ndim != 1:
                    continue
                units = getattr(v, "units", "").lower().replace("_", "")
                if units in ("degreesnorth", "degreenorth", "degreesn", "degreen"):
                    key, edges = "lat", (south, north)
                elif units in ("degreeseast", "degreeeast", "degreese", "degreee"):
                    key, edges = "lon", (west, east)
                else:
                    continue
                if key in coords:
                    raise ValueError(f"Eje ambiguo: {key}")
                coords[key] = (v.dimensions[0], *axis(v, *edges))
            if set(coords) != {"lon", "lat"}:
                raise ValueError(f"Faltan coordenadas geográficas 1D: {source}")
            y, lat, iy = coords["lat"]
            x, lon, ix = coords["lon"]
            if x == y:
                raise ValueError("Se requieren dos dimensiones independientes")
            found = False
            for v in ds.variables.values():
                if v.dimensions not in ((y, x), (x, y)):
                    continue
                key = classify(v)
                if not key:
                    continue
                if key in layers:
                    raise ValueError(f"Capa duplicada: {key}; usa ZIP o ficheros, no ambos")
                for name, vec in (("lon", lon), ("lat", lat)):
                    if name in arrays and not np.allclose(arrays[name], vec, atol=TOL, rtol=0):
                        raise ValueError(f"Capas desalineadas en {name}")
                    if key == "elevation" or name not in arrays:
                        arrays[name] = vec
                v.set_auto_maskandscale(True)
                raw = v[iy, ix] if v.dimensions == (y, x) else v[ix, iy].T
                data = np.ma.masked_invalid(raw)
                mask = np.ma.getmaskarray(data)
                valid = data.compressed()
                if not valid.size and key == "elevation":
                    raise ValueError("No hay elevaciones válidas")
                if key == "tid" and (np.any(valid != np.trunc(valid)) or np.any(abs(valid.astype(float)) > 2**31-1)):
                    raise ValueError("TID no entero o fuera de rango")
                arrays[key] = data.filled(0).astype("<i4" if key == "tid" else "<f8")
                arrays[key + "_mask"] = mask
                layers[key] = dict(**source, variable=v.name, global_attributes=info,
                                   variables=inventory, version_evidence=version,
                                   evidence_text=evidence,
                                   steps_lon_lat=[float(np.mean(np.diff(c))) for c in (lon, lat)],
                                   source_indices_yx=[[int(i[0]), int(i[-1])] for i in (iy, ix)],
                                   missing=int(mask.sum()))
                found = True
            if not found:
                raise ValueError(f"No se reconoce la capa: {inventory}")
    if "elevation" not in layers:
        raise ValueError(f"Falta elevación NetCDF o ZIP en {folder}")
    return arrays, layers


def fingerprints(arrays):
    return {k: dict(shape=list(v.shape), dtype=v.dtype.str,
                    sha256=sha256(v.tobytes(order="C")).hexdigest()) for k, v in arrays.items()}


def control_points(a):
    rows = []
    for name, x, y, sign, url in CHECKS:
        i = int(np.argmin(abs(a["lat"] - y)))
        j = int(np.argmin(abs(a["lon"] - x)))
        z = None if a["elevation_mask"][i, j] else float(a["elevation"][i, j])
        rows.append(dict(name=name, reference=url, lon=x, lat=y, expected_sign=sign,
                         center=[float(a["lon"][j]), float(a["lat"][i])], elevation_m=z,
                         matches=z is not None and bool(z * sign > 0)))
    return rows


def draw(path, a, title, points):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm

    x, y = a["lon"], a["lat"]
    z = np.ma.array(a["elevation"], mask=a["elevation_mask"])
    ratio = 1 / np.cos(np.deg2rad((y[0]+y[-1])/2))
    fig, ax = plt.subplots(figsize=(11, 7.7))
    fig.subplots_adjust(left=.10, right=.95, top=.88, bottom=.19)
    cmap = LinearSegmentedColormap.from_list("relief", [
        (0, "#10264e"), (.37, "#106fa0"), (.499, "#98e1e4"), (.5, "#f5e5ad"),
        (.58, "#a2b36b"), (.74, "#806543"), (1, "#faf3ee")], N=1024)
    cmap.set_bad("#bfbfbf")
    norm = TwoSlopeNorm(0, vmin=min(-1, float(z.min())), vmax=max(1, float(z.max())))
    img = ax.imshow(z, interpolation="nearest", origin="lower", aspect=ratio, norm=norm,
                    cmap=cmap, extent=(x[0]-STEP/2, x[-1]+STEP/2, y[0]-STEP/2, y[-1]+STEP/2))
    if z.min() < 0 < z.max():
        ax.contour(x, y, z, levels=[0], colors="#172327", linewidths=.72)
    for p in points:
        ax.plot(p["lon"], p["lat"], "o", ms=5, mec="white", mfc="#172327")
        ax.annotate(p["name"], (p["lon"], p["lat"]), xytext=(0, 7),
                    textcoords="offset points", ha="center",
                    bbox=dict(fc="white", alpha=.85, ec="none", pad=2))
    ax.set(title=title, xlabel="Longitud (° E)", ylabel="Latitud (° N)")
    ax.ticklabel_format(useOffset=False)
    ax.grid(alpha=.15)
    fig.colorbar(img, ax=ax, shrink=.88, pad=.03, label="Elevación (m)")
    fig.text(.10, .088, "Norte arriba   /   Línea oscura: 0 m   /   Gris: sin datos", fontsize=9)
    fig.text(.10, .054, CREDIT, fontsize=9)
    fig.text(.10, .028, "https://doi.org/" + DOI, fontsize=9)
    fig.savefig(path, dpi=145)
    plt.close(fig)


def run(folder=RAW, output=OUT, bounds=BOUNDS, *, synthetic=False):
    a, layers = read(folder, bounds)
    if not synthetic and any("synthetic" in v["evidence_text"].lower() for v in layers.values()):
        raise ValueError("No se admite un fichero sintético como producto real")
    second, provenance = read(folder, bounds)
    hashes = fingerprints(a)
    if hashes != fingerprints(second) or layers != provenance:
        raise ValueError("Resultados inestables al releer los originales")
    x, y = a["lon"], a["lat"]
    valid = a["elevation"][~a["elevation_mask"]]
    points = [] if synthetic else control_points(a)
    report = dict(
        target="GEBCO_2026 Global", synthetic=synthetic, imported_utc=datetime.now(timezone.utc).isoformat(),
        version="2026" if not synthetic and all(v["version_evidence"] == "metadata"
                                               for v in layers.values()) else None,
        attribution=CREDIT, doi=DOI, documentation=DOC, portal="https://download.gebco.net/",
        requested_wesn=bounds, effective_wesn=[float(x[0]-STEP/2), float(x[-1]+STEP/2),
                                              float(y[0]-STEP/2), float(y[-1]+STEP/2)],
        step_degrees=STEP, tolerance_degrees=TOL, shape=a["elevation"].shape,
        cells=int(a["elevation"].size), orientation="Z[lat S->N, lon W->E], cell centres",
        units=dict(lat="degrees_north", lon="degrees_east", elevation="m up", tid="category"),
        datum="WGS84 assumed; nominal MSL, heterogeneous vertical sources",
        masks="True = missing (CF fill, invalid range or non-finite); storage placeholder 0",
        layers=layers, arrays=hashes, range_m=[float(valid.min()), float(valid.max())],
        tid_status="pending", point_checks=points, source_reread=True)
    if "tid" in a:
        values, counts = np.unique(a["tid"][~a["tid_mask"]], return_counts=True)
        report.update(tid_status="present", tid_known={}, tid_unknown={})
        for v, n in zip(values.tolist(), counts.tolist()):
            if v in TID:
                report["tid_known"][str(v)] = dict(label=TID[v], count=n)
            else:
                report["tid_unknown"][str(v)] = n
    title = "SINTÉTICO · Prueba de importación" if synthetic else "Mallorca y Menorca · Control 003A"
    if not synthetic and any(v["version_evidence"] != "metadata" for v in layers.values()):
        title += " · Versión por confirmar"
    if not synthetic and not all(p["matches"] for p in points):
        title += " · Revisar signos"
    dest = output / (("synthetic_" if synthetic else "import_") +
                     datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ"))
    dest.mkdir(parents=True, exist_ok=False)
    np.savez_compressed(dest / "grid.npz", **a)
    with np.load(dest / "grid.npz", allow_pickle=False) as saved:
        if fingerprints(saved) != hashes:
            raise ValueError("No coincide el NPZ")
    draw(dest / "control.png", a, title, points)
    (dest / "manifest.json").write_text(json.dumps(report, indent=2, ensure_ascii=False,
                                                  allow_nan=False) + "\n", encoding="utf-8")
    return dest, report


if __name__ == "__main__":
    try:
        path, report = run()
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    print(path)
    print({k: (v["version_evidence"], v["missing"]) for k, v in report["layers"].items()})
    print({k: report[k] for k in ("range_m", "tid_status", "tid_known", "tid_unknown", "point_checks")
           if k in report})
