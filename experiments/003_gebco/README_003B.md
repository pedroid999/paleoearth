# 003B · Conectividad estática y anchura de sección

Usar la importación real validada en 003A y el ZIP original conservado. Este análisis no modifica las alturas ni requiere Blender. Los resultados son escenarios sin fecha.

## Ejecución sin red

Desde la raíz del repositorio, con el entorno de 003A ya disponible:

```sh
MPLCONFIGDIR="$PWD/output/003_gebco/.mpl" uv --cache-dir output/003_gebco/.uv-cache run --offline --project experiments/003_gebco --locked python -B -m unittest discover -s experiments/003_gebco -v
MPLCONFIGDIR="$PWD/output/003_gebco/.mpl" uv --cache-dir output/003_gebco/.uv-cache run --offline --project experiments/003_gebco --locked python -B experiments/003_gebco/analyze.py --input-dir output/003_gebco/import_20261212T232747_160946Z
```

Repetir la segunda orden para obtener una carpeta nueva en `output/003_gebco/analysis_<UTC>/`. `--input-dir` es obligatorio. Parámetros en metros: `--half-span-m 3000` para la dirección local y `--offset-m 1000` para las estaciones de sensibilidad. Rechazar ejecuciones incompletas sin manifiesto. Comparar `scientific_sha256` entre ejecuciones y los SHA-256 de los CSV: se excluyen fechas, rutas y tiempos. La huella científica usa JSON de las tablas con claves ordenadas, separadores compactos y sin NaN. El código local de 003B se identifica por sus propias huellas; la etiqueta 003A solo fija el importador.

## Auditar el resultado

Abrir `report.md` dentro de la ejecución: incluye hipótesis, ecuaciones, resultados, mapas y limitaciones. Los PNG muestran extensiones nativas, norte arriba, con ancho corregido por coseno de latitud media del panel; la escala es local. CSV en UTF-8, grados positivos E y N, celdas [fila sur→norte, columna oeste→este] e índices desde cero. Vacío = no aplicable o ausente; las áreas son horizontales en km², las distancias y cotas en metros.

| Archivo | Interpretación |
|---|---|
| anchors.csv, patches.csv | Anclas fijas y manchas candidatas de Cabrera Gran; selección por área máxima y mayor elevación, empate por fila y columna. |
| levels.csv | Tierra válida z > L con cuatro vecinos, 0 a −140 m y transiciones. Áreas individuales compartidas tras una fusión; unión sin repeticiones. `*_edge` indica contacto del grupo con el borde. Agua al borde o encerrada por cuatro vecinos; no se inundan los ausentes. |
| connections.csv | H por par y vecindad; niveles enteros ceil(H) y ceil(H)−1 verificados por búsqueda en anchura. `third_prejoined` es la tercera isla ya incorporada a un extremo; `witness_via` indica cruce de tierra actual de esa tercera isla; `bypass_modern_third` contrasta si existe un camino que la evita. |
| route.csv | Celdas en orden Mallorca–Menorca, cotas y TID, distancia acumulada, límite, cuello y tramo entre costas modernas. |
| corridor.csv | Sección base con desplazamiento y giro cero. Ángulo desde el norte en sentido horario; giro positivo antihorario. `direction_from/to` son índices de la ruta. Los extremos 0/1 delimitan la parte observada; `width_m` queda vacía si no hay conexión, si el centro no está seco o si se alcanza un borde o dato ausente. `observed_m` conserva la longitud parcial en censuras. |
| sensitivity.csv, tid_counts.csv | Desplazamientos hipotéticos de todo el relieve y distribución local de categorías, incluidos TID ausentes. |

Las áreas usan activación incremental en orden descendente para tierra y ascendente para agua; no se suman varios grupos con la misma raíz. Se comprueba el balance contra el dominio válido. `channel.py` no lee ficheros. Las pruebas comparan los umbrales de componentes disjuntas con búsquedas exhaustivas en rejillas pequeñas y controlan empates, igualdad, huecos, diagonales, uniones, área por latitud y cortes censurados.

GEBCO Bathymetric Compilation Group 2026, GEBCO_2026 Grid, NERC EDS British Oceanographic Data Centre NOC. [DOI: 10.5285/4f68d5c7-45eb-f999-e063-7086abc036fa](https://doi.org/10.5285/4f68d5c7-45eb-f999-e063-7086abc036fa). No apto para navegación.
