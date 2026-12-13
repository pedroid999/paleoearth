"""Build the self-contained, physical-scale 003C terrain scene in background Blender."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from time import perf_counter

import bpy
import numpy as np
from mathutils import Vector

CODE_DIRECTORY = Path(__file__).resolve().parent
if str(CODE_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(CODE_DIRECTORY))


def _arguments():
    raw = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepared", required=True, type=Path)
    parser.add_argument("--prepare-report", required=True, type=Path)
    parser.add_argument("--analysis-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--repeat-check", action="store_true")
    return parser.parse_args(raw)


def _read_inputs(path, report_path, analysis_dir):
    report = json.loads(report_path.read_text(encoding="utf-8"), parse_constant=lambda v: (_ for _ in ()).throw(
        ValueError(f"non-standard JSON constant: {v}")))
    with np.load(path, allow_pickle=False) as archive:
        arrays = {name: archive[name] for name in archive.files}
    if any(value.dtype.hasobject for value in arrays.values()):
        raise ValueError("prepared inputs must not contain object arrays")
    expected = report["mesh"]
    if (arrays["vertices_km"].shape != (expected["vertices"], 3)
            or arrays["triangles_sw_ne"].shape != (expected["triangles"], 3)
            or arrays["quads"].shape != (expected["quads"], 4)
            or arrays["dry_masks"].shape[0] != 6
            or np.any(~arrays["valid_mask"])):
        raise ValueError("prepared arrays differ from the C1 verification report")
    import csv
    with (analysis_dir / "anchors.csv").open(encoding="utf-8", newline="") as stream:
        anchors = list(csv.DictReader(stream))
    if len(anchors) != 3:
        raise ValueError("expected exactly three analysis anchors")
    return arrays, report, anchors


def _clear_factory_scene():
    """Reset to an empty factory scene so repeated generation cannot duplicate objects."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "PaleoEarth 003C"
    return scene


def _collection(name, parent):
    collection = bpy.data.collections.new(name)
    parent.children.link(collection)
    return collection


def _object(name, data, collection):
    obj = bpy.data.objects.new(name, data)
    collection.objects.link(obj)
    return obj


def _make_terrain(collection, arrays):
    coords = np.ascontiguousarray(arrays["vertices_km"], dtype=np.float32)
    triangles = np.ascontiguousarray(arrays["triangles_sw_ne"], dtype=np.int32)
    mesh = bpy.data.meshes.new("Native cell-centre terrain mesh")
    mesh.vertices.add(len(coords))
    mesh.vertices.foreach_set("co", coords.ravel())
    mesh.loops.add(triangles.size)
    mesh.loops.foreach_set("vertex_index", triangles.ravel())
    mesh.polygons.add(len(triangles))
    mesh.polygons.foreach_set("loop_start", np.arange(len(triangles), dtype=np.int32) * 3)
    mesh.polygons.foreach_set("loop_total", np.full(len(triangles), 3, dtype=np.int32))
    mesh.polygons.foreach_set("use_smooth", np.zeros(len(triangles), dtype=np.bool_))
    mesh.update(calc_edges=True)
    if mesh.validate(verbose=False, clean_customdata=False):
        raise ArithmeticError("Blender mesh validation changed triangle topology")

    for name, kind, value in (("elevation_m", "FLOAT", arrays["elevation_m"].ravel()),
                              ("row", "INT", np.repeat(np.arange(len(arrays["lat_deg"])),
                                                        len(arrays["lon_deg"]))),
                              ("col", "INT", np.tile(np.arange(len(arrays["lon_deg"])),
                                                      len(arrays["lat_deg"])) )):
        attribute = mesh.attributes.new(name=name, type=kind, domain="POINT")
        attribute.data.foreach_set("value", np.ascontiguousarray(value))
    obj = _object("GEBCO terrain · native centres", mesh, collection)
    obj.scale.z = 3.0
    obj["source_elevation_units"] = "metres, positive up"
    obj["mesh_units"] = "kilometres; scene scale_length=1000 m per BU"
    obj["diagonal"] = "southwest-to-northeast"
    return obj


def _make_ramp_material(name, attr_name, stops, scene):
    from scene_palette import TERRAIN_MAX_M, TERRAIN_MIN_M
    material = bpy.data.materials.new(name)
    material.diffuse_color = (0.35, 0.46, 0.43, 1.0)
    material.use_nodes = True
    nodes, links = material.node_tree.nodes, material.node_tree.links
    nodes.clear()
    output = nodes.new("ShaderNodeOutputMaterial")
    output.location = (640, 40)
    shader = nodes.new("ShaderNodeBsdfPrincipled")
    shader.location = (390, 40)
    shader.inputs["Roughness"].default_value = 0.72
    shader.inputs["Metallic"].default_value = 0.06
    attribute = nodes.new("ShaderNodeAttribute")
    attribute.attribute_name = attr_name
    attribute.location = (-600, 40)
    mapper = nodes.new("ShaderNodeMapRange")
    mapper.location = (-390, 40)
    mapper.clamp = True
    mapper.inputs["From Min"].default_value = TERRAIN_MIN_M
    mapper.inputs["From Max"].default_value = TERRAIN_MAX_M
    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.name = "Elevation · zero-metre boundary"
    ramp.label = "Limestone shelf through 0 m; ochre above 1 m"
    ramp.location = (-120, 40)
    ramp.color_ramp.interpolation = "LINEAR"
    ramp.color_ramp.elements.remove(ramp.color_ramp.elements[1])
    first = ramp.color_ramp.elements[0]
    first.position = stops[0][0]
    first.color = stops[0][1]
    for position, color in stops[1:]:
        element = ramp.color_ramp.elements.new(position)
        element.color = color
    links.new(attribute.outputs["Fac"], mapper.inputs["Value"])
    links.new(mapper.outputs["Result"], ramp.inputs["Fac"])
    water_color, wet_factor = _make_depth_color_nodes(material, scene, terrain=True)
    mix = nodes.new("ShaderNodeMixRGB")
    mix.blend_type = "MIX"
    mix.location = (170, -90)
    links.new(wet_factor, mix.inputs[0])
    links.new(ramp.outputs["Color"], mix.inputs[1])
    links.new(water_color, mix.inputs[2])
    links.new(mix.outputs[0], shader.inputs["Base Color"])
    links.new(shader.outputs["BSDF"], output.inputs["Surface"])
    return material


def _drive_sea_level(material, scene):
    value = material.node_tree.nodes.get("Sea level (m)")
    curve = material.node_tree.driver_add('nodes["Sea level (m)"].outputs[0].default_value')
    curve.driver.type = "SCRIPTED"
    curve.driver.expression = "sea"
    variable = curve.driver.variables.new()
    variable.name = "sea"
    variable.type = "SINGLE_PROP"
    variable.targets[0].id_type = "SCENE"
    variable.targets[0].id = scene
    variable.targets[0].data_path = '["sea_level_m"]'
    return value


def _make_depth_color_nodes(material, scene, *, terrain=False):
    from scene_palette import DEEP_WATER_COLOR, SHALLOW_WATER_COLOR
    nodes, links = material.node_tree.nodes, material.node_tree.links
    attribute = nodes.new("ShaderNodeAttribute")
    attribute.attribute_name = "elevation_m"
    attribute.location = (-700, 80)
    sea = nodes.new("ShaderNodeValue")
    sea.name = "Sea level (m)"
    sea.label = "Driven by scene sea_level_m"
    sea.location = (-700, 300)
    sea.outputs[0].default_value = 0.0
    _drive_sea_level(material, scene)
    difference = nodes.new("ShaderNodeMath")
    difference.operation = "SUBTRACT"
    difference.location = (-480, 200)
    links.new(sea.outputs[0], difference.inputs[0])
    links.new(attribute.outputs["Fac"], difference.inputs[1])
    mapper = nodes.new("ShaderNodeMapRange")
    mapper.clamp = True
    mapper.inputs["From Min"].default_value = 0.0
    mapper.inputs["From Max"].default_value = 1400.0
    mapper.inputs["To Min"].default_value = 0.0
    mapper.inputs["To Max"].default_value = 1.0
    mapper.location = (-250, 200)
    links.new(difference.outputs[0], mapper.inputs["Value"])
    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.name = "Bathymetry · depth only"
    ramp.label = "Planar water; colour encodes sea − original elevation"
    ramp.location = (-20, 200)
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = SHALLOW_WATER_COLOR
    ramp.color_ramp.elements[1].position = 1.0
    ramp.color_ramp.elements[1].color = DEEP_WATER_COLOR
    middle = ramp.color_ramp.elements.new(0.24)
    middle.color = (0.035, 0.28, 0.35, 1.0)
    links.new(mapper.outputs["Result"], ramp.inputs["Fac"])
    if not terrain:
        return ramp.outputs["Color"], difference.outputs[0]
    threshold = nodes.new("ShaderNodeMath")
    threshold.operation = "GREATER_THAN"
    threshold.inputs[1].default_value = -0.001
    threshold.location = (-220, -60)
    links.new(difference.outputs[0], threshold.inputs[0])
    return ramp.outputs["Color"], threshold.outputs[0]


def _make_water_material(scene):
    material = bpy.data.materials.new("Balearic water · depth gradient")
    material.diffuse_color = (0.035, 0.28, 0.35, 1.0)
    material.use_nodes = True
    nodes, links = material.node_tree.nodes, material.node_tree.links
    nodes.clear()
    output = nodes.new("ShaderNodeOutputMaterial")
    shader = nodes.new("ShaderNodeBsdfPrincipled")
    shader.inputs["Roughness"].default_value = 0.42
    shader.inputs["Metallic"].default_value = 0.04
    color, _ = _make_depth_color_nodes(material, scene)
    links.new(color, shader.inputs["Base Color"])
    shader.inputs["Roughness"].default_value = 0.42
    links.new(shader.outputs["BSDF"], output.inputs["Surface"])
    return material


def _add_driver(owner, property_name, index, expression, variables, scene):
    curve = owner.driver_add(property_name, index)
    driver = curve.driver
    driver.type = "SCRIPTED"
    driver.expression = expression
    for name, data_path in variables:
        variable = driver.variables.new()
        variable.name = name
        variable.type = "SINGLE_PROP"
        variable.targets[0].id_type = "SCENE"
        variable.targets[0].id = scene
        variable.targets[0].data_path = data_path
    return curve


def _make_water(collection, arrays, report, scene):
    from water_surface import build_water_surface
    coords, faces, depth_values = build_water_surface(
        arrays["vertices_km"], arrays["elevation_m"], border_cells=10)
    coords = np.ascontiguousarray(coords, dtype=np.float32)
    faces = np.ascontiguousarray(faces, dtype=np.int32)
    mesh = bpy.data.meshes.new("Horizontal sea-level surface")
    mesh.vertices.add(len(coords))
    mesh.vertices.foreach_set("co", coords.ravel())
    mesh.loops.add(faces.size)
    mesh.loops.foreach_set("vertex_index", faces.ravel())
    mesh.polygons.add(len(faces))
    mesh.polygons.foreach_set("loop_start", np.arange(len(faces), dtype=np.int32) * 3)
    mesh.polygons.foreach_set("loop_total", np.full(len(faces), 3, dtype=np.int32))
    mesh.polygons.foreach_set("use_smooth", np.zeros(len(faces), dtype=np.bool_))
    mesh.update(calc_edges=True)
    if mesh.validate(verbose=False, clean_customdata=False):
        raise ArithmeticError("water surface validation changed the fixed triangle topology")
    elevation = mesh.attributes.new(name="elevation_m", type="FLOAT", domain="POINT")
    elevation.data.foreach_set("value", depth_values)
    mesh.update(calc_edges=True)
    obj = _object("Water plane · driven sea level", mesh, collection)
    obj.visible_shadow = False
    obj["surface"] = "planar; 10-cell water-only border; no height displacement"
    obj.data.materials.append(_make_water_material(scene))
    _add_driver(obj, "location", 2, "sea / 1000.0 * exaggeration",
                (("sea", '["sea_level_m"]'),
                 ("exaggeration", '["vertical_exaggeration"]')), scene)
    return obj


def _make_anchor_references(collection, anchors, arrays, scene):
    from geography import local_km
    created = {}
    for row in anchors:
        name, grid_row, grid_col = row["island"], int(row["row"]), int(row["col"])
        x, y = local_km(np.asarray([float(row["lon"])]), np.asarray([float(row["lat"])]),
                        tuple(scene["projection_origin_lonlat"]))
        marker = _object(f"Anchor · {name.title()}", None, collection)
        marker.empty_display_type = "SPHERE"
        marker.empty_display_size = 0.75
        marker.location = (float(x[0]), float(y[0]), 0.0)
        marker["row"] = grid_row
        marker["col"] = grid_col
        marker["elevation_m"] = float(row["elevation_m"])
        marker.hide_render = True
        height_curve = marker.driver_add("location", 2)
        height_driver = height_curve.driver
        height_driver.type = "SCRIPTED"
        height_driver.expression = "height / 1000.0 * exaggeration"
        for variable_name, target, path in (
                ("height", marker, '["elevation_m"]'),
                ("exaggeration", scene, '["vertical_exaggeration"]')):
            variable = height_driver.variables.new()
            variable.name = variable_name
            variable.type = "SINGLE_PROP"
            variable.targets[0].id_type = "OBJECT" if target is marker else "SCENE"
            variable.targets[0].id = target
            variable.targets[0].data_path = path
        created[name] = marker
    if set(created) != {"mallorca", "menorca", "cabrera"}:
        raise ValueError("unexpected anchor names")
    return created


def _aim(camera, target):
    camera.rotation_euler = (Vector(target) - camera.location).to_track_quat("-Z", "Y").to_euler()


def _make_cameras(collection, arrays, report, scene):
    xy = arrays["vertices_km"][:, :2]
    x0, y0 = xy.min(axis=0)
    x1, y1 = xy.max(axis=0)
    center_x, center_y = float((x0 + x1) / 2), float((y0 + y1) / 2)
    width, height = float(x1 - x0), float(y1 - y0)
    target = (center_x, center_y, -0.5)

    oblique_data = bpy.data.cameras.new("Oblique camera · island group")
    oblique = _object("Camera · oblique", oblique_data, collection)
    oblique.location = (center_x, center_y - 330, 330)
    oblique_data.lens = 50
    _aim(oblique, target)
    oblique_data.clip_end = 5000

    atlas_data = bpy.data.cameras.new("North-up overview camera")
    atlas = _object("Camera · north-up overview", atlas_data, collection)
    atlas.location = (center_x, center_y, 260)
    atlas.rotation_euler = (0, 0, 0)
    aspect = 16 / 9
    atlas_data.type = "ORTHO"
    atlas_data.ortho_scale = max(width, height * aspect) * 1.08
    atlas_data.clip_end = 5000

    neck = report["analysis_csv_evidence"]["route_neck_lonlat"]
    from geography import local_km
    neck_x, neck_y = local_km(np.asarray([neck[0]]), np.asarray([neck[1]]),
                              tuple(report["projection"]["origin_lonlat"]))
    canal_data = bpy.data.cameras.new("North-up saddle detail camera")
    canal = _object("Camera · saddle detail", canal_data, collection)
    canal.location = (float(neck_x[0]), float(neck_y[0]), 80)
    canal.rotation_euler = (0, 0, 0)
    canal_data.type = "ORTHO"
    canal_data.ortho_scale = 26
    canal_data.clip_end = 300
    scene.camera = oblique
    return {"oblique": oblique, "overview": atlas, "saddle": canal}


def _make_lighting(collection, scene):
    world = bpy.data.worlds.new("Warm twilight studio")
    world.use_nodes = True
    background = world.node_tree.nodes.get("Background")
    background.inputs["Color"].default_value = (0.055, 0.085, 0.12, 1)
    background.inputs["Strength"].default_value = 0.38
    scene.world = world

    for name, location, energy, size, color in (
            ("Key · northwest softbox", (-120, -100, 145), 280000, 110, (1.0, .84, .64)),
            ("Fill · eastern softbox", (135, 80, 120), 165000, 90, (.62, .83, 1.0))):
        data = bpy.data.lights.new(name, type="AREA")
        data.energy = energy
        data.shape = "DISK"
        data.size = size
        data.color = color
        lamp = _object(name, data, collection)
        lamp.location = location
        _aim(lamp, (0, 0, -0.7))


def _setup_scene(scene, arrays, report, anchors):
    root = _collection("003C · PaleoEarth", scene.collection)
    terrain_collection = _collection("01 · Terrain", root)
    water_collection = _collection("02 · Water", root)
    reference_collection = _collection("03 · Anchors", root)
    lighting_collection = _collection("04 · Lighting", root)
    camera_collection = _collection("05 · Cameras", root)
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1000.0
    scene.unit_settings.length_unit = "KILOMETERS"
    scene["sea_level_m"] = -120.0
    scene["vertical_exaggeration"] = 3.0
    scene["projection_origin_lonlat"] = report["projection"]["origin_lonlat"]
    scene["grid_step_degrees"] = report["grid"]["step_degrees"]
    scene["scientific_sha256"] = report["analysis_scientific_sha256"]
    terrain = _make_terrain(terrain_collection, arrays)
    terrain.visible_shadow = False
    _add_driver(terrain, "scale", 2, "exaggeration",
                (("exaggeration", '["vertical_exaggeration"]'),), scene)
    from scene_palette import terrain_color_stops
    terrain.data.materials.append(_make_ramp_material("Terrain · limestone shelf and land",
        "elevation_m", terrain_color_stops(), scene))
    water = _make_water(water_collection, arrays, report, scene)
    anchors = _make_anchor_references(reference_collection, anchors, arrays, scene)
    _make_lighting(lighting_collection, scene)
    cameras = _make_cameras(camera_collection, arrays, report, scene)
    cameras["oblique"].data.lens = 48
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 20
    scene.cycles.use_denoising = True
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.render.filepath = "//PaleoEarth-003C-render.png"
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                space = area.spaces.active
                space.region_3d.view_perspective = "CAMERA"
                space.clip_end = 5000
                space.shading.type = "MATERIAL"
                space.shading.use_scene_world = True
                space.shading.use_scene_lights = True
    return {"terrain": terrain, "water": water, "anchors": anchors,
            "cameras": cameras, "collections": root}


def _evaluate_geometry(scene, objects, arrays):
    terrain, water = objects["terrain"], objects["water"]
    from water_surface import build_water_surface
    expected_base_z = arrays["vertices_km"][:, 2].astype(np.float32).astype(np.float64)
    expected_water, expected_faces, expected_depth = build_water_surface(
        arrays["vertices_km"], arrays["elevation_m"], border_cells=10)
    expected_water = expected_water.astype(np.float32)
    water_coords = np.empty((len(water.data.vertices), 3), dtype=np.float32)
    water.data.vertices.foreach_get("co", water_coords.ravel())
    water_faces = np.empty(len(water.data.loops), dtype=np.int32)
    water.data.loops.foreach_get("vertex_index", water_faces)
    if (not np.array_equal(water_coords, expected_water)
            or not np.array_equal(water_faces.reshape(-1, 3), expected_faces)):
        raise ArithmeticError("flat water surface must be the half-cell-expanded native grid")
    water_elevation = np.empty(len(water.data.vertices), dtype=np.float32)
    water.data.attributes["elevation_m"].data.foreach_get("value", water_elevation)
    if not np.array_equal(water_elevation, expected_depth):
        raise ArithmeticError("water depth shading must use the original elevation_m attribute")
    sea_value = water.data.materials[0].node_tree.nodes["Sea level (m)"].outputs[0]
    checks = []
    levels = (0.0, -38.0, -39.0, -77.0, -78.0, -120.0)
    control_order = [(sea, 1.0) for sea in levels]
    control_order.extend(((-120.0, 1.0), (0.0, 1.0), (0.0, 3.0)))
    control_order.extend((sea, 3.0) for sea in levels)
    control_order.extend(((-120.0, 3.0), (0.0, 3.0), (0.0, 1.0), (-120.0, 3.0)))
    reference_by_scale = {}
    for sea, exaggeration in control_order:
        scene["sea_level_m"] = sea
        scene["vertical_exaggeration"] = exaggeration
        scene.update_tag(refresh={"TIME"})
        bpy.context.view_layer.update()
        depsgraph = bpy.context.evaluated_depsgraph_get()
        evaluated = terrain.evaluated_get(depsgraph)
        if len(evaluated.data.vertices) != len(expected_base_z):
            raise ArithmeticError("evaluated terrain vertex count changed")
        coords = np.empty((len(expected_base_z), 3), dtype=np.float32)
        evaluated.data.vertices.foreach_get("co", coords.ravel())
        actual_world_z = coords[:, 2].astype(np.float64) * evaluated.scale.z + evaluated.location.z
        expected_world_z = expected_base_z * exaggeration
        height_error = float(np.max(np.abs(actual_world_z - expected_world_z)))
        if height_error > 1e-7:
            raise ArithmeticError(f"evaluated terrain heights drifted at {sea} m / {exaggeration}x: "
                                  f"scale={evaluated.scale.z}, max_error={height_error}")
        previous = reference_by_scale.setdefault(exaggeration, actual_world_z.copy())
        if not np.allclose(actual_world_z, previous, atol=1e-7, rtol=0):
            raise ArithmeticError(f"terrain drifted after controls at {sea} m / {exaggeration}x")
        expected_water = sea / 1000 * exaggeration
        water_error = abs(float(water.evaluated_get(depsgraph).location.z) - expected_water)
        if water_error > 1e-7:
            raise ArithmeticError("water plane driver does not follow sea level and vertical scale")
        if abs(float(sea_value.default_value) - sea) > 1e-6:
            raise ArithmeticError("water depth shader did not follow the exact sea level")
        for name, anchor_obj in objects["anchors"].items():
            expected_anchor_z = float(anchor_obj["elevation_m"]) / 1000 * exaggeration
            if abs(float(anchor_obj.evaluated_get(depsgraph).location.z) - expected_anchor_z) > 1e-6:
                raise ArithmeticError(f"anchor height driver mismatch: {name}")
        checks.append({"sea_level_m": sea, "vertical_exaggeration": exaggeration,
                       "evaluated_vertices": len(expected_base_z),
                       "max_height_error_km": height_error,
                       "water_plane_z_km": float(water.evaluated_get(depsgraph).location.z)})
    for name, obj in objects["anchors"].items():
        row, col = int(obj["row"]), int(obj["col"])
        index = row * len(arrays["lon_deg"]) + col
        if abs(float(arrays["elevation_m"].ravel()[index]) - float(obj["elevation_m"])) > 1e-9:
            raise ArithmeticError(f"anchor reference mismatch: {name}")
        if not np.allclose(obj.location[:2], arrays["vertices_km"][index, :2], atol=1e-6, rtol=0):
            raise ArithmeticError(f"anchor projected coordinates mismatch: {name}")
    base_coords = np.empty((len(terrain.data.vertices), 3), dtype=np.float32)
    terrain.data.vertices.foreach_get("co", base_coords.ravel())
    if not np.allclose(base_coords, arrays["vertices_km"], atol=1e-6, rtol=0):
        raise ArithmeticError("scene controls modified immutable base terrain coordinates")
    base_elevation = np.empty(len(terrain.data.vertices), dtype=np.float32)
    terrain.data.attributes["elevation_m"].data.foreach_get("value", base_elevation)
    if not np.array_equal(base_elevation, arrays["elevation_m"].ravel().astype(np.float32)):
        raise ArithmeticError("scene controls modified immutable elevation_m attribute")
    return checks


def _build_once(arrays, report, anchors, output_dir):
    scene = _clear_factory_scene()
    objects = _setup_scene(scene, arrays, report, anchors)
    checks = _evaluate_geometry(scene, objects, arrays)
    stats = {"objects": len(bpy.data.objects), "collections": len(bpy.data.collections),
             "vertices": len(objects["terrain"].data.vertices),
             "polygons": len(objects["terrain"].data.polygons),
             "water_planes": sum(o.name.startswith("Water plane") for o in bpy.data.objects),
             "anchor_objects": len(objects["anchors"]), "driver_checks": checks}
    return scene, objects, stats


def main():
    if not bpy.app.background:
        raise RuntimeError("003C scene generation requires standalone background Blender")
    args = _arguments()
    arrays, report, anchors = _read_inputs(args.prepared, args.prepare_report, args.analysis_dir)
    for path in (args.prepared, args.prepare_report, args.analysis_dir):
        if not path.exists():
            raise FileNotFoundError(path)
    output_dir = args.output_dir.resolve(strict=True)
    if not args.output_dir.is_dir():
        raise ValueError("output directory must be a pre-existing new scene_<UTC> run")
    started = perf_counter()
    first = _build_once(arrays, report, anchors, output_dir)
    if args.repeat_check:
        second = _build_once(arrays, report, anchors, output_dir)
        identity_keys = ("objects", "collections", "vertices", "polygons",
                         "water_planes", "anchor_objects")
        if any(first[2][key] != second[2][key] for key in identity_keys):
            raise ArithmeticError("regenerating the scene duplicated data")
    scene, objects, stats = second if args.repeat_check else first
    scene["sea_level_m"] = -120.0
    scene["vertical_exaggeration"] = 3.0
    bpy.context.view_layer.update()
    scene.camera = objects["cameras"]["oblique"]
    engine = {"engine": scene.render.engine, "device": scene.cycles.device}
    preview_paths = []
    for level, name in ((0.0, "preview_0m.png"), (-120.0, "preview_minus120m.png")):
        scene["sea_level_m"] = level
        scene["vertical_exaggeration"] = 3.0
        scene.update_tag(refresh={"TIME"})
        scene.render.filepath = str(output_dir / name)
        scene.render.resolution_x = 960
        scene.render.resolution_y = 540
        bpy.context.view_layer.update()
        bpy.ops.render.render(write_still=True)
        preview_paths.append(name)
    scene["sea_level_m"] = -120.0
    scene["vertical_exaggeration"] = 3.0
    scene.update_tag(refresh={"TIME"})
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    scene.render.resolution_percentage = 100
    scene.render.filepath = "//PaleoEarth-003C-render.png"
    scene.camera = objects["cameras"]["oblique"]
    bpy.context.view_layer.update()
    import struct
    preview_sizes = {}
    for name in preview_paths:
        header = (output_dir / name).read_bytes()[:24]
        if header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
            raise ArithmeticError(f"preview is not a valid PNG: {name}")
        preview_sizes[name] = list(struct.unpack(">II", header[16:24]))
        if preview_sizes[name] != [960, 540]:
            raise ArithmeticError(f"preview framing is not 16:9: {name} {preview_sizes[name]}")
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                area.spaces.active.region_3d.view_perspective = "CAMERA"
    blend_path = output_dir / "PaleoEarth-003C.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path), check_existing=False)
    elapsed = perf_counter() - started
    build_report = {
        "status": "built",
        "blend": blend_path.name,
        "previews": preview_paths,
        "renderer": engine,
        "repeat_check": bool(args.repeat_check),
        "stats": stats,
        "default_controls": {"sea_level_m": -120.0, "vertical_exaggeration": 3.0},
        "water_plane_z_formula": "sea_level_m / 1000 * vertical_exaggeration",
        "render_resolution": [scene.render.resolution_x, scene.render.resolution_y],
        "preview_resolution": [960, 540],
        "preview_dimensions": preview_sizes,
        "timing_seconds": elapsed,
        "input_scientific_sha256": report["analysis_scientific_sha256"],
        "external_assets": 0,
        "notes": ["Blender denied its optional thumbnail and extension-cache write attempts; scene, atlas, and render outputs remained within the run directory."],
    }
    (output_dir / "build_report.json").write_text(json.dumps(
        build_report, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    print(f"built {blend_path.name}; {stats['vertices']} vertices; {stats['polygons']} triangles; "
          f"{engine['engine']}/{engine['device']}; {elapsed:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
