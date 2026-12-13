"""Synthetic G2 acceptance cases; no real-region decisions are encoded here."""
import unittest

import numpy as np


class RasterSemanticsTests(unittest.TestCase):
    def test_sloping_shelf_changes_dry_cells_at_integer_levels(self):
        from analysis import dry_mask

        z = np.array([[3.0, 1.0, -1.0, -3.0]])
        valid = np.ones_like(z, dtype=bool)
        self.assertEqual(int(dry_mask(z, valid, 0).sum()), 2)
        self.assertEqual(int(dry_mask(z, valid, -2).sum()), 3)

    def test_already_emergent_island_attaches_when_shelf_activates(self):
        from analysis import label_components, dry_mask

        z = np.array([[2.0, -1.0, 3.0]])
        valid = np.ones_like(z, dtype=bool)
        high, _ = label_components(dry_mask(z, valid, 0), neighbors=4)
        low, _ = label_components(dry_mask(z, valid, -2), neighbors=4)
        self.assertNotEqual(int(high[0, 0]), int(high[0, 2]))
        self.assertEqual(int(low[0, 0]), int(low[0, 2]))

    def test_closed_lagoon_is_not_boundary_connected_water(self):
        from analysis import label_components

        wet = np.array([[False, False, False], [False, True, False], [False, False, False]])
        labels, components = label_components(wet, neighbors=4)
        component = next(c for c in components if c["label"] == labels[1, 1])
        self.assertFalse(component["touches_edge"])

    def test_edge_depression_is_boundary_connected_but_censored_not_sea_proven(self):
        from analysis import label_components

        wet = np.array([[True, True, False], [False, True, False], [False, False, False]])
        labels, components = label_components(wet, neighbors=4)
        component = next(c for c in components if c["label"] == labels[1, 1])
        self.assertTrue(component["touches_edge"])
        self.assertTrue(component["censored"])

    def test_diagonal_contact_depends_on_neighbor_rule(self):
        from analysis import label_components

        mask = np.array([[True, False], [False, True]])
        _, four = label_components(mask, neighbors=4)
        _, eight = label_components(mask, neighbors=8)
        self.assertEqual(len(four), 2)
        self.assertEqual(len(eight), 1)

    def test_equality_with_level_is_not_dry_and_missing_is_excluded(self):
        from analysis import dry_mask

        z = np.array([[1.0, 0.0, -1.0, np.nan]])
        valid = np.array([[True, True, True, False]])
        np.testing.assert_array_equal(dry_mask(z, valid, 0), [[True, False, False, False]])

    def test_cut_domain_is_reported_as_edge_censored(self):
        from analysis import label_components

        mask = np.array([[True, True, False], [False, False, False]])
        _, components = label_components(mask, neighbors=4)
        self.assertTrue(components[0]["touches_edge"])
        self.assertTrue(components[0]["censored"])

    def test_transect_reports_each_dry_crossing_separately(self):
        from analysis import section_crossings

        z = np.array([[1.0, 1.0, 1.0, -1.0, 1.0, 1.0]])
        valid = np.ones_like(z, dtype=bool)
        segments = section_crossings(z, valid, center=(0, 0), direction=(1, 0),
                                     level=0, spacing=(1.0, 1.0))
        self.assertEqual(len(segments), 2)
        self.assertEqual([s["length_m"] for s in segments], [3.0, 2.0])

    def test_row_areas_are_spherical_and_half_pixel_extent_is_preserved(self):
        from analysis import row_areas_km2, cell_extent

        areas = row_areas_km2(np.array([0.0, 60.0]), step_degrees=1.0)
        self.assertAlmostEqual(areas[0] / areas[1], 2.0, places=6)
        west, east, south, north = cell_extent(np.array([2.5]), np.array([3.5]), 1.0)
        self.assertEqual((west, east, south, north), (2.0, 3.0, 3.0, 4.0))


if __name__ == "__main__":
    unittest.main()
