"""G3 product and sealing acceptance tests."""
import tempfile
import unittest
from pathlib import Path

import numpy as np

from products import (
    _level_mask,
    _unpack,
    dry_gain_metrics,
    platform_label_plan,
    profile_panel_slots,
    profile_legend_layout,
    report_context_notes,
    rendered_class_budgets,
    seal_manifest,
    science_hashes,
)
from audit_g3 import build_audit
from compare_g3 import compare_runs


class G3IntegrityTests(unittest.TestCase):
    def test_platform_labels_are_placed_away_from_section_origins(self):
        sections = [
            {"id": "roussillon_east_center", "start": {"lon": 2.82, "lat": 42.70}},
            {"id": "languedoc_sse_center", "start": {"lon": 3.55, "lat": 43.53}},
            {"id": "camargue_south_center", "start": {"lon": 4.65, "lat": 43.77}},
        ]
        plan = platform_label_plan(sections)
        self.assertEqual(plan["roussillon_east_center"]["text_xy"], (2.45, 42.95))
        self.assertEqual(plan["languedoc_sse_center"]["text_xy"], (3.25, 43.8))
        self.assertEqual(plan["camargue_south_center"]["text_xy"], (4.65, 43.98))
        for item in plan.values():
            self.assertNotEqual(item["text_xy"], item["start_xy"])

    def test_profile_layout_pairs_each_shallow_detail_above_its_full_profile(self):
        slots = profile_panel_slots()
        self.assertEqual(len(slots), 9)
        for section_id, slot in slots.items():
            self.assertEqual(slot["profile_row"], slot["detail_row"] + 1)
            self.assertIn(slot["column"], range(3))
            self.assertIn(section_id, ("roussillon_east_center", "roussillon_east_offset_minus",
                "roussillon_east_offset_plus", "languedoc_sse_center", "languedoc_sse_offset_minus",
                "languedoc_sse_offset_plus", "camargue_south_center", "camargue_south_offset_minus",
                "camargue_south_offset_plus"))

    def test_profile_legend_is_outside_axes_and_reserved_below_them(self):
        layout = profile_legend_layout()
        self.assertEqual(layout["loc"], "upper center")
        self.assertLess(layout["bbox_to_anchor"][1], 0)
        self.assertEqual(layout["bbox_inches"], "tight")

    def test_report_context_uses_southern_edge_and_interprets_discrete_fronts(self):
        rows = [
            {"section_id": sid, "level_m": str(level), "front_displacement_vs_0m_m": str(distance)}
            for sid, values in (("roussillon_east_center", (10000, 20000, 50000)),
                                ("languedoc_sse_center", (20000, 30000, 67000)),
                                ("camargue_south_center", (30000, 47000, 59000)))
            for level, distance in zip((-60, -90, -120), values)
        ]
        notes = report_context_notes(["sur", "este"], rows)
        joined = " ".join(notes)
        self.assertIn("sur", joined)
        self.assertIn("41,5° N", joined)
        self.assertIn("última transición", joined)
        self.assertIn("interior", joined)
        self.assertIn("Camarga", joined)
        self.assertIn("Languedoc", joined)
        self.assertNotIn("al oeste de 2° E", joined)

    def test_comparison_rejects_missing_run_products(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(FileNotFoundError):
                compare_runs(root, root)

    def test_audit_cannot_claim_visual_review_without_explicit_confirmation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(PermissionError):
                build_audit(root, root, visual_review_passed=False)
            self.assertFalse((root / "audit.json").exists())

    def test_four_neighbour_masks_use_the_full_121_level_axis(self):
        levels = np.arange(0, -121, -1, dtype=np.int16)
        expected = np.array([[True, False, True], [False, True, False]])
        packed = np.zeros((121, 2, 1), dtype=np.uint8)
        packed[120] = np.packbits(expected, axis=-1, bitorder="big")

        class Archive:
            def __getitem__(self, name):
                return {"levels_m": levels, "g3_key_levels_m": np.array([0, -60, -90, -120]),
                        "full_masks": packed, "longitude": np.arange(3)}[name]

        decoded = _level_mask(Archive(), -120, "full_masks")
        np.testing.assert_array_equal(decoded, expected)

    def test_rendered_key_class_masks_match_csv_areas_for_all_key_levels(self):
        levels = np.array([0, -60, -90, -120], dtype=np.int16)
        row_area = np.array([2.0, 3.0])
        p = np.zeros((4, 2, 2), dtype=bool)
        a = np.zeros_like(p)
        interior = np.zeros_like(p)
        # Distinct cells prove class priority and P=A+insular; all four slices vary.
        for i in range(4):
            p[i, 0, :i + 1] = True
            a[i, 0, :i] = True
            interior[i, 1, :i] = True
        archive = {
            "levels_m": levels,
            "longitude": np.array([2.0, 2.1]),
            "latitude": np.array([42.0, 42.1]),
            "elevation_m": np.array([[0, -60], [5, -90]]),
            "elevation_mask": np.zeros((2, 2), dtype=np.uint8),
            "g3_baseline_sea_4n": np.array([[1, 0], [1, 0]], dtype=np.uint8),
            "g3_interior_water_4n": np.array([[0, 0], [0, 1]], dtype=np.uint8),
            "g3_exposed_marine_masks_4n_packed": np.packbits(p, axis=-1, bitorder="big"),
            "g3_mainland_attached_marine_masks_4n_packed": np.packbits(a, axis=-1, bitorder="big"),
            "g3_interior_gain_masks_4n_packed": np.packbits(interior, axis=-1, bitorder="big"),
            "row_areas_km2": row_area,
        }
        rows = [
            {"level_m": str(level), "marine_exposed_P_km2": "0",
             "mainland_attached_A_km2": "0", "insular_exposed_marine_km2": "0",
             "interior_wet_gain_km2": "0"}
            for level in levels
        ]
        for i, row in enumerate(rows):
            row.update({"marine_exposed_P_km2": str(np.count_nonzero(p[i]) * row_area[0]),
                        "mainland_attached_A_km2": str(np.count_nonzero(a[i]) * row_area[0]),
                        "insular_exposed_marine_km2": str(np.count_nonzero(p[i] & ~a[i]) * row_area[0]),
                        "interior_wet_gain_km2": str(np.count_nonzero(interior[i]) * row_area[1])})
        checked = rendered_class_budgets(archive, rows)
        self.assertEqual(len(checked), 4)
        self.assertEqual(checked[-120]["P_km2"], 4.0)
        self.assertEqual(checked[-120]["A_km2"], 4.0)

    def test_packed_mask_preserves_row_and_column_axes(self):
        expected = np.array([[True, False, True], [False, True, False]])
        source = np.packbits(expected[None, ...], axis=-1, bitorder="big")
        class Archive:
            def __getitem__(self, _name):
                return source
        decoded = _unpack(Archive(), "mask", 0, 3)
        self.assertEqual(decoded.shape, (2, 3))
        np.testing.assert_array_equal(decoded, expected)

    def test_initially_wet_gain_is_exact_zero_at_modern_level(self):
        z = np.array([[12.0, 0.0, -4.0], [8.0, -1.0, -20.0]])
        valid = np.ones_like(z, dtype=bool)
        row_areas = np.array([3.0, 2.0])
        result = dry_gain_metrics(z, valid, row_areas, 0)
        self.assertEqual(result["gain_km2"], 0.0)
        self.assertAlmostEqual(result["gain_km2"], result["dry_area_delta_km2"], places=12)

    def test_gain_counts_only_initially_wet_cells_and_balances_dry_delta(self):
        z = np.array([[10.0, 0.0, -4.0], [8.0, -1.0, -20.0]])
        valid = np.ones_like(z, dtype=bool)
        result = dry_gain_metrics(z, valid, np.array([3.0, 2.0]), -1)
        self.assertEqual(result["gain_cells"], 1)
        self.assertEqual(result["dry_area_delta_cells"], 1)
        self.assertEqual(result["gain_km2"], 3.0)
        self.assertEqual(result["dry_area_delta_km2"], 3.0)

    def test_science_hashes_are_stable_and_include_all_csv_and_array_products(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "levels.csv").write_bytes(b"level_m\n0\n")
            np.savez(root / "grid.npz", x=np.arange(4))
            first = science_hashes(root)
            second = science_hashes(root)
            self.assertEqual(first, second)
            self.assertIn("levels.csv", first)
            self.assertIn("array:x", first)
            (root / "levels.csv").write_bytes(b"level_m\n-1\n")
            self.assertNotEqual(first, science_hashes(root))

    def test_sealing_requires_explicit_audit_confirmation_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "report.md").write_text("partial", encoding="utf-8")
            with self.assertRaises(PermissionError):
                seal_manifest(root, independent_audit_confirmed=False)
            self.assertFalse((root / "manifest.json").exists())
            with self.assertRaises(PermissionError):
                seal_manifest(root, independent_audit_confirmed=True)
            self.assertFalse((root / "manifest.json").exists())
            (root / "manifest.json").write_text("{}\n", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                seal_manifest(root, independent_audit_confirmed=True)


if __name__ == "__main__":
    unittest.main()
