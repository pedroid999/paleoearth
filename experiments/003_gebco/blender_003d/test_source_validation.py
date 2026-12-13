import csv
import unittest
from pathlib import Path

try:
    from .analysis import analyze_reference
    from .source_validation import verify_reference
    from .timeline import build_timeline
except ImportError:
    from analysis import analyze_reference
    from source_validation import verify_reference
    from timeline import build_timeline


class SourceValidationTests(unittest.TestCase):
    def test_only_the_manifested_003c_blend_and_matching_correction_are_accepted(self):
        root = Path(__file__).resolve().parents[3]
        evidence = verify_reference(root)
        self.assertEqual(evidence["blend_sha256"],
                         "5e5182d016aacf69a7ee592d1fbec84298b443b13b070f212c4c6215b9b705a1")
        self.assertEqual(evidence["scientific_sha256"],
                         "eba2581f16ed52b13c6e47628c392978e0a05c251bec292ddbdfeda20207acb4")
        self.assertEqual(evidence["corrected_c_source_hash_count"], 19)
        self.assertEqual(evidence["corrected_c_product_hash_count"], 14)
        self.assertEqual(evidence["four_neighbor_connection_rows"], 3)

    def test_timeline_inputs_preserve_verified_csv_area_and_gain_floats_exactly(self):
        root = Path(__file__).resolve().parents[3]
        result = analyze_reference(root)
        csv_path = root / "output/003_gebco/analysis_20261212T235959_696623Z/levels.csv"
        with csv_path.open(encoding="utf-8", newline="") as stream:
            originals = {int(float(row["level_m"])): row for row in csv.DictReader(stream)
                         if -120 <= int(float(row["level_m"])) <= 0}
        self.assertEqual(len(result["levels"]), 121)
        timeline = build_timeline(result["levels"])
        for item in result["levels"]:
            source = originals[item["level_m"]]
            self.assertEqual(item["area_km2"], float(source["dry_km2"]))
            self.assertEqual(item["area_gain_km2"], float(source["gain_km2"]))
        for item in timeline:
            source = originals[item["level_m"]]
            self.assertEqual(item["area_km2"], float(source["dry_km2"]))
            self.assertEqual(item["area_gain_km2"], float(source["gain_km2"]))


if __name__ == "__main__":
    unittest.main()
