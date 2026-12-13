import unittest

import numpy as np

try:
    from .atlas import _categorical, _decimal_km, _plate_label
except ImportError:
    from atlas import _categorical, _decimal_km, _plate_label


class AtlasCategoryTests(unittest.TestCase):
    def test_existing_emerged_equal_and_missing_cells_remain_distinct(self):
        z = np.array([[10.0, -0.1, 0.0, -38.0, -39.0]])
        valid = np.array([[True, True, True, True, False]])
        np.testing.assert_array_equal(_categorical(z, valid, 0), [[2, 0, 0, 0, 3]])
        np.testing.assert_array_equal(_categorical(z, valid, -38), [[2, 1, 1, 0, 3]])
        np.testing.assert_array_equal(_categorical(z, valid, -39), [[2, 1, 1, 1, 3]])

    def test_spanish_decimal_and_plate_labels_use_real_scenario_values(self):
        self.assertEqual(_decimal_km(4.9142), "4,91 km")
        self.assertEqual(_decimal_km(23.2658), "23,27 km")
        self.assertEqual(_plate_label(-77), "Ráster GEBCO · −77 m")


if __name__ == "__main__":
    unittest.main()
