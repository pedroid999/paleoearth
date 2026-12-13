"""Render exact discrete timeline states, with fail-closed explicit resume."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from time import perf_counter

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from render_cache import _read_png, configuration_digest, validate_resume, validate_session


FPS = 24
VERTICAL_EXAGGERATION = 3.0
RESOLUTION = (1920, 1080)
EXPECTED_REFERENCE_BLEND_SHA256 = "5e5182d016aacf69a7ee592d1fbec84298b443b13b070f212c4c6215b9b705a1"
WATER_OBJECT = "Water plane · driven sea level"
CAMERA_NAME = "Camera · oblique"
REQUIRED_VERSION = "5.3.1"


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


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
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--levels", required=True,
                        help="comma-separated integer sea levels in timeline order")
    parser.add_argument("--resume", action="store_true")
    return parser.parse_args(sys.argv[sys.argv.index("--") + 1:])


def _matrix_tuple(matrix):
    return tuple(round(float(value), 12) for row in matrix for value in row)


def _world_xy(lon, lat, origin):
    import math
    radius = 6_371_008.8
    lon0, lat0 = origin
    return (radius * math.cos(math.radians(lat0)) * math.radians(lon - lon0) / 1000,
            radius * math.radians(lat - lat0) / 1000)


def _camera_points(sequence, scene):
    camera = scene.camera
    if camera is None or camera.name != CAMERA_NAME:
        raise ValueError(f"expected stable scene camera {CAMERA_NAME!r}")
    result = {}
    for point in sequence["geographic_points"]:
        x, y = _world_xy(float(point["lon"]), float(point["lat"]),
                         sequence["origin_lonlat"])
        z = float(point["elevation_m"]) / 1000 * VERTICAL_EXAGGERATION
        normalized = world_to_camera_view(scene, camera, Vector((x, y, z)))
        result[point["name"]] = [float(normalized.x * RESOLUTION[0]),
                                 float((1 - normalized.y) * RESOLUTION[1]),
                                 float(normalized.z)]
    return result


def _save_render_state(run, state):
    state["updated_utc"] = datetime.now(timezone.utc).isoformat()
    _atomic_json(run / "render_state.json", state)


def render_states(run_dir, requested_levels, resume=False):
    started = perf_counter()
    run = Path(run_dir).resolve()
    if bpy.app.version_string != REQUIRED_VERSION:
        raise ValueError(f"requires Blender {REQUIRED_VERSION}, got {bpy.app.version_string}")
    if (run / "manifest.json").exists():
        raise ValueError("closed render directory cannot be changed")
    scene = bpy.context.scene
    sequence_path, timeline_path, blend_path = (run / "sequence.json", run / "timeline.csv",
                                                run / "PaleoEarth-003D.blend")
    sequence = json.loads(sequence_path.read_text(encoding="utf-8"))
    build_report = json.loads((run / "build_report.json").read_text(encoding="utf-8"))
    if (sequence.get("status") != "prepared" or sequence.get("frame_count") != 720
            or sequence.get("frame_rate") != FPS or sequence.get("vertical_exaggeration") != 3.0
            or sequence.get("reference_blend_sha256") != EXPECTED_REFERENCE_BLEND_SHA256):
        raise ValueError("sequence configuration is incompatible with the verified D scene")
    if not blend_path.is_file() or scene.get("animation_reference_blend_sha256") != EXPECTED_REFERENCE_BLEND_SHA256:
        raise ValueError("loaded scene is not the prepared 003D scene")
    blend_sha = sha256(blend_path)
    if build_report.get("saved_blend_sha256") != blend_sha:
        raise ValueError("loaded D scene digest differs from its verified build report")
    if scene.get("scientific_sha256") != sequence["scientific_sha256"]:
        raise ValueError("scene scientific digest does not match the sequence")
    if (scene.frame_start != 1 or scene.frame_end != 720 or scene.render.fps != FPS
            or scene["vertical_exaggeration"] != VERTICAL_EXAGGERATION):
        raise ValueError("saved scene timeline or vertical scale is incompatible")
    if (scene.camera is None or scene.camera.name != CAMERA_NAME
            or bpy.data.objects.get(WATER_OBJECT) is None):
        raise ValueError("saved camera or driven water plane is missing")

    with timeline_path.open(encoding="utf-8", newline="") as stream:
        import csv
        timeline_rows = list(csv.DictReader(stream))
    if len(timeline_rows) != 720:
        raise ValueError("timeline.csv must contain 720 rows")
    rows_by_level = {}
    for row in timeline_rows:
        level = int(row["level_m"])
        rows_by_level.setdefault(level, []).append(row)
    spans = {int(span["level_m"]): span for span in sequence["level_spans"]}
    ordered_levels = [int(span["level_m"]) for span in sequence["level_spans"]]
    if set(rows_by_level) != set(spans) or requested_levels != [l for l in ordered_levels if l in requested_levels]:
        raise ValueError("requested render levels must be unique and in exact timeline order")
    if any(level not in spans for level in requested_levels):
        raise ValueError("render request contains a level outside the timeline")

    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 20
    scene.cycles.seed = 0
    scene.cycles.use_animated_seed = False
    scene.render.resolution_x, scene.render.resolution_y = RESOLUTION
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    camera_matrix = _matrix_tuple(scene.camera.matrix_world)
    camera_lens = float(scene.camera.data.lens)
    base_config = {
        "schema": "paleoearth.003d-physical-render/v1",
        "scene_blend_sha256": blend_sha,
        "sequence_sha256": sha256(sequence_path),
        "timeline_sha256": sha256(timeline_path),
        "renderer_sha256": sha256(Path(__file__)),
        "cache_validator_sha256": sha256(Path(__file__).with_name("render_cache.py")),
        "blender_version": bpy.app.version_string,
        "engine": "CYCLES", "device": "CPU", "samples": 20,
        "seed": 0, "animated_seed": False,
        "resolution": list(RESOLUTION), "resolution_percentage": 100,
        "fps": FPS, "vertical_exaggeration": VERTICAL_EXAGGERATION,
        "camera": CAMERA_NAME, "camera_matrix_world": camera_matrix,
        "camera_lens_mm": camera_lens,
        "view_transform": scene.view_settings.view_transform,
        "look": scene.view_settings.look,
    }
    session = validate_session(run, base_config, resume_requested=resume)
    if session.get("status") != "in_progress":
        raise ValueError("render session is not open")
    expected_levels = set(ordered_levels)
    completed = set(int(level) for level in session.get("completed_levels", []))
    state_root = run / "physical_states"
    state_root.mkdir(exist_ok=True)
    existing_states = [path for path in state_root.iterdir() if path.is_dir()]
    if existing_states and not resume:
        raise ValueError("physical state cache exists; explicit resume is required")
    for directory in existing_states:
        try:
            level = int(directory.name.removeprefix("level_").removesuffix("m"))
        except ValueError as exc:
            raise ValueError(f"unexpected cached state directory {directory.name}") from exc
        if level not in expected_levels:
            raise ValueError(f"cached level {level} is outside the sequence")
        if not (directory / "render.png").is_file() or not (directory / "state.json").is_file():
            raise ValueError(f"cached level {level} is incomplete")
        if level in completed and not resume:
            raise ValueError("existing rendered level requires explicit resume")
        metadata = json.loads((directory / "state.json").read_text(encoding="utf-8"))
        span = spans[level]
        expected = {**base_config, "level_m": level, "frame": int(span["start_frame"])}
        if not resume:
            raise ValueError("existing state requires explicit resume")
        validate_resume(directory / "render.png", metadata, expected, resume_requested=True)
        if metadata.get("level_m") != level or metadata.get("frame") != int(span["start_frame"]):
            raise ValueError("cached level sidecar does not match its level or first frame")
        completed.add(level)
    for level in completed:
        if not (state_root / f"level_{level:+04d}m").is_dir():
            raise ValueError(f"render session lists missing cached level {level}")
    if not resume and session.get("completed_levels"):
        raise ValueError("existing completed-level registry requires explicit resume")
    session["completed_levels"] = [level for level in ordered_levels if level in completed]
    session["expected_level_count"] = 121
    session["expected_levels"] = ordered_levels
    session["configuration"] = base_config
    session["configuration_sha256"] = configuration_digest(base_config)
    session.setdefault("created_utc", datetime.now(timezone.utc).isoformat())
    session["status"] = "in_progress"
    _save_render_state(run, session)

    camera_points = None
    processed = 0
    for level in requested_levels:
        span = spans[level]
        frame = int(span["start_frame"])
        expected_row = rows_by_level[level][0]
        if int(expected_row["frame"]) != frame or int(expected_row["render_level_m"]) != level:
            raise ValueError(f"timeline row mismatch for {level} m")
        state_dir = state_root / f"level_{level:+04d}m"
        expected_config = {**base_config, "level_m": level, "frame": frame}
        if state_dir.exists():
            if not resume:
                raise FileExistsError(f"cached render requires --resume: {state_dir}")
            metadata = json.loads((state_dir / "state.json").read_text(encoding="utf-8"))
            validate_resume(state_dir / "render.png", metadata, expected_config, resume_requested=True)
            if metadata.get("level_m") != level or metadata.get("frame") != frame:
                raise ValueError("cache level metadata disagrees with timeline")
            completed.add(level)
            processed += 1
            continue
        scene.frame_set(frame)
        if (abs(float(scene["sea_level_m"]) - level) > 1e-7
                or abs(float(scene["vertical_exaggeration"]) - VERTICAL_EXAGGERATION) > 1e-7):
            raise ValueError(f"scene controls do not match {level} m at first frame {frame}")
        depsgraph = bpy.context.evaluated_depsgraph_get()
        water = bpy.data.objects[WATER_OBJECT].evaluated_get(depsgraph)
        water_z = float(water.matrix_world.translation.z)
        if abs(water_z - level * VERTICAL_EXAGGERATION / 1000) > 1e-7:
            raise ValueError(f"water plane does not match {level} m before render")
        if (scene.camera.name != CAMERA_NAME or _matrix_tuple(scene.camera.matrix_world) != camera_matrix
                or float(scene.camera.data.lens) != camera_lens):
            raise ValueError("camera changed across discrete level states")
        camera_points = _camera_points(sequence, scene)
        partial_dir = state_root / f".{state_dir.name}.{os.getpid()}.partial"
        if partial_dir.exists():
            raise FileExistsError(f"partial state output exists and will not be overwritten: {partial_dir}")
        partial_dir.mkdir()
        scene.render.filepath = str(partial_dir / "render")
        render_start = perf_counter()
        bpy.ops.render.render(write_still=True)
        render_seconds = perf_counter() - render_start
        partial_image = partial_dir / "render.png"
        dimensions = _read_png(partial_image)
        if dimensions != list(RESOLUTION):
            raise ValueError(f"render {level} m has unexpected dimensions {dimensions}")
        image_sha = sha256(partial_image)
        metadata = {
            "schema": "paleoearth.003d-render-state/v1",
            "status": "rendered",
            "level_m": level,
            "frame": frame,
            "time_s": (frame - 1) / FPS,
            "configuration": expected_config,
            "configuration_sha256": configuration_digest(expected_config),
            "dimensions": dimensions,
            "image_sha256": image_sha,
            "camera_points_px": camera_points,
            "render_timing_seconds": render_seconds,
            "created_utc": datetime.now(timezone.utc).isoformat(),
        }
        _atomic_json(partial_dir / "state.json", metadata)
        partial_dir.replace(state_dir)
        completed.add(level)
        session["completed_levels"] = [value for value in ordered_levels if value in completed]
        processed += 1
        if processed % 10 == 0:
            session["last_progress_utc"] = datetime.now(timezone.utc).isoformat()
            _save_render_state(run, session)
            print(f"physical renders validated: {len(completed)}/121")
    session["completed_levels"] = [value for value in ordered_levels if value in completed]
    session["last_batch_levels"] = requested_levels
    session["last_batch_count"] = len(requested_levels)
    session["batch_timing_seconds"] = perf_counter() - started
    session["last_batch_completed_utc"] = datetime.now(timezone.utc).isoformat()
    _save_render_state(run, session)
    print(f"render batch complete: {len(requested_levels)} states, "
          f"{len(completed)}/121 cached; {session['batch_timing_seconds']:.2f}s")


def main():
    args = _arguments()
    levels = [int(item.strip()) for item in args.levels.split(",") if item.strip()]
    if not levels or len(set(levels)) != len(levels):
        raise ValueError("--levels must be a non-empty list of unique integer levels")
    render_states(args.run_dir, levels, resume=args.resume)


if __name__ == "__main__":
    main()
