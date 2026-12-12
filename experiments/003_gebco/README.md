# PaleoEarth 003A · Mallorca y Menorca

Importación local de una rejilla geográfica nativa. No hay descarga automática ni cambios en el relieve. El código de prueba no aporta datos geográficos reales. El programa de producción solo lee la carpeta de originales.

## Obtener los originales

1. En [GEBCO](https://download.gebco.net/), elegir **Select → GEBCO 2026 Global**, rejilla estándar de 15″. En **Select subset options**, introducir los bordes exteriores en grados decimales (sin signos negativos):

   | West | East | South | North |
   |---:|---:|---:|---:|
   | 2.0 | 4.6 | 39.0 | 40.3 |

2. En **Layers and formats**, seleccionar elevación de superficie (Ice Surface Elevation, no sub-ice) y Type Identifier (TID); formato **NetCDF** en ambas. Añadir a la cesta, abrirla y pulsar **Submit** sin correo. En descargas, esperar al ZIP del recorte. No pedir la rejilla mundial.
3. Guardar **el ZIP sin renombrar o los NetCDF extraídos**, no ambas copias, en `data/raw/gebco_2026/mallorca_menorca/`. Sin otros pedidos. Se aceptan subcarpetas. No se extrae el ZIP: se leen en memoria los miembros NetCDF. Se rechazan rutas absolutas, componentes `..`, enlaces ZIP y entradas ambiguas. Límite local: 64 MiB por fichero original y por suma de miembros NetCDF de cada ZIP.

## Ejecutar desde la raíz

Con uv y CPython 3.12. El primer uso en otro equipo requiere obtener las dependencias de `uv.lock`; el entorno virtual queda en esta carpeta. No se consulta el portal.

```sh
MPLCONFIGDIR="$PWD/output/003_gebco/.mpl" uv --cache-dir output/003_gebco/.uv-cache run --project experiments/003_gebco --locked python -B experiments/003_gebco/gebco.py
```

Pruebas sin red con el entorno ya resuelto:

```sh
MPLCONFIGDIR="$PWD/output/003_gebco/.mpl" uv --cache-dir output/003_gebco/.uv-cache run --offline --project experiments/003_gebco --locked python -B -m unittest discover -s experiments/003_gebco -v
```

Los casos temporales sintéticos comprueban ejes invertidos y transpuestos, matriz rectangular, margen, recorte completo, desplazamiento de medio píxel, huecos de cobertura, coherencia entre capas, escalado, cero y relleno, TID entero, ausencia de TID, versión incompatible, ZIP y segunda lectura. No certifican el contenido de un pedido real.

## Contrato de lectura

- Una muestra ya es un **centro**. El importador selecciona por coordenadas sin promediar, interpolar ni reproyectar. Se admiten márgenes si la cobertura es completa. Forma (312, 624), 194 688 celdas, paso 1/240°. Primer centro (2,002083333° E, 39,002083333° N), último (4,597916667° E, 40,297916667° N).
- Tolerancia absoluta de 0,000003° por centro y entre capas, sin tolerancia relativa. A 40° la mitad de una unidad del último bit de float32 es aproximadamente 0,00000191°. Para diferencias entre centros se admite el doble del error por centro. Medio paso (0,00208333°) queda muy fuera del margen.
- Se usan unidades angulares y dimensiones de las variables 1D para identificar los ejes. Se revisan nombres y atributos de capa, unidades y versión. Un nombre de fichero es solo un indicio. Si la versión no está acreditada en metadatos, `version` queda a null y se debe revisar la evidencia antes de aceptar el recorte. Se rechazan años de producto incompatibles y variantes sub-ice identificadas. Los originales se conservan.
- Coordenadas relativas a WGS84 según la hipótesis de GEBCO. Altura positiva hacia arriba, en metros respecto al nivel medio del mar nominal; algunas fuentes someras tienen otro datum vertical. El paso angular no mide la precisión ni equivale a una distancia constante. El TID indica procedencia, no error vertical. El código 71 es una categoría oficial de fuente desconocida; no equivale a un código fuera de tabla.

## Salidas y aceptación

Cada ejecución crea `output/003_gebco/import_<fecha UTC>/`. Solo se considera completa la escritura cuando existe `manifest.json`.

- `grid.npz`: abrir con `numpy.load(ruta, allow_pickle=False)`. Ejes `lat`, `lon` float64 crecientes; matrices [latitud, longitud], sur → norte y oeste → este. `elevation` float64 en m, `tid` int32 si existe. Para cada capa, máscara booleana `<capa>_mask`: **True significa ausente**. netCDF4 descodifica los valores de relleno, rangos válidos y escala/desplazamiento CF; se enmascaran también los no finitos. En posiciones ausentes se almacena 0; un 0 sin máscara es válido. Si solo llega elevación, se valida por separado y `tid_status` queda en `pending`. Si llega una capa desplazada, la importación se detiene.
- `manifest.json`: fecha de importación, atribución, inventario y atributos, evidencias por capa, índices originales seleccionados (primero y último, inclusivos), bordes solicitados y efectivos en orden oeste, este, sur, norte, pasos, rango, ausentes y recuentos TID conocidos y no catalogados. SHA-256 de originales y miembros, y por matriz de sus bytes en orden C junto a forma y tipo. Se releen los originales y luego el NPZ, no se comparan fechas ni bytes de contenedores regenerados.
- `control.png`: norte arriba, este a la derecha, gris para ausentes y curva de 0 m. Solo para dibujar, se comprime el ancho por cos(39,65°) respecto a una rejilla angular cuadrada. Revisar Mallorca al oeste, Menorca al este y el canal intermedio. El manifiesto registra el centro más próximo y el signo en [Inca](https://mapcarta.com/es/17378582) (+), [canal, punto 6 del límite sur](https://www.boe.es/buscar/pdf/2016/BOE-A-2016-8512-consolidado.pdf#page=4) (−) y [Alaior](https://mapcarta.com/es/17390196) (+). Son controles independientes de ubicación, no cotas de calibración. Revisar cualquier signo discrepante o ausente antes de aceptar las salidas.

## Validación real de 003A

Se verificó `output/003_gebco/import_20261212T232747_160946Z/` frente a `GEBCO_12_Dec_2026_d00279e7c9be.zip` (SHA-256 `6223b041b4e689aca8f0f911e549845ef282f79a35293baf606e1da00fdb98c1`). Ambos NetCDF acreditan GEBCO 2026. La rejilla no sintética de 312 × 624 centros cubre los bordes solicitados sin ausentes en elevación ni TID. Rango: −2700 a +1304 m. El mapa sitúa Mallorca al oeste de Menorca y el canal entre ambas. Controles: Inca +127 m, canal −68 m y Alaior +123 m. La cota puntual del canal no determina un umbral de conexión.

Las 11 pruebas pasaron. Para contrastar de nuevo los originales, las matrices y el manifiesto sin exportar nada, desde la raíz con el entorno ya resuelto:

```sh
uv --cache-dir output/003_gebco/.uv-cache run --offline --project experiments/003_gebco --locked python -B - <<'PY'
import json, sys
sys.path.insert(0, "experiments/003_gebco")
import gebco as g
import numpy as np
p = g.OUT / "import_20261212T232747_160946Z"
m = json.loads((p / "manifest.json").read_text())
a, layers = g.read(g.RAW)
assert json.loads(json.dumps(layers)) == m["layers"]
assert all(v["sha256"] == "6223b041b4e689aca8f0f911e549845ef282f79a35293baf606e1da00fdb98c1" for v in layers.values())
with np.load(p / "grid.npz", allow_pickle=False) as stored:
    assert g.fingerprints(a) == g.fingerprints(stored) == m["arrays"]
assert g.control_points(a) == m["point_checks"]
print("003A: fuentes, matrices y controles coinciden")
PY
```

## Procedencia

GEBCO Bathymetric Compilation Group 2026, GEBCO_2026 Grid, NERC EDS British Oceanographic Data Centre NOC. [DOI: 10.5285/4f68d5c7-45eb-f999-e063-7086abc036fa](https://doi.org/10.5285/4f68d5c7-45eb-f999-e063-7086abc036fa). [Especificación, tabla TID y condiciones de uso](https://www.gebco.net/data-products-gridded-bathymetry-data/gebco2026-grid). No apto para navegación.
