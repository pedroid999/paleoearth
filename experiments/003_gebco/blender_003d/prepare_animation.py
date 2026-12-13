"""Verify native data and prepare a reproducible 720-frame D sequence."""

import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
from time import perf_counter

from analysis import analyze_reference
from render_cache import configuration_digest
from timeline import FPS, EXPECTED_FRAMES, build_timeline, level_spans


def _atomic_text(path, contents):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                     prefix=f".{path.name}.", suffix=".tmp",
                                     delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(contents)
        stream.flush()
    temporary.replace(path)


def prepare(repo_root, output_dir):
    started = perf_counter()
    root = Path(repo_root).resolve()
    run = Path(output_dir).resolve()
    run.mkdir(parents=True, exist_ok=True)
    if any(run.iterdir()):
        raise FileExistsError(f"refusing to reuse non-empty run directory {run}")
    analysis = analyze_reference(root)
    rows = build_timeline(analysis["levels"])
    spans = level_spans(rows)
    if len(rows) != EXPECTED_FRAMES or len(spans) != 121:
        raise ArithmeticError("prepared schedule does not contain 121 levels and 720 frames")
    fieldnames = list(rows[0])
    timeline_path = run / "timeline.csv"
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="", dir=run,
                                     prefix=".timeline.", suffix=".tmp", delete=False) as stream:
        temporary = Path(stream.name)
        writer = csv.DictWriter(stream, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        stream.flush()
    temporary.replace(timeline_path)

    config_base = {
        "scene_sha256": analysis["provenance"]["blend_sha256"],
        "render_engine": "CYCLES",
        "render_device": "CPU",
        "resolution": [1920, 1080],
        "resolution_percentage": 100,
        "camera": "Camera · oblique",
        "samples": 20,
        "fps": FPS,
        "vertical_exaggeration": 3.0,
        "view_transform": "AgX",
        "look": "AgX - Medium High Contrast",
    }
    render_configs = []
    for span in spans:
        config = {**config_base, "level_m": span["level_m"]}
        render_configs.append({**span, "configuration": config,
                               "configuration_sha256": configuration_digest(config),
                               "render_reference": f"level_{span['level_m']:+04d}m.png"})
    sequence = {
        "schema": "paleoearth.003d-sequence/v1",
        "status": "prepared",
        "frame_rate": FPS,
        "frame_count": EXPECTED_FRAMES,
        "duration_seconds": EXPECTED_FRAMES / FPS,
        "vertical_exaggeration": 3.0,
        "scientific_sha256": analysis["scientific_sha256"],
        "reference_blend_sha256": analysis["provenance"]["blend_sha256"],
        "corrected_prepared_npz_sha256": analysis["provenance"]["prepared_npz_sha256"],
        "origin_lonlat": analysis["origin_lonlat"],
        "step_degrees": analysis["step_degrees"],
        "level_spans": spans,
        "render_configs": render_configs,
        "geographic_points": analysis["geographic_points"],
        "thresholds_4_neighbor": analysis["thresholds_4_neighbor"],
    }
    _atomic_text(run / "sequence.json", json.dumps(sequence, indent=2, allow_nan=False) + "\n")
    verification = {
        "schema": "paleoearth.003d-verification/v1",
        "status": "prepared",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "provenance": analysis["provenance"],
        "scientific_sha256": analysis["scientific_sha256"],
        "grid_shape": analysis["grid_shape"],
        "step_degrees": analysis["step_degrees"],
        "levels_independently_recomputed": len(analysis["levels"]),
        "spherical_area_and_gain_checks": "all levels match levels.csv within 1e-8 km2 absolute tolerance",
        "four_neighbor_bfs_states_checked": len(analysis["levels"]) * 3,
        "thresholds_4_neighbor": analysis["thresholds_4_neighbor"],
        "witnesses": analysis["witnesses"],
        "timeline_rows": len(rows),
        "timeline_duration_seconds": len(rows) / FPS,
        "milestone_frames": {str(span["level_m"]): span["start_frame"] for span in spans
                              if span["level_m"] in (0, -38, -39, -77, -78, -120)},
        "timing_seconds": perf_counter() - started,
    }
    _atomic_text(run / "verification.json", json.dumps(verification, indent=2, allow_nan=False) + "\n")
    return verification


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    report = prepare(args.repo_root, args.output_dir)
    print(f"prepared {report['timeline_rows']} frames at {FPS} fps; "
          f"verified {report['levels_independently_recomputed']} levels; "
          f"{report['timing_seconds']:.2f}s")


if __name__ == "__main__":
    main()
