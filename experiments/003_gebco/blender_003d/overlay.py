"""Spanish, high-contrast frame typography and native-cell threshold insets."""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


WIDTH, HEIGHT = 1920, 1080
FONT_REGULAR = Path("/System/Library/Fonts/Supplemental/Arial.ttf")
FONT_BOLD = Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf")
PALETTE = {
    "ink": (13, 30, 42),
    "paper": (247, 241, 224),
    "ochre": (214, 166, 93),
    "limestone": (230, 215, 174),
    "shallow": (59, 153, 150),
    "deep": (15, 49, 72),
    "nodata": (190, 191, 183),
    "accent": (242, 111, 84),
    "white": (255, 252, 240),
}
QUESTION = "¿Cuánto tiene que bajar el mar para que las tres islas queden unidas?"


def format_spanish_number(value, decimals=2):
    formatted = f"{float(value):,.{decimals}f}"
    return formatted.replace(",", "\0").replace(".", ",").replace("\0", ".")


def format_level(level_m):
    level = int(level_m)
    return "0 m" if level == 0 else f"−{abs(level)} m"


def _state_value(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in ("true", "1"):
            return True
        if normalized in ("false", "0"):
            return False
    raise ValueError(f"invalid connectivity state: {value!r}")


def frame_copy(row):
    """Map one timeline row to user-facing text without deriving state from labels."""
    level = int(row["level_m"])
    mm = _state_value(row["mallorca_menorca"])
    mc = _state_value(row["mallorca_cabrera"])
    all_joined = mm and mc and _state_value(row["menorca_cabrera"])
    if level == -38:
        status = "Rejilla: Mallorca–Cabrera separadas" if not mc else "Rejilla: Mallorca–Cabrera conectadas"
    elif level == -39:
        status = "Rejilla: Mallorca–Cabrera conectadas" if mc else "Rejilla: Mallorca–Cabrera separadas"
    elif level == -77:
        status = "Rejilla: Mallorca–Menorca separadas" if not mm else "Rejilla: Mallorca–Menorca conectadas"
    elif level == -78:
        status = "Rejilla: Mallorca–Menorca conectadas" if mm else "Rejilla: Mallorca–Menorca separadas"
    elif level == -120 or all_joined:
        status = "Las tres islas conectadas en la rejilla desde −78 m"
    elif level == 0:
        status = "En la rejilla, las tres áreas siguen separadas"
    elif mc and not mm:
        status = "Rejilla: Mallorca–Cabrera conectadas; Mallorca–Menorca separadas"
    else:
        status = "Conectividad del ráster por vecindad de celdas ortogonales"
    title = QUESTION if level == 0 else "MALLORCA · MENORCA · CABRERA"
    area = format_spanish_number(row["area_km2"])
    gain = format_spanish_number(row["area_gain_km2"])
    gain_sign = "+" if float(row["area_gain_km2"]) >= 0 else "−"
    return {
        "title": title,
        "level_label": format_level(level),
        "status_label": status,
        "area_label": f"Superficie seca del recorte · {area} km²",
        "gain_label": f"Ganancia frente a 0 m · {gain_sign}{gain} km²",
        "disclaimer": "Conectividad por celdas ortogonales · escenario hipotético · sin datación",
        "source_label": "GEBCO 2026 · exageración vertical 3×",
    }


def _font(size, bold=False):
    return ImageFont.truetype(str(FONT_BOLD if bold else FONT_REGULAR), size=size)


def legend_labels():
    return ("Tierra actual", "Plataforma emergida", "Aguas someras", "Mar profundo")


def inset_caption(row, pair_name):
    states = {
        "mallorca_menorca": ("mallorca_menorca", "Mallorca–Menorca"),
        "mallorca_cabrera": ("mallorca_cabrera", "Mallorca–Cabrera"),
    }
    if pair_name not in states:
        raise ValueError(f"unknown island pair: {pair_name!r}")
    key, label = states[pair_name]
    state = "conectadas" if _state_value(row[key]) else "separadas"
    return f"{format_level(row['level_m'])} · {label} {state}"


def native_map_extent(pair_name, plot_width_px, plot_height_px):
    widths = {"mallorca_cabrera": 10.0, "mallorca_menorca": 14.0}
    if pair_name not in widths:
        raise ValueError(f"unknown island pair: {pair_name!r}")
    width_km = widths[pair_name]
    height_km = width_km * float(plot_height_px) / float(plot_width_px)
    return width_km, height_km


def _xy_km(lon, lat, origin):
    radius = 6_371_008.8
    lon0, lat0 = origin
    return (radius * math.cos(math.radians(lat0)) * math.radians(lon - lon0) / 1000.0,
            radius * math.radians(lat - lat0) / 1000.0)


def _category(elevation, valid, level):
    if not valid:
        return PALETTE["nodata"]
    if elevation > level:
        return PALETTE["ochre"] if elevation > 0 else PALETTE["limestone"]
    return PALETTE["shallow"] if level - elevation <= 30 else PALETTE["deep"]


def _nearest_edge_pixel(coordinate, origin, scale, start):
    return start + int(math.floor((coordinate - origin) * scale + 0.5))


def cell_pixel_bounds(x0, x1, y0, y1, *, xmin, ymax, scale, left, top):
    """Use one nearest-pixel transform for shared cell edges, with north at top."""
    return (
        _nearest_edge_pixel(x0, xmin, scale, left),
        _nearest_edge_pixel(ymax - y1, 0.0, scale, top),
        _nearest_edge_pixel(x1, xmin, scale, left),
        _nearest_edge_pixel(ymax - y0, 0.0, scale, top),
    )


def build_native_inset(arrays, point, timeline_row, pair_name, origin_lonlat, step_deg,
                       size=(470, 400)):
    """Draw native complete-cell categories with shared edges and equal XY scale."""
    image = Image.new("RGB", size, PALETTE["ink"])
    draw = ImageDraw.Draw(image)
    width, height = size
    title = ("Rejilla GEBCO · Mallorca–Menorca" if pair_name == "mallorca_menorca"
             else "Rejilla GEBCO · Mallorca–Cabrera")
    draw.text((18, 12), title, font=_font(22, True), fill=PALETTE["paper"])
    draw.text((18, 43), inset_caption(timeline_row, pair_name),
              font=_font(17, True), fill=PALETTE["limestone"])
    left, top, right, bottom = 18, 82, width - 18, height - 54
    draw.rectangle((left, top, right, bottom), fill=PALETTE["deep"], outline=PALETTE["paper"], width=1)
    center_x, center_y = _xy_km(point["lon"], point["lat"], origin_lonlat)
    plot_width, plot_height = right - left, bottom - top
    width_km, height_km = native_map_extent(pair_name, plot_width, plot_height)
    xmin, xmax = center_x - width_km / 2, center_x + width_km / 2
    ymin, ymax = center_y - height_km / 2, center_y + height_km / 2
    scale = plot_width / width_km
    xaxis, yaxis = arrays["lon"], arrays["lat"]
    elevation, valid = arrays["elevation"], arrays["valid_mask"]
    cos_lat0 = math.cos(math.radians(origin_lonlat[1]))
    radius_km = 6_371_008.8 / 1000
    for row, latitude in enumerate(yaxis):
        lat_low, lat_high = latitude - step_deg / 2, latitude + step_deg / 2
        y0 = radius_km * math.radians(lat_low - origin_lonlat[1])
        y1 = radius_km * math.radians(lat_high - origin_lonlat[1])
        if y1 < ymin or y0 > ymax:
            continue
        for col, longitude in enumerate(xaxis):
            lon_low, lon_high = longitude - step_deg / 2, longitude + step_deg / 2
            x0 = radius_km * cos_lat0 * math.radians(lon_low - origin_lonlat[0])
            x1 = radius_km * cos_lat0 * math.radians(lon_high - origin_lonlat[0])
            if x1 < xmin or x0 > xmax:
                continue
            px0, py0, px1, py1 = cell_pixel_bounds(
                x0, x1, y0, y1, xmin=xmin, ymax=ymax,
                scale=scale, left=left, top=top)
            x_start, x_end = max(left, px0), min(right, px1)
            y_start, y_end = max(top, py0), min(bottom, py1)
            if x_end > x_start and y_end > y_start:
                draw.rectangle((x_start, y_start, x_end - 1, y_end - 1),
                               fill=_category(float(elevation[row, col]),
                                              bool(valid[row, col]),
                                              int(timeline_row["level_m"])))
    marker_x, marker_y = center_x, center_y
    mx = _nearest_edge_pixel(marker_x, xmin, scale, left)
    my = _nearest_edge_pixel(marker_y, ymax, -scale, top)
    bracket = 9
    arm = 6
    for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
        x, y = mx + dx * bracket, my + dy * bracket
        draw.line((x, y, x + dx * arm, y), fill=PALETTE["ink"], width=5)
        draw.line((x, y, x, y + dy * arm), fill=PALETTE["ink"], width=5)
        draw.line((x, y, x + dx * arm, y), fill=PALETTE["paper"], width=2)
        draw.line((x, y, x, y + dy * arm), fill=PALETTE["paper"], width=2)
    # Contrasted north cue sits in a small reserved water corner.
    draw.rounded_rectangle((right - 45, top + 10, right - 8, top + 58),
                           radius=7, fill=PALETTE["deep"], outline=PALETTE["paper"], width=1)
    draw.line((right - 27, top + 46, right - 27, top + 24), fill=PALETTE["paper"], width=3)
    draw.polygon(((right - 27, top + 18), (right - 34, top + 29), (right - 20, top + 29)),
                 fill=PALETTE["paper"])
    draw.text((right - 33, top + 42), "N", font=_font(13, True), fill=PALETTE["paper"])
    return image


def _draw_halo_line(draw, start, end, *, accent=False):
    color = PALETTE["accent"] if accent else PALETTE["paper"]
    draw.line((start, end), fill=PALETTE["ink"], width=7)
    draw.line((start, end), fill=color, width=3)


def _draw_marker(draw, pixel, *, accent=False, radius=11):
    px, py = (int(round(float(value))) for value in pixel[:2])
    color = PALETTE["accent"] if accent else PALETTE["paper"]
    draw.ellipse((px - radius, py - radius, px + radius, py + radius),
                 outline=PALETTE["ink"], width=7)
    draw.ellipse((px - radius, py - radius, px + radius, py + radius),
                 outline=color, width=3)
    draw.line((px - radius - 5, py, px + radius + 5, py), fill=PALETTE["ink"], width=5)
    draw.line((px, py - radius - 5, px, py + radius + 5), fill=PALETTE["ink"], width=5)
    draw.line((px - radius - 5, py, px + radius + 5, py), fill=color, width=2)
    draw.line((px, py - radius - 5, px, py + radius + 5), fill=color, width=2)


def _draw_island_labels(image, camera_points_px):
    """Add stable, haloed names with leaders ending at projected coordinates."""
    draw = ImageDraw.Draw(image)
    font = _font(32, True)
    specifications = (
        ("mallorca", "Mallorca", -320, -92, "right"),
        ("menorca", "Menorca", 26, -120, "left"),
        ("cabrera", "Cabrera", -164, 37, "right"),
    )
    for key, label, offset_x, offset_y, side in specifications:
        point = camera_points_px.get(key)
        if not point:
            continue
        px, py = float(point[0]), float(point[1])
        x, y = px + offset_x, py + offset_y
        box = draw.textbbox((x, y), label, font=font, stroke_width=5)
        text_edge = (box[2] + 4, y + 19) if side == "right" else (box[0] - 4, y + 19)
        _draw_halo_line(draw, text_edge, (px, py))
        _draw_marker(draw, point, radius=6)
        draw.text((x, y), label, font=font, fill=PALETTE["paper"],
                  stroke_width=5, stroke_fill=PALETTE["ink"])


def _draw_threshold_link(image, pixel, inset_origin):
    """Link the native-grid inset to its actual projected sill, not nearby sea."""
    if not pixel:
        return
    px, py = int(round(pixel[0])), int(round(pixel[1]))
    if not (0 <= px < image.width and 0 <= py < image.height):
        return
    draw = ImageDraw.Draw(image)
    panel_x, panel_y = inset_origin
    edge = (panel_x, panel_y + 24)
    _draw_halo_line(draw, (px, py), edge, accent=True)
    _draw_marker(draw, (px, py), accent=True, radius=12)


def _draw_footer(image):
    draw = ImageDraw.Draw(image, "RGBA")
    draw.rounded_rectangle((48, 925, 1872, 1060), radius=20,
                           fill=(*PALETTE["ink"], 238),
                           outline=(*PALETTE["paper"], 145), width=2)
    labels = legend_labels()
    swatches = (PALETTE["ochre"], PALETTE["limestone"],
                PALETTE["shallow"], PALETTE["deep"])
    positions = (82, 480, 930, 1370)
    for x, label, color in zip(positions, labels, swatches):
        draw.rounded_rectangle((x, 948, x + 28, 976), radius=3,
                               fill=color, outline=PALETTE["paper"], width=1)
        draw.text((x + 42, 945), label, font=_font(22, True),
                  fill=PALETTE["paper"])
    footer = "GEBCO 2026 · Escenario hipotético sin datación · Exageración vertical 3×"
    draw.text((82, 1002), footer, font=_font(21), fill=PALETTE["limestone"])
    return footer


def composite_frame(physical_path, timeline_row, camera_points_px, sequence, arrays,
                    output_path):
    image = Image.open(physical_path).convert("RGB")
    if image.size != (WIDTH, HEIGHT):
        raise ValueError(f"physical frame must be {WIDTH}x{HEIGHT}")
    copy = frame_copy(timeline_row)
    _draw_island_labels(image, camera_points_px)
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay, "RGBA")
    draw.rounded_rectangle((48, 34, 1872, 214), radius=20, fill=(*PALETTE["ink"], 238),
                           outline=(*PALETTE["paper"], 120), width=2)
    if int(timeline_row["level_m"]) == 0:
        draw.text((82, 53), "¿Cuánto tiene que bajar el mar", font=_font(39, True), fill=PALETTE["paper"])
        draw.text((82, 101), "para unir Mallorca, Menorca y Cabrera?", font=_font(39, True), fill=PALETTE["paper"])
    else:
        draw.text((82, 48), "MALLORCA · MENORCA · CABRERA", font=_font(34, True), fill=PALETTE["paper"])
        draw.text((82, 103), copy["status_label"], font=_font(29, True), fill=PALETTE["limestone"])
    draw.text((1430, 42), copy["level_label"], font=_font(60, True), fill=PALETTE["paper"])
    draw.text((1290, 112), copy["area_label"], font=_font(23, True), fill=PALETTE["paper"])
    draw.text((1290, 157), copy["gain_label"], font=_font(23), fill=PALETTE["limestone"])
    level = int(timeline_row["level_m"])
    pair = None
    point_name = None
    if level in (-38, -39):
        pair, point_name = "mallorca_cabrera", "collado_mallorca_cabrera"
    elif level in (-77, -78):
        pair, point_name = "mallorca_menorca", "collado_mallorca_menorca"
    if pair:
        points = {point["name"]: point for point in sequence["geographic_points"]}
        inset = build_native_inset(arrays, points[point_name], timeline_row, pair,
                                   sequence["origin_lonlat"], sequence["step_degrees"])
        inset_layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
        inset_origin = (1425, 510)
        inset_layer.alpha_composite(inset.convert("RGBA"), inset_origin)
        overlay = Image.alpha_composite(overlay, inset_layer)
        _draw_threshold_link(image, camera_points_px.get(point_name), inset_origin)
    composed = Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")
    footer = _draw_footer(composed)
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    composed.save(output, format="PNG", optimize=False)
    return {"copy": copy, "size": list(composed.size), "level_m": level,
            "inset_pair": pair, "inset_point": point_name,
            "footer": footer, "island_labels": ["Mallorca", "Menorca", "Cabrera"]}
