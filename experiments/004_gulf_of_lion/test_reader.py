"""G1 contracts for the native-resolution Gulf of Lion reader."""
import json
from pathlib import Path
import sys
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments/003_gebco"))
import gebco


def _netcdf_dir():
    candidates = sorted((ROOT / "output/004_gulf_of_lion").glob("run_*/netcdf"))
    if not candidates:
        raise FileNotFoundError("No G1 run contains the converted NetCDF pair")
    return candidates[-1]


class ReaderRegressionTests(unittest.TestCase):
    def test_existing_balearic_import_fingerprints_are_unchanged(self):
        imported = ROOT / "output/003_gebco/import_20261212T232747_160946Z"
        arrays, _ = gebco.read(gebco.RAW, gebco.BOUNDS)
        expected = json.loads((imported / "manifest.json").read_text(encoding="utf-8"))["arrays"]
        self.assertEqual(gebco.fingerprints(arrays), expected)

    def test_gulf_crop_is_native_geBCO_2026_with_elevation_and_tid(self):
        from reader import load_crop

        arrays, layers, hashes = load_crop(_netcdf_dir())
        self.assertEqual(arrays["elevation"].shape, (720, 960))
        self.assertEqual(arrays["lat"].shape, (720,))
        self.assertEqual(arrays["lon"].shape, (960,))
        self.assertEqual(set(layers), {"elevation", "tid"})
        self.assertTrue(all(v["version_evidence"] == "metadata" for v in layers.values()))
        self.assertEqual(arrays["elevation_mask"].shape, (720, 960))
        self.assertEqual(arrays["tid_mask"].shape, (720, 960))
        self.assertEqual(set(hashes), set(arrays))
        self.assertAlmostEqual(float(arrays["lon"][0]), 2.002083333333333, places=10)
        self.assertAlmostEqual(float(arrays["lon"][-1]), 5.997916666666667, places=10)
        self.assertAlmostEqual(float(arrays["lat"][0]), 41.50208333333333, places=10)
        self.assertAlmostEqual(float(arrays["lat"][-1]), 44.49791666666667, places=10)

    def test_valid_zero_is_distinct_from_missing(self):
        from reader import load_crop

        arrays, _, _ = load_crop(_netcdf_dir())
        zero = arrays["elevation"] == 0
        self.assertTrue(np.any(zero & ~arrays["elevation_mask"]))
        self.assertTrue(np.all(arrays["elevation"][arrays["elevation_mask"]] == 0))


if __name__ == "__main__":
    unittest.main()
