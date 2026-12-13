"""Render two physical-scale 003C obliques from the saved scene in background Blender."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import struct
import sys
from time import perf_counter

import bpy


def _arguments():
    raw = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    return parser.parse_args(raw)


def _png_dimensions(path):
    header = path.read_bytes()[:24]
    if header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise ArithmeticError(f"render output is not a PNG: {path.name}")
    return struct.unpack(">II", header[16:24])


def main():
    if not bpy.app.background:
        raise RuntimeError("HD render requires standalone background Blender")
    args = _arguments()
    if not args.output_dir.is_dir():
        raise ValueError("render output must be an existing scene_<UTC> directory")
    scene = bpy.context.scene
    if scene.render.engine != "CYCLES" or scene.cycles.device != "CPU":
        raise ArithmeticError("HD renders require the saved Cycles CPU configuration")
    camera = bpy.data.objects.get("Camera · oblique")
    if camera is None or scene.camera != camera:
        raise ArithmeticError("HD renders must reuse the saved oblique camera")
    if scene.unit_settings.scale_length != 1000.0 or scene["vertical_exaggeration"] != 3.0:
        raise ArithmeticError("scene must be physical-scale kilometres at 3× vertical exaggeration")

    scene.camera = camera
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    original_controls = (float(scene["sea_level_m"]), float(scene["vertical_exaggeration"]))
    results = []
    for level, filename in ((0.0, "oblique_0m_3x_1920x1080.png"),
                            (-120.0, "oblique_minus120m_3x_1920x1080.png")):
        path = args.output_dir / filename
        if path.exists():
            raise FileExistsError(f"refusing to overwrite render: {path}")
        scene["sea_level_m"] = level
        scene["vertical_exaggeration"] = 3.0
        scene.update_tag(refresh={"TIME"})
        bpy.context.view_layer.update()
        started = perf_counter()
        scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        duration = perf_counter() - started
        dimensions = _png_dimensions(path)
        if dimensions != (1920, 1080):
            raise ArithmeticError(f"HD render dimensions differ: {filename} {dimensions}")
        results.append({"path": filename, "sea_level_m": level,
                        "vertical_exaggeration": 3.0,
                        "resolution": list(dimensions),
                        "camera": camera.name,
                        "engine": scene.render.engine,
                        "device": scene.cycles.device,
                        "samples": scene.cycles.samples,
                        "timing_seconds": duration})

    scene["sea_level_m"], scene["vertical_exaggeration"] = original_controls
    scene.update_tag(refresh={"TIME"})
    bpy.context.view_layer.update()
    report = {"status": "rendered", "blender": bpy.app.version_string,
              "autoexec_disabled_by_command": True, "renders": results,
              "controls_restored_in_process": True,
              "scientific_sha256": scene.get("scientific_sha256"),
              "created_utc": datetime.now(timezone.utc).isoformat()}
    (args.output_dir / "hd_render_report.json").write_text(json.dumps(
        report, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    print("rendered 2 obliques at 1920x1080, CYCLES/CPU")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
