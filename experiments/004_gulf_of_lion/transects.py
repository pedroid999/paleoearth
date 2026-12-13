"""Freeze pre-comparison, modern-reference section endpoints."""
from datetime import datetime, timezone
import json
from pathlib import Path

import numpy as np

from prepare_g1 import DEEP_SEEDS, LAND_CONTROLS

RADIUS_M = 6_371_008.8
CANDIDATES = {
    "roussillon_east": {
        "start": (2.82, 42.70), "end": (4.30, 42.70),
        "rationale_es": "Sección aproximadamente normal a la llanura litoral del Rosellón; termina en mar abierto.",
    },
    "languedoc_sse": {
        "start": (3.55, 43.53), "end": (4.30, 42.10),
        "rationale_es": "Sección SSE desde la llanura del Languedoc hasta mar abierto.",
    },
    "camargue_south": {
        "start": (4.65, 43.77), "end": (4.65, 42.15),
        "rationale_es": "Sección hacia el sur por el delta actual del Ródano y su plataforma marina.",
    },
}
OFFSETS_M = (0, -5000, 5000)


def _component(mask, seed):
    if not mask[seed]:
        raise ValueError(f"Reference seed is not in the requested mask: {seed}")
    found = {seed}
    queue = [seed]
    for row, col in queue:
        for dr, dc in ((0, 1), (1, 0), (0, -1), (-1, 0)):
            cell = row + dr, col + dc
            if (0 <= cell[0] < mask.shape[0] and 0 <= cell[1] < mask.shape[1]
                    and mask[cell] and cell not in found):
                found.add(cell)
                queue.append(cell)
    return found


def _sample(arrays, point):
    lon, lat = point
    row = int(np.abs(arrays["lat"] - lat).argmin())
    col = int(np.abs(arrays["lon"] - lon).argmin())
    if arrays["elevation_mask"][row, col]:
        raise ValueError(f"Section endpoint is masked: {(lon, lat)}")
    tid = None if arrays["tid_mask"][row, col] else int(arrays["tid"][row, col])
    return {"requested_lon": lon, "requested_lat": lat,
            "row": row, "col": col,
            "lon": float(arrays["lon"][col]), "lat": float(arrays["lat"][row]),
            "elevation_m": float(arrays["elevation"][row, col]), "tid": tid}


def _offset_pair(start, end, offset_m):
    lon1, lat1 = start
    lon2, lat2 = end
    mid_lat = np.radians((lat1 + lat2) / 2)
    dx = (lon2 - lon1) * np.cos(mid_lat)
    dy = lat2 - lat1
    norm = float(np.hypot(dx, dy))
    if norm == 0:
        raise ValueError("Section endpoints must be distinct")
    nx, ny = -dy / norm, dx / norm
    dlat = offset_m * ny / RADIUS_M * 180 / np.pi
    dlon = offset_m * nx / RADIUS_M * 180 / np.pi / np.cos(mid_lat)
    return (lon1 + dlon, lat1 + dlat), (lon2 + dlon, lat2 + dlat)


def freeze_sections(arrays, fingerprints, destination):
    """Validate all nine sections at 0 m, then persist an immutable selection record."""
    valid = ~arrays["elevation_mask"]
    elevation = arrays["elevation"]
    dry0 = valid & (elevation > 0)
    wet0 = valid & (elevation <= 0)
    land = [_sample(arrays, point) for point in LAND_CONTROLS.values()]
    seas = [_sample(arrays, point) for point in DEEP_SEEDS.values()]
    land_component = _component(dry0, (land[0]["row"], land[0]["col"]))
    sea_component = _component(wet0, (seas[0]["row"], seas[0]["col"]))
    if any((p["row"], p["col"]) not in land_component for p in land):
        raise ValueError("The three continental anchors do not share one modern dry component")
    if any((p["row"], p["col"]) not in sea_component for p in seas):
        raise ValueError("The deep-water seeds do not share one modern wet component")

    sections = []
    for name, config in CANDIDATES.items():
        for offset in OFFSETS_M:
            start_xy, end_xy = _offset_pair(config["start"], config["end"], offset)
            start, end = _sample(arrays, start_xy), _sample(arrays, end_xy)
            start_cell, end_cell = (start["row"], start["col"]), (end["row"], end["col"])
            if start["elevation_m"] <= 0 or start_cell not in land_component:
                raise ValueError(f"Section start is not anchored dry at 0 m: {name}/{offset}")
            if end["elevation_m"] > -120 or end_cell not in sea_component:
                raise ValueError(f"Section end is not seeded marine below -120 m: {name}/{offset}")
            sections.append({
                "id": f"{name}_{'center' if offset == 0 else 'offset_minus' if offset < 0 else 'offset_plus'}",
                "parent": name,
                "offset_m": offset,
                "rationale_es": config["rationale_es"],
                "start": start,
                "end": end,
                "selection_checks": {
                    "strictly_dry_at_0m": True,
                    "connected_to_mainland_anchor_at_0m_4n": True,
                    "endpoint_below_minus_120m": True,
                    "connected_to_deep_seed_at_0m_4n": True,
                },
            })
    record = {
        "status": "frozen_before_level_comparison",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "selection_rule": "Endpoints chosen and validated only against the modern 0 m raster; no lowered-level result was computed or consulted.",
        "source_fingerprints": fingerprints,
        "land_anchor_component_cells": len(land_component),
        "deep_seed_component_cells": len(sea_component),
        "offset_policy": "Three fixed parallel sections per candidate: centre and ±5000 m in local tangent-plane normal direction; endpoint cells snap to native cell centres.",
        "sections": sections,
    }
    destination = Path(destination)
    if destination.exists():
        raise FileExistsError(destination)
    destination.write_text(json.dumps(record, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    return record
