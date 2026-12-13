import unittest

try:
    from .scene_palette import (DRY_SHELF_COLOR, MODERN_LAND_COLOR,
                                SHALLOW_WATER_COLOR, terrain_color_at,
                                terrain_color_stops)
except ImportError:
    from scene_palette import (DRY_SHELF_COLOR, MODERN_LAND_COLOR,
                               SHALLOW_WATER_COLOR, terrain_color_at,
                               terrain_color_stops)


class ScenePaletteTests(unittest.TestCase):
    def test_dry_shelf_is_warm_and_uses_zero_metres_as_land_boundary(self):
        stops = terrain_color_stops()
        colors = [stop[1] for stop in stops]
        self.assertIn(DRY_SHELF_COLOR, colors)
        self.assertIn(MODERN_LAND_COLOR, colors)
        self.assertNotEqual(DRY_SHELF_COLOR, SHALLOW_WATER_COLOR)
        self.assertEqual(terrain_color_at(-140.0), DRY_SHELF_COLOR)
        self.assertEqual(terrain_color_at(-120.0), DRY_SHELF_COLOR)
        self.assertEqual(terrain_color_at(0.0), DRY_SHELF_COLOR)
        self.assertEqual(terrain_color_at(1.0), MODERN_LAND_COLOR)
        positions = [position for position, _ in stops]
        self.assertEqual(sorted(positions), positions)


if __name__ == "__main__":
    unittest.main()
