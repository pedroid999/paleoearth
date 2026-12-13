import csv
import io
import csv
import io
import json
import tempfile
import unittest
from pathlib import Path

try:
    from .encode_animation import build_frame_map, validate_composite_labels
    from .overlay import frame_copy
    from .seal_manifest import validate_seal_ready
    from .timeline import build_timeline
except ImportError:
    from encode_animation import build_frame_map, validate_composite_labels
    from overlay import frame_copy
    from seal_manifest import validate_seal_ready
    from timeline import build_timeline


def timeline_rows():
    levels = [{
        "level_m": level,
        "area_km2": 4246.932856785018 + (-level) * 50.8249,
        "area_gain_km2": (-level) * 50.8249,
        "pair_states": {
            "mallorca_menorca": level <= -78,
            "mallorca_cabrera": level <= -39,
            "menorca_cabrera": level <= -78,
        },
    } for level in range(0, -121, -1)]
    return build_timeline(levels)


class EncodeAnimationTests(unittest.TestCase):
    def test_expands_timeline_to_exact_frame_source_and_boundary_mapping(self):
        mapping = build_frame_map(timeline_rows(), "atlas_v3")
        self.assertEqual(len(mapping), 720)
        self.assertEqual(mapping[0]["frame"], 1)
        self.assertEqual(mapping[0]["time_s"], 0.0)
        self.assertEqual(mapping[0]["source"], "atlas_v3/level_+000m/composite.png")
        self.assertEqual([mapping[n - 1]["level_m"] for n in (231, 232, 233, 234)],
                         [-38, -38, -39, -39])
        self.assertEqual([mapping[n - 1]["level_m"] for n in (451, 452, 453, 454)],
                         [-77, -77, -78, -78])
        self.assertEqual(mapping[-1]["frame"], 720)
        self.assertEqual(mapping[-1]["time_s"], 719 / 24)

    def test_refuses_a_timeline_with_missing_or_reordered_frames(self):
        rows = timeline_rows()
        with self.assertRaisesRegex(ValueError, "720"):
            build_frame_map(rows[:-1], "atlas_v3")
        shuffled = rows.copy()
        shuffled[231], shuffled[232] = shuffled[232], shuffled[231]
        with self.assertRaisesRegex(ValueError, "timeline"):
            build_frame_map(shuffled, "atlas_v3")

    def test_builds_frame_map_from_actual_csv_string_rows(self):
        rows = timeline_rows()
        text = io.StringIO(newline="")
        writer = csv.DictWriter(text, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        serialized = list(csv.DictReader(io.StringIO(text.getvalue(), newline="")))
        self.assertEqual(len(build_frame_map(serialized, "atlas_v3")), 720)

    def test_builds_frame_map_from_actual_csv_string_rows(self):
        rows = timeline_rows()
        text = io.StringIO(newline="")
        writer = csv.DictWriter(text, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        serialized = list(csv.DictReader(io.StringIO(text.getvalue(), newline="")))
        self.assertEqual(len(build_frame_map(serialized, "atlas_v3")), 720)

    def test_composite_copy_must_match_source_timeline_row(self):
        row = next(item for item in timeline_rows() if item["level_m"] == -77)
        labels = frame_copy(row)
        self.assertTrue(validate_composite_labels(row, labels))
        self.assertFalse(validate_composite_labels(row, {**labels,
                         "status_label": "Rejilla: Mallorca–Menorca conectadas"}))


class ManifestSealTests(unittest.TestCase):
    def test_seal_requires_completed_stage_reports_and_matching_products(self):
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            report = run / "encode_report.json"
            product = run / "PaleoEarth-003D.mp4"
            product.write_bytes(b"video")
            expected_hash = __import__("hashlib").sha256(b"video").hexdigest()
            report.write_text(json.dumps({"status": "encoded"}), encoding="utf-8")
            self.assertTrue(validate_seal_ready(
                run, {"encode_report.json": "encoded"},
                {"PaleoEarth-003D.mp4": expected_hash}))
            self.assertFalse(validate_seal_ready(
                run, {"encode_report.json": "decoded"},
                {"PaleoEarth-003D.mp4": expected_hash}))
            product.write_bytes(b"truncated")
            self.assertFalse(validate_seal_ready(
                run, {"encode_report.json": "encoded"},
                {"PaleoEarth-003D.mp4": expected_hash}))

    def test_seal_refuses_partial_or_closed_run(self):
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            (run / "manifest.json").write_text("{}", encoding="utf-8")
            self.assertFalse(validate_seal_ready(run, {}, {}))


if __name__ == "__main__":
    unittest.main()
