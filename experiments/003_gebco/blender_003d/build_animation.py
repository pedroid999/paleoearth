"""Save a keyed D scene to a new run path; never modify the 003C input."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import tempfile
from time import perf_counter

import bpy


EXPECTED_BLEND_SHA256 = "5e5182d016aacf69a7ee592d1fbec84298b443b13b070f212c4c6215b9b705a1"
FPS = 24
VERTICAL_EXAGGERATION = 3.0
RADIUS_M = 6_371_008.8
ORIGIN_LONLAT = (3.3, 39.65)
MILESTONE_LEVELS = (0, -38, -39, -77, -78, -120)


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _arguments():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", type=Path, required=True)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--reference-blend", type=Path, required=True)
    known, _ = parser.parse_known_args(sys.argv[sys.argv.index("--") + 1:])
    return known


def _make_marker(collection, point, scene):
    name = point["name"]
    lon, lat = float(point["lon"]), float(point["lat"])
    phi0 = math.radians(ORIGIN_LONLAT[1])
    x = RADIUS_M * math.cos(phi0) * math.radians(lon - ORIGIN_LONLAT[0]) / 1000
    y = RADIUS_M * math.radians(lat - ORIGIN_LONLAT[1]) / 1000
    z = float(point["elevation_m"]) / 1000
    marker = bpy.data.objects.new(f"003D marker · {name}", None)
    marker.empty_display_type = "SPHERE"
    marker.empty_display_size = 1.0
    marker.location = (x, y, z * VERTICAL_EXAGGERATION)
    marker["source_lon"] = lon
    marker["source_lat"] = lat
    marker["source_elevation_m"] = float(point["elevation_m"])
    marker["source"] = point["source"]
    collection.objects.link(marker)
    curve = bpy.data.curves.new(f"Label · {name}", type="FONT")
    curve.body = name.replace("_", " ").replace("collado", "Collado").title()
    curve.size = 1.5
    label = bpy.data.objects.new(f"003D label · {name}", curve)
    label.location = (x + 1.0, y + 0.6, z * VERTICAL_EXAGGERATION + 0.4)
    label["source_lon"] = lon
    label["source_lat"] = lat
    collection.objects.link(label)
    return marker, label


def _action_curves(animation_data):
    action = animation_data.action
    if hasattr(action, "fcurves"):
        return list(action.fcurves)
    slot = animation_data.action_slot
    curves = []
    for layer in action.layers:
        for strip in layer.strips:
            channelbag = strip.channelbag(slot)
            if channelbag is not None:
                curves.extend(channelbag.fcurves)
    return curves


def _atomic_json(path, report):
    path = Path(path)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                     prefix=f".{path.name}.", suffix=".tmp",
                                     delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(json.dumps(report, indent=2, allow_nan=False) + "\n")
        stream.flush()
    temporary.replace(path)


def build(repo_root, run_dir, reference_blend):
    started = perf_counter()
    root = Path(repo_root).resolve()
    run = Path(run_dir).resolve()
    reference = Path(reference_blend).resolve()
    if sha256(reference) != EXPECTED_BLEND_SHA256:
        raise ValueError("reference scene SHA-256 does not match the authorized 003C blend")
    verification = json.loads((run / "verification.json").read_text(encoding="utf-8"))
    sequence = json.loads((run / "sequence.json").read_text(encoding="utf-8"))
    if (verification.get("status") != "prepared"
            or sequence.get("reference_blend_sha256") != EXPECTED_BLEND_SHA256
            or sequence.get("frame_count") != 720 or sequence.get("frame_rate") != FPS):
        raise ValueError("prepared sequence does not match this reference or frame contract")
    out = run / "PaleoEarth-003D.blend"
    if out.exists():
        raise FileExistsError(f"refusing to overwrite {out}")
    bpy.ops.wm.open_mainfile(filepath=str(reference))
    scene = bpy.context.scene
    if scene is None or "sea_level_m" not in scene or "vertical_exaggeration" not in scene:
        raise ValueError("reference scene lacks its sea-level controls")
    if scene.get("scientific_sha256") != sequence["scientific_sha256"]:
        raise ValueError("scene scientific digest does not match prepared sequence")

    scene["vertical_exaggeration"] = VERTICAL_EXAGGERATION
    scene.render.fps = FPS
    scene.render.fps_base = 1.0
    scene.frame_start = 1
    scene.frame_end = 720
    scene.frame_set(1)
    if scene.animation_data:
        scene.animation_data_clear()
    starts = [span for span in sequence["level_spans"]]
    if len(starts) != 121 or starts[0]["level_m"] != 0 or starts[-1]["level_m"] != -120:
        raise ValueError("sequence must carry all 121 frame spans")
    for span in starts:
        scene["sea_level_m"] = float(span["level_m"])
        scene.keyframe_insert(data_path='["sea_level_m"]', frame=int(span["start_frame"]))
    if not scene.animation_data or not scene.animation_data.action:
        raise ValueError("sea-level keyframes were not created")
    sea_curve = next((curve for curve in _action_curves(scene.animation_data)
                      if curve.data_path == '["sea_level_m"]'), None)
    if sea_curve is None or len(sea_curve.keyframe_points) != 121:
        raise ValueError("scene must contain 121 sea-level keys")
    for point in sea_curve.keyframe_points:
        point.interpolation = "CONSTANT"
    for marker in list(scene.timeline_markers):
        scene.timeline_markers.remove(marker)
    milestone_spans = {span["level_m"]: span for span in starts
                       if span["level_m"] in MILESTONE_LEVELS}
    if set(milestone_spans) != set(MILESTONE_LEVELS):
        raise ValueError("six event marker levels are missing")
    for level in MILESTONE_LEVELS:
        label = f"Nivel del mar: {level} m"
        if level == -39:
            label = "Mallorca–Cabrera conectadas · −39 m"
        elif level == -78:
            label = "Mallorca–Menorca conectadas · −78 m"
        scene.timeline_markers.new(label, frame=milestone_spans[level]["start_frame"])

    collection = bpy.data.collections.new("06 · Hitos 003D")
    scene.collection.children.link(collection)
    for geographic_point in sequence["geographic_points"]:
        _make_marker(collection, geographic_point, scene)
    scene.frame_set(1)
    scene.render.filepath = "//PaleoEarth-003D-frame-"
    scene["animation_fps"] = FPS
    scene["animation_frame_count"] = 720
    scene["animation_reference_blend_sha256"] = EXPECTED_BLEND_SHA256
    scene["animation_scientific_sha256"] = sequence["scientific_sha256"]
    temporary_blend = run / f".PaleoEarth-003D.{os.getpid()}.partial.blend"
    if temporary_blend.exists():
        raise FileExistsError(f"refusing to overwrite partial blend {temporary_blend}")
    bpy.ops.wm.save_as_mainfile(filepath=str(temporary_blend))
    if not temporary_blend.is_file() or temporary_blend.stat().st_size == 0:
        raise IOError("Blender did not produce the temporary scene file")
    temporary_blend.replace(out)
    report = {
        "schema": "paleoearth.003d-build/v1",
        "status": "built",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "input_blend_sha256": EXPECTED_BLEND_SHA256,
        "scientific_sha256": sequence["scientific_sha256"],
        "saved_blend": out.name,
        "saved_blend_sha256": sha256(out),
        "frame_start": scene.frame_start,
        "frame_end": scene.frame_end,
        "fps": scene.render.fps,
        "vertical_exaggeration": scene["vertical_exaggeration"],
        "sea_level_keyframes": len(sea_curve.keyframe_points),
        "sea_level_interpolation": "CONSTANT",
        "milestone_markers": len(milestone_spans),
        "geographic_marker_points": len(sequence["geographic_points"]),
        "timing_seconds": perf_counter() - started,
    }
    _atomic_json(run / "build_report.json", report)
    print(f"built {out.name}; 720 frames @24 fps; 121 constant sea-level keys; "
          f"{report['timing_seconds']:.2f}s")


def main():
    args = _arguments()
    build(args.repo_root, args.run_dir, args.reference_blend)


if __name__ == "__main__":
    main()
