"""Elevation-anchored terrain palette shared by the Blender scene and tests."""

TERRAIN_MIN_M = -2700.0
TERRAIN_MAX_M = 1304.0
DRY_SHELF_COLOR = (0.85, 0.69, 0.43, 1.0)
MODERN_LAND_COLOR = (0.60, 0.40, 0.20, 1.0)
SHALLOW_WATER_COLOR = (0.13, 0.49, 0.45, 1.0)
DEEP_WATER_COLOR = (0.008, 0.055, 0.12, 1.0)


def normalized_elevation(elevation_m):
    """Map metres to the same clamped interval used by Blender's MapRange."""
    return (float(elevation_m) - TERRAIN_MIN_M) / (TERRAIN_MAX_M - TERRAIN_MIN_M)


def terrain_color_stops():
    """Return sorted ramp stops, with the dry shelf ending at exactly 0 m."""
    zero = normalized_elevation(0.0)
    one_metre = normalized_elevation(1.0)
    return (
        (0.0, (0.012, 0.035, 0.075, 1.0)),
        (normalized_elevation(-900.0), (0.025, 0.16, 0.25, 1.0)),
        (normalized_elevation(-300.0), (0.075, 0.38, 0.43, 1.0)),
        (normalized_elevation(-140.0), DRY_SHELF_COLOR),
        (zero, DRY_SHELF_COLOR),
        (one_metre, MODERN_LAND_COLOR),
        (0.82, (0.72, 0.54, 0.31, 1.0)),
        (1.0, (0.80, 0.72, 0.53, 1.0)),
    )


def terrain_color_at(elevation_m):
    """Evaluate the linear palette at an elevation in metres for tests/docs."""
    value = max(0.0, min(1.0, normalized_elevation(elevation_m)))
    stops = terrain_color_stops()
    if value <= stops[0][0]:
        return stops[0][1]
    for (left_pos, left_color), (right_pos, right_color) in zip(stops, stops[1:]):
        if value <= right_pos:
            fraction = (value - left_pos) / (right_pos - left_pos)
            return tuple(left + fraction * (right - left)
                         for left, right in zip(left_color, right_color))
    return stops[-1][1]
