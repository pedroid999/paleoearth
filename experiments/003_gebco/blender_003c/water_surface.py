"""Build a flat bathymetry-shaded water grid around cell-centre coverage."""
import numpy as np


def build_water_surface(vertices_km, elevation_m, *, border_cells=1):
    """Return flat mesh coordinates, SW–NE triangles, and padded source depth data.

    The half-cell perimeter closes the geometric edge of a cell-centre grid. Its
    copied elevation values are shading inputs only; all water vertices remain
    exactly planar at local z=0.
    """
    vertices = np.asarray(vertices_km, dtype=np.float64)
    elevations = np.asarray(elevation_m, dtype=np.float64)
    if vertices.ndim != 2 or vertices.shape[1] != 3 or elevations.ndim != 2:
        raise ValueError("water surface requires N×3 vertices and a 2-D elevation grid")
    rows, columns = elevations.shape
    if rows < 2 or columns < 2 or len(vertices) != rows * columns:
        raise ValueError("water surface dimensions do not match the source grid")
    if not isinstance(border_cells, int) or border_cells < 1:
        raise ValueError("water border must be at least one half-cell")
    grid = vertices.reshape(rows, columns, 3)
    x_centres, y_centres = grid[0, :, 0], grid[:, 0, 1]
    if (not np.all(np.isfinite(vertices)) or not np.all(np.isfinite(elevations))
            or not np.allclose(grid[:, :, 0], x_centres[None, :], rtol=0, atol=1e-10)
            or not np.allclose(grid[:, :, 1], y_centres[:, None], rtol=0, atol=1e-10)):
        raise ValueError("source coordinates must be finite rectilinear local X/Y")
    dx, dy = float(np.diff(x_centres).mean()), float(np.diff(y_centres).mean())
    # Prepared X/Y coordinates are float32; their 1e-5 km quantization can
    # create several-micrometre differences between nominally equal steps.
    if (dx <= 0 or dy <= 0 or not np.allclose(np.diff(x_centres), dx, rtol=0, atol=1e-5)
            or not np.allclose(np.diff(y_centres), dy, rtol=0, atol=1e-5)):
        raise ValueError("source coordinates must have uniform south-first grid spacing")
    x = np.concatenate((x_centres[0] - dx * np.arange(border_cells - .5, 0, -1),
                        x_centres,
                        x_centres[-1] + dx * np.arange(.5, border_cells, 1)))
    y = np.concatenate((y_centres[0] - dy * np.arange(border_cells - .5, 0, -1),
                        y_centres,
                        y_centres[-1] + dy * np.arange(.5, border_cells, 1)))
    xx, yy = np.meshgrid(x, y)
    flat = np.column_stack((xx.ravel(), yy.ravel(), np.zeros(xx.size, dtype=np.float64)))
    padded_elevation = np.pad(elevations, ((border_cells, border_cells),
                                           (border_cells, border_cells)), mode="edge").astype(np.float32)
    water_rows, water_columns = padded_elevation.shape
    row, col = np.indices((water_rows - 1, water_columns - 1), dtype=np.int32)
    southwest = row * water_columns + col
    southeast = southwest + 1
    northwest = southwest + water_columns
    northeast = northwest + 1
    triangles = np.stack((
        np.column_stack((southwest.ravel(), southeast.ravel(), northeast.ravel())),
        np.column_stack((southwest.ravel(), northeast.ravel(), northwest.ravel())),
    ), axis=1).reshape(-1, 3).astype(np.int32)
    return flat, triangles, padded_elevation.ravel()
