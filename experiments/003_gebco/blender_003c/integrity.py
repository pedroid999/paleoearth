"""Strict, hash-checked loading of the frozen 003A/003B experiment inputs."""
import csv
from hashlib import sha256
import json
from pathlib import Path

import numpy as np


EXPECTED_SCIENTIFIC_SHA256 = "eba2581f16ed52b13c6e47628c392978e0a05c251bec292ddbdfeda20207acb4"
REQUIRED_CSVS = ("levels.csv", "connections.csv", "anchors.csv", "route.csv", "corridor.csv")
EXPECTED_SHAPE = (312, 624)
EXPECTED_WESN = (2.0, 4.6, 39.0, 40.3)
EXPECTED_STEP_DEG = 1 / 240


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def _reject_constant(value):
    raise ValueError(f"non-standard JSON constant: {value}")


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def strict_json(path):
    """Parse UTF-8 JSON while rejecting NaN/Infinity and duplicate object keys."""
    return json.loads(Path(path).read_text(encoding="utf-8"), parse_constant=_reject_constant,
                      object_pairs_hook=_unique_pairs)


def _repo_path(repo_root, value):
    root = Path(repo_root).resolve(strict=True)
    path = Path(value)
    if path.is_absolute():
        raise ValueError("input paths must be repository-relative")
    resolved = (root / path).resolve(strict=True)
    if not resolved.is_relative_to(root):
        raise ValueError("input path escapes the repository root")
    return resolved


def verify_source_zip(repo_root, import_meta, analysis_meta):
    """Verify the original local GEBCO source archive bytes against both manifests."""
    layers = import_meta.get("layers", {})
    elevation, tid = layers.get("elevation", {}), layers.get("tid", {})
    filename = elevation.get("file", "")
    expected = elevation.get("sha256")
    if (not filename or Path(filename).name != filename
            or filename != tid.get("file") or expected != tid.get("sha256")
            or expected != analysis_meta.get("zip_sha256")):
        raise ValueError("source ZIP checksum mismatch in manifest evidence")
    root = Path(repo_root).resolve(strict=True)
    source = (root / "data/raw/gebco_2026/mallorca_menorca" / filename).resolve(strict=True)
    if not source.is_relative_to(root) or not source.is_file() or digest(source) != expected:
        raise ValueError("source ZIP checksum mismatch against original archive")
    return {"file": source.relative_to(root).as_posix(), "sha256": expected}


def validate_grid(arrays, import_meta):
    """Validate complete centre-registered 003A matrices, masks, axes and bounds."""
    shape = tuple(import_meta.get("shape", ()))
    step = import_meta.get("step_degrees")
    bounds = tuple(import_meta.get("requested_wesn", ()))
    if shape != EXPECTED_SHAPE:
        raise ValueError("grid dimensions do not match the selected 003A import")
    if bounds != EXPECTED_WESN:
        raise ValueError("requested WESN bounds do not match the selected 003A import")
    if step != EXPECTED_STEP_DEG:
        raise ValueError("grid step does not match the selected 003A import")
    expected_orientation = "Z[lat S->N, lon W->E], cell centres"
    if import_meta.get("orientation") != expected_orientation:
        raise ValueError("grid orientation or cell registration changed")
    if (arrays["elevation"].shape != shape or arrays["elevation_mask"].shape != shape
            or arrays["lon"].shape != (shape[1],) or arrays["lat"].shape != (shape[0],)
            or arrays["elevation_mask"].dtype.kind != "b"
            or arrays["tid"].shape != shape or arrays["tid_mask"].shape != shape
            or arrays["tid_mask"].dtype.kind != "b"
            or arrays["elevation"].dtype.kind not in "if"
            or arrays["tid"].dtype.kind not in "iu"):
        raise ValueError("grid arrays have inconsistent dimensions")
    if np.any(arrays["elevation_mask"]):
        raise ValueError("masked elevation gap in selected native grid")
    if not np.isfinite(arrays["lon"]).all() or not np.isfinite(arrays["lat"]).all():
        raise ValueError("coordinate axes contain non-finite values")
    if not (np.all(np.diff(arrays["lon"]) > 0) and np.all(np.diff(arrays["lat"]) > 0)):
        raise ValueError("coordinate axes must increase west-east and south-north")
    if not np.allclose(np.diff(arrays["lon"]), step, atol=1e-12, rtol=0):
        raise ValueError("longitude axis has gaps or a changed grid step")
    if not np.allclose(np.diff(arrays["lat"]), step, atol=1e-12, rtol=0):
        raise ValueError("latitude axis has gaps or a changed grid step")
    west, east, south, north = bounds
    half_step = step / 2
    tolerance = import_meta["tolerance_degrees"]
    if (abs(arrays["lon"][0] - (west + half_step)) > tolerance
            or abs(arrays["lon"][-1] - (east - half_step)) > tolerance
            or abs(arrays["lat"][0] - (south + half_step)) > tolerance
            or abs(arrays["lat"][-1] - (north - half_step)) > tolerance):
        raise ValueError("grid axes do not cover the declared centre-registered bounds")
    actual_wesn = [float(arrays["lon"][0] - half_step), float(arrays["lon"][-1] + half_step),
                   float(arrays["lat"][0] - half_step), float(arrays["lat"][-1] + half_step)]
    if not np.allclose(actual_wesn, import_meta.get("effective_wesn", ()),
                       atol=tolerance, rtol=0):
        raise ValueError("grid axes disagree with the declared effective WESN bounds")
    if not np.isfinite(arrays["elevation"]).all():
        raise ValueError("elevation matrix contains non-finite values")
    return actual_wesn


def load_inputs(repo_root, import_dir, analysis_dir):
    """Load only explicitly selected, repository-contained and hash-matched inputs."""
    root = Path(repo_root).resolve(strict=True)
    imported = _repo_path(root, import_dir)
    analysis = _repo_path(root, analysis_dir)
    import_manifest_path = imported / "manifest.json"
    archive_path = imported / "grid.npz"
    analysis_manifest_path = analysis / "manifest.json"
    import_meta = strict_json(import_manifest_path)
    analysis_meta = strict_json(analysis_manifest_path)

    if analysis_meta.get("source") != imported.name:
        raise ValueError("analysis manifest does not identify the selected import")
    if analysis_meta.get("scientific_sha256") != EXPECTED_SCIENTIFIC_SHA256:
        raise ValueError("analysis scientific fingerprint is not the verified 003B result")
    layers = import_meta.get("layers", {})
    elevation_source = layers.get("elevation", {})
    tid_source = layers.get("tid", {})
    if (elevation_source.get("sha256") != tid_source.get("sha256")
            or analysis_meta.get("attribution") != import_meta.get("attribution")
            or analysis_meta.get("doi") != import_meta.get("doi")
            or analysis_meta.get("input_arrays") != import_meta.get("arrays")):
        raise ValueError("003A source ZIP or attribution evidence disagrees")
    zip_evidence = verify_source_zip(root, import_meta, analysis_meta)
    expected_inputs = analysis_meta.get("input_sha256", {})
    for name, path in (("manifest.json", import_manifest_path), ("grid.npz", archive_path)):
        if expected_inputs.get(name) != digest(path):
            raise ValueError(f"input checksum mismatch: {path.name}")

    declared_files = analysis_meta.get("files_sha256", {})
    for name in REQUIRED_CSVS:
        path = analysis / name
        if name not in declared_files or declared_files[name] != digest(path):
            raise ValueError(f"analysis checksum mismatch: {name}")

    if (import_meta.get("synthetic") is not False or import_meta.get("version") != "2026"
            or import_meta.get("shape") != [312, 624]
            or import_meta.get("orientation") != "Z[lat S->N, lon W->E], cell centres"
            or import_meta.get("masks") is None):
        raise ValueError("import manifest does not describe the expected native grid")
    arrays = {}
    with np.load(archive_path, allow_pickle=False) as archive:
        arrays = {key: archive[key] for key in archive.files}
    if any(value.dtype.hasobject for value in arrays.values()):
        raise ValueError("object arrays are forbidden")
    expected_arrays = import_meta.get("arrays", {})
    if set(arrays) != set(expected_arrays):
        raise ValueError("NPZ inventory differs from import manifest")
    for key, value in arrays.items():
        expected = expected_arrays[key]
        fingerprint = {"shape": list(value.shape), "dtype": value.dtype.str,
                       "sha256": sha256(value.tobytes(order="C")).hexdigest()}
        if fingerprint != expected:
            raise ValueError(f"array fingerprint mismatch: {key}")

    actual_wesn = validate_grid(arrays, import_meta)
    arrays["valid_mask"] = ~arrays["elevation_mask"].astype(bool)

    tables = {}
    for name in REQUIRED_CSVS:
        with (analysis / name).open(encoding="utf-8", newline="") as stream:
            tables[name.removesuffix(".csv")] = list(csv.DictReader(stream))
    return arrays, import_meta, analysis_meta, tables, {
        "import_manifest_sha256": digest(import_manifest_path),
        "grid_npz_sha256": digest(archive_path),
        "analysis_manifest_sha256": digest(analysis_manifest_path),
        "analysis_csv_sha256": {name: declared_files[name] for name in REQUIRED_CSVS},
        "source_zip": zip_evidence,
        "validated_effective_wesn": actual_wesn,
        "scientific_sha256": analysis_meta["scientific_sha256"],
        "import_dir": import_dir,
        "analysis_dir": analysis_dir,
    }
