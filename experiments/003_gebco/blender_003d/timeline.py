"""Pure, deterministic schedule for the 003D sea-level sequence."""

from __future__ import annotations

FPS = 24
LEVEL_HOLDS = {
    0: 48,
    -38: 36,
    -39: 36,
    -77: 36,
    -78: 44,
    -120: 60,
}
EXPECTED_FRAMES = 720
PAIR_LABELS = {
    "mallorca_menorca": "Mallorca–Menorca conectadas",
    "mallorca_cabrera": "Mallorca–Cabrera conectadas",
    "menorca_cabrera": "Menorca–Cabrera conectadas",
}


def build_timeline(level_results, fps=FPS):
    """Expand 121 one-metre observations into a constant-rate frame table."""
    expected_levels = list(range(0, -121, -1))
    observed = [int(row["level_m"]) for row in level_results]
    if observed != expected_levels:
        raise ValueError("levels must contain 121 consecutive levels descending by one metre from 0 to -120")
    if fps != FPS:
        raise ValueError(f"timeline frame rate must be {FPS} fps")
    by_level = {int(row["level_m"]): row for row in level_results}
    baseline = float(by_level[0]["area_km2"])
    rows = []
    previous_states = {name: False for name in PAIR_LABELS}
    frame = 1
    for level in expected_levels:
        observation = by_level[level]
        area = float(observation["area_km2"])
        area_gain = float(observation.get("area_gain_km2", area - baseline))
        states = observation["pair_states"]
        if set(states) != set(PAIR_LABELS):
            raise ValueError(f"pair states are incomplete at {level} m")
        events = [PAIR_LABELS[name] for name in PAIR_LABELS
                  if bool(states[name]) and not previous_states[name]]
        previous_states = {name: bool(states[name]) for name in PAIR_LABELS}
        duration = LEVEL_HOLDS.get(level, 4)
        render_reference = f"level_{level:+04d}m.png"
        for offset in range(duration):
            rows.append({
                "frame": frame,
                "time_s": (frame - 1) / FPS,
                "level_m": level,
                "area_km2": area,
                "area_gain_km2": area_gain,
                "mallorca_menorca": bool(states["mallorca_menorca"]),
                "mallorca_cabrera": bool(states["mallorca_cabrera"]),
                "menorca_cabrera": bool(states["menorca_cabrera"]),
                "event_labels": "; ".join(events) if offset == 0 else "",
                "render_level_m": level,
                "render_reference": render_reference,
            })
            frame += 1
    if len(rows) != EXPECTED_FRAMES:
        raise ArithmeticError(f"schedule has {len(rows)} frames; expected {EXPECTED_FRAMES}")
    return rows


def level_spans(rows):
    """Return inclusive start/end frames for each discrete level."""
    spans = []
    start = 1
    previous = rows[0]["level_m"]
    for row in rows[1:]:
        if row["level_m"] != previous:
            spans.append({"level_m": previous, "start_frame": start,
                          "end_frame": row["frame"] - 1})
            previous, start = row["level_m"], row["frame"]
    spans.append({"level_m": previous, "start_frame": start,
                  "end_frame": rows[-1]["frame"]})
    return spans
