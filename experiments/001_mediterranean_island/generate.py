"""Experiment 001: generate metric terrain independently, then build a Blender scene."""

from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
import math
import runpy
from time import perf_counter
from types import SimpleNamespace

import numpy as np


HERE = Path(__file__).resolve().parent
config = SimpleNamespace(**runpy.run_path(str(HERE / "config.py")))
SCENE = "PE_Experiment_001"
COLLECTIONS = ("PE_Terrain", "PE_Ocean", "PE_Lighting", "PE_Cameras")
OWNER = "paleoearth/001"
LEVEL_NODE = "PE_SeaLevel"


@contextmanager
def stage(label):
    start = perf_counter()
    yield
    print(f"[001] {label}: {perf_counter() - start:.2f} s", flush=True)


def axes(cfg):
    """Sample coordinates from southwest to northeast, including both boundaries."""
    return [np.linspace(-size / 2, size / 2, cfg.RESOLUTION)
            for size in (cfg.WIDTH_METERS, cfg.HEIGHT_METERS)]


def smooth(a, b, values):
    t = np.clip((values - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def generate_heightfield(cfg=config):
    """Replace this function with a real DEM source. Returns absolute Z[y,x] in metres."""
    x, y = np.meshgrid(*axes(cfg))
    rng = np.random.default_rng(cfg.SEED)
    angles = rng.uniform(0, 2 * np.pi, (512, 512))
    gx, gy = np.cos(angles), np.sin(angles)

    def noise(u, v, scale):
        # Gradient noise with a fresh lattice offset at each octave.
        a, b = rng.uniform(0, 512, 2)
        p, q = u / scale + a, v / scale + b
        i, j = np.floor(p).astype(int), np.floor(q).astype(int)
        s, t = p - i, q - j

        def dot(di, dj):
            idx = (j + dj) % 512, (i + di) % 512
            return gx[idx] * (s - di) + gy[idx] * (t - dj)

        wx, wy = smooth(0, 1, s), smooth(0, 1, t)
        return 1.5 * ((1 - wy) * ((1 - wx) * dot(0, 0) + wx * dot(1, 0))
                      + wy * ((1 - wx) * dot(0, 1) + wx * dot(1, 1)))

    def warp():
        return sum(amp * noise(x, y, scale) for amp, scale in cfg.WARP_OCTAVES)

    u, v = x + warp(), y + warp()

    def lobe(cx, cy, rx, ry):
        return min(rx, ry) * (1 - np.hypot((u - cx) / rx, (v - cy) / ry))

    # Signed coast proxy; cut embayments into the overlapping headlands.
    coast = np.maximum.reduce([
        lobe(-550, 630, 3500, 1850), lobe(-1200, -180, 1910, 2040),
        lobe(-2640, -910, 770, 1600), lobe(1510, -170, 2440, 1590),
        lobe(1950, -1080, 1020, 1590), lobe(480, 1470, 1260, 1360),
    ])
    coast = np.minimum.reduce([coast, -lobe(360, -1950, 1090, 1050),
                               -lobe(2970, 1600, 1090, 950)])
    coast = np.maximum.reduce([coast, lobe(4050, -1670, 360, 185),
                               lobe(3540, -2060, 195, 141), lobe(-3920, -1190, 230, 290)])
    rough = noise(x, y, 470) + 0.45 * noise(x, y, 145)
    cliff = smooth(-0.2, 0.42, noise(x, y, 1750) + 0.33 * rough)
    # Broad tilted mountain backbone with a curving divide and converging spurs.
    divide = v - 540 + 0.24 * u - 260 * np.sin(u / 940)
    spine = np.exp(-abs(divide) / cfg.SPINE_WIDTH - ((u + 650) / cfg.SPINE_LENGTH) ** 2)
    ridges = np.zeros_like(x)
    for k in range(cfg.RIDGE_OCTAVES):
        scale = cfg.RIDGE_SCALE * cfg.RIDGE_SCALE_RATIO ** k
        fold = noise(x + 0.28 * (u - x), y + 0.28 * (v - y), scale)
        ridges += (cfg.RIDGE_PERSISTENCE ** k) * (0.40 - abs(fold))
    # Narrow the floors of the cross-cutting ravines towards the watershed.
    gullies = abs(np.sin((u + 0.31 * abs(divide) + 170 * rough) / cfg.VALLEY_SCALE))
    incision = np.exp(-5 * gullies) * smooth(120, 1150, abs(divide))
    massif = ((0.34 + 0.76 * spine) * (1 + cfg.RIDGE_STRENGTH * ridges)
              * (1 - cfg.VALLEY_DEPTH_FRACTION * incision))
    land = np.maximum(0, coast)
    foothills = (1 - np.exp(-land / cfg.FOOTHILL_WIDTH)) ** 1.42
    relief = (massif * foothills + cfg.CLIFF_STRENGTH * cliff * (1 - np.exp(-land / cfg.CLIFF_WIDTH))
              + 0.052 * rough * smooth(0, 490, land))
    relief = np.maximum(relief, 0.000035 * land)
    above = cfg.PEAK_METERS * relief / np.max(relief)

    offshore = np.maximum(0, -coast)
    width = np.clip(cfg.SHELF_WIDTH + cfg.SHELF_VARIATION * noise(x, y, 1370) - 330 * cliff, 220, 1250)
    shelf = (0.026 + 0.12 * cliff) * offshore + cfg.SHELF_DROP * smooth(0.35, 2, offshore / width)
    edge = np.minimum(cfg.WIDTH_METERS / 2 - abs(x), cfg.HEIGHT_METERS / 2 - abs(y))
    depth = shelf * (1 + 0.14 * rough) + 215 * (1 - smooth(0, 1100, edge))
    return np.where(coast > 0, above, -depth).astype(np.float32)


def validate(field, cfg=config):
    if field.shape != (cfg.RESOLUTION, cfg.RESOLUTION) or not np.isfinite(field).all():
        raise ValueError("Expected a finite square elevation matrix at configured resolution")
    border = np.concatenate((field[0], field[-1], field[:, 0], field[:, -1]))
    if border.max() >= min(-120, cfg.SEA_LEVEL_METERS) or field.max() <= cfg.SEA_LEVEL_METERS:
        raise ValueError("Domain must contain an island surrounded by deep water")
    print(f"[001] {field.shape}, elevation {field.min():.2f} to {field.max():.2f} m, "
          f"shallowest edge {border.max():.2f} m")


def owned(data):
    data["generator"] = OWNER
    return data


def is_owned(data):
    return data.get("generator") == OWNER


def fresh_scene(bpy):
    """Replace only the tagged scene; never clear or purge the user's startup scene."""
    data = bpy.data
    old = data.scenes.get(SCENE)
    if old and (not is_owned(old) or any(not is_owned(obj) for obj in old.objects)
                or any(not is_owned(c) for c in old.collection.children_recursive)):
        raise RuntimeError(f"{SCENE} contains unrelated data; keep it in a separate scene")
    for name in COLLECTIONS:
        existing = data.collections.get(name)
        if existing:
            if not is_owned(existing):
                raise RuntimeError(f"Unrelated collection already uses {name}")
            expected_users = (
                1 if old and old.collection.children.get(name) == existing else 0
            )
            if existing.users != expected_users or existing.use_fake_user:
                raise RuntimeError(
                    f"{name} is linked or retained outside {SCENE}; keep it in a separate scene"
                )
    scene = owned(data.scenes.new(SCENE))
    for window in bpy.context.window_manager.windows:
        if window == bpy.context.window or (old and window.scene == old):
            window.scene = scene
    if old:
        data.scenes.remove(old)
    # Removing a scene unlinks its collections. Leave any IDs used elsewhere intact.
    for store in (data.collections, data.objects, data.meshes, data.lights,
                  data.cameras, data.materials, data.worlds):
        for item in list(store):
            if is_owned(item) and item.users == 0:
                store.remove(item)
    scene.name = SCENE
    scene.unit_settings.system = 'METRIC'
    scene.unit_settings.scale_length = 1
    for name in COLLECTIONS:
        scene.collection.children.link(owned(data.collections.new(name)))
    return scene


def link_object(bpy, scene, collection, data):
    obj = owned(bpy.data.objects.new(data.name, data))
    scene.collection.children[collection].objects.link(obj)
    return obj


def grid_mesh(bpy, field, water=False):
    """Use matching diagonals on both grids; extend the sea with a connected outer ring."""
    x, y = np.meshgrid(*axes(config))
    z = np.zeros_like(field) if water else field
    points = np.column_stack((x.ravel(), y.ravel(), z.ravel()))
    ids = np.arange(field.size, dtype=np.int32).reshape(field.shape)
    faces = np.stack((ids[:-1, :-1], ids[:-1, 1:], ids[1:, 1:], ids[1:, :-1]), -1).reshape(-1, 4)
    if water:
        rim = np.concatenate((ids[0, :-1], ids[:-1, -1], ids[-1, :0:-1], ids[:0:-1, 0]))
        outer = np.arange(len(points), len(points) + len(rim), dtype=np.int32)
        points = np.vstack((points, points[rim] * config.OCEAN_EXTENT_FACTOR))
        ring = np.column_stack((rim, outer, np.roll(outer, -1), np.roll(rim, -1)))
        faces = np.vstack((faces, ring))

    mesh = owned(bpy.data.meshes.new("PE_SeaSurface" if water else "PE_Heightfield"))
    mesh.vertices.add(len(points))
    mesh.vertices.foreach_set("co", points.astype(np.float32).ravel())
    mesh.loops.add(faces.size)
    mesh.loops.foreach_set("vertex_index", faces.ravel())
    mesh.polygons.add(len(faces))
    mesh.polygons.foreach_set("loop_start", np.arange(0, faces.size, 4, dtype=np.int32))
    mesh.polygons.foreach_set("use_smooth", np.ones(len(faces), dtype=bool))
    if water:
        bottom = mesh.attributes.new("bottom_m", 'FLOAT', 'POINT')
        depths = np.concatenate((field.ravel(), np.full(len(rim), -1000, dtype=np.float32)))
        bottom.data.foreach_set("value", depths.astype(np.float32))
    mesh.update(calc_edges=True)
    return mesh


class Surface:
    """Small node-building helpers; all procedural texture scales are in world metres."""

    def __init__(self, bpy, name, level):
        self.material = owned(bpy.data.materials.new(name))
        self.material.use_nodes = True
        self.tree = self.material.node_tree
        self.tree.nodes.clear()
        self.rows = {}
        geometry = self.node("NewGeometry", 0)
        self.position = geometry.outputs["Position"]
        self.normal = geometry.outputs["Normal"]
        sea = self.node("Value", 0)
        sea.name = sea.label = LEVEL_NODE
        self.level = sea.outputs[0]
        self.level.default_value = level

    def node(self, kind, column):
        node = self.tree.nodes.new("ShaderNode" + kind)
        node.location = (column * 290, self.rows.get(column, 0))
        self.rows[column] = node.location.y - {
            "TexNoise": 570, "ValToRGB": 330, "NewGeometry": 450,
            "BsdfPrincipled": 720, "MapRange": 320
        }.get(kind, 240)
        return node

    def connect(self, node, key, value):
        if hasattr(value, "is_output"):
            self.tree.links.new(value, node.inputs[key])
        else:
            node.inputs[key].default_value = value

    def noise(self, size, detail=4):
        node = self.node("TexNoise", 1)
        self.connect(node, "Vector", self.position)
        self.connect(node, "Scale", 1 / size)
        self.connect(node, "Detail", detail)
        return node.outputs["Fac"]

    def math(self, op, a, b, column):
        node = self.node("Math", column)
        node.operation = op
        self.connect(node, 0, a)
        self.connect(node, 1, b)
        return node.outputs[0]

    def ramp(self, factor, stops, column):
        node = self.node("ValToRGB", column)
        self.connect(node, "Fac", factor)
        elements = node.color_ramp.elements
        for index, (pos, rgb) in enumerate(stops):
            element = elements[index] if index < 2 else elements.new(pos)
            element.position, element.color = pos, (*rgb, 1)
        return node.outputs[0]

    def normalize(self, value, low, high, column):
        node = self.node("MapRange", column)
        node.clamp = True
        self.connect(node, "Value", value)
        self.connect(node, "From Min", low)
        self.connect(node, "From Max", high)
        return node.outputs[0]

    def blend(self, factor, a, b, column):
        node = self.node("MixRGB", column)
        for key, value in enumerate((factor, a, b)):
            self.connect(node, key, value)
        return node.outputs[0]

    def finish(self, color, texture, bump, roughness, ior):
        normal = self.node("Bump", 8)
        self.connect(normal, "Height", texture)
        self.connect(normal, "Distance", bump)
        bsdf = self.node("BsdfPrincipled", 9)
        for key, value in (("Base Color", color), ("Roughness", roughness),
                           ("IOR", ior), ("Normal", normal.outputs[0])):
            self.connect(bsdf, key, value)
        # Restrained aerial perspective without expensive volumetric marching.
        distance = self.node("CameraData", 8).outputs["View Distance"]
        haze = self.normalize(distance, 8200, 118_000, 9)
        air = self.node("Emission", 10)
        self.connect(air, "Color", (0.20, 0.35, 0.52, 1))
        mix = self.node("MixShader", 11)
        self.connect(mix, 0, haze)
        self.connect(mix, 1, bsdf.outputs[0])
        self.connect(mix, 2, air.outputs[0])
        self.connect(self.node("OutputMaterial", 12), "Surface", mix.outputs[0])
        return self.material


def terrain_material(bpy, level):
    g = Surface(bpy, "PE_LimestoneAndScrub", level)
    z = g.node("SeparateXYZ", 1)
    g.connect(z, 0, g.position)
    elevation = g.math('SUBTRACT', z.outputs["Z"], g.level, 2)
    normal = g.node("SeparateXYZ", 1)
    g.connect(normal, 0, g.normal)
    slope = g.math('SUBTRACT', 1, normal.outputs["Z"], 2)
    patches, detail = g.noise(280, 5), g.noise(29, 3)
    weather = g.blend(0.47, patches, detail, 2)
    scrub = g.ramp(weather, [
        (0.24, (0.052, 0.070, 0.031)), (0.43, (0.098, 0.135, 0.054)),
        (0.53, (0.208, 0.233, 0.096)), (0.62, (0.365, 0.268, 0.137)),
        (0.77, (0.54, 0.419, 0.265)),
    ], 3)
    rock = g.ramp(detail, [(0.23, (0.235, 0.207, 0.18)), (0.5, (0.398, 0.363, 0.308)),
                           (0.74, (0.63, 0.59, 0.50))], 3)
    exposed = g.math('ADD', slope, g.math('MULTIPLY', weather, 0.30, 3), 4)
    alpine = g.normalize(elevation, 510, 840, 4)
    stone = g.math('MAXIMUM', g.normalize(exposed, 0.28, 0.53, 5), alpine, 6)
    inland = g.blend(stone, scrub, rock, 7)
    sand = g.ramp(detail, [(0.24, (0.48, 0.358, 0.209)), (0.76, (0.86, 0.774, 0.56))], 4)
    flat = g.normalize(slope, 0.075, 0.008, 4)
    shore = g.math('MULTIPLY', g.normalize(elevation, 16, 2, 4), flat, 5)
    return g.finish(g.blend(shore, inland, sand, 8), g.noise(16, 3), 2.4, 0.84, 1.48)


def ocean_material(bpy, level):
    g = Surface(bpy, "PE_DepthWater", level)
    attr = g.node("Attribute", 1)
    attr.attribute_name = "bottom_m"
    depth = g.math('SUBTRACT', g.level, attr.outputs["Fac"], 2)
    variation = g.math('ADD', 0.68, g.math('MULTIPLY', g.noise(260), 0.64, 2), 3)
    optical = g.math('MULTIPLY', depth, variation, 4)
    blue = g.ramp(g.normalize(optical, 0, 105, 5), [
        (0, (0.46, 0.718, 0.56)), (0.025, (0.114, 0.576, 0.498)),
        (0.085, (0.022, 0.32, 0.349)), (0.2, (0.008, 0.14, 0.22)),
        (0.48, (0.004, 0.046, 0.108)), (1, (0.002, 0.017, 0.052)),
    ], 6)
    # Short wind ripples cross broader wavelets, breaking up the sky reflection.
    wind = g.node("VectorMath", 1)
    wind.operation = 'MULTIPLY'
    g.connect(wind, 0, g.position)
    g.connect(wind, 1, (0.48, 1.65, 1))
    ripple = g.node("TexNoise", 2)
    g.connect(ripple, "Vector", wind.outputs[0])
    g.connect(ripple, "Scale", 1 / 19)
    g.connect(ripple, "Detail", 2)
    chop = g.blend(0.56, g.noise(52, 3), ripple.outputs["Fac"], 4)
    return g.finish(blue, chop, 2.5, 0.205, 1.333)


def lighting(bpy, scene):
    scene.world = owned(bpy.data.worlds.new("PE_Sky"))
    scene.world.use_nodes = True
    tree = scene.world.node_tree
    sky = next(node for node in tree.nodes if node.type == 'BACKGROUND')
    coords = tree.nodes.new("ShaderNodeTexCoord")
    height = tree.nodes.new("ShaderNodeSeparateXYZ")
    gradient = tree.nodes.new("ShaderNodeValToRGB")
    coords.location, height.location, gradient.location = (-990, 0), (-790, 0), (-560, 0)
    gradient.color_ramp.elements[0].color = (0.94, 0.90, 0.81, 1)
    gradient.color_ramp.elements[1].color = (0.24, 0.51, 0.96, 1)
    tree.links.new(coords.outputs["Generated"], height.inputs[0])
    tree.links.new(height.outputs["Z"], gradient.inputs[0])
    tree.links.new(gradient.outputs[0], sky.inputs["Color"])
    sky.inputs["Strength"].default_value = config.SKY_STRENGTH
    sun = owned(bpy.data.lights.new("PE_Sun", 'SUN'))
    sun.energy = config.SUN_STRENGTH
    sun.angle = math.radians(1.3)
    sun.color = (1, 0.815, 0.606)
    obj = link_object(bpy, scene, "PE_Lighting", sun)
    az, alt = map(math.radians, (config.SUN_AZIMUTH_DEG, config.SUN_ALTITUDE_DEG))
    obj.location = (8000 * math.sin(az) * math.cos(alt), 8000 * math.cos(az) * math.cos(alt),
                    8000 * math.sin(alt))
    obj.rotation_euler = (-obj.location).to_track_quat('-Z', 'Y').to_euler()


def frame_island(bpy, scene, field, level):
    from mathutils import Vector

    camera = owned(bpy.data.cameras.new("PE_IslandCamera"))
    camera.lens = config.CAMERA_LENS_MM
    camera.sensor_fit, camera.sensor_width = 'HORIZONTAL', 36
    scene.camera = link_object(bpy, scene, "PE_Cameras", camera)
    rows, cols = np.where(field > level)
    x, y = axes(config)
    x, y, z = x[cols], y[rows], field[rows, cols] - level
    cx, cy = (x.max() + x.min()) / 2, (y.max() + y.min()) / 2
    az = math.radians(config.CAMERA_AZIMUTH_DEG)
    s, c = math.sin(az), math.cos(az)
    right = (x - cx) * c + (y - cy) * s
    near = (x - cx) * s - (y - cy) * c
    h = config.CAMERA_HEIGHT_METERS
    aspect = config.RENDER_WIDTH / config.RENDER_HEIGHT

    def project(distance):
        length = math.hypot(distance, h)
        depth = length - (distance * near + h * z) / length
        scale = camera.lens / camera.sensor_width / depth
        return right * scale, (distance * z - h * near) / length * scale

    # Fit the projected silhouette, including detached rocks, not the rectangular DEM.
    low, high = max(0, near.max()), 60_000
    for _ in range(24):
        d = (low + high) / 2
        u, v = project(d)
        if max(np.ptp(u), aspect * np.ptp(v)) > config.CAMERA_FILL:
            low = d
        else:
            high = d
    u, v = project(high)
    camera.shift_x, camera.shift_y = (u.min() + u.max()) / 2, (v.min() + v.max()) / 2
    offset = Vector((s * high, -c * high, h))
    scene.camera.location = Vector((cx, cy, level)) + offset
    scene.camera.rotation_euler = (-offset).to_track_quat('-Z', 'Y').to_euler()
    # Include the offshore corners while reserving depth precision near the relief.
    radius = math.hypot(config.WIDTH_METERS, config.HEIGHT_METERS) * config.OCEAN_EXTENT_FACTOR / 2
    camera.clip_start = max(0.1, (h - float(z.max())) / 1000)
    camera.clip_end = 1.05 * (radius + scene.camera.location.length + abs(level))
    print(f"[001] camera distance {high:.0f} m, frame {np.ptp(u):.1%} × {aspect*np.ptp(v):.1%}")


def build():
    """Create and activate one fresh experiment scene. Does not render or save."""
    import bpy

    with stage("terrain generation"):
        field = generate_heightfield()
        validate(field)
    with stage("scene and geometry"):
        scene = fresh_scene(bpy)
        scene.render.engine = 'BLENDER_EEVEE'
        scene.render.resolution_x = config.RENDER_WIDTH
        scene.render.resolution_y = config.RENDER_HEIGHT
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = 'PNG'
        scene.render.image_settings.color_mode = 'RGB'
        scene.render.use_overwrite = False
        scene.eevee.taa_render_samples = config.SAMPLES
        scene.view_settings.view_transform = 'AgX'
        scene.view_settings.look = 'AgX - Medium High Contrast'
        level = config.SEA_LEVEL_METERS
        scene["sea_level_m"] = level
        scene["seed"] = config.SEED
        terrain = link_object(bpy, scene, "PE_Terrain", grid_mesh(bpy, field))
        ocean = link_object(bpy, scene, "PE_Ocean", grid_mesh(bpy, field, water=True))
        ocean.location.z = level
    with stage("materials, lighting and camera"):
        terrain.data.materials.append(terrain_material(bpy, level))
        ocean.data.materials.append(ocean_material(bpy, level))
        lighting(bpy, scene)
        frame_island(bpy, scene, field, level)
        bpy.context.view_layer.update()
        if bpy.context.screen:
            for area in bpy.context.screen.areas:
                if area.type == 'VIEW_3D':
                    view = area.spaces.active
                    view.clip_start = scene.camera.data.clip_start
                    view.clip_end = scene.camera.data.clip_end
                    view.region_3d.view_perspective = 'CAMERA'
                    view.region_3d.view_camera_zoom = 0
                    view.region_3d.view_camera_offset = (0, 0)
                    area.tag_redraw()
    return scene


def experiment():
    import bpy

    scene = bpy.data.scenes.get(SCENE)
    if not scene or not is_owned(scene):
        raise RuntimeError("Run build() first")
    return scene


def set_sea_level(m):
    """Update water elevation, bottom-relative color and land classification in place."""
    import bpy

    scene = experiment()
    if not math.isfinite(m):
        raise ValueError("Sea level must be finite")
    for name in ("PE_Terrain", "PE_Ocean"):
        obj = next(o for o in scene.collection.children[name].objects if is_owned(o))
        if name == "PE_Ocean":
            obj.location.z = m
        obj.active_material.node_tree.nodes[LEVEL_NODE].outputs[0].default_value = m
    scene["sea_level_m"] = float(m)
    bpy.context.view_layer.update()


def output_path(folder, suffix):
    scene = experiment()
    target = HERE.parents[1] / config.OUTPUT_DIR / folder
    target.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    stem = f"001_island_{scene['seed']}_{scene['sea_level_m']:+g}m_{stamp}"
    path = target / (stem + suffix)
    n = 1
    while path.exists():
        path = target / f"{stem}_{n}{suffix}"
        n += 1
    return path


def render():
    """Write exactly one new PNG from the experiment camera."""
    import bpy

    scene = experiment()
    path = output_path("renders", ".png")
    scene.render.filepath = str(path)
    with stage("EEVEE render"):
        status = bpy.ops.render.render(scene=scene.name, write_still=True)
    if 'FINISHED' not in status or not path.is_file():
        raise RuntimeError(f"Render did not complete: {path}")
    print(path)
    return str(path)


def save():
    """Write a new .blend copy; do not redirect the current working file."""
    import bpy

    path = output_path("scenes", ".blend")
    with stage("scene copy"):
        status = bpy.ops.wm.save_as_mainfile(filepath=str(path), copy=True)
    if 'FINISHED' not in status or not path.is_file():
        raise RuntimeError(f"Save did not complete: {path}")
    print(path)
    return str(path)
