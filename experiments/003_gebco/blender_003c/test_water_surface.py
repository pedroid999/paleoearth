import unittest

import numpy as np

try:
    from .water_surface import build_water_surface
except ImportError:
    from water_surface import build_water_surface


class WaterSurfaceTests(unittest.TestCase):
    def test_flat_half_cell_border_uses_source_xy_and_fixed_diagonal(self):
        x, y = np.meshgrid(np.array([1.0, 3.0, 5.0]), np.array([10.0, 20.0]))
        vertices = np.column_stack((x.ravel(), y.ravel(), np.zeros(x.size)))
        elevation = np.array([[-1, -2, -3], [-4, -5, -6]], dtype=float)
        flat, triangles, depth_source = build_water_surface(vertices, elevation)
        self.assertEqual(flat.shape, (20, 3))
        self.assertEqual(triangles.shape, (24, 3))
        np.testing.assert_array_equal(np.unique(flat[:, 0]), [0, 1, 3, 5, 6])
        np.testing.assert_array_equal(np.unique(flat[:, 1]), [5, 10, 20, 25])
        np.testing.assert_array_equal(flat[:, 2], np.zeros(20))
        np.testing.assert_array_equal(depth_source.reshape(4, 5), [
            [-1, -1, -2, -3, -3],
            [-1, -1, -2, -3, -3],
            [-4, -4, -5, -6, -6],
            [-4, -4, -5, -6, -6],
        ])
        np.testing.assert_array_equal(triangles[0], [0, 1, 6])
        np.testing.assert_array_equal(triangles[1], [0, 6, 5])

    def test_float32_projection_rounding_keeps_uniform_edge_extension(self):
        x, y = np.meshgrid(np.linspace(-4.2, 4.2, 8), np.linspace(-7.3, 7.3, 7))
        vertices = np.column_stack((x.ravel(), y.ravel(), np.zeros(x.size))).astype(np.float32)
        elevation = np.arange(x.size, dtype=np.float32).reshape(x.shape)
        flat, _, _ = build_water_surface(vertices, elevation)
        self.assertAlmostEqual(float(np.unique(flat[:, 0]).min()), float(x.min() - np.diff(x[0]).mean() / 2), places=5)

    def test_water_only_margin_can_cover_grazing_submerged_edges(self):
        x, y = np.meshgrid(np.array([1.0, 3.0, 5.0]), np.array([10.0, 20.0]))
        vertices = np.column_stack((x.ravel(), y.ravel(), np.zeros(x.size)))
        flat, triangles, depth = build_water_surface(
            vertices, np.full(x.shape, -1500.0), border_cells=10)
        self.assertEqual(flat.shape, (22 * 23, 3))
        self.assertEqual(triangles.shape, (21 * 22 * 2, 3))
        self.assertEqual(float(flat[:, 2].min()), 0.0)
        self.assertEqual(float(flat[:, 2].max()), 0.0)
        self.assertEqual(float(flat[:, 0].min()), -18.0)
        self.assertEqual(float(flat[:, 0].max()), 24.0)
        self.assertEqual(float(flat[:, 1].min()), -85.0)
        self.assertEqual(float(flat[:, 1].max()), 115.0)
        self.assertTrue(np.all(depth == -1500.0))


if __name__ == "__main__":
    unittest.main()
