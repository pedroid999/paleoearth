"""Private 002 resources, controlled level changes and Blender-side checks."""

import bpy
import numpy as np


NAME = "PE_Experiment_002"
OWNER = "paleoearth/002"
LEVEL = "PE_SeaLevel"
ROLES = ("Terrain", "Ocean", "Lighting", "Cameras")


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def matrix(obj):
    return tuple(tuple(row) for row in obj.matrix_world)


def snapshot():
    """Fingerprint the original scenes, ignoring only which scene is currently active."""
    result = [bpy.data.filepath]
    for s in bpy.data.scenes:
        if s.name == NAME:
            continue
        r = s.render
        result.append((s.name, s.as_pointer(), s.world, s.camera, r.engine, r.resolution_x,
                       r.resolution_y, r.resolution_percentage, r.filepath, s.view_settings.exposure))
        for obj in s.objects:
            result.append((obj.name, obj.as_pointer(), obj.data, matrix(obj),
                           tuple(slot.material for slot in obj.material_slots)))
    return result


def roles(s):
    """Refuse foreign data, missing tags or shared resources before any level change."""
    check(s and s.get("generator") == OWNER and not s.library, "Unknown 002 scene")
    items = {o.get("role"): o for o in s.objects}
    check(len(s.objects) == 4 and set(items) == set(ROLES) and s.camera == items["Cameras"],
          "Ambiguous experiment objects")
    ids = [s.world]
    for key, obj in items.items():
        check(tuple(obj.users_scene) == (s,) and len(obj.users_collection) == 1,
              f"Shared {key} object")
        ids.extend((obj.users_collection[0], obj.data))
        if obj.type == 'MESH':
            check(len(obj.material_slots) == 1, "Unexpected material slots")
            ids.append(obj.active_material)
        check(obj.get("generator") == OWNER and not obj.library, "Unowned object")
    for data in ids:
        check(data and data.get("generator") == OWNER and data.users == 1 and not data.library,
              f"Foreign or shared 002 data: {data}")
    return items


def shader_controls(terrain, water, wire=False):
    land = terrain.active_material.node_tree
    sea = water.active_material.node_tree
    # In 001, two MAP_RANGE nodes use relative height. Only sand should follow the sea.
    alpine, = (n for n in land.nodes if n.type == 'MAP_RANGE' and n.inputs[1].default_value == 510)
    sand, = (n for n in land.nodes if n.type == 'MAP_RANGE' and n.inputs[1].default_value == 16)
    relative = sand.inputs[0].links[0].from_node
    z = relative.inputs[0].links[0].from_socket
    if wire:
        land.links.new(z, alpine.inputs[0])
        # World-space XY keeps ripples and water noise fixed while the plane descends.
        pos, = (n.outputs["Position"] for n in sea.nodes if n.type == 'NEW_GEOMETRY')
        targets = [link.to_socket for link in pos.links]
        xy = sea.nodes.new("ShaderNodeVectorMath")
        xy.operation = 'MULTIPLY'
        xy.inputs[1].default_value = (1, 1, 0)
        xy.location = (-240, 280)
        sea.links.new(pos, xy.inputs[0])
        for socket in targets:
            sea.links.new(xy.outputs[0], socket)
    check(z.name == "Z" and z.node.inputs[0].links[0].from_socket.name == "Position"
          and alpine.inputs[0].links[0].from_socket == z and relative.operation == 'SUBTRACT'
          and sand.clamp and len(relative.outputs[0].links) == 1
          and relative.inputs[1].links[0].from_node == land.nodes[LEVEL],
          "Land classification is not isolated from water level")
    depth, = (link.to_node for link in sea.nodes[LEVEL].outputs[0].links)
    check(depth.operation == 'SUBTRACT' and depth.inputs[1].links[0].from_node.attribute_name == "bottom_m",
          "Ocean depth is not relative to the stored bottom")
    return [tree.nodes[LEVEL].outputs[0] for tree in (land, sea)]


def set_level(level):
    if not -120 <= level <= 0:
        raise ValueError("Expected -120 to 0 metres")
    s = bpy.data.scenes.get(NAME)
    objs = roles(s)
    sea = objs["Ocean"]
    controls = shader_controls(objs["Terrain"], sea)
    sea.location.z = level
    for socket in controls:
        socket.default_value = level
    s["sea_level_m"] = float(level)
    bpy.context.view_layer.update()
    check(sea.matrix_world.translation.z == level and all(v.default_value == level for v in controls),
          "Sea plane and shaders disagree")


def build(original, field, digest):
    s = bpy.data.scenes.get(NAME)
    if s:
        roles(s)
        check(s.get("dem_sha256") == digest, "Different DEM in 002; refusing to replace")
        bpy.context.window.scene = s
        return s

    # Private runpy namespace only. Redirect the two name-based helpers used by
    # lighting and camera; no access to the original experiment's scene or IDs.
    ns = original["grid_mesh"].__globals__
    ns["OWNER"] = OWNER
    owned = ns["owned"]
    s = owned(bpy.data.scenes.new(NAME))
    groups = {}
    for key in ROLES:
        groups[key] = owned(bpy.data.collections.new("PE002_" + key))
        s.collection.children.link(groups[key])

    def link(api, scene, name, data):
        key = name.removeprefix("PE_")
        data.name = "PE002_" + key
        obj = owned(api.data.objects.new(data.name, data))
        obj["role"] = key
        groups[key].objects.link(obj)
        return obj

    ns["link_object"] = link
    s.unit_settings.system = 'METRIC'
    s.render.engine = 'BLENDER_EEVEE'
    s.render.resolution_x, s.render.resolution_y, s.render.resolution_percentage = 1280, 720, 100
    s.render.image_settings.file_format, s.render.image_settings.color_mode = 'PNG', 'RGB'
    s.render.use_overwrite = False
    s.eevee.taa_render_samples = original["config"].SAMPLES
    s.view_settings.view_transform = 'AgX'
    s.view_settings.look = 'AgX - Medium High Contrast'
    meshes = []
    for key, material in (("Terrain", "terrain_material"), ("Ocean", "ocean_material")):
        data = ns["grid_mesh"](bpy, field, water=key == "Ocean")
        obj = link(bpy, s, "PE_" + key, data)
        mat = ns[material](bpy, 0)
        mat.name = "PE002_" + key
        data.materials.append(mat)
        meshes.append(obj)
    shader_controls(*meshes, wire=True)
    ns["lighting"](bpy, s)
    s.world.name = "PE002_Sky"
    ns["frame_island"](bpy, s, field, -120)
    s["dem_sha256"] = digest
    s["seed"] = original["config"].SEED
    bpy.context.window.scene = s
    bpy.context.view_layer.update()
    return s


def coordinates(obj):
    xyz = np.empty((len(obj.data.vertices), 3), np.float32)
    obj.data.vertices.foreach_get("co", xyz.ravel())
    return xyz


def fixed(s):
    objs = roles(s)
    sun, cam = objs["Lighting"], s.camera
    return (matrix(objs["Terrain"]), matrix(sun), sun.data.energy, tuple(sun.data.color),
            matrix(cam), cam.data.lens, cam.data.shift_x, cam.data.shift_y, s.world,
            s.view_settings.exposure, s.view_settings.look, s.render.engine,
            s.render.resolution_x, s.render.resolution_y, s.render.resolution_percentage)


def verify(state, level):
    s = state.scene
    objs = roles(s)
    sea, land = objs["Ocean"], objs["Terrain"]
    vertices = coordinates(land)
    check(np.array_equal(vertices, state.xyz) and fixed(s) == state.fixed, "Scene drift")
    check(np.array_equal(coordinates(sea), state.water), "Water geometry changed")
    bottom = np.empty(len(state.water), np.float32)
    sea.data.attributes["bottom_m"].data.foreach_get("value", bottom)
    check(np.array_equal(bottom[:state.field.size], state.field.ravel()), "Incorrect bottom")
    high = vertices[:, 2] > 16
    check(np.all(vertices[high, 2] - level > 16), "Inland shoreline mask changed")
    check(all(socket.default_value == level for socket in shader_controls(land, sea))
          and sea.matrix_world.translation.z == level and s["sea_level_m"] == level,
          "Level readback failed")
    check(snapshot() == state.before, "Original scene or file path changed")


def preflight(state, original, levels):
    s = state.scene
    objs = roles(s)
    state.xyz = coordinates(objs["Terrain"])
    state.water = coordinates(objs["Ocean"])
    state.fixed = fixed(s)
    x, y = np.meshgrid(*original["axes"](original["config"]))
    expected = np.column_stack((x.ravel(), y.ravel(), state.field.ravel()))
    check(np.array_equal(state.xyz, expected) and np.array_equal(np.eye(4), state.fixed[0]),
          "DEM and terrain disagree")
    check(np.array_equal(state.water[:len(expected), :2], expected[:, :2])
          and not state.water[:, 2].any(), "Misaligned sea")
    check(state.fixed[-4:] == ('BLENDER_EEVEE', 1280, 720, 100), "Unexpected render settings")
    cam = s.camera
    clip = cam.calc_matrix_camera(bpy.context.evaluated_depsgraph_get(), x=1280, y=720)
    projection = np.array(clip @ cam.matrix_world.inverted())
    p = state.xyz @ projection[:, :3].T + projection[:, 3]
    for level in (*levels, 0):
        set_level(level)
        verify(state, level)
        q = p[state.xyz[:, 2] > level]
        ndc = q[:, :3] / q[:, 3:]
        check((q[:, 3] > 0).all() and np.abs(ndc[:, :2]).max() < 0.96
              and np.abs(ndc[:, 2]).max() < 1, "Exposed terrain outside camera margin")
        uv = ndc[:, :2] * 0.5 + 0.5
        print("level", level, "UV min/max", uv.min(0).round(4), uv.max(0).round(4))
