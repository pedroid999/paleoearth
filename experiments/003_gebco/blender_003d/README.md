# 003D · Secuencia de conexión de las islas Baleares

Este trabajo transforma el análisis 003B y la escena 003C, ya verificados, en una escena Blender reproducible y un vídeo Full HD de 30 segundos. La secuencia muestra escenarios hipotéticos del nivel del mar, sin asignarles fecha ni ritmo geológico.

## Ruta rápida

El proyecto usa el bloqueo local de `experiments/003_gebco/pyproject.toml` y `uv.lock`; no descarga dependencias. Blender se ejecuta en segundo plano, con inicio de fábrica y autoejecución desactivada. No abras ni guardes preferencias.

```sh
RUN="output/003_gebco/animation_$(date -u +%Y%m%dT%H%M%SZ)"
LEVELS="$(python3 -c 'print(",".join(map(str, range(0, -121, -1))))')"

# Verificar/crear la secuencia base en una carpeta RUN vacía:
UV_PYTHON_DOWNLOADS=never MPLCONFIGDIR="$PWD/output/003_gebco/.mpl" uv --cache-dir output/003_gebco/.uv-cache run --offline --project experiments/003_gebco --locked python -B experiments/003_gebco/blender_003d/prepare_animation.py --repo-root "$PWD" --output-dir "$PWD/$RUN"
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --disable-autoexec --python-exit-code 1 --python experiments/003_gebco/blender_003d/build_animation.py -- --repo-root "$PWD" --run-dir "$PWD/$RUN" --reference-blend "$PWD/output/003_gebco/scene_20261213T121327_134140Z/PaleoEarth-003C.blend"
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --disable-autoexec --python-exit-code 1 "$PWD/$RUN/PaleoEarth-003D.blend" --python experiments/003_gebco/blender_003d/verify_animation.py -- --run-dir "$PWD/$RUN"

# Reanudar las 121 superficies; los 10 renders válidos del piloto se comprueban y reutilizan:
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --disable-autoexec --python-exit-code 1 "$PWD/$RUN/PaleoEarth-003D.blend" --python experiments/003_gebco/blender_003d/render_states.py -- --run-dir "$PWD/$RUN" --levels "$LEVELS" --resume

# Componer el atlas final, codificar, verificar y preparar las pruebas visuales:
UV_PYTHON_DOWNLOADS=never MPLCONFIGDIR="$PWD/output/003_gebco/.mpl" uv --cache-dir output/003_gebco/.uv-cache run --offline --project experiments/003_gebco --locked python -B experiments/003_gebco/blender_003d/composite_states.py --repo-root "$PWD" --run-dir "$PWD/$RUN" --levels "$LEVELS" --resume --composition-dir atlas_v3
UV_PYTHON_DOWNLOADS=never MPLCONFIGDIR="$PWD/output/003_gebco/.mpl" uv --cache-dir output/003_gebco/.uv-cache run --offline --project experiments/003_gebco --locked python -B experiments/003_gebco/blender_003d/encode_animation.py -- --run-dir "$PWD/$RUN" --composition-dir atlas_v3
UV_PYTHON_DOWNLOADS=never MPLCONFIGDIR="$PWD/output/003_gebco/.mpl" uv --cache-dir output/003_gebco/.uv-cache run --offline --project experiments/003_gebco --locked python -B experiments/003_gebco/blender_003d/decode_animation.py -- --run-dir "$PWD/$RUN" --composition-dir atlas_v3
UV_PYTHON_DOWNLOADS=never MPLCONFIGDIR="$PWD/output/003_gebco/.mpl" uv --cache-dir output/003_gebco/.uv-cache run --offline --project experiments/003_gebco --locked python -B experiments/003_gebco/blender_003d/contact_sheet.py -- --run-dir "$PWD/$RUN"
UV_PYTHON_DOWNLOADS=never MPLCONFIGDIR="$PWD/output/003_gebco/.mpl" uv --cache-dir output/003_gebco/.uv-cache run --offline --project experiments/003_gebco --locked python -B experiments/003_gebco/blender_003d/seal_manifest.py -- --repo-root "$PWD" --run-dir "$PWD/$RUN"
```

Los comandos de codificación, verificación y contacto se ejecutan sin `--resume`: no sobrescriben productos existentes. El sellado es el último comando de escritura. Tras crear `manifest.json`, la carpeta queda cerrada. Para rehacer la secuencia, crea otra carpeta de ejecución; no limpies ni reutilices esta.

## Controles y productos

| Producto | Uso |
|---|---|
| `PaleoEarth-003D.blend` | Escena de Blender con malla física y controles de nivel del mar y exageración vertical. La animación usa 121 claves constantes; 24 fps. |
| `PaleoEarth-003D.mp4` | Vídeo H.264, 1920×1080, 24 fps, 720 fotogramas, sin audio. Incluye rótulos estáticos, leyenda e insertos de rejilla. |
| `atlas_v3/level_*/composite.png` | Láminas de estado; cada una combina un render físico con la cartela y, en los cuatro umbrales, el recorte nativo GEBCO. Es la única composición final. |
| `timeline.csv` | Correspondencia completa entre fotograma, tiempo, nivel, área seca y estado de conectividad. El fotograma es base 1; el tiempo empieza en 0. |
| `contact_sheet.png` | Seis paradas del MP4 y secuencias de cuatro fotogramas alrededor de los cambios principales. |
| `manifest.json` | Último archivo de la ejecución: inventario de hashes, entradas, herramientas, pruebas y tiempos. Su presencia prohíbe reanudar o cambiar la carpeta. |

La escena usa 1 unidad de Blender por km, escala de longitud 1000 m y exageración vertical 3×. El control de nivel mueve el plano del mar; no reescala las elevaciones fuente. Los rótulos y mapas del MP4 son composiciones estáticas; no están vinculados a los controles de Blender. Abrir la escena no requiere autoejecución.

## Reanudación y verificación

La reanudación válida exige `--resume`, la misma carpeta abierta, configuración idéntica y cachés PNG completas con checksum y dimensiones correctos. Los estados existentes se validan, no se vuelven a renderizar. No reanudes una ejecución que tenga `manifest.json`.

Para continuar una ejecución interrumpida ANTES del sellado, fija `RUN` a su ruta existente y vacía, conserva `LEVELS` y usa el comando Blender de reanudación mostrado arriba con `--resume`. No vuelvas a ejecutar `prepare_animation.py` ni `build_animation.py` sobre esa carpeta. La ejecución entregada es `output/003_gebco/animation_20261213T154544Z`; ya está sellada y no se modifica.

```sh
UV_PYTHON_DOWNLOADS=never MPLCONFIGDIR="$PWD/output/003_gebco/.mpl" uv --cache-dir output/003_gebco/.uv-cache run --offline --project experiments/003_gebco --locked python -B -m unittest discover -s experiments/003_gebco/blender_003d -v
UV_PYTHON_DOWNLOADS=never MPLCONFIGDIR="$PWD/output/003_gebco/.mpl" uv --cache-dir output/003_gebco/.uv-cache run --offline --project experiments/003_gebco --locked python -B -m unittest discover -s experiments/003_gebco -v
```

## Alcance científico

La conectividad se calcula sobre celdas GEBCO completas con `z > nivel_del_mar` y vecindad ortogonal de cuatro celdas. La malla Blender es una superficie continua triangulada con una diagonal fija; la interpolación visual puede parecer continua antes de que exista conexión ortogonal en la rejilla. Para los umbrales prevalecen las tablas y los insertos `Rejilla GEBCO`, no la apariencia de un cuello interpolado.

La malla es estática; no se suaviza, remuestrea ni desplaza verticalmente la elevación original. El relieve, la proyección local y la exageración 3× son decisiones de visualización. Es una reconstrucción hipotética sin datación ni tasa de descenso, sin inferencias sobre presencia o movimiento humano y **no apta para navegación**.

## Datos

GEBCO Bathymetric Compilation Group (2026), *The GEBCO_2026 Grid*, NERC EDS British Oceanographic Data Centre NOC. DOI: [10.5285/4f68d5c7-45eb-f999-e063-7086abc036fa](https://doi.org/10.5285/4f68d5c7-45eb-f999-e063-7086abc036fa).
