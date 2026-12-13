import unittest
from pathlib import Path

import numpy as np

try:
    from . import integrity
except ImportError:
    import integrity


ROOT = Path(__file__).resolve().parents[3]
IMPORT_DIR = "output/003_gebco/import_20261212T232747_160946Z"
ANALYSIS_DIR = "output/003_gebco/analysis_20261212T235959_696623Z"


class IntegrityHardeningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.arrays, cls.import_meta, cls.analysis_meta, _, _ = integrity.load_inputs(
            ROOT, IMPORT_DIR, ANALYSIS_DIR)

    def test_rejects_any_masked_elevation_gap(self):
        arrays = dict(self.arrays)
        arrays["elevation_mask"] = arrays["elevation_mask"].copy()
        arrays["elevation_mask"][100, 100] = True
        with self.assertRaisesRegex(ValueError, "masked elevation gap"):
            integrity.validate_grid(arrays, self.import_meta)

    def test_rejects_wrong_longitude_step(self):
        arrays = dict(self.arrays)
        arrays["lon"] = arrays["lon"].copy()
        arrays["lon"][1] += 0.001
        with self.assertRaisesRegex(ValueError, "longitude axis"):
            integrity.validate_grid(arrays, self.import_meta)

    def test_rejects_wrong_declared_western_bound(self):
        meta = dict(self.import_meta)
        meta["requested_wesn"] = list(meta["requested_wesn"])
        meta["requested_wesn"][0] += 0.01
        with self.assertRaisesRegex(ValueError, "requested WESN bounds"):
            integrity.validate_grid(self.arrays, meta)

    def test_verifies_the_original_source_zip_bytes(self):
        self.assertEqual(integrity.verify_source_zip(ROOT, self.import_meta,
                                                     self.analysis_meta)["sha256"],
                         self.analysis_meta["zip_sha256"])

    def test_rejects_source_zip_hash_mismatch(self):
        meta = dict(self.import_meta)
        meta["layers"] = {key: dict(value) for key, value in self.import_meta["layers"].items()}
        meta["layers"]["elevation"]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "source ZIP checksum mismatch"):
            integrity.verify_source_zip(ROOT, meta, self.analysis_meta)


if __name__ == "__main__":
    unittest.main()
