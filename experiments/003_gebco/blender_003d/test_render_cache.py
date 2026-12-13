import hashlib
import json
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

try:
    from .render_cache import configuration_digest, validate_resume, validate_session
except ImportError:
    from render_cache import configuration_digest, validate_resume, validate_session


def chunk(kind, payload):
    return (struct.pack(">I", len(payload)) + kind + payload
            + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))


def one_pixel_png():
    header = struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0)
    data = zlib.compress(b"\x00\x18\x38\x58\xff")
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", data) + chunk(b"IEND", b""))


class RenderCacheTests(unittest.TestCase):
    def test_explicit_resume_refuses_truncated_png(self):
        config = {"level_m": -78, "scene_sha256": "a" * 64, "resolution": [1920, 1080]}
        with tempfile.TemporaryDirectory() as directory:
            image = Path(directory) / "level.png"
            image.write_bytes(one_pixel_png()[:-8])
            data = one_pixel_png()[:-8]
            metadata = {"configuration_sha256": configuration_digest(config),
                        "dimensions": [1, 1], "image_sha256": hashlib.sha256(data).hexdigest()}
            with self.assertRaisesRegex(ValueError, "truncated or invalid PNG"):
                validate_resume(image, metadata, config, resume_requested=True)

    def test_explicit_resume_refuses_incompatible_configuration(self):
        config = {"level_m": -78, "scene_sha256": "a" * 64, "resolution": [1, 1]}
        changed = {**config, "level_m": -79}
        with tempfile.TemporaryDirectory() as directory:
            image = Path(directory) / "level.png"
            data = one_pixel_png()
            image.write_bytes(data)
            metadata = {"configuration_sha256": configuration_digest(config),
                        "dimensions": [1, 1], "image_sha256": hashlib.sha256(data).hexdigest()}
            with self.assertRaisesRegex(ValueError, "configuration mismatch"):
                validate_resume(image, metadata, changed, resume_requested=True)

    def test_existing_cache_requires_explicit_resume_and_valid_decode(self):
        config = {"level_m": 0, "scene_sha256": "b" * 64, "resolution": [1, 1]}
        with tempfile.TemporaryDirectory() as directory:
            image = Path(directory) / "level.png"
            data = one_pixel_png()
            image.write_bytes(data)
            metadata = {"configuration_sha256": configuration_digest(config),
                        "dimensions": [1, 1], "image_sha256": hashlib.sha256(data).hexdigest()}
            with self.assertRaisesRegex(ValueError, "explicit resume"):
                validate_resume(image, metadata, config, resume_requested=False)
            self.assertEqual(validate_resume(image, metadata, config, resume_requested=True), [1, 1])

    def test_resume_requires_matching_open_session_and_never_opens_closed_runs(self):
        config = {"scene_sha256": "c" * 64, "levels": [0, -120]}
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            state = validate_session(run, config, resume_requested=False)
            self.assertEqual(state["status"], "in_progress")
            with self.assertRaisesRegex(ValueError, "explicit resume"):
                validate_session(run, config, resume_requested=True)
            (run / "render_state.json").write_text(json.dumps(state), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "configuration mismatch"):
                validate_session(run, {**config, "scene_sha256": "d" * 64}, resume_requested=True)
            self.assertEqual(validate_session(run, config, resume_requested=True)["status"], "in_progress")
            (run / "manifest.json").write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "closed render directory"):
                validate_session(run, config, resume_requested=True)


if __name__ == "__main__":
    unittest.main()
