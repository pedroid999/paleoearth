"""Spanish scientific report from 003B tables, without external services."""
from collections import Counter
import math
import numpy as np

from channel import R, STEP
from gebco import CREDIT, DOI, TID, DOC

WINDOW = 10
SUMMARY = (0, -20, -40, -60, -80, -100, -120, -130, -140)


def distributions(a, route):
    p = next(k for k in route if k["neck"])
    i, j = p["row"], p["col"]
    radius = range(-WINDOW, WINDOW + 1)
    groups = {"Cuello": [(i, j)],
              "Limitantes": [(k["row"], k["col"]) for k in route if k["limiting"]],
              "Entre costas": [(k["row"], k["col"]) for k in route if k["interisland"]],
              "Ventana": [(i+di, j+dj) for di in radius for dj in radius]}
    rows = []
    for group, cells in groups.items():
        counts = Counter(None if a["tid_mask"][p] else int(a["tid"][p]) for p in cells)
        for k, n in counts.items():
            label = TID.get(k, "Sin catalogar") if k is not None else "Ausente"
            rows.append(dict(zone=group, tid=k, source=label, count=n, total=len(cells), pct=100*n/len(cells)))
    return rows


def km(value):
    return "—" if value is None else f"{value/1000:.3f}"


def write(folder, a, data, meta):
    levels = {v["level_m"]: v for v in data["levels"]}
    neck = next(v for v in data["route"] if v["neck"])
    main, cab, indirect = data["connections"][:3]
    first = main["connected_m"]
    dry_south = next((v for v in levels if np.any((a["elevation"][0] > v) & ~a["elevation_mask"][0])), None)
    contact = next((v for v, r in levels.items() if r["cabrera_edge"]), None)
    dx = R * math.radians(STEP) * math.cos(math.radians(neck["lat"]))
    dy = R * math.radians(STEP)
    lines = [f"""# 003B · ¿Cuándo aparece un paso seco?

Con cuatro vecinos, Mallorca y Menorca se conectan por primera vez entre los escenarios enteros a **{first} m**. El collado rasterizado está a **{main['h_m']:g} m**: la igualdad no cuenta como tierra. Cabrera Gran ya pertenece al grupo de Mallorca desde {cab['connected_m']} m. A −120 m emergen **{levels[-120]['gain_km2']:.2f} km² adicionales** dentro del recorte, no solo en el canal. No se asignan fechas.

**Fuente:** {CREDIT}. [DOI {DOI}](https://doi.org/{DOI}). [Especificación y códigos](https://www.gebco.net/data-products-gridded-bathymetry-data/gebco2026-grid). No apto para navegación.

## Cómo se identifica la conexión

Centros GEBCO nativos S→N, O→E, sin interpolación, con z válida > L. Alturas ausentes fuera del grafo. Conjuntos disjuntos activados en cotas descendentes, consultados solo tras completar empates. El primer contacto da H = máximo de las cotas mínimas de los caminos. Un recorrido en anchura independiente verificó ambos estados de cada par. Anclas fijas desde 0 m (fila y columna desde cero):

| Isla | Celda | ° E | ° N | m | TID |
|---|---|---:|---:|---:|---:|"""]
    for p in data["anchors"]:
        lines.append(f"| {p['island']} | {p['row']}, {p['col']} | {p['lon']:.6f} | {p['lat']:.6f} | {p['elevation_m']:g} | {p['tid']} |")
    lines.append(f"""
Inca y Alaior proceden de los controles de 003A. Cabrera: máximo de la mayor mancha seca ortogonal en 2,90–3,00° E y 39,10–39,18° N ({data['patches'][0]['cells']} celdas, no el islote al norte). Ver [parches](patches.csv).

| Par | Vecinos | H (m) | Separado (m) | Unido (m) | Limitantes del testigo | Toca borde |
|---|---:|---:|---:|---:|---:|---|""")
    for p in data["connections"]:
        lines.append(f"| {p['pair']} | {p['neighbors']} | {p['h_m']:g} | {p['disconnected_m']} | {p['connected_m']} | {p['limiting_cells']} | {'sí' if p['witness_edge'] else 'no'} |")
    lines.append(f"""
La coincidencia de umbrales entre 4 y 8 vecinos no garantiza rutas iguales. Menorca se incorpora al grupo Mallorca–Cabrera; el testigo Menorca–Cabrera pasa por {indirect['witness_via']}. {'También se encontró un itinerario que evita las celdas de la Mallorca actual.' if indirect['bypass_modern_third'] else 'No se encontró un desvío que evite esa isla actual.'} No se demuestra una conexión exclusiva. Los −68 m del control marino no describen un camino.

![Comparación geográfica](comparison.png)

## Balance horizontal del recorte

A = R² Δλ (sin φN − sin φS) por fila, bordes en radianes y R = {R} m. La unión cuenta una sola vez cada grupo anclado, aunque su área aparezca repetida por isla en [la serie](levels.csv). La ganancia compara toda la tierra con 0 m. Grupos nuevos y fusiones permiten recuentos no monótonos.

| L m | Seco km² | Δ km² | Δ % | Unión km² | Grupos | Agua al borde km² | Aislada km² |
|---:|---:|---:|---:|---:|---:|---:|---:|""")
    summary = sorted(set(SUMMARY).union(*(set([p["connected_m"], p["disconnected_m"]]) for p in data["connections"])), reverse=True)
    for level in summary:
        r = levels[level]
        lines.append(f"| {level} | {r['dry_km2']:.2f} | {r['gain_km2']:.2f} | {r['gain_pct']:.2f} | {r['union_km2']:.2f} | {r['components']} | {r['open_km2']:.2f} | {r['enclosed_km2']:.2f} |")
    lines.append(f"""
La inundación plana cubre depresiones sin drenaje. Se clasifican por cuatro vecinos las celdas mojadas conectadas al borde y las aisladas; «al borde» no acredita conexión oceánica exterior. Primera tierra en el límite sur: {dry_south} m. El grupo de Cabrera toca el límite desde {contact} m. Áreas limitadas al rectángulo: puede faltar tierra o existir conexiones externas que no se modelan.

![Curva de áreas](area_curve.png)

## Anchura local del canal

Testigo más corto en pasos ortogonales a {first} m, con prioridad este, norte, oeste y sur. Entre la última costa actual previa a las celdas limitantes y la primera posterior se elige la celda limitante más próxima al punto medio por distancia acumulada (**{neck['lon']:.6f}° E, {neck['lat']:.6f}° N**, índice {neck['index']}). No implica un collado único ni la mínima anchura global.

Dirección local por la cuerda entre estaciones próximas a ±{meta['rules']['half_span_m']:g} m de recorrido; corte perpendicular en plano tangente local esférico. Escala en el cuello: {dx:.1f} × {dy:.1f} m/celda. Se intersectan todas las líneas de la cuadrícula, sin sumar intervalos tras encontrar agua. Una esquina aislada no aporta longitud. Borde o ausencia censuran la medida. Se mantienen los mismos cortes: el central, rotaciones ±15° y estaciones vecinas a unos ±{meta['rules']['offset_m']:g} m. La variación es geométrica, no estadística.

| L m | Central km | Celdas | −15° km | +15° km | Antes km | Después km | Estado |
|---:|---:|---:|---:|---:|---:|---:|---|""")
    for level in summary:
        r, *others = [s for s in data["corridor"] if s["level_m"] == level]
        state = r["reason"] or ("1–2 celdas" if r["cells"] <= 2 else "medida")
        variants = " | ".join(km(o["width_m"]) for o in others)
        lines.append(f"| {level} | {km(r['width_m'])} | {r['cells']} | {variants} | {state} |")
    lines.append(f"""
Véanse [tramos, extremos y censuras](corridor.csv) y [ruta y limitantes](route.csv). Los guiones indican falta de medida, no anchura cero. Las cifras decimales facilitan la reproducción, no indican precisión física.

![Secciones de control](corridor.png)

## Procedencia y sensibilidad

Ventana de {2*WINDOW+1} × {2*WINDOW+1} centros alrededor del cuello, incluidas todas las categorías. Porcentajes sobre cada conjunto; las zonas se solapan.

| Zona | TID | Procedencia | Celdas/total | % |
|---|---:|---|---:|---:|""")
    for t in data["tid_counts"]:
        lines.append(f"| {t['zone']} | {t['tid']} | {t['source']} | {t['count']}/{t['total']} | {t['pct']:.2f} |")
    lines.append(f"""
![Tipos de fuente](tid.png)

Un desplazamiento uniforme δ del relieve equivale a usar L−δ: H cambia en δ. Para δ = −10, −5, −1, +1, +5, +10 m, los primeros niveles conectados Mallorca–Menorca son {', '.join(str(first+d) for d in (-10,-5,-1,1,5,10))} m respectivamente. [Todos los escenarios](sensitivity.csv). No son errores medidos, probabilidades ni intervalos de confianza.

La malla de 15″ puede omitir pasos estrechos. La cuantización vertical a metros enteros no define la exactitud batimétrica. TID describe procedencia, no error. Referencia horizontal WGS84 asumida; nivel medio nominal y fuentes verticales heterogéneas. El fondo moderno no incluye aquí evolución sedimentaria, erosión, tectónica, ajuste glacioisostático ni cambios regionales del nivel relativo. Estos escenarios no establecen duración, hábitats ni desplazamientos humanos.
""")
    (folder / "report.md").write_text("\n".join(lines), encoding="utf-8")
