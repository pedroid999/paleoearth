# Experimento 004A · Golfo de León

## Resultado

Cuantifica superficie marina expuesta, conexión al continente y cambios del frente en nueve secciones congeladas sobre GEBCO 2026 moderno. No fecha la exposición ni demuestra movilidad humana. Las ejecuciones quedan parciales hasta completar revisión independiente.

## Prueba y repetición offline

Usa CPython 3.12 y las dependencias del uv.lock de 003_gebco. No requiere instalar paquetes ni acceso a red.

```sh
UV_PYTHON_DOWNLOADS=never MPLCONFIGDIR="$PWD/output/004_gulf_of_lion/.mpl" uv --cache-dir output/003_gebco/.uv-cache run --offline --project experiments/003_gebco --locked python -B -m unittest discover -s experiments/004_gulf_of_lion -v
```

La selección quedó congelada antes de comparar cotas en output/004_gulf_of_lion/run_20261213T172032Z/selection_frozen.json. Genera dos rutas frescas y distintas con STAMP_A y STAMP_B sustituidos por UTC únicos; no crees antes las carpetas:

```sh
export UV_PYTHON_DOWNLOADS=never MPLCONFIGDIR="$PWD/output/004_gulf_of_lion/.mpl"
STAMP_A="$(date -u +%Y%m%dT%H%M%SZ)"
sleep 1
STAMP_B="$(date -u +%Y%m%dT%H%M%SZ)"
RUN_A="output/004_gulf_of_lion/run_$STAMP_A"
RUN_B="output/004_gulf_of_lion/run_$STAMP_B"
uv --cache-dir output/003_gebco/.uv-cache run --offline --project experiments/003_gebco --locked python -B experiments/004_gulf_of_lion/run_g3.py --source-run output/004_gulf_of_lion/run_20261213T172032Z --run-dir "$RUN_A"
uv --cache-dir output/003_gebco/.uv-cache run --offline --project experiments/003_gebco --locked python -B experiments/004_gulf_of_lion/run_g3.py --source-run output/004_gulf_of_lion/run_20261213T172032Z --run-dir "$RUN_B"
uv --cache-dir output/003_gebco/.uv-cache run --offline --project experiments/003_gebco --locked python -B experiments/004_gulf_of_lion/compare_g3.py --run-a "$RUN_A" --run-b "$RUN_B"
uv --cache-dir output/003_gebco/.uv-cache run --offline --project experiments/003_gebco --locked python -B experiments/004_gulf_of_lion/verify_g3.py --run-dir "$RUN_A"
uv --cache-dir output/003_gebco/.uv-cache run --offline --project experiments/003_gebco --locked python -B experiments/004_gulf_of_lion/verify_g3.py --run-dir "$RUN_B"
```

Incluye UV_PYTHON_DOWNLOADS=never y MPLCONFIGDIR como en el test para cada llamada. compare_g3.py exige igualdad byte a byte de los cinco CSV y compara hashes por dtype, forma y bytes de cada array NPZ. verify_g3.py recalcula conectividad mediante flood fill independiente y áreas esféricas. Inspecciona los cinco PNG y el informe de ambas rutas. No sobrescribas ejecuciones anteriores.

## Datos y adquisición

Respuestas CEDA originales, inmutables, y formularios metadata:
- data/raw/gebco_2026/gulf_of_lion/GEBCO_2026_elevation.dods
- data/raw/gebco_2026/gulf_of_lion/GEBCO_2026_elevation.nc.html
- data/raw/gebco_2026/gulf_of_lion/GEBCO_2026_tid.dods
- data/raw/gebco_2026/gulf_of_lion/GEBCO_2026_tid.nc.html

Recorte DAP2 XDR 720 × 960; índices latitud [31560:1:32279], longitud [43680:1:44639]; centros 41.5020833–44.4979167° N, 2.0020833–5.9979167° E; WESN 2, 6, 41.5, 44.5. ceda_opendap.py valida XDR y crea NetCDF sin remuestreo. La hora original de transferencia no quedó preservada; no la infieras desde mtime. GEBCO declara creación del producto 2026-04-17.

Para repetir la descarga pública anónima (opcional, requiere autorización de red para esta descarga concreta), solicita solo estas respuestas limitadas y sus páginas .nc.html, nunca los NetCDF globales:
- Superficie: https://dap.ceda.ac.uk/thredds/dodsC/bodc/gebco/global/gebco_2026/ice_surface_elevation/netcdf/GEBCO_2026.nc.dods?elevation%5B31560:1:32279%5D%5B43680:1:44639%5D
- TID: https://dap.ceda.ac.uk/thredds/dodsC/bodc/gebco/global/gebco_2026/type_identifier_grid/netcdf/gebco_2026_tid.nc.dods?tid%5B31560:1:32279%5D%5B43680:1:44639%5D

Ejemplo explícito de almacenamiento de respuestas y metadata originales (solo si se autoriza esa descarga):

```sh
RAW="data/raw/gebco_2026/gulf_of_lion"
curl -q -fsS --proto '=https' --max-filesize 5000000 --max-time 90 --globoff --no-clobber -o "$RAW/GEBCO_2026_elevation.dods" 'https://dap.ceda.ac.uk/thredds/dodsC/bodc/gebco/global/gebco_2026/ice_surface_elevation/netcdf/GEBCO_2026.nc.dods?elevation%5B31560:1:32279%5D%5B43680:1:44639%5D'
curl -q -fsS --proto '=https' --max-filesize 5000000 --max-time 90 --globoff --no-clobber -o "$RAW/GEBCO_2026_tid.dods" 'https://dap.ceda.ac.uk/thredds/dodsC/bodc/gebco/global/gebco_2026/type_identifier_grid/netcdf/gebco_2026_tid.nc.dods?tid%5B31560:1:32279%5D%5B43680:1:44639%5D'
curl -q -fsS --proto '=https' --max-filesize 1000000 --max-time 90 --globoff --no-clobber -o "$RAW/GEBCO_2026_elevation.nc.html" 'https://dap.ceda.ac.uk/thredds/dodsC/bodc/gebco/global/gebco_2026/ice_surface_elevation/netcdf/GEBCO_2026.nc.html'
curl -q -fsS --proto '=https' --max-filesize 1000000 --max-time 90 --globoff --no-clobber -o "$RAW/GEBCO_2026_tid.nc.html" 'https://dap.ceda.ac.uk/thredds/dodsC/bodc/gebco/global/gebco_2026/type_identifier_grid/netcdf/gebco_2026_tid.nc.html'
```

Conserva las respuestas sin cambios y compara sus SHA-256 con products.json. No uses cuentas, cookies, tokens, credenciales ni datos fuera de este recorte. La conversión debe dirigirse a una carpeta vacía; no reescribas datos ni ejecuciones anteriores.

## Contrato científico

- GEBCO Bathymetric Compilation Group (2026), *The GEBCO_2026 Grid – a continuous terrain model for oceans and land at 15 arc-second intervals*, DOI 10.5285/4f68d5c7-45eb-f999-e063-7086abc036fa. La [página de productos GEBCO](https://www.gebco.net/data-products/gridded-bathymetry-data) indica dominio público bajo sus condiciones y descargo. No apto para navegación.
- Elevación en metros, positiva hacia arriba. Tierra seca estricta z > L; igualdad sigue húmeda. Nodata y cero válido separados.
- S0: agua basal z ≤ 0 conectada a semillas profundas; I0: agua basal restante. El borde no define mar.
- D(L)=valid ∩ (z>L); P=S0∩D(L); A=P conectado por 4 vecinos a anclas continentales; insular=P−A; interior=I0∩D(L). Área esférica nativa por fila. Ganancia cuenta solo celdas inicialmente húmedas.
- Serie principal 4 vecinos; sensibilidad 8 vecinos en 0, −60, −90, −120 m. Tres perfiles primarios y paralelas ±5 km, congelados usando controles modernos antes de comparar.
- TID identifica tipo de fuente, no incertidumbre vertical: 16 sensor óptico; 17 combinación de métodos directos; 40 predicción; 44 restringido por sondeos con interpolación gravimétrica. Metadata local de TID termina el DOI en ...036f y la superficie en ...036fa; se conservan ambos textos.

El dominio puede cortar la plataforma a −120 m: componentes conectados al borde se informan como censurados y no se completan artificialmente. Topografía actual incorpora sedimentación, erosión, subsidencia y cambios posteriores; no se corrigen ni fechan.

## Salidas y sellado posterior

Cada run incluye levels.csv (121 niveles), sensitivity.csv (2 reglas × 4 niveles × 9 perfiles), transects.csv, profiles.csv (intervalos y todos los cruces), components.csv, grid.npz, cinco PNG, informe.md, products.json y estados parciales. products.json incluye UTC, metadata de fuente, hashes de datos, código, selección, CSV y arrays NPZ; excluye los timestamps internos del ZIP para la huella de array. El runner valida las áreas ponderadas de P, A, insular e interior contra las cuatro cotas clave antes de producir las figuras.

Después de inspeccionar visualmente los cinco PNG y el informe en ambas rutas, genera audit.json para cada ruta. El comando realiza el flood-fill/áreas independiente, verifica igualdad de las dos ejecuciones y exige la confirmación visual explícita:

```sh
uv --cache-dir output/003_gebco/.uv-cache run --offline --project experiments/003_gebco --locked python -B experiments/004_gulf_of_lion/audit_g3.py --run-dir "$RUN_A" --compare-run "$RUN_B" --visual-review-passed
uv --cache-dir output/003_gebco/.uv-cache run --offline --project experiments/003_gebco --locked python -B experiments/004_gulf_of_lion/audit_g3.py --run-dir "$RUN_B" --compare-run "$RUN_A" --visual-review-passed
```

Solo cuando ambos audit.json indiquen `passed`, sella cada ejecución:

```sh
UV_PYTHON_DOWNLOADS=never MPLCONFIGDIR="$PWD/output/004_gulf_of_lion/.mpl" uv --cache-dir output/003_gebco/.uv-cache run --offline --project experiments/003_gebco --locked python -B experiments/004_gulf_of_lion/seal.py --run-dir "$RUN_A" --confirm-independent-audit
UV_PYTHON_DOWNLOADS=never MPLCONFIGDIR="$PWD/output/004_gulf_of_lion/.mpl" uv --cache-dir output/003_gebco/.uv-cache run --offline --project experiments/003_gebco --locked python -B experiments/004_gulf_of_lion/seal.py --run-dir "$RUN_B" --confirm-independent-audit
```

El sealer requiere audit.json con status=passed, science_sha256 coincidente, visual_review_passed=true y cross_run_match_passed=true; revalida huellas de ciencia, figuras, informe, datos, código, lock y selección, y crea manifest.json con apertura exclusiva. Rechaza cambios y reseal. No implica publicación ni aprobación científica adicional.
