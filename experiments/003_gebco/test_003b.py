"""Small analytical fixtures independent of GEBCO and disk inputs."""
import unittest
import numpy as np

import channel as c


class Connectivity(unittest.TestCase):
    def test_strict_saddle_and_equal_plateau(self):
        z = np.array([[8, -7, -7, 2]])
        a, b = (0, 0), (0, 3)
        self.assertEqual(c.thresholds(z, [a, b], 4)[0, 1], -7)
        self.assertIsNone(c.path(z > -7, a, b, 4))
        self.assertEqual(c.path(z > -8, a, b, 4), [(0, i) for i in range(4)])
        self.assertEqual(c.bracket(-7), (-7, -8))
        self.assertEqual(c.bracket(-7.2), (-7, -8))

    def test_longer_route_and_zero(self):
        z = np.array([[2, -15, 2], [1, 0, 1]])
        self.assertEqual(c.thresholds(z, [(0, 0), (0, 2)], 4)[0, 1], 0)
        self.assertIsNone(c.path(z > 0, (0, 0), (0, 2), 4))
        self.assertEqual(c.bracket(0), (0, -1))

    def test_diagonal_and_missing_without_wrap(self):
        z = np.array([[3, np.nan, 3], [np.nan, 1, np.nan]])
        anchors = [(0, 0), (0, 2)]
        self.assertEqual(c.thresholds(z, anchors, 4), {})
        self.assertEqual(c.thresholds(z, anchors, 8)[0, 1], 1)
        self.assertIsNone(c.path(z > -99, *anchors, 4))

    def test_indirect_and_union(self):
        z = np.array([[1, -3, 5, -4, 2]], float)
        anchors = [(0, 0), (0, 2), (0, 4)]
        self.assertEqual(c.thresholds(z, anchors, 4), {(0, 1): -3, (0, 2): -4, (1, 2): -4})
        rows = c.areas(z, anchors, [0, -4, -5], [2.])
        self.assertEqual([r["union_km2"] for r in rows], [6, 8, 10])
        self.assertEqual([r["components"] for r in rows], [3, 2, 1])
        self.assertEqual(rows[-1]["mallorca_km2"], rows[-1]["menorca_km2"])
        self.assertEqual(rows[-1]["gain_km2"], 4)
        via = c.path(z > -5, anchors[0], anchors[2])
        self.assertIn(anchors[1], via)
        labels = c.zero_labels(z, anchors, 4)
        self.assertIsNone(c.path((z > -5) & (labels != 1), anchors[0], anchors[2]))

    def test_components_by_independent_flood(self):
        anchors = [(0, 0), (1, 2), (2, 4)]
        z = np.array([[1, 0, -3, 0, -4], [-1, np.nan, 3, -1, -3], [-2, 1, -3, -2, 1]])
        weights = [3., 2., 1.]
        for r in c.areas(z, anchors, range(0, -6, -1), weights):
            mask = z > r["level_m"]
            union = set()
            for name, anchor in zip(c.ISLANDS, anchors):
                part = {p for p in np.ndindex(mask.shape) if c.path(mask, anchor, p)}
                self.assertEqual(r[name+"_km2"], sum(weights[i] for i, _ in part))
                union.update(part)
            self.assertEqual(r["union_km2"], sum(weights[i] for i, _ in union))

    def test_wet_pocket_and_mask(self):
        z = np.array([[3, 3, 3], [3, -1, 3], [3, np.nan, -2]])
        anchors = [(0, 0), (0, 1), (0, 2)]
        r = c.areas(z, anchors, [0, -2], [1, 2, 3])
        self.assertEqual(r[0]["enclosed_km2"], 2)
        self.assertEqual(r[0]["open_km2"], 3)
        self.assertEqual(r[1]["enclosed_km2"], 0)
        self.assertEqual(r[0]["dry_km2"], 10)

    def test_exhaustive_flood_crosscheck(self):
        rng = np.random.default_rng(42)
        anchors = [(0, 0), (3, 5), (1, 3)]
        for n in (4, 8):
            for _ in range(12):
                z = rng.integers(-5, 3, size=(4, 6)).astype(float)
                z[1, 1] = np.nan
                z[tuple(zip(*anchors))] = 4
                h = c.thresholds(z, anchors, n)
                for i, j in ((0, 1), (0, 2), (1, 2)):
                    first = next(v for v in range(4, -6, -1)
                                 if c.path(z >= v, anchors[i], anchors[j], n))
                    self.assertEqual(h[i, j], first)


class MetricTests(unittest.TestCase):
    def test_spherical_area(self):
        area = c.row_areas([0, 60], step=1)
        self.assertAlmostEqual(area[0] / area[1], 2.)
        self.assertAlmostEqual(area[0], 12364, delta=1)

    def test_contiguous_width(self):
        wet = np.array([[0, 1, 1, 1, 0, 1, 0]], dtype=bool)
        r = c.crossing(wet, np.ones_like(wet), (0, 2), (1., 0.), (300., 400.))
        self.assertAlmostEqual(r["width_m"], 900)
        self.assertEqual(r["cells"], 3)
        self.assertFalse(r["censored"])

    def test_tilted_cell_and_truncation(self):
        dry = np.eye(3, dtype=bool)
        valid = np.ones_like(dry)
        r = c.crossing(dry, valid, (1, 1), (3, -4), (300., 400.))
        self.assertAlmostEqual(r["width_m"], 500)
        dry[1, 2] = True
        r = c.crossing(dry, valid, (1, 1), (1, 0), (300., 400.))
        self.assertTrue(r["censored"])
        self.assertIsNone(r["width_m"])
        self.assertEqual(r["observed_m"], 600)
        valid[1, 2] = False
        self.assertIn("missing", c.crossing(dry, valid, (1,1), (1,0), (300.,400.))["reason"])


if __name__ == "__main__":
    unittest.main()
