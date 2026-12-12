"""Independent fixtures use metres. Run with unittest discovery from the repository root."""

import unittest

import numpy as np

import analysis as a


class Fixtures(unittest.TestCase):
    def test_rectangular_cells_and_equality(self):
        samples = [[-1, 1, 3, 5], [-1, 1, 3, 5], [1, 3, 5, 7]]
        z = a.cells(samples)
        np.testing.assert_array_equal(z, [[0, 2, 4], [1, 3, 5]])
        row, _ = a.measure(z, 2, dx=200, dy=50)
        self.assertAlmostEqual(row["dry_km2"], 3 * 0.01)
        self.assertAlmostEqual(row["submerged_km2"], 3 * 0.01)

    def test_diagonal_and_reporting_cutoff(self):
        z = np.eye(3)
        row, _ = a.measure(z, 0, 10, 10)
        self.assertEqual(row["components"], 3)
        self.assertEqual(row["components_ge_001"], 0)
        self.assertAlmostEqual(row["dry_km2"], 0.0003)
        _, refs = a.measure(z, 0, 100, 100)
        self.assertEqual(refs, {"main": (0, 0), "I01": (1, 1), "I02": (2, 2)})

    def test_known_saddle(self):
        z = np.array([[8, 4, -7, 5, 6], [1, -8, -8, -8, 1]])
        self.assertEqual(a.bracket(z, (0, 0), (0, 4), 0, -30), (-7, -8))

    def test_closed_depression(self):
        wet = np.eye(3, dtype=bool)
        self.assertEqual(a.enclosed(wet), 1)
        wet[0, 1] = True
        self.assertEqual(a.enclosed(wet), 0)


class Experiment(unittest.TestCase):
    def test_original_grid_and_return(self):
        _, field = a.reference()
        original = a.digest(field)
        z = a.cells(field)
        rows, tracks = a.analyze(field)
        self.assertEqual([r["level_m"] for r in rows], list(a.LEVELS))
        last = 0
        for row in rows:
            area = row["dry_km2"]
            self.assertTrue(last <= area <= 120)
            self.assertEqual(area + row["submerged_km2"], 120)
            self.assertEqual(area, np.count_nonzero(z > row["level_m"]) * 120 / z.size)
            last = area
        self.assertEqual(rows[0], a.measure(a.cells(field), 0, a.DX, a.DY)[0])
        self.assertEqual(original, a.digest(field))
        main = tracks[0]["row"], tracks[0]["col"]
        for item in tracks[1:]:
            first = next((r["level_m"] for r in rows if r[item["id"]]), None)
            self.assertEqual(first, item["first_sample_m"])
            if first is None:
                continue
            sep, join = item["disconnected_m"], item["connected_m"]
            self.assertTrue(0 < sep - join <= 1)
            for level, expected in ((sep, False), (join, True)):
                labels, _ = a.components(z > level)
                self.assertEqual(labels[main] == labels[item["row"], item["col"]], expected)


if __name__ == "__main__":
    unittest.main()
