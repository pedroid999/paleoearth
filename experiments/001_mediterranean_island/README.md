# Experiment 001 — Mediterranean island

A synthetic relief and sea-level study. Target: Blender 5.3.1, its bundled Python
3.13 and NumPy 2.3.4, and an EEVEE-capable GPU. No add-ons, downloads or
external assets are needed.

## Run

Open Blender's Python Console (Shift+F4) and enter these lines, replacing the
repository path. Run the build once, then render or save only when desired.

```python
import runpy
pe = runpy.run_path("/absolute/path/to/paleoearth/experiments/001_mediterranean_island/generate.py")
scene = pe["build"]()
png = pe["render"]()
blend = pe["save"]()
```

Return to the 3D Viewport (Shift+F5) and use Numpad 0 if necessary to enter
camera view. Use Rendered shading to inspect the materials and lighting.
The generated scene is `PE_Experiment_001`. Rebuilding replaces its tagged
content; keep other objects and collections in a separate scene. The original
scene stays in the file. Saving creates a **whole-file copy**, including other
scenes, without changing the open file's path.

Each call creates a new timestamped file in `output/renders/` (one PNG) or
`output/scenes/` (one .blend) under the repository root. Loading the script
alone does not build, render or save. Timings and elevation bounds go to stdout.

## Change the water or terrain

```python
pe["set_sea_level"](-120)  # metres, relative to the original zero
pe["set_sea_level"](0)     # restore present-day sea level
```

This moves the sea and updates both materials without rebuilding terrain or
reframing the camera. The lower shoreline may extend beyond the original
framing. To frame a different level at build time, set `SEA_LEVEL_METERS` in
[config.py](config.py). Change `SEED` there to generate a different island.
Reload with `runpy.run_path` after edits, then run `build()` again.

## Representation and limits

One Blender unit equals one metre. `generate_heightfield(cfg)` is independent of
Blender. It returns absolute elevation as a finite float32 matrix indexed
`[y, x]` from southwest to northeast. The default 513 × 513 samples include
both ends of a 12 km × 10 km domain (23.44 m × 19.53 m spacing). To use
survey data, replace this function with a reader returning the same projected
grid and vertical datum, including negative bathymetry. Keep all four edges
deeper than −120 m and the configured sea level.

Warped headlands, ridged noise, incised channels and a variable shelf suggest
limestone terrain. This is not a geological reconstruction or a hydrological
simulation. Elevation relative to the waterline, slope and procedural variation
control sand, scrub, dry soil and exposed rock. The matching sea grid stores
the seabed as a vertex attribute: local depth is sea level minus `bottom_m`.
A depth-dependent color ramp approximates attenuation; the water is opaque,
with shader ripples rather than displaced waves. A connected offshore ring
extends the water beyond the sampled domain. A camera-distance blend suggests
atmospheric haze. The −120 m example illustrates inundation only, not dated
historical geography.
