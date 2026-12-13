"""Compose deterministic Spanish overlays and native-cell inset maps."""

import argparse
from datetime import datetime, timezone
import csv
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from time import perf_counter

from overlay import FONT_BOLD, FONT_REGULAR, composite_frame
from render_cache import _read_png, configuration_digest, validate_resume
from source_validation import sha256, verify_reference


def _atomic_json(path, value):
    path = Path(path)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                     prefix=f".{path.name}.", suffix=".tmp",
                                     delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(json.dumps(value, indent=2, allow_nan=False) + "\n")
        stream.flush()
    temporary.replace(path)


def _arguments():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", type=Path, required=True)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--levels", required=True)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--composition-dir", default="composites")
    known, _ = parser.parse_known_args(sys.argv[1:])
    return known


def composite_states(repo_root, run_dir, requested_levels, *, resume=False,
                     composition_dir="composites"):
    started = perf_counter()
    root, run = Path(repo_root).resolve(), Path(run_dir).resolve()
    if (run / "manifest.json").exists():
        raise ValueError("closed run cannot be recomposed")
    verify_reference(root)
    sequence = json.loads((run / "sequence.json").read_text(encoding="utf-8"))
    render_session = json.loads((run / "render_state.json").read_text(encoding="utf-8"))
    if render_session.get("status") != "in_progress":
        raise ValueError("physical render session is not open")
    sys.path.insert(0, str(root / "experiments/003_gebco/blender_003d"))
    from analysis import _load_inputs
    arrays, _, _, _, _ = _load_inputs(root)
    with (run / "timeline.csv").open(encoding="utf-8", newline="") as stream:
        timeline = list(csv.DictReader(stream))
    rows_by_level = {}
    for row in timeline:
        rows_by_level.setdefault(int(row["level_m"]), []).append(row)
    spans = {int(span["level_m"]): span for span in sequence["level_spans"]}
    order = [int(span["level_m"]) for span in sequence["level_spans"]]
    if requested_levels != [level for level in order if level in requested_levels]:
        raise ValueError("composite levels must follow timeline order without duplicates")
    renderer_hash = sha256(Path(__file__).with_name("render_states.py"))
    overlay_hash = sha256(Path(__file__).with_name("overlay.py"))
    cache_hash = sha256(Path(__file__).with_name("render_cache.py"))
    font_hashes = {FONT_REGULAR.name: sha256(FONT_REGULAR), FONT_BOLD.name: sha256(FONT_BOLD)}
    grid_npz = root / "output/003_gebco/import_20261212T232747_160946Z/grid.npz"
    analysis_csv = root / "output/003_gebco/analysis_20261212T235959_696623Z/levels.csv"
    output_root = run / composition_dir
    if output_root.exists() and not resume:
        raise FileExistsError("composites already exist; explicit resume or a new composition directory is required")
    output_root.mkdir(parents=True, exist_ok=True)
    completed = set()
    for state_dir in (path for path in output_root.iterdir() if path.is_dir()):
        try:
            level = int(state_dir.name.removeprefix("level_").removesuffix("m"))
        except ValueError as exc:
            raise ValueError(f"unexpected composite state folder {state_dir.name}") from exc
        if not resume:
            raise ValueError("existing composite output requires explicit resume")
        metadata_path = state_dir / "composite.json"
        image_path = state_dir / "composite.png"
        if not metadata_path.is_file() or not image_path.is_file():
            raise ValueError("partial composite state is incomplete")
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        config = metadata.get("configuration")
        if not isinstance(config, dict):
            raise ValueError("composite metadata lacks its configuration")
        validate_resume(image_path, metadata, config, resume_requested=True)
        if metadata.get("level_m") != level:
            raise ValueError("composite level metadata differs from folder")
        completed.add(level)

    for level in requested_levels:
        physical_dir = run / "physical_states" / f"level_{level:+04d}m"
        physical_path = physical_dir / "render.png"
        physical_metadata = json.loads((physical_dir / "state.json").read_text(encoding="utf-8"))
        physical_config = physical_metadata["configuration"]
        if (physical_config.get("renderer_sha256") != renderer_hash
                or physical_config.get("scene_blend_sha256") != sha256(run / "PaleoEarth-003D.blend")
                or physical_config.get("timeline_sha256") != sha256(run / "timeline.csv")
                or physical_config.get("sequence_sha256") != sha256(run / "sequence.json")):
            raise ValueError(f"physical render is stale for {level} m")
        validate_resume(physical_path, physical_metadata, physical_config, resume_requested=True)
        config = {
            "schema": "paleoearth.003d-editorial-composite/v1",
            "level_m": level,
            "frame": int(spans[level]["start_frame"]),
            "physical_png_sha256": physical_metadata["image_sha256"],
            "physical_config_sha256": physical_metadata["configuration_sha256"],
            "overlay_sha256": overlay_hash,
            "render_cache_sha256": cache_hash,
            "renderer_sha256": renderer_hash,
            "sequence_sha256": sha256(run / "sequence.json"),
            "timeline_sha256": sha256(run / "timeline.csv"),
            "grid_npz_sha256": sha256(grid_npz),
            "analysis_levels_csv_sha256": sha256(analysis_csv),
            "font_sha256": font_hashes,
            "dimensions": [1920, 1080],
        }
        level_dir = output_root / f"level_{level:+04d}m"
        if level_dir.exists():
            if not resume:
                raise FileExistsError(f"composite cache requires explicit resume: {level_dir}")
            metadata = json.loads((level_dir / "composite.json").read_text(encoding="utf-8"))
            validate_resume(level_dir / "composite.png", metadata, config, resume_requested=True)
            if metadata.get("level_m") != level:
                raise ValueError("composite cache level mismatch")
            completed.add(level)
            continue
        if level in completed:
            raise ValueError(f"composite registry lists missing level {level}")
        temporary = output_root / f".{level_dir.name}.{os.getpid()}.partial"
        if temporary.exists():
            raise FileExistsError(f"partial composite exists and will not be overwritten: {temporary}")
        temporary.mkdir()
        row = rows_by_level[level][0]
        if (int(row["frame"]) != config["frame"]
                or int(row["render_level_m"]) != level):
            raise ValueError(f"timeline/composite state mismatch at {level} m")
        visual = composite_frame(physical_path, row, physical_metadata["camera_points_px"],
                                 sequence, arrays, temporary / "composite.png")
        dims = _read_png(temporary / "composite.png")
        if dims != [1920, 1080]:
            raise ValueError(f"composite dimensions differ at {level} m")
        metadata = {
            "schema": "paleoearth.003d-composite-state/v1",
            "status": "composited",
            "level_m": level,
            "frame": config["frame"],
            "time_s": (config["frame"] - 1) / 24,
            "configuration": config,
            "configuration_sha256": configuration_digest(config),
            "dimensions": dims,
            "image_sha256": sha256(temporary / "composite.png"),
            "labels": visual["copy"],
            "inset_pair": visual["inset_pair"],
            "inset_point": visual["inset_point"],
        }
        _atomic_json(temporary / "composite.json", metadata)
        temporary.replace(level_dir)
        completed.add(level)
        if len(completed) % 10 == 0:
            _atomic_json(run / "composite_progress.json", {
                "status": "in_progress", "completed_levels": sorted(completed, reverse=True),
                "updated_utc": datetime.now(timezone.utc).isoformat(),
            })
    _atomic_json(run / "composite_progress.json", {
        "status": "in_progress", "completed_levels": sorted(completed, reverse=True),
        "last_batch": requested_levels,
        "timing_seconds": perf_counter() - started,
        "updated_utc": datetime.now(timezone.utc).isoformat(),
    })
    print(f"composited {len(requested_levels)} states; "
          f"{len(completed)} cached; {perf_counter() - started:.2f}s")


def main():
    args = _arguments()
    levels = [int(part.strip()) for part in args.levels.split(",") if part.strip()]
    if not levels or len(set(levels)) != len(levels):
        raise ValueError("--levels must be non-empty unique integer levels")
    composite_states(args.repo_root, args.run_dir, levels,
                     resume=args.resume, composition_dir=args.composition_dir)


if __name__ == "__main__":
    main()
