"""Read-only reopen/evaluation checks for the saved 003C Blender scene."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from time import perf_counter

import bpy
import numpy as np

CODE_DIRECTORY = Path(__file__).resolve().parent
if str(CODE_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(CODE_DIRECTORY))


def _arguments():
    raw = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepared", required=True, type=Path)
    parser.add_argument("--prepare-report", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    return parser.parse_args(raw)


def _update(scene):
    scene.update_tag(refresh={"TIME"})
    bpy.context.view_layer.update()


def main():
    if not bpy.app.background:
        raise RuntimeError("reopen verification requires standalone background Blender")
    args = _arguments()
    started = perf_counter()
    report = json.loads(args.prepare_report.read_text(encoding="utf-8"), parse_constant=lambda v: (_ for _ in ()).throw(
        ValueError(f"non-standard JSON constant: {v}")))
    with np.load(args.prepared, allow_pickle=False) as archive:
        arrays = {key: archive[key] for key in archive.files}
    scene = bpy.context.scene
    if scene["sea_level_m"] != -120.0 or scene["vertical_exaggeration"] != 3.0:
        raise ArithmeticError("saved scene default controls were not restored")
    if scene.camera is None or scene.camera.name != "Camera · oblique":
        raise ArithmeticError("saved scene did not reopen with the oblique camera")
    if scene.unit_settings.scale_length != 1000.0 or scene.unit_settings.system != "METRIC":
        raise ArithmeticError("scene units are not kilometres in metres-scaled Blender units")
    terrain = bpy.data.objects.get("GEBCO terrain · native centres")
    water = bpy.data.objects.get("Water plane · driven sea level")
    if terrain is None or water is None:
        raise ArithmeticError("saved terrain or driven water plane is missing")
    if sum(obj.name.startswith("Water plane") for obj in bpy.data.objects) != 1:
        raise ArithmeticError("scene must contain exactly one water plane")
    if "water_clearance_m" in scene.keys():
        raise ArithmeticError("water surface must not use a physical clearance offset")
    mesh = terrain.data
    if (len(mesh.vertices) != len(arrays["vertices_km"])
            or len(mesh.polygons) != len(arrays["triangles_sw_ne"])
            or len(mesh.vertices) != 312 * 624
            or len(mesh.polygons) != 387506
            or len(terrain.modifiers) != 0):
        raise ArithmeticError("saved mesh counts or modifiers changed")
    if terrain.visible_shadow:
        raise ArithmeticError("terrain must not cast a shadow fringe onto the flat sea surface")
    coords = np.empty((len(mesh.vertices), 3), dtype=np.float32)
    mesh.vertices.foreach_get("co", coords.ravel())
    if not np.allclose(coords, arrays["vertices_km"], atol=1e-6, rtol=0):
        raise ArithmeticError("saved source vertex coordinates differ from the prepared grid")
    indices = np.empty(len(mesh.loops), dtype=np.int32)
    mesh.loops.foreach_get("vertex_index", indices)
    if not np.array_equal(indices.reshape(-1, 3), arrays["triangles_sw_ne"]):
        raise ArithmeticError("saved triangle topology or SW-NE winding changed")
    for name in ("elevation_m", "row", "col"):
        if name not in mesh.attributes:
            raise ArithmeticError(f"saved vertex attribute is missing: {name}")
    stored_elevation = np.empty(len(mesh.vertices), dtype=np.float32)
    mesh.attributes["elevation_m"].data.foreach_get("value", stored_elevation)
    if not np.array_equal(stored_elevation, arrays["elevation_m"].ravel().astype(np.float32)):
        raise ArithmeticError("original elevation_m attribute changed")
    stored_row = np.empty(len(mesh.vertices), dtype=np.int32)
    stored_col = np.empty(len(mesh.vertices), dtype=np.int32)
    mesh.attributes["row"].data.foreach_get("value", stored_row)
    mesh.attributes["col"].data.foreach_get("value", stored_col)
    if (not np.array_equal(stored_row, np.repeat(np.arange(312), 624))
            or not np.array_equal(stored_col, np.tile(np.arange(624), 312))):
        raise ArithmeticError("saved native row/col attributes changed")
    normals = np.empty((len(mesh.polygons), 3), dtype=np.float32)
    mesh.polygons.foreach_get("normal", normals.ravel())
    if not np.all(normals[:, 2] > 0):
        raise ArithmeticError("saved mesh contains non-upward triangle normals")

    water_mesh = water.data
    from water_surface import build_water_surface
    expected_water, expected_water_faces, expected_depth = build_water_surface(
        arrays["vertices_km"], arrays["elevation_m"], border_cells=10)
    expected_water = expected_water.astype(np.float32)
    water_coords = np.empty((len(water_mesh.vertices), 3), dtype=np.float32)
    water_mesh.vertices.foreach_get("co", water_coords.ravel())
    water_indices = np.empty(len(water_mesh.loops), dtype=np.int32)
    water_mesh.loops.foreach_get("vertex_index", water_indices)
    if (not np.array_equal(water_coords, expected_water)
            or not np.array_equal(water_indices.reshape(-1, 3), expected_water_faces)
            or water.visible_shadow):
        raise ArithmeticError("water geometry is not flat on the padded native grid")
    if "elevation_m" not in water_mesh.attributes:
        raise ArithmeticError("water depth material lacks original elevation_m data")
    water_elevation = np.empty(len(water_mesh.vertices), dtype=np.float32)
    water_mesh.attributes["elevation_m"].data.foreach_get("value", water_elevation)
    if not np.array_equal(water_elevation, expected_depth):
        raise ArithmeticError("water depth attribute differs from original elevations")
    water_material = water_mesh.materials[0]
    sea_value = water_material.node_tree.nodes["Sea level (m)"].outputs[0]
    shallow = tuple(water_material.node_tree.nodes["Bathymetry · depth only"].color_ramp.elements[0].color)
    terrain_material = mesh.materials[0]
    from scene_palette import TERRAIN_MAX_M, TERRAIN_MIN_M, terrain_color_stops
    elevation_map = terrain_material.node_tree.nodes.get("Map Range")
    elevation_ramp_node = terrain_material.node_tree.nodes.get("Elevation · zero-metre boundary")
    if elevation_map is None or elevation_ramp_node is None:
        raise ArithmeticError("saved terrain lacks its elevation-anchored dry-shelf palette")
    if (float(elevation_map.inputs["From Min"].default_value) != TERRAIN_MIN_M
            or float(elevation_map.inputs["From Max"].default_value) != TERRAIN_MAX_M):
        raise ArithmeticError("saved terrain elevation map range differs from palette constants")
    elevation_ramp = elevation_ramp_node.color_ramp
    expected_stops = terrain_color_stops()
    if len(elevation_ramp.elements) != len(expected_stops):
        raise ArithmeticError("saved terrain palette stop count differs from tested palette")
    for element, (position, color) in zip(elevation_ramp.elements, expected_stops):
        if (abs(float(element.position) - position) > 1e-7
                or not np.allclose(tuple(element.color), color, atol=1e-6, rtol=0)):
            raise ArithmeticError("saved terrain dry-shelf/zero-metre color stops changed")
    terrain_shallow = tuple(terrain_material.node_tree.nodes[
        "Bathymetry · depth only"].color_ramp.elements[0].color)
    if not np.allclose(shallow, terrain_shallow, atol=1e-8, rtol=0):
        raise ArithmeticError("terrain and water must share the exact-level shallow colour")

    if (scene.render.resolution_x != 1920 or scene.render.resolution_y != 1080
            or scene.render.resolution_percentage != 100
            or not scene.render.filepath.endswith("PaleoEarth-003C-render.png")):
        raise ArithmeticError("saved render must be 1920x1080 without targeting a preview filename")
    overview = bpy.data.objects.get("Camera · north-up overview")
    if overview is None or overview.data.clip_end <= 1000:
        raise ArithmeticError("saved north-up overview camera has insufficient clipping distance")
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                space = area.spaces.active
                if (space.clip_end <= 1000 or space.shading.type != "MATERIAL"
                        or not space.shading.use_scene_world or not space.shading.use_scene_lights):
                    raise ArithmeticError("saved viewport is not a lit material-preview camera view")

    base_z = arrays["vertices_km"][:, 2].astype(np.float32).astype(np.float64)
    controls = []
    original_controls = (float(scene["sea_level_m"]), float(scene["vertical_exaggeration"]))
    levels = (0, -38, -39, -77, -78, -120)
    control_order = [(float(level), 1.0) for level in levels]
    control_order.extend(((-120.0, 1.0), (0.0, 1.0), (0.0, 3.0)))
    control_order.extend((float(level), 3.0) for level in levels)
    control_order.extend(((-120.0, 3.0), (0.0, 3.0), (0.0, 1.0), (-120.0, 3.0)))
    reference_by_scale = {}
    for sea, exaggeration in control_order:
        scene["sea_level_m"] = sea
        scene["vertical_exaggeration"] = exaggeration
        _update(scene)
        depsgraph = bpy.context.evaluated_depsgraph_get()
        evaluated = terrain.evaluated_get(depsgraph)
        evaluated_coords = np.empty((len(evaluated.data.vertices), 3), dtype=np.float32)
        evaluated.data.vertices.foreach_get("co", evaluated_coords.ravel())
        world_z = evaluated_coords[:, 2].astype(np.float64) * evaluated.scale.z + evaluated.location.z
        error = float(np.max(np.abs(world_z - base_z * exaggeration)))
        if error > 1e-7:
            raise ArithmeticError(f"reopened evaluated terrain changed at {sea} m / {exaggeration}x: {error} km")
        water_z = float(water.evaluated_get(depsgraph).location.z)
        expected_water = sea / 1000 * exaggeration
        if abs(water_z - expected_water) > 1e-7:
            raise ArithmeticError(f"reopened water driver changed at {sea} m / {exaggeration}x")
        if abs(float(sea_value.default_value) - sea) > 1e-6:
            raise ArithmeticError(f"reopened depth shading changed at {sea} m / {exaggeration}x")
        previous = reference_by_scale.setdefault(exaggeration, world_z.copy())
        if not np.allclose(world_z, previous, atol=1e-7, rtol=0):
            raise ArithmeticError(f"reopened terrain drifted after control changes at {sea} m / {exaggeration}x")
        controls.append({"sea_level_m": sea, "vertical_exaggeration": exaggeration,
                         "water_plane_z_km": water_z,
                         "water_level_error_km": abs(water_z - expected_water),
                         "max_elevation_error_km": error})
        for island in ("Mallorca", "Menorca", "Cabrera"):
            marker = bpy.data.objects.get(f"Anchor · {island}")
            if marker is None:
                raise ArithmeticError(f"saved anchor reference is missing: {island}")
            expected_anchor_z = float(marker["elevation_m"]) / 1000 * exaggeration
            if abs(float(marker.evaluated_get(depsgraph).location.z) - expected_anchor_z) > 1e-6:
                raise ArithmeticError(f"reopened anchor height driver changed: {island}")

    scene["sea_level_m"], scene["vertical_exaggeration"] = original_controls
    _update(scene)
    report_path = args.output_dir / "reopen_report.json"
    result = {"status": "reopened_and_verified", "blender": bpy.app.version_string,
              "autoexec_disabled_by_command": True, "terrain_vertices": len(mesh.vertices),
              "terrain_triangles": len(mesh.polygons), "upward_normals": len(normals),
              "water_planes": 1, "external_assets": 0, "default_controls": {
                  "sea_level_m": -120.0, "vertical_exaggeration": 3.0},
              "water_level_offset_m": 0.0,
              "control_sequence": controls,
              "scientific_sha256": report["analysis_scientific_sha256"],
              "timing_seconds": perf_counter() - started,
              "created_utc": datetime.now(timezone.utc).isoformat()}
    report_path.write_text(json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n",
                           encoding="utf-8")
    print(f"reopened and verified {len(mesh.vertices)} vertices, {len(mesh.polygons)} triangles, "
          f"{len(controls)} control states")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
