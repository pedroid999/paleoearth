import unittest

try:
    from .timeline import FPS, LEVEL_HOLDS, build_timeline
except ImportError:
    from timeline import FPS, LEVEL_HOLDS, build_timeline


def sample_levels():
    levels = []
    for level in range(0, -121, -1):
        levels.append({
            "level_m": level,
            "area_km2": 10000.125 - level * 1.125,
            "pair_states": {
                "mallorca_menorca": level <= -78,
                "mallorca_cabrera": level <= -39,
                "menorca_cabrera": level <= -78,
            },
        })
    return levels


class TimelineTests(unittest.TestCase):
    def test_exact_holds_total_frames_and_boundary_frames(self):
        rows = build_timeline(sample_levels())
        self.assertEqual(len(rows), 720)
        self.assertEqual(FPS, 24)
        self.assertEqual(dict(LEVEL_HOLDS), {
            0: 48, -38: 36, -39: 36, -77: 36, -78: 44, -120: 60,
        })
        starts = {row["level_m"]: row["frame"] for row in rows
                  if row["frame"] == 1 or row["level_m"] != rows[row["frame"] - 2]["level_m"]}
        self.assertEqual([starts[level] for level in (-38, -39, -77, -78, -120)],
                         [197, 233, 417, 453, 661])
        self.assertEqual(rows[0]["level_m"], 0)
        self.assertEqual(rows[-1]["level_m"], -120)

    def test_frame_time_level_area_gain_and_render_reference_are_synchronous(self):
        rows = build_timeline(sample_levels())
        for row in rows:
            self.assertEqual(row["time_s"], (row["frame"] - 1) / FPS)
            self.assertEqual(row["render_level_m"], row["level_m"])
            self.assertEqual(row["area_gain_km2"], row["area_km2"] - 10000.125)
            self.assertEqual(row["render_reference"], f"level_{row['level_m']:+04d}m.png")
        self.assertAlmostEqual(rows[48]["area_gain_km2"], 1.125)

    def test_pair_states_and_transition_labels_follow_actual_state_change(self):
        rows = build_timeline(sample_levels())
        at_minus_38 = rows[196]
        at_minus_39 = rows[232]
        at_minus_77 = rows[451]
        at_minus_78 = rows[452]
        self.assertFalse(at_minus_38["mallorca_cabrera"])
        self.assertTrue(at_minus_39["mallorca_cabrera"])
        self.assertIn("Mallorca–Cabrera conectadas", at_minus_39["event_labels"])
        self.assertFalse(at_minus_77["mallorca_menorca"])
        self.assertTrue(at_minus_78["mallorca_menorca"])
        self.assertIn("Mallorca–Menorca conectadas", at_minus_78["event_labels"])

    def test_rejects_missing_or_unsorted_levels(self):
        with self.assertRaisesRegex(ValueError, "121 consecutive levels"):
            build_timeline(sample_levels()[:-1])
        levels = sample_levels()
        levels[1], levels[2] = levels[2], levels[1]
        with self.assertRaisesRegex(ValueError, "descending by one metre"):
            build_timeline(levels)


if __name__ == "__main__":
    unittest.main()
