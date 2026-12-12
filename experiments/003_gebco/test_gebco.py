"""Temporary synthetic NetCDF files only. No network or provider data."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

import numpy as np
from netCDF4 import Dataset

import gebco as g

BOX = (2, 2 + 6*g.STEP, 39, 39 + 4*g.STEP)


def fixture(path, tid=False, shift=0, pad=0, year=2026, n=6, m=4):
    # Different axis order and direction for each layer.
    x = np.arange(-pad, n+pad)
    y = np.arange(-pad, m+pad)
    values = (10*y[:, None] + x[None, :] - 12).astype("i2")
    if tid:
        values = np.where(values < 0, 11, 0).astype("i2")
        values[pad, pad] = 99
    values[pad+2, pad+1] = -999
    with Dataset(path, "w") as ds:
        ds.title = f"SYNTHETIC TEST GEBCO_{year}"
        ds.createDimension("i", len(x))
        ds.createDimension("j", len(y))
        lon = ds.createVariable("longitude", "f8", ("i",))
        lat = ds.createVariable("latitude", "f8", ("j",))
        lon.units, lat.units = "degrees_east", "degrees_north"
        lon[:] = 2 + ((x if tid else x[::-1]) + .5 + shift)/240
        lat[:] = 39 + ((y[::-1] if tid else y) + .5)/240
        v = ds.createVariable("layer", "i2", ("j", "i") if tid else ("i", "j"), fill_value=-999)
        v.long_name = "Type Identifier" if tid else "Surface elevation"
        v.units = "1" if tid else "m"
        v[:] = values[::-1] if tid else values[:, ::-1].T
        if not tid:
            v.scale_factor = 0.5
            v.add_offset = 0.0


class ImportTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.z, self.t = self.root / "z.nc", self.root / "t.nc"

    def test_axes_scale_zero_fill_and_margin(self):
        fixture(self.z, pad=1)
        fixture(self.t, tid=True)
        a, meta = g.read(self.root, BOX)
        self.assertEqual(a["elevation"].shape, (4, 6))
        self.assertEqual(a["lon"].dtype, np.dtype("float64"))
        np.testing.assert_allclose(a["lat"], 39 + (np.arange(4)+.5)/240, rtol=0, atol=1e-12)
        np.testing.assert_allclose(a["lon"], 2 + (np.arange(6)+.5)/240, rtol=0, atol=1e-12)
        self.assertEqual(a["elevation"][0, 0], -6)
        self.assertEqual(a["elevation"][-1, -1], 11.5)
        for key in ("elevation", "tid"):
            self.assertEqual(a[key][1, 2], 0)
            self.assertFalse(a[key+"_mask"][1, 2])
            self.assertTrue(a[key+"_mask"][2, 1])
            self.assertEqual(meta[key]["missing"], 1)
        self.assertEqual(a["tid"][0, 0], 99)
        self.assertEqual(a["tid"].dtype.kind, "i")

    def test_half_cell_same_shape(self):
        fixture(self.z, shift=.5)
        with self.assertRaisesRegex(ValueError, "registro"):
            g.read(self.root, BOX)

    def test_tid_offset(self):
        fixture(self.z)
        fixture(self.t, tid=True, shift=.01)
        with self.assertRaisesRegex(ValueError, "registro"):
            g.read(self.root, BOX)

    def test_pair_must_also_agree_with_each_other(self):
        # Both pass the absolute registration tolerance, but not the pairwise one.
        fixture(self.z, shift=-.0005)
        fixture(self.t, tid=True, shift=.0005)
        with self.assertRaisesRegex(ValueError, "desalineadas"):
            g.read(self.root, BOX)

    def test_elevation_only_and_synthetic_guard(self):
        fixture(self.z)
        with self.assertRaisesRegex(ValueError, "sintético"):
            g.run(self.root, self.root, BOX)
        folder, report = g.run(self.root, self.root, BOX, synthetic=True)
        self.assertEqual(report["tid_status"], "pending")
        self.assertEqual(report["range_m"], [-6.0, 11.5])
        self.assertNotIn("tid", report["arrays"])
        self.assertEqual(report["layers"]["elevation"]["missing"], 1)
        self.assertTrue((folder / "control.png").is_file())

    def test_non_integer_tid(self):
        fixture(self.z)
        fixture(self.t, tid=True)
        with Dataset(self.t, "r+") as ds:
            ds.variables["layer"].scale_factor = .5
        with self.assertRaisesRegex(ValueError, "no entero"):
            g.read(self.root, BOX)

    def test_coverage(self):
        fixture(self.z, n=5)
        with self.assertRaisesRegex(ValueError, "cobertura"):
            g.read(self.root, BOX)

    def test_version(self):
        fixture(self.z, year=2025)
        with self.assertRaisesRegex(ValueError, "incompatible"):
            g.read(self.root, BOX)

    def test_zip_repeat_and_npz(self):
        fixture(self.z)
        fixture(self.t, tid=True)
        folder = self.root / "package"
        folder.mkdir()
        with ZipFile(folder / "basket.zip", "w") as archive:
            archive.write(self.z, "subset/surface.nc")
            archive.write(self.t, "subset/type.nc")
            archive.writestr("ignore.txt", "unused")
        p, report = g.run(folder, self.root, BOX, synthetic=True)
        self.assertEqual(report["tid_unknown"], {"99": 1})
        self.assertEqual(report["arrays"], g.fingerprints(g.read(folder, BOX)[0]))
        with np.load(p / "grid.npz", allow_pickle=False) as npz:
            self.assertEqual(report["arrays"], g.fingerprints(npz))
        self.assertTrue(json.loads((p / "manifest.json").read_text())["synthetic"])
        self.assertTrue((p / "control.png").is_file())

    def test_unsafe_archive(self):
        for path in ("../escape.nc", "/absolute.nc", "C:\\outside.nc", "d\\..\\x.nc"):
            with self.subTest(path=path):
                with ZipFile(self.root / "test.zip", "w") as archive:
                    archive.writestr(path, b"")
                with self.assertRaisesRegex(ValueError, "no segura"):
                    g.read(self.root, BOX)

    def test_aligned_target_without_tid(self):
        fixture(self.z, n=624, m=312, pad=1)
        a, _ = g.read(self.root)
        self.assertEqual(a["elevation"].shape, (312, 624))
        self.assertEqual(a["elevation"].size, 194688)
        self.assertNotIn("tid", a)


if __name__ == "__main__":
    unittest.main()
