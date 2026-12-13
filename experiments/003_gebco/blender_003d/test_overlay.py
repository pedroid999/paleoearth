import unittest
import csv
import io

try:
    from .overlay import (frame_copy, format_level, format_spanish_number,
                          cell_pixel_bounds, inset_caption, legend_labels,
                          native_map_extent)
    from .timeline import build_timeline
except ImportError:
    from overlay import (frame_copy, format_level, format_spanish_number,
                         cell_pixel_bounds, inset_caption, legend_labels,
                         native_map_extent)
    from timeline import build_timeline


def sample_rows():
    levels = [{
        "level_m": level,
        "area_km2": 4246.932856785018 + (-level) * (6098.99 / 120),
        "area_gain_km2": (-level) * (6098.99 / 120),
        "pair_states": {
            "mallorca_menorca": level <= -78,
            "mallorca_cabrera": level <= -39,
            "menorca_cabrera": level <= -78,
        },
    } for level in range(0, -121, -1)]
    return build_timeline(levels)


class OverlayCopyTests(unittest.TestCase):
    def test_spanish_number_and_level_format_preserve_precision_and_minus_sign(self):
        self.assertEqual(format_spanish_number(6098.99), "6.098,99")
        self.assertEqual(format_level(-78), "−78 m")
        self.assertEqual(format_level(0), "0 m")

    def test_disconnection_and_connection_labels_match_exact_timeline_states(self):
        rows = sample_rows()
        cases = ((-38, "Rejilla: Mallorca–Cabrera separadas"),
                 (-39, "Rejilla: Mallorca–Cabrera conectadas"),
                 (-77, "Rejilla: Mallorca–Menorca separadas"),
                 (-78, "Rejilla: Mallorca–Menorca conectadas"))
        for level, label in cases:
            row = next(item for item in rows if item["level_m"] == level)
            self.assertEqual(frame_copy(row)["status_label"], label)

    def test_csv_serialized_boolean_states_do_not_turn_false_into_true(self):
        rows = sample_rows()
        text = io.StringIO(newline="")
        writer = csv.DictWriter(text, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        serialized = list(csv.DictReader(io.StringIO(text.getvalue(), newline="")))
        labels = {int(row["level_m"]): frame_copy(row)["status_label"]
                  for row in serialized if int(row["level_m"]) in (-38, -39, -77, -78)}
        self.assertEqual(labels[-38], "Rejilla: Mallorca–Cabrera separadas")
        self.assertEqual(labels[-39], "Rejilla: Mallorca–Cabrera conectadas")
        self.assertEqual(labels[-77], "Rejilla: Mallorca–Menorca separadas")
        self.assertEqual(labels[-78], "Rejilla: Mallorca–Menorca conectadas")

    def test_start_and_end_cards_do_not_claim_connection_early(self):
        rows = sample_rows()
        intro = frame_copy(rows[0])
        final = frame_copy(next(item for item in rows if item["level_m"] == -120))
        self.assertEqual(intro["title"], "¿Cuánto tiene que bajar el mar para que las tres islas queden unidas?")
        self.assertNotIn("conectadas", intro["status_label"].lower())
        self.assertIn("en la rejilla desde −78 m", final["status_label"])
        self.assertIn("celdas ortogonales", final["disclaimer"])
        self.assertTrue(final["gain_label"].endswith("+6.098,99 km²"))

    def test_inset_caption_uses_actual_serialized_timeline_state(self):
        rows = sample_rows()
        text = io.StringIO(newline="")
        writer = csv.DictWriter(text, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        serialized = list(csv.DictReader(io.StringIO(text.getvalue(), newline="")))
        states = {int(row["level_m"]): inset_caption(row, "mallorca_menorca")
                  for row in serialized if int(row["level_m"]) in (-77, -78)}
        self.assertIn("separadas", states[-77].lower())
        self.assertIn("conectadas", states[-78].lower())
        self.assertNotIn("Rejilla: Rejilla", states[-77])

    def test_native_inset_has_uniform_physical_scale_and_pair_specific_zoom(self):
        cabrera = native_map_extent("mallorca_cabrera", 440, 290)
        menorca = native_map_extent("mallorca_menorca", 440, 290)
        self.assertAlmostEqual(cabrera[0] / 440, cabrera[1] / 290)
        self.assertAlmostEqual(menorca[0] / 440, menorca[1] / 290)
        self.assertGreaterEqual(cabrera[0], 8)
        self.assertLessEqual(cabrera[0], 12)
        self.assertGreaterEqual(menorca[0], 12)
        self.assertLessEqual(menorca[0], 16)

    def test_persistent_legend_explains_all_four_surface_categories(self):
        self.assertEqual(legend_labels(), (
            "Tierra actual", "Plataforma emergida", "Aguas someras", "Mar profundo"))

    def test_native_cell_edges_map_north_up_and_share_exact_boundaries(self):
        bounds = cell_pixel_bounds(1.0, 2.0, 3.0, 4.0,
                                   xmin=0.0, ymax=5.0, scale=10.0,
                                   left=20, top=30)
        self.assertEqual(bounds, (30, 40, 40, 50))
        adjacent = cell_pixel_bounds(2.0, 3.0, 3.0, 4.0,
                                     xmin=0.0, ymax=5.0, scale=10.0,
                                     left=20, top=30)
        self.assertEqual(bounds[2], adjacent[0])


if __name__ == "__main__":
    unittest.main()
