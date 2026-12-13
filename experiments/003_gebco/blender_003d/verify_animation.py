"""Reopen the saved 003D scene and validate every frame without autoexec."""

import argparse
from array import array
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import sys
import tempfile
from time import perf_counter

import bpy


FPS = 24
VERTICAL_EXAGGERATION = 3.0
EXPECTED_BLEND_SHA256 = "5e5182d016aacf69a7ee592d1fbec84298b443b13b070f212c4c6215b9b705a1"
MILESTONE_LEVELS = (0, -38, -39, -77, -78, -120)
WATER_OBJECT = "Water plane · driven sea level"
TERRAIN_OBJECT = "GEBCO terrain · native centres"


def _action_curves(animation_data):
    action = animation_data.action
    if hasattr(action, "fcurves"):
        return list(action.fcurves)
    curves = []
    for layer in action.layers:
        for strip in layer.strips:
            channelbag = strip.channelbag(animation_data.action_slot)
            if channelbag is not None:
                curves.extend(channelbag.fcurves)
    return curves


def _terrain_digest(terrain):
    coords = array("f", [0.0]) * (3 * len(terrain.data.vertices))
    terrain.data.vertices.foreach_get("co", coords)
    elevations = array("f", [0.0]) * len(terrain.data.vertices)
    terrain.data.attributes["elevation_m"].data.foreach_get("value", elevations)
    digest = hashlib.sha256(coords.tobytes() + elevations.tobytes()).hexdigest()
    max_error = max(abs(coords[i * 3 + 2] - elevations[i] / 1000.0)
                    for i in range(len(elevations)))
    return digest, max_error, coords


def _sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _atomic_json(path, report):
    path = Path(path)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                     prefix=f".{path.name}.", suffix=".tmp",
                                     delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(json.dumps(report, indent=2, allow_nan=False) + "\n")
        stream.flush()
    temporary.replace(path)


def _arguments():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, required=True)
    known, _ = parser.parse_known_args(sys.argv[sys.argv.index("--") + 1:])
    return known


def verify(run_dir):
    started = perf_counter()
    run = Path(run_dir).resolve()
    sequence = json.loads((run / "sequence.json").read_text(encoding="utf-8"))
    build = json.loads((run / "build_report.json").read_text(encoding="utf-8"))
    blend_sha = _sha256(run / "PaleoEarth-003D.blend")
    if build.get("saved_blend_sha256") != blend_sha:
        raise ValueError("saved 003D scene does not match the build report digest")
    with (run / "timeline.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != 720 or sequence["frame_count"] != 720:
        raise ValueError("timeline must contain exactly 720 frames")
    scene = bpy.context.scene
    if (scene.frame_start != 1 or scene.frame_end != 720 or scene.render.fps != FPS
            or scene.render.fps_base != 1.0 or scene["vertical_exaggeration"] != VERTICAL_EXAGGERATION
            or scene["animation_reference_blend_sha256"] != EXPECTED_BLEND_SHA256
            or build["input_blend_sha256"] != EXPECTED_BLEND_SHA256):
        raise ValueError("saved scene configuration does not match the prepared animation")
    if scene["scientific_sha256"] != sequence["scientific_sha256"]:
        raise ValueError("saved scene scientific digest differs from its timeline")
    if len(scene.timeline_markers) != len(MILESTONE_LEVELS):
        raise ValueError("expected exactly six labelled timeline milestones")
    if not scene.animation_data or not scene.animation_data.action:
        raise ValueError("saved animation action is missing")
    curve = next((fcurve for fcurve in _action_curves(scene.animation_data)
                  if fcurve.data_path == '["sea_level_m"]'), None)
    if curve is None or len(curve.keyframe_points) != 121 or any(
            key.interpolation != "CONSTANT" for key in curve.keyframe_points):
        raise ValueError("sea-level animation must have 121 constant keys")
    water = bpy.data.objects.get(WATER_OBJECT)
    terrain = bpy.data.objects.get(TERRAIN_OBJECT)
    if water is None or terrain is None:
        raise ValueError("reference water or terrain object is missing")
    if terrain.data.attributes.get("elevation_m") is None:
        raise ValueError("terrain's immutable elevation_m attribute is missing")
    if len(terrain.data.vertices) != 194688 or len(terrain.data.polygons) != 387506:
        raise ValueError("terrain topology differs from the verified 003C geometry")
    immutable_mesh_sha, max_elevation_error_km, coords = _terrain_digest(terrain)
    if max_elevation_error_km > 1e-6:
        raise ValueError(f"terrain original-height error exceeds 1e-6 km: {max_elevation_error_km}")
    terrain_count = sum("mesh_units" in obj for obj in bpy.data.objects)
    water_count = sum("surface" in obj for obj in bpy.data.objects)
    if terrain_count != 1 or water_count != 1:
        raise ValueError(f"expected exactly one terrain and one water object; got {terrain_count}/{water_count}")

    repo_root = run.parents[2]
    csv_path = repo_root / "output/003_gebco/analysis_20261212T235959_696623Z/levels.csv"
    with csv_path.open(encoding="utf-8", newline="") as stream:
        source_levels = {int(float(row["level_m"])): row for row in csv.DictReader(stream)
                         if -120 <= int(float(row["level_m"])) <= 0}
    if len(source_levels) != 121:
        raise ValueError("verified source levels.csv does not contain all 121 levels")
    spans_by_level = {int(item["level_m"]): item for item in sequence["level_spans"]}
    expected_keys = {(int(span["start_frame"]), int(span["level_m"]))
                     for span in sequence["level_spans"]}
    actual_keys = {(round(float(key.co.x)), round(float(key.co.y)))
                    for key in curve.keyframe_points}
    if actual_keys != expected_keys:
        raise ValueError("scene keyframe positions and values differ from exact timeline spans")
    marker_frames = {int(marker.frame) for marker in scene.timeline_markers}
    milestone_frames = {int(spans_by_level[level]["start_frame"]) for level in MILESTONE_LEVELS}
    if marker_frames != milestone_frames:
        raise ValueError("timeline marker frames differ from the six milestone starts")

    max_water_error = 0.0
    max_level_property_error = 0.0
    max_vertical_scale_error = 0.0
    for expected in rows:
        frame = int(expected["frame"])
        level = int(expected["level_m"])
        if str(frame) != expected["frame"] or frame < 1 or frame > 720:
            raise ValueError("timeline frame index is invalid")
        if float(expected["time_s"]) != (frame - 1) / FPS:
            raise ValueError(f"timeline timestamp differs at frame {frame}")
        if int(expected["render_level_m"]) != level:
            raise ValueError(f"render reference differs from scene level at frame {frame}")
        source = source_levels[level]
        if (float(expected["area_km2"]) != float(source["dry_km2"])
                or float(expected["area_gain_km2"]) != float(source["gain_km2"])):
            raise ValueError(f"timeline area/gain differs from verified CSV at frame {frame}")
        scene.frame_set(frame)
        vertical_scale_error = abs(float(scene["vertical_exaggeration"]) - VERTICAL_EXAGGERATION)
        max_vertical_scale_error = max(max_vertical_scale_error, vertical_scale_error)
        if vertical_scale_error > 1e-7:
            raise ValueError(f"vertical exaggeration property differs at frame {frame}")
        level_error = abs(float(scene["sea_level_m"]) - level)
        max_level_property_error = max(max_level_property_error, level_error)
        if level_error > 1e-7:
            raise ValueError(f"sea-level control differs at frame {frame}")
        depsgraph = bpy.context.evaluated_depsgraph_get()
        water_eval = water.evaluated_get(depsgraph)
        water_z = float(water_eval.matrix_world.translation.z)
        water_error = abs(water_z - level * VERTICAL_EXAGGERATION / 1000.0)
        max_water_error = max(max_water_error, water_error)
        if water_error > 1e-7:
            raise ValueError(f"evaluated water plane differs at frame {frame}: {water_error} km")
        terrain_eval = terrain.evaluated_get(depsgraph)
        if abs(float(terrain_eval.scale.z) - VERTICAL_EXAGGERATION) > 1e-7:
            raise ValueError(f"terrain vertical scale drifts at frame {frame}")
        if terrain.data.vertices[0].co.z != coords[2]:
            raise ValueError(f"terrain source vertex mutated at frame {frame}")
    scene.frame_set(1)
    final_mesh_sha, final_height_error, _ = _terrain_digest(terrain)
    if final_mesh_sha != immutable_mesh_sha:
        raise ValueError("terrain vertex coordinates or elevation attribute changed during frame scan")
    if final_height_error > 1e-6:
        raise ValueError("returned terrain exceeds the original-elevation tolerance")
    report = {
        "schema": "paleoearth.003d-reopen-validation/v1",
        "status": "reopened_and_verified",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "autoexec_disabled_by_command": True,
        "frames_checked": len(rows),
        "fps": scene.render.fps,
        "frame_start": scene.frame_start,
        "frame_end": scene.frame_end,
        "constant_keys": len(curve.keyframe_points),
        "milestone_markers": len(scene.timeline_markers),
        "max_level_property_error_m": max_level_property_error,
        "max_vertical_scale_error": max_vertical_scale_error,
        "max_evaluated_water_error_km": max_water_error,
        "max_original_elevation_error_km": max_elevation_error_km,
        "immutable_mesh_sha256": immutable_mesh_sha,
        "terrain_count": terrain_count,
        "water_count": water_count,
        "final_frame_restored": scene.frame_current == 1,
        "timing_seconds": perf_counter() - started,
    }
    _atomic_json(run / "reopen_report.json", report)
    print(f"reopened and verified {len(rows)} frames; max water error "
          f"{max_water_error:.3g} km; {report['timing_seconds']:.2f}s")


def main():
    verify(_arguments().run_dir)


if __name__ == "__main__":
    main()
