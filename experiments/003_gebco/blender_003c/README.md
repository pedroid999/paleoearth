# PaleoEarth 003C — escena GEBCO

## Reproducibilidad local sin red

Desde la raíz del repositorio, con la importación y el análisis 003B existentes:

```sh
export UV_PYTHON_DOWNLOADS=never
export RUN_DIR="output/003_gebco/scene_$(date -u +%Y%m%dT%H%M%SZ)"
UV_PYTHON_DOWNLOADS=never MPLCONFIGDIR="$PWD/output/003_gebco/.mpl" uv --cache-dir output/003_gebco/.uv-cache run --offline --project experiments/003_gebco --locked python -B experiments/003_gebco/blender_003c/prepare.py --repo-root "$PWD" --import-dir output/003_gebco/import_20261212T232747_160946Z --analysis-dir output/003_gebco/analysis_20261212T235959_696623Z --output-root output/003_gebco --levels 0,-38,-39,-77,-78,-120 --origin-lon 3.3 --origin-lat 39.65 --horizontal-scale 1 --vertical-exaggeration 1
```

`prepare.py` crea un directorio UTC nuevo e imprime su ruta; asígnela a `RUN_DIR` antes de las etapas siguientes. No reutilice ni sobrescriba una ejecución previa.

```sh
UV_PYTHON_DOWNLOADS=never MPLCONFIGDIR="$PWD/output/003_gebco/.mpl" uv --cache-dir output/003_gebco/.uv-cache run --offline --project experiments/003_gebco --locked python -B experiments/003_gebco/blender_003c/atlas.py --prepared "$RUN_DIR/prepared_scene.npz" --prepare-report "$RUN_DIR/prepare.json" --analysis-dir output/003_gebco/analysis_20261212T235959_696623Z --output-dir "$RUN_DIR"
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --disable-autoexec --python-exit-code 1 --python experiments/003_gebco/blender_003c/build_scene.py -- --prepared "$RUN_DIR/prepared_scene.npz" --prepare-report "$RUN_DIR/prepare.json" --analysis-dir output/003_gebco/analysis_20261212T235959_696623Z --output-dir "$RUN_DIR" --repeat-check
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --disable-autoexec --python-exit-code 1 "$RUN_DIR/PaleoEarth-003C.blend" --python experiments/003_gebco/blender_003c/verify_scene.py -- --prepared "$RUN_DIR/prepared_scene.npz" --prepare-report "$RUN_DIR/prepare.json" --output-dir "$RUN_DIR"
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --disable-autoexec --python-exit-code 1 "$RUN_DIR/PaleoEarth-003C.blend" --python experiments/003_gebco/blender_003c/render_hd.py -- --output-dir "$RUN_DIR"
```

Versiones verificadas en la ejecución sellada: Python 3.12.8, NumPy 2.3.4, Blender 5.3.1, macOS 27.2.1 arm64; render Cycles CPU. La comprobación de Metal no indicó disponibilidad y no se cambió ninguna preferencia. Pruebas desde la raíz:

```sh
UV_PYTHON_DOWNLOADS=never MPLCONFIGDIR="$PWD/output/003_gebco/.mpl" uv --cache-dir output/003_gebco/.uv-cache run --offline --project experiments/003_gebco --locked python -B -m unittest discover -s experiments/003_gebco/blender_003c -v
UV_PYTHON_DOWNLOADS=never MPLCONFIGDIR="$PWD/output/003_gebco/.mpl" uv --cache-dir output/003_gebco/.uv-cache run --offline --project experiments/003_gebco --locked python -B -m unittest discover -s experiments/003_gebco -v
UV_PYTHON_DOWNLOADS=never MPLCONFIGDIR="$PWD/output/003_gebco/.mpl" uv --cache-dir output/003_gebco/.uv-cache run --offline --project experiments/003_gebco --locked python -B experiments/003_gebco/blender_003c/seal_manifest.py --repo-root "$PWD" --run-dir "$RUN_DIR"
```

El sellado vuelve a ejecutar ambos descubrimientos de `unittest`, exige sus resultados satisfactorios y registra el número de pruebas observado. También rechaza los informes si no hay exactamente tres umbrales de conectividad 4-conexa y seis umbrales verificados en total. Ejecute esta orden como último paso: crea `manifest.json` y no sobrescribirá uno existente.

## Uso de la escena

Abra `PaleoEarth-003C.blend` en Blender. Las propiedades de escena `sea_level_m` y `vertical_exaggeration` controlan el plano de agua y la escala vertical; la escena se guarda en −120 m y 3×. Para volver a la escala física, establezca `vertical_exaggeration = 1.0`. La cámara oblicua es la vista inicial; también hay cámaras ortográfica norte y detalle del collado. El terreno conserva las elevaciones originales en metros como atributo `elevation_m`; no se altera al cambiar la exageración. Los renders HD usan la oblicua y la misma iluminación, a 1920×1080.

## Límites

La zona usa celdas GEBCO nativas de 15″, centros de celda y regla estricta `z > nivel`. El atlas es categórico, de celda completa y con norte arriba; la malla Blender interpola triángulos con diagonal fija SW–NE, por lo que su superficie visible no define conectividad de celdas. La proyección local equirectangular es una aproximación métrica, no navegación. No se infieren fechas, clima, movimiento humano ni ocupación.
