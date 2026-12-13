"""Validated Gulf of Lion reader built on the existing local 003A importer."""
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments/003_gebco"))
import gebco

BOUNDS = (2.0, 6.0, 41.5, 44.5)
SHAPE = (720, 960)
STEP = 1 / 240
TOL = gebco.TOL
DOI = "10.5285/4f68d5c7-45eb-f999-e063-7086abc036fa"


def load_crop(folder):
    arrays, layers = gebco.read(Path(folder), BOUNDS)
    if set(layers) != {"elevation", "tid"}:
        raise ValueError("Gulf of Lion requires both GEBCO 2026 elevation and TID")
    if arrays["elevation"].shape != SHAPE or arrays["tid"].shape != SHAPE:
        raise ValueError(f"unexpected crop shape; expected {SHAPE}")
    if arrays["lat"].shape != (SHAPE[0],) or arrays["lon"].shape != (SHAPE[1],):
        raise ValueError("unexpected 1D coordinate shape")
    expected_lon = BOUNDS[0] + (np.arange(SHAPE[1]) + .5) * STEP
    expected_lat = BOUNDS[2] + (np.arange(SHAPE[0]) + .5) * STEP
    if (not np.allclose(arrays["lon"], expected_lon, atol=TOL, rtol=0)
            or not np.allclose(arrays["lat"], expected_lat, atol=TOL, rtol=0)):
        raise ValueError("crop coordinates are not the requested native cell centres")
    for name, layer in layers.items():
        attrs = layer["global_attributes"]
        title = attrs.get("title", "")
        doi = attrs.get("id", "") + " " + attrs.get("identifier_product_doi", "")
        doi_ok = DOI in doi or (name == "tid" and DOI[:-1] in doi)
        if (layer["version_evidence"] != "metadata" or "GEBCO_2026" not in title
                or not doi_ok or float(attrs.get("node_offset", "nan")) != 1.0):
            raise ValueError(f"{name} lacks verified GEBCO 2026 source metadata")
    elevation = arrays["elevation"]
    if not np.isfinite(elevation[~arrays["elevation_mask"]]).all():
        raise ValueError("valid elevation contains non-finite values")
    if not np.any((elevation == 0) & ~arrays["elevation_mask"]):
        raise ValueError("source must retain valid zero-metre cells separately from missing cells")
    valid_tid = arrays["tid"][~arrays["tid_mask"]]
    if not np.all(valid_tid == np.trunc(valid_tid)) or np.any(valid_tid < 0) or np.any(valid_tid > 127):
        raise ValueError("TID source contains an invalid category")
    return arrays, layers, gebco.fingerprints(arrays)
