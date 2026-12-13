import unittest
from pathlib import Path

import numpy as np

try:
    from .prepare import DEFAULT_LEVELS, DEFAULT_ORIGIN, analyze
    from .geography import (
        build_mesh, cell_extent, diagonal_corner_diagnostics, dry_mask,
        east_west_projection_distortion, inverse_local_km, local_km,
        local_surface_coverage, orthogonal_reachable, scaled_vertices,
        triangulated_reachable,
    )
    from .integrity import load_inputs
except ImportError:
    from prepare import DEFAULT_LEVELS, DEFAULT_ORIGIN, analyze
    from geography import (
        build_mesh, cell_extent, diagonal_corner_diagnostics, dry_mask,
        east_west_projection_distortion, inverse_local_km, local_km,
        local_surface_coverage, orthogonal_reachable, scaled_vertices,
        triangulated_reachable,
    )
    from integrity import load_inputs


class GeographyTests(unittest.TestCase):
    def test_selected_import_and_analysis_are_hash_verified(self):
        root = Path(__file__).resolve().parents[3]
        arrays, imported, analysis, tables, evidence = load_inputs(
            root, "output/003_gebco/import_20261212T232747_160946Z",
            "output/003_gebco/analysis_20261212T235959_696623Z")
        self.assertEqual(arrays["elevation"].shape, (312, 624))
        self.assertEqual(arrays["valid_mask"].shape, (312, 624))
        self.assertEqual(imported["version"], "2026")
        self.assertEqual(analysis["scientific_sha256"], evidence["scientific_sha256"])
        self.assertEqual(len(tables["levels"]), 141)
        self.assertGreater(len(tables["route"]), 0)
        self.assertEqual(int(arrays["valid_mask"].sum()), 194688)

    def test_prepare_reports_three_four_neighbor_connection_thresholds(self):
        root = Path(__file__).resolve().parents[3]
        arrays, imported, _, tables, _ = load_inputs(
            root, "output/003_gebco/import_20261212T232747_160946Z",
            "output/003_gebco/analysis_20261212T235959_696623Z")
        report, _ = analyze(arrays, imported, tables, DEFAULT_LEVELS, DEFAULT_ORIGIN,
                            horizontal_scale=1.0, vertical_exaggeration=1.0)
        self.assertEqual(report["analysis_csv_evidence"]["four_neighbor_connection_rows"], 3)

    def test_local_projection_orientation_and_round_trip(self):
        origin = (3.3, 39.65)
        x, y = local_km(np.array([3.3, 3.4]), np.array([39.65, 39.75]), origin)
        self.assertAlmostEqual(float(x[0]), 0.0, places=12)
        self.assertAlmostEqual(float(y[0]), 0.0, places=12)
        self.assertGreater(float(x[1]), 0.0)
        self.assertGreater(float(y[1]), 0.0)
        lon, lat = inverse_local_km(x, y, origin)
        np.testing.assert_allclose(lon, [3.3, 3.4], atol=1e-10)
        np.testing.assert_allclose(lat, [39.65, 39.75], atol=1e-10)

    def test_cell_extent_expands_centres_by_half_a_pixel(self):
        extent = cell_extent(np.array([2.002083333333333]), np.array([39.00208333333333]), 1 / 240)
        np.testing.assert_allclose(extent, [2.0, 2.0041666666666664, 39.0, 39.004166666666664])

    def test_strict_sea_level_equality_is_not_dry_and_missing_is_excluded(self):
        z = np.array([[1.0, 0.0, -1.0]])
        valid = np.array([[True, True, False]])
        np.testing.assert_array_equal(dry_mask(z, valid, 0.0), [[True, False, False]])
        np.testing.assert_array_equal(dry_mask(z, valid, -1.0), [[True, True, False]])

    def test_mesh_counts_indices_fixed_southwest_northeast_diagonal_and_normals(self):
        lon = np.array([3.0, 3.1, 3.2])
        lat = np.array([39.0, 39.1])
        z = np.full((2, 3), 100.0)
        vertices, quads, triangles = build_mesh(lon, lat, z, (3.0, 39.0))
        self.assertEqual(vertices.shape, (6, 3))
        self.assertEqual(quads.shape, (2, 4))
        self.assertEqual(triangles.shape, (4, 3))
        np.testing.assert_array_equal(quads[0], [0, 1, 4, 3])
        np.testing.assert_array_equal(triangles[:2], [[0, 1, 4], [0, 4, 3]])
        self.assertEqual(int(triangles.min()), 0)
        self.assertEqual(int(triangles.max()), 5)
        points = vertices[triangles]
        normals_z = np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0])[:, 2]
        self.assertTrue(np.all(normals_z > 0))

    def test_vertical_exaggeration_changes_only_mesh_z_in_kilometres(self):
        vertices = np.array([[1.0, 2.0, 0.1], [3.0, 4.0, -0.02]])
        scaled = scaled_vertices(vertices, horizontal_scale=1.5, vertical_exaggeration=8.0)
        np.testing.assert_allclose(scaled, [[1.5, 3.0, 0.8], [4.5, 6.0, -0.16]])
        np.testing.assert_allclose(vertices[:, :2], [[1.0, 2.0], [3.0, 4.0]])

    def test_fixed_diagonal_can_join_dry_corner_cells_but_equality_cannot(self):
        diagonal_corners = np.array([[True, False], [False, True]])
        self.assertNotIn((1, 1), orthogonal_reachable(diagonal_corners, (0, 0)))
        self.assertIn((1, 1), triangulated_reachable(diagonal_corners, (0, 0)))
        equality_is_wet = np.array([[True, False], [False, False]])
        self.assertNotIn((1, 1), triangulated_reachable(equality_is_wet, (0, 0)))

    def test_diagonal_is_only_southwest_to_northeast(self):
        other_diagonal = np.array([[False, True], [True, False]])
        self.assertNotIn((1, 0), triangulated_reachable(other_diagonal, (0, 1)))

    def test_corner_diagnostic_counts_fixed_diagonal_and_equality_is_not_dry(self):
        z = np.array([[1.0, -1.0], [-1.0, 1.0]])
        valid = np.ones_like(z, dtype=bool)
        result = diagonal_corner_diagnostics(z, valid, (0, 0), 0.0, radius_cells=1)
        self.assertEqual(result["fixed_diagonal_corner_links"], 1)
        equal = diagonal_corner_diagnostics(z, valid, (0, 0), 1.0, radius_cells=1)
        self.assertEqual(equal["fixed_diagonal_corner_links"], 0)
        self.assertEqual(equal["quads_with_exact_level_corner"], 1)

    def test_local_triangle_and_nearest_cell_coverage_are_separate_diagnostics(self):
        z = np.array([[4.0, -1.0, -1.0], [-1.0, 0.1, -1.0], [-1.0, -1.0, -1.0]])
        result = local_surface_coverage(z, np.ones_like(z, dtype=bool), (1, 1), 0.0,
                                        radius_cells=0.4, samples_per_cell=10)
        self.assertEqual(result["sample_count"], result["samples_per_axis"] ** 2)
        self.assertGreater(result["disagreement_fraction"], 0.0)

    def test_projection_reports_distortion_at_south_and_north_edges(self):
        result = east_west_projection_distortion(np.array([39.0, 40.3]), 1 / 240, 39.65)
        self.assertLess(result["south"]["relative_error_percent"], 0.0)
        self.assertGreater(result["north"]["relative_error_percent"], 0.0)


if __name__ == "__main__":
    unittest.main()
