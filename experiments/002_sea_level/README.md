# PaleoEarth 002 · Nivel del mar y conectividad

Experimento geométrico sobre la superficie **sintética** de 001, sin fechas ni interpretación paleoclimática. Las áreas son proyecciones horizontales, no superficies de ladera. Se ejecuta con Blender 5.3.1, Python 3.13 y NumPy 2.3.4 incluidos en la instalación de referencia. No requiere red, datos ni complementos.

## Repetir las mediciones sin Blender

Desde la raíz del repositorio, con un intérprete que tenga NumPy:

```sh
python3 -B -m unittest discover -s experiments/002_sea_level -v
cd experiments/002_sea_level
python3 -B -c 'import analysis as a; _, f = a.reference(); print(f.shape, f.dtype, a.digest(f)); print(a.analyze(f))'
```

En macOS, si falta NumPy, sustituir `python3` por el intérprete de la instalación, por ejemplo `/Applications/Blender.app/Contents/Resources/5.3/python/bin/python3.13`. El análisis no importa `bpy`. Las pruebas cubren una cuadrícula rectangular con pasos desiguales, igualdad con la lámina, contacto diagonal, desempates, umbral de área, un paso de cota −7 m y una depresión cerrada. La prueba de 001 verifica áreas, monotonía, intervalos, hash y vuelta a cero.

## Repetir la comparación visual

En la consola Python de Blender, sustituir la ruta absoluta. Cargar el script no genera imágenes. Solo llamar a `render` si se desea iniciar **otra ejecución**; son tres intentos por ejecución, sin reintentos.

```python
import runpy
pe = runpy.run_path("/ruta/al/repositorio/experiments/002_sea_level/run.py")
st = pe["prepare"]()
# Revisar controles, márgenes UV y datos antes del primer render.
pe["render"](st, 0)
pe["render"](st, -60)
pe["render"](st, -120)
pe["finish"](st)
```

`prepare` construye la escena privada `PE_Experiment_002` o reutiliza sus recursos identificados; repite la entrada de construcción y comprueba que las identidades se mantienen. No elimina recursos. Si detecta identificadores incompatibles o recursos compartidos, detenerse e inspeccionar el archivo, sin purgar datos. No editar ni vincular estos recursos entre ejecuciones.

Para cambiar solo la cota en una escena ya preparada, cargar el script y usar `pe["set_level"](-120)` y después `pe["set_level"](0)`. Esto cambia la posición del agua, la profundidad y la transición de playa, sin recalcular el relieve ni mover la cámara.

Se emplea el estilo final de 001, con cámara encuadrada una vez para −120 m. La roca de altura depende de la Z absoluta, no de la distancia al agua. La mezcla de arena usa la altura relativa de 2 a 16 m y la pendiente. Por encima de 16 m originales se mantiene fuera de esa banda a todas las cotas. El agua usa Z del plano menos el atributo `bottom_m`; el ruido se evalúa en XY fijo. El aspecto del terreno que emerge es ilustrativo.

Se comprueban coordenadas, transformaciones, cotas de los materiales, controles de cámara y luz, fondo y proyección de los vértices emergidos en los cinco escenarios antes de renderizar. También se comparan las referencias de escenas originales, mundos, cámaras, objetos y materiales, las transformaciones y los principales ajustes de salida. No es una comparación binaria de todo el archivo. `finish` vuelve a 0 m, comprueba los datos y guarda **una copia del archivo completo**, que puede incluir otras escenas, sin redirigir el archivo abierto.

## Método y salidas

- Una generación de 001 por ejecución: semilla 34179, dominio 12 000 × 10 000 m, 513 × 513 muestras. Se comprueba que no hay valores no finitos y que todos los bordes quedan por debajo de −120 m. La consola muestra el rango y SHA-256 de los bytes contiguos del campo `float32`.
- Cada una de las 512 × 512 celdas representa 23,4375 × 19,53125 m, en total 120 km². Se usa la media de cuatro esquinas en doble precisión; solo la media estrictamente superior al nivel está seca. La ganancia porcentual se refiere a la superficie seca a 0 m.
- Grupos de cuatro vecinos, sin diagonales, tanto para tierra como para agua. Se recorren también los grupos mojados y se descuentan los que tocan cualquier borde para obtener las depresiones aisladas. Son parte del área sumergida, no océano abierto. El plano llena todos los puntos bajos sin simular drenaje.
- A 0 m se escoge el grupo mayor y se numeran los islotes de al menos 0,01 km² por área decreciente. Los empates y máximos se resuelven por primera aparición en orden de filas desde el suroeste. Las anclas son las celdas de mayor cota de cada grupo y no cambian. Las celdas menores no se eliminan. La aparición de grupos nuevos puede aumentar el recuento al bajar el agua.
- Se acota cada unión con el continente por bisección en metros enteros, entre la última cota desconectada y la primera conectada. La precisión de 1 m se limita a este modelo: el muestreo y la vecindad pueden cerrar o abrir canales estrechos; la intersección visual del plano con los triángulos no es el contorno exacto de las celdas.

Cada ejecución crea `output/renders/002_<fecha>_<hora>_<microsegundos>/` con `measurements.csv` (niveles y conexiones), `anchors.csv` (índices, coordenadas y límites), `plan.png` y `sea_0.png`, `sea_-60.png`, `sea_-120.png`. La escena se guarda en `output/scenes/<identificador>.blend`.

**Mapa:** norte arriba, este a la derecha, 1200 × 1000 píxeles, 10 m/píxel, origen en el centro. Verde = tierra a 0 m; ocre = terreno que emerge al bajar a −120 m; azul = superficie aún sumergida, incluidas depresiones. Los anillos blancos señalan las anclas de los islotes; `x_m` crece hacia el este, `y_m` hacia el norte. El mapa no interviene en las mediciones.

## Registro de ejecución · 002_20261212_235614_626674

Campo `float32` de 513 × 513, de −893,66 a 850 m; máximo en el borde: −293,46 m. SHA-256: `f6ae5090216a3a5ede988ab538abe9434640357156b4f0303f8209524bc4b737`.

| Nivel (m) | Seca (km²) | Ganancia (km²) | Aumento | Mayor (km²) | Grupos: total / ≥0,01 km² | Agua aislada: celdas / km² |
|---:|---:|---:|---:|---:|---:|---:|
| 0 | 29,471 | 0,000 | 0,00 % | 28,822 | 9 / 4 | 9 / 0,0041 |
| −30 | 44,721 | 15,249 | 51,74 % | 44,667 | 10 / 3 | 69 / 0,0316 |
| −60 | 51,189 | 21,718 | 73,69 % | 50,973 | 12 / 6 | 483 / 0,2211 |
| −90 | 56,776 | 27,304 | 92,65 % | 56,713 | 13 / 2 | 2729 / 1,2492 |
| −120 | 61,354 | 31,882 | 108,18 % | 61,354 | 1 / 1 | 1967 / 0,9004 |

Los tres islotes ya estaban unidos a la isla principal a −30 m. Última cota desconectada → primera conectada, con coordenadas (este; norte) en metros: I01 (−3902; −1162), −11 → −12 m; I02 (4184; −1787) e I03 (3832; −2041), −4 → −5 m.

**Verificación:** cinco pruebas superadas. En Blender, la construcción repetida conservó los recursos y el margen mínimo proyectado fue del 8 %. Coincidieron las huellas SHA de mallas, transformaciones, controles de sombreado y ajustes de render de las escenas originales. Se recuperaron el nivel 0 m y sus métricas; las salidas anteriores permanecieron intactas.

**Inspección de los tres PNG (tres intentos):** cumbres estables, costa más extensa, bajos turquesa y una depresión inundada cerrada a −120 m. Sin recortes evidentes.

**Tiempos:** campo 0,358 s; análisis 0,923 s; construcción y comprobaciones 0,384 s; renders a 0, −60 y −120 m: 2,602, 1,056 y 1,024 s; copia de la escena 0,088 s.
