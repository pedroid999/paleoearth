"""Pin the requested 003C .blend and independently verify its corrected audit run."""

import hashlib
import json
from pathlib import Path


REFERENCE_RUN = Path("output/003_gebco/scene_20261213T121327_134140Z")
CORRECTED_RUN = Path("output/003_gebco/scene_20261213T145018_664211Z")
EXPECTED_BLEND_SHA256 = "5e5182d016aacf69a7ee592d1fbec84298b443b13b070f212c4c6215b9b705a1"
EXPECTED_SCIENTIFIC_SHA256 = "eba2581f16ed52b13c6e47628c392978e0a05c251bec292ddbdfeda20207acb4"
EXPECTED_PREPARED_SHA256 = "bf61de7d07fd9e34091a20bdceb0c3b3e1aa6e91967e1a31878042f204b398a9"


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"),
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))


def _verify_hash_map(root, run, hashes):
    for relative, expected in hashes.items():
        path = (root / run / relative).resolve()
        if not path.is_file() or sha256(path) != expected:
            raise ValueError(f"manifest checksum mismatch: {path.name}")


def verify_reference(repo_root):
    """Verify the original selected scene and the later corrected C evidence."""
    root = Path(repo_root).resolve()
    reference_manifest = _read_json(root / REFERENCE_RUN / "manifest.json")
    reference_blend = root / REFERENCE_RUN / "PaleoEarth-003C.blend"
    manifested_blend_sha = reference_manifest["product_hashes_sha256"].get(reference_blend.name)
    actual_blend_sha = sha256(reference_blend)
    if (reference_manifest.get("status") != "complete"
            or manifested_blend_sha != EXPECTED_BLEND_SHA256
            or actual_blend_sha != EXPECTED_BLEND_SHA256):
        raise ValueError("selected 003C reference blend does not match its sealed manifest")

    corrected_manifest = _read_json(root / CORRECTED_RUN / "manifest.json")
    if corrected_manifest.get("status") != "complete":
        raise ValueError("corrected 003C audit run is not sealed complete")
    source_hashes = corrected_manifest.get("source_hashes_sha256", {})
    product_hashes = corrected_manifest.get("product_hashes_sha256", {})
    if len(source_hashes) != 19 or len(product_hashes) != 14:
        raise ValueError("corrected C audit hash inventory does not match the sealed 19/14 inventory")
    _verify_hash_map(root, Path("."), source_hashes)
    _verify_hash_map(root, CORRECTED_RUN, product_hashes)

    corrected_prepare = _read_json(root / CORRECTED_RUN / "prepare.json")
    if corrected_prepare["analysis_scientific_sha256"] != EXPECTED_SCIENTIFIC_SHA256:
        raise ValueError("corrected C scientific digest differs from the selected reference")
    if corrected_prepare["artifacts"]["prepared_npz_sha256"] != EXPECTED_PREPARED_SHA256:
        raise ValueError("corrected C prepared NPZ digest differs from the sealed reference")
    ref_prepared = _read_json(root / REFERENCE_RUN / "prepare.json")
    if (ref_prepared["artifacts"]["prepared_npz_sha256"] != EXPECTED_PREPARED_SHA256
            or corrected_prepare["analysis_csv_evidence"]["four_neighbor_connection_rows"] != 3
            or len(corrected_prepare["analysis_csv_evidence"]["connection_thresholds"]) != 6):
        raise ValueError("corrected C run has inconsistent prepared data or connectivity audit")
    return {
        "reference_blend": str(REFERENCE_RUN / reference_blend.name),
        "blend_sha256": actual_blend_sha,
        "scientific_sha256": EXPECTED_SCIENTIFIC_SHA256,
        "prepared_npz_sha256": EXPECTED_PREPARED_SHA256,
        "corrected_c_source_hash_count": len(source_hashes),
        "corrected_c_product_hash_count": len(product_hashes),
        "four_neighbor_connection_rows": corrected_prepare["analysis_csv_evidence"]["four_neighbor_connection_rows"],
        "connection_threshold_count": len(corrected_prepare["analysis_csv_evidence"]["connection_thresholds"]),
    }
