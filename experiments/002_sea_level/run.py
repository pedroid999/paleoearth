"""Blender console entry point. Loading this file never builds, renders or saves."""

from datetime import datetime
from pathlib import Path
import runpy
from time import perf_counter
from types import SimpleNamespace

import bpy

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / "output"
a = SimpleNamespace(**runpy.run_path(str(HERE / "analysis.py")))
b = SimpleNamespace(**runpy.run_path(str(HERE / "scene.py")))
set_level = b.set_level
SHOTS = (0, -60, -120)


def prepare(export=True):
    start = perf_counter()
    run = datetime.now().strftime("002_%Y%m%d_%H%M%S_%f")
    st = SimpleNamespace(before=b.snapshot(), folder=OUT / "renders" / run,
                         blend=OUT / "scenes" / (run + ".blend"), attempts=[])
    original, st.field = a.reference()
    st.hash = a.digest(st.field)
    print(run, st.field.shape, st.field.dtype, st.hash, "DEM seconds", perf_counter() - start)
    t = perf_counter()
    st.rows, st.tracks = a.analyze(st.field)
    print(st.rows, st.tracks, "analysis seconds", perf_counter() - t)
    t = perf_counter()
    st.scene = b.build(original, st.field, st.hash)
    ids = tuple(o.as_pointer() for o in st.scene.objects)
    again = b.build(original, st.field, st.hash)
    b.check(again == st.scene and tuple(o.as_pointer() for o in again.objects) == ids,
            "Repeated build created duplicate resources")
    b.preflight(st, original, a.LEVELS)
    print("repeat build and preflight OK, seconds", perf_counter() - t)
    if export:
        st.folder.mkdir(parents=True, exist_ok=False)
        a.export(st.folder, st.field, st.rows, st.tracks)
        print(st.folder)
    return st


def render(st, level):
    b.check(st.attempts == list(SHOTS[:len(st.attempts)]) and
            len(st.attempts) < len(SHOTS) and level == SHOTS[len(st.attempts)],
            "Unexpected or repeated render attempt")
    target = st.folder / f"sea_{level}.png"
    b.check(st.folder.is_dir() and not target.exists(), "Invalid output path")
    set_level(level)
    b.verify(st, level)
    st.scene.render.filepath = str(target)
    st.attempts.append(level)
    t = perf_counter()
    result = bpy.ops.render.render(scene=st.scene.name, write_still=True)
    b.check('FINISHED' in result and target.is_file(), "No render; do not retry")
    print(target, "render seconds", perf_counter() - t)


def finish(st):
    set_level(0)
    b.verify(st, 0)
    b.check(a.digest(st.field) == st.hash and
            a.measure(a.cells(st.field), 0, a.DX, a.DY)[0] == st.rows[0], "Return drift")
    b.check(st.attempts == list(SHOTS) and not st.blend.exists() and
            all((st.folder / f"sea_{v}.png").is_file() for v in SHOTS), "Check render outputs")
    st.blend.parent.mkdir(parents=True, exist_ok=True)
    st.scene.render.filepath = str(st.folder) + "/"
    bpy.context.window.scene = st.scene
    t = perf_counter()
    result = bpy.ops.wm.save_as_mainfile(filepath=str(st.blend), copy=True)
    b.check('FINISHED' in result and st.blend.is_file(), "Save failed")
    b.verify(st, 0)
    print("Zero restored, original scenes verified", st.blend, "save seconds", perf_counter() - t)
