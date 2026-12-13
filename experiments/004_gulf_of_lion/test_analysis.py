"""Synthetic regional-budget and section contracts for G2."""
import unittest

import numpy as np


class RegionalBudgetTests(unittest.TestCase):
    def test_area_budget_fractions_tid_and_connectivity_sensitivity(self):
        from analysis import analyze_grid

        z = np.array([[-1., 2., 2., 2., -1.],
                      [2., 2., 2., 2., -1.],
                      [-1., 2., 2., 2., -200.]])
        valid = np.ones_like(z, dtype=bool)
        tid = np.where(z <= 0, 17, 0)
        tid_valid = np.ones_like(valid)
        result = analyze_grid(z, valid, np.array([42., 43., 44.]),
                              anchors=[(0, 1), (1, 1)], ocean_seeds=[(2, 4)],
                              tid=tid, tid_valid=tid_valid, levels=[0, -1, -3],
                              sensitivity_levels=[0, -1, -3])
        self.assertEqual(len(result["levels"]), 3)
        for row in result["levels"]:
            self.assertAlmostEqual(row["dry_km2"] + row["wet_km2"], row["valid_domain_km2"], places=9)
            self.assertAlmostEqual(row["dry_fraction"] + row["wet_fraction"], 1.0, places=12)
            self.assertAlmostEqual(row["tid_area_sum_km2"] + row["tid_missing_area_km2"], row["dry_km2"], places=9)
            self.assertLessEqual(row["edge_dry_censored_km2"], row["dry_km2"])
            self.assertLessEqual(row["edge_wet_censored_km2"], row["wet_km2"])
        at_zero = next(row for row in result["levels"] if row["level_m"] == 0)
        at_minus_three = next(row for row in result["levels"] if row["level_m"] == -3)
        self.assertEqual(at_zero["components_4n"], 1)
        self.assertGreater(at_zero["unseeded_wet_km2"], 0)
        self.assertGreater(at_minus_three["anchor_union_km2"], at_zero["anchor_union_km2"])
        self.assertEqual(len(result["sensitivity"]), 6)
        by_rule = {(row["level_m"], row["neighbors"]): row for row in result["sensitivity"]}
        for level in (0, -1, -3):
            self.assertGreaterEqual(by_rule[(level, 4)]["dry_components"],
                                    by_rule[(level, 8)]["dry_components"])
            self.assertLessEqual(by_rule[(level, 4)]["marine_km2"],
                                 by_rule[(level, 8)]["marine_km2"])

    def test_edge_water_without_a_deep_seed_is_not_labelled_marine(self):
        from analysis import analyze_grid

        z = np.array([[-1., 2., 2., 2., -1.],
                      [2., 2., 2., 2., -1.],
                      [-1., 2., 2., 2., -200.]])
        result = analyze_grid(z, np.ones_like(z, dtype=bool), np.array([42., 43., 44.]),
                              anchors=[(0, 1)], ocean_seeds=[(2, 4)],
                              tid=np.zeros_like(z), tid_valid=np.ones_like(z, dtype=bool),
                              levels=[0], sensitivity_levels=[0])
        row = result["levels"][0]
        self.assertGreater(row["unseeded_wet_km2"], 0)
        self.assertGreater(row["marine_km2"], 0)
        self.assertGreater(row["edge_wet_components_unseeded"], 0)
        self.assertGreater(row["edge_unseeded_wet_km2"], 0)

    def test_seeded_sea_and_interior_budgets_exclude_an_island_that_later_attaches(self):
        from analysis import analyze_grid

        z = np.array([[3., -5., 3., 3., 3., 3., 3.],
                      [3., -5., 2., -4., -5., -5., 3.],
                      [4., -5., 2., -4., -20., -200., -200.],
                      [3., -5., 2., 3., 3., 3., 3.],
                      [3., -5., 3., 3., 3., 3., 3.]])
        valid = np.ones_like(z, dtype=bool)
        tid = np.where(z <= 0, 17, 0)
        result = analyze_grid(z, valid, np.linspace(40., 44., 5),
                              anchors=[(2, 0)], ocean_seeds=[(2, 6)],
                              tid=tid, tid_valid=valid, levels=[0, -5, -6],
                              sensitivity_levels=[0, -5, -6], query_cells=[(2, 2), (2, 3)])
        at_zero, at_minus_five, at_minus_six = result["levels"]
        self.assertIn("total_dry_gain_km2", at_minus_six)
        self.assertIn("marine_exposed_P_km2", at_minus_six)
        self.assertIn("mainland_attached_A_km2", at_minus_six)
        self.assertIn("attached_fraction_of_P", at_minus_six)
        self.assertIn("insular_exposed_marine_km2", at_minus_six)
        self.assertIn("interior_wet_gain_km2", at_minus_six)
        self.assertAlmostEqual(at_zero["total_dry_gain_km2"], 0.)
        self.assertGreater(at_minus_five["marine_exposed_P_km2"], 0.)
        self.assertAlmostEqual(at_minus_five["mainland_attached_A_km2"], 0.)
        self.assertAlmostEqual(at_minus_five["insular_exposed_marine_km2"],
                               at_minus_five["marine_exposed_P_km2"], places=9)
        self.assertGreater(at_minus_six["mainland_attached_A_km2"], 0.)
        self.assertGreater(at_minus_six["interior_wet_gain_km2"], 0.)
        self.assertFalse(result["masks"]["baseline_sea_4n"][2, 2])
        self.assertIn((2, 2), result["masks"]["mainland_connected_4n"][-6])
        self.assertEqual(len(result["sensitivity"]), 6)
        self.assertEqual({row["neighbors"] for row in result["sensitivity"]}, {4, 8})
        for row in result["sensitivity"]:
            self.assertIn("marine_exposed_P_km2", row)
            self.assertIn("mainland_attached_A_km2", row)


class ProfileOutputTests(unittest.TestCase):
    def test_outer_front_distance_is_from_start_not_front_run_length(self):
        from analysis import profile_section

        z = np.array([[2., 2., -1., 2., -200.]])
        valid = np.ones_like(z, dtype=bool)
        section = {"id": "known_crossings", "start": {"row": 0, "col": 0},
                   "end": {"row": 0, "col": 4}}
        profile = profile_section(section, z, valid, np.arange(5.), np.array([0.]), 0,
                                  tid=np.array([[0, 0, 17, 0, 17]]), tid_valid=valid,
                                  marine_cells={(0, 2), (0, 4)},
                                  mainland_cells={(0, 0), (0, 1), (0, 3)})
        self.assertEqual(len(profile["crossings"]), 2)
        front = profile["outer_front"]
        self.assertGreater(front["distance_from_start_m"], front["run_length_m"])
        self.assertAlmostEqual(front["distance_from_start_m"], 3.5 * 111195.080234, delta=2.)
        self.assertAlmostEqual(profile["continuous_dry_from_start_m"], 1.5 * 111195.080234, delta=2.)
        self.assertEqual(front["tid_land"], 0)
        self.assertEqual(front["tid_water"], 17)
        self.assertEqual(len(profile["intervals"]), 4)
        self.assertEqual([x["sequence"] for x in profile["intervals"]], [0, 1, 2, 3])
        self.assertTrue(all("distance_start_m" in x and "distance_end_m" in x
                            for x in profile["intervals"]))

    def test_sensitivity_schema_contains_areas_and_all_nine_profile_shifts(self):
        from analysis import (OUTPUT_REQUIRED_COLUMNS, SENSITIVITY_LEVELS,
                              build_sensitivity_rows, csv_columns)

        area = []
        transects = {4: [], 8: []}
        for level in SENSITIVITY_LEVELS:
            for neighbors in (4, 8):
                area.append({"level_m": level, "neighbors": neighbors,
                             "valid_domain_km2": 100., "dry_km2": 50.,
                             "total_dry_gain_km2": 4., "dry_area_delta_km2": 4.,
                             "marine_exposed_P_km2": 3.,
                             "mainland_attached_A_km2": 2., "attached_fraction_of_P": 2 / 3,
                             "insular_exposed_marine_km2": 1., "interior_wet_gain_km2": 1.,
                             "marine_km2": 20., "unseeded_wet_km2": 5.,
                             "dry_components": 2, "wet_components": 3,
                             "edge_dry_censored_km2": 10., "edge_wet_censored_km2": 4.})
            for neighbors in (4, 8):
                for parent in ("roussillon", "languedoc", "camargue"):
                    for offset, suffix in ((0, "center"), (-5000, "offset_minus"), (5000, "offset_plus")):
                        transects[neighbors].append({
                            "section_id": f"{parent}_{suffix}", "parent": parent,
                            "offset_m": offset, "level_m": level, "neighbors": neighbors,
                            "usable": True, "front_reason": "", "front_distance_from_start_m": 1000. + offset / 1000 + neighbors,
                            "front_displacement_vs_0m_m": float(level),
                        })
        rows = build_sensitivity_rows(area, transects[4], transects[8])
        self.assertEqual(len(rows), 4 * 2 * 9)
        self.assertTrue(set(OUTPUT_REQUIRED_COLUMNS["sensitivity.csv"]).issubset(rows[0]))
        for filename, required in OUTPUT_REQUIRED_COLUMNS.items():
            self.assertEqual(csv_columns(filename, []), list(required))
        for row in rows:
            self.assertIn(row["level_m"], SENSITIVITY_LEVELS)
            self.assertIn(row["neighbors"], (4, 8))
            self.assertIn("front_shift_vs_4n_m", row)
            self.assertIn("front_shift_vs_center_profile_m", row)


class FixedSectionTests(unittest.TestCase):
    def test_fixed_section_reports_front_and_all_disjoint_dry_crossings(self):
        from analysis import profile_section

        z = np.array([[2., 2., -1., 2., 2., -200.]])
        valid = np.ones_like(z, dtype=bool)
        section = {"id": "synthetic", "start": {"row": 0, "col": 0},
                   "end": {"row": 0, "col": 5}}
        record = profile_section(section, z, valid, np.arange(6.), np.array([0.]), 0,
                                 tid=np.array([[0, 0, 17, 0, 0, 17]]),
                                 tid_valid=valid, marine_mask=np.array([[False, False, True, False, False, True]]))
        self.assertEqual(len(record["crossings"]), 2)
        np.testing.assert_allclose([c["length_m"] for c in record["crossings"]],
                                   [166792.62035, 222390.160467], rtol=1e-8)
        self.assertTrue(record["crossings"][0]["from_start"])
        self.assertTrue(record["crossings"][0]["outer_continental_front"])
        self.assertFalse(record["crossings"][1]["outer_continental_front"])

    def test_missing_elevation_marks_fixed_section_unusable_with_reason(self):
        from analysis import profile_section

        z = np.array([[2., 1., 0., -200.]])
        valid = np.array([[True, True, False, True]])
        section = {"id": "masked", "start": {"row": 0, "col": 0},
                   "end": {"row": 0, "col": 3}}
        record = profile_section(section, z, valid, np.arange(4.), np.array([0.]), 0,
                                 tid=np.zeros_like(z), tid_valid=np.ones_like(valid),
                                 marine_mask=np.array([[False, False, False, True]]))
        self.assertFalse(record["usable"])
        self.assertEqual(record["reason"], "missing_elevation_on_section")


if __name__ == "__main__":
    unittest.main()
