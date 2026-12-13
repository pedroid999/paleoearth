"""Final atomic, fail-closed product manifest sealing."""

import hashlib
import argparse
import csv
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from time import perf_counter


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"),
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))


def _has_partial_artifacts(run):
    for path in run.rglob("*"):
        if not path.is_file() or "pilot_drafts" in path.relative_to(run).parts:
            continue
        if ".partial" in path.name or path.suffix == ".tmp":
            return True
    return False


def validate_seal_ready(run_dir, report_statuses, product_hashes):
    """Return true only when every required report/product is readable and current."""
    run = Path(run_dir)
    if not run.is_dir() or (run / "manifest.json").exists() or _has_partial_artifacts(run):
        return False
    try:
        for relative, expected_status in report_statuses.items():
            report = _read_json(run / relative)
            if report.get("status") != expected_status:
                return False
        for relative, expected_hash in product_hashes.items():
            path = run / relative
            if not path.is_file() or path.stat().st_size == 0 or sha256(path) != expected_hash:
                return False
    except (OSError, ValueError, json.JSONDecodeError):
        return False
    return True


def seal_manifest(run_dir, manifest, report_statuses, product_hashes):
    """Write and read back manifest.json as the last atomic run artifact."""
    run = Path(run_dir)
    if not validate_seal_ready(run, report_statuses, product_hashes):
        raise ValueError("manifest sealing refused: reports, products, or open-run state failed validation")
    manifest_path = run / "manifest.json"
    document = {**manifest, "schema": "paleoearth.003d-manifest/v1",
                "status": "sealed", "report_statuses": report_statuses,
                "product_sha256": product_hashes}
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=run,
                                     prefix=".manifest.", suffix=".partial",
                                     delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(json.dumps(document, indent=2, allow_nan=False, sort_keys=True) + "\n")
        stream.flush()
    temporary.replace(manifest_path)
    readback = _read_json(manifest_path)
    if readback != document:
        raise IOError("sealed manifest failed strict readback")
    return readback


def _atomic_json(path, value):
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=Path(path).parent,
                                     prefix=f".{Path(path).name}.", suffix=".tmp",
                                     delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(json.dumps(value, indent=2, allow_nan=False, sort_keys=True) + "\n")
        stream.flush()
    temporary.replace(path)


def _run_tests(root):
    commands = (
        ["uv", "--cache-dir", "output/003_gebco/.uv-cache", "run", "--offline",
         "--project", "experiments/003_gebco", "--locked", "python", "-B", "-m",
         "unittest", "discover", "-s", "experiments/003_gebco/blender_003d", "-v"],
        ["uv", "--cache-dir", "output/003_gebco/.uv-cache", "run", "--offline",
         "--project", "experiments/003_gebco", "--locked", "python", "-B", "-m",
         "unittest", "discover", "-s", "experiments/003_gebco", "-v"],
    )
    env = os.environ.copy()
    env["UV_PYTHON_DOWNLOADS"] = "never"
    env["MPLCONFIGDIR"] = str(root / "output/003_gebco/.mpl")
    results = []
    for command in commands:
        started = perf_counter()
        result = subprocess.run(command, cwd=root, env=env, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        elapsed = perf_counter() - started
        match = re.search(r"Ran (\d+) tests in ([0-9.]+)s", result.stdout)
        results.append({"command": " ".join(command), "exit_code": result.returncode,
                        "test_count": int(match.group(1)) if match else None,
                        "reported_duration_seconds": float(match.group(2)) if match else None,
                        "wall_seconds": elapsed,
                        "status": "passed" if result.returncode == 0 and match else "failed"})
        if results[-1]["status"] != "passed":
            return {"schema": "paleoearth.003d-tests/v1", "status": "failed",
                    "commands": results}
    return {"schema": "paleoearth.003d-tests/v1", "status": "passed", "commands": results}


def _input_hashes(root):
    from source_validation import CORRECTED_RUN, REFERENCE_RUN, verify_reference
    evidence = verify_reference(root)
    corrected = _read_json(root / CORRECTED_RUN / "manifest.json")
    paths = [
        REFERENCE_RUN / "PaleoEarth-003C.blend",
        REFERENCE_RUN / "manifest.json",
        CORRECTED_RUN / "manifest.json",
        Path("output/003_gebco/import_20261212T232747_160946Z/grid.npz"),
        Path("output/003_gebco/import_20261212T232747_160946Z/manifest.json"),
        Path("output/003_gebco/analysis_20261212T235959_696623Z/levels.csv"),
        Path("output/003_gebco/analysis_20261212T235959_696623Z/connections.csv"),
        Path("output/003_gebco/analysis_20261212T235959_696623Z/anchors.csv"),
        Path("output/003_gebco/analysis_20261212T235959_696623Z/route.csv"),
        Path("output/003_gebco/analysis_20261212T235959_696623Z/corridor.csv"),
    ]
    for relative, expected in {**corrected["source_hashes_sha256"],
                               **{str(CORRECTED_RUN / key): value for key, value in
                                  corrected["product_hashes_sha256"].items()}}.items():
        path = root / relative
        if not path.is_file() or sha256(path) != expected:
            raise ValueError(f"corrected 003C provenance hash mismatch: {relative}")
    hashes = {str(path): sha256(root / path) for path in paths}
    return {"files": hashes, "corrected_c_source_sha256": corrected["source_hashes_sha256"],
            "corrected_c_product_sha256": corrected["product_hashes_sha256"],
            "verification": evidence}


def _product_inventory(run):
    return {str(path.relative_to(run)): sha256(path)
            for path in sorted(run.rglob("*")) if path.is_file()
            and path.relative_to(run).parts[0] != "pilot_drafts"
            and path.name != "manifest.json"}


def _source_inventory(root):
    folder = root / "experiments/003_gebco/blender_003d"
    paths = sorted(folder.glob("*.py")) + [folder / "README.md"]
    return {str(path.relative_to(root)): sha256(path) for path in paths}


def _tool_versions(root):
    import numpy
    import PIL
    from encode_animation import FFMPEG
    from decode_animation import FFPROBE

    def line(command):
        result = subprocess.run(command, capture_output=True, text=True, check=True)
        return result.stdout.splitlines()[0].strip()

    build = _read_json(root / "output/003_gebco/animation_20261213T154544Z/build_report.json")
    return {"python": sys.version.split()[0], "numpy": numpy.__version__,
            "pillow": PIL.__version__, "blender": build.get("blender_version", "5.3.1"),
            "ffmpeg": line([str(FFMPEG), "-version"]),
            "ffprobe": line([str(FFPROBE), "-version"]),
            "uv": line(["uv", "--version"])}


def seal_run(repo_root, run_dir):
    started = perf_counter()
    root, run = Path(repo_root).resolve(), Path(run_dir).resolve()
    if (run / "manifest.json").exists():
        raise ValueError("animation run is already sealed")
    if not (run / "pilot_drafts").is_dir() or not (run / "atlas_v3").is_dir():
        raise ValueError("final atlas or isolated draft archive is missing")
    test_report = _run_tests(root)
    _atomic_json(run / "test_report.json", test_report)
    if test_report["status"] != "passed":
        raise ValueError("required ODD unit tests did not pass; run remains unsealed")

    sequence = _read_json(run / "sequence.json")
    verification = _read_json(run / "verification.json")
    build = _read_json(run / "build_report.json")
    reopen = _read_json(run / "reopen_report.json")
    render_state = _read_json(run / "render_state.json")
    composition = _read_json(run / "composite_progress.json")
    video = _read_json(run / "encoding_report.json")
    decoded = _read_json(run / "decode_report.json")
    contact = _read_json(run / "contact_sheet_report.json")
    if (sequence.get("frame_count") != 720 or sequence.get("frame_rate") != 24
            or verification.get("levels_independently_recomputed") != 121
            or len(render_state.get("completed_levels", [])) != 121
            or len(composition.get("completed_levels", [])) != 121
            or video.get("frame_count") != 720 or decoded.get("status") != "verified"
            or contact.get("status") != "verified"
            or reopen.get("final_frame_restored") is not True
            or reopen.get("max_original_elevation_error_km", 0) > 1e-6
            or not (run / "informe.md").is_file()
            or not (root / "experiments/003_gebco/blender_003d/README.md").is_file()):
        raise ValueError("one or more final stage readbacks or documentation checks failed")

    inputs = _input_hashes(root)
    source_hashes = _source_inventory(root)
    physical_paths = sorted((run / "physical_states").glob("level_*/state.json"))
    pilot_levels = (0, -37, -38, -39, -40, -76, -77, -78, -79, -120)
    state_timings = {int(_read_json(path)["level_m"]): float(_read_json(path)["render_timing_seconds"])
                     for path in physical_paths}
    pilot_render_seconds = sum(state_timings[level] for level in pilot_levels)
    new_render_seconds = sum(value for level, value in state_timings.items() if level not in pilot_levels)
    created = datetime.fromisoformat(verification["created_utc"])
    now = datetime.now(timezone.utc)
    elapsed = (now - created).total_seconds()
    finalization = {
        "schema": "paleoearth.003d-finalization/v1",
        "status": "ready_to_seal",
        "created_utc": now.isoformat(),
        "physical_states": {"expected": 121, "validated": len(physical_paths),
                            "pilot_reused": 10, "newly_rendered": 111},
        "atlas_states": len(list((run / "atlas_v3").glob("level_*/composite.png"))),
        "timeline_frames": 720,
        "tests": test_report,
        "provenance": inputs["verification"],
        "timings_seconds": {
            "prepare": verification["timing_seconds"],
            "build_scene": build.get("timing_seconds"),
            "reopen_validation": reopen.get("timing_seconds"),
            "pilot_batch_wall": 66.17,
            "pilot_state_render_sum": pilot_render_seconds,
            "resume_batch_wall_including_cache_validation": render_state.get("batch_timing_seconds"),
            "new_state_render_sum": new_render_seconds,
            "all_121_state_render_sum": sum(state_timings.values()),
            "atlas_composition": composition.get("timing_seconds"),
            "encode": video.get("timing_seconds"),
            "video_validation": decoded.get("timing_seconds"),
            "contact_sheet": contact.get("timing_seconds"),
            "elapsed_from_prepare": elapsed,
        },
        "elapsed_seconds": elapsed,
        "final_files": ["PaleoEarth-003D.blend", "PaleoEarth-003D.mp4",
                        "contact_sheet.png", "informe.md", "atlas_v3/"],
    }
    _atomic_json(run / "finalization_report.json", finalization)
    reports = {
        "verification.json": "prepared",
        "build_report.json": "built",
        "render_state.json": "in_progress",
        "composite_progress.json": "in_progress",
        "encoding_report.json": "encoded",
        "decode_report.json": "verified",
        "contact_sheet_report.json": "verified",
        "test_report.json": "passed",
        "finalization_report.json": "ready_to_seal",
    }
    products = _product_inventory(run)
    if len(products) < 121 * 4 or any(value == "" for value in products.values()):
        raise ValueError("final product hash inventory is incomplete")
    config = _read_json(run / "render_state.json")["configuration"]
    manifest = {
        "run_directory": str(run.relative_to(root)),
        "base_commit_003b": "13e6ecd9483c712293bb7416690089cb25b5dbcb",
        "reference_blend_sha256": inputs["verification"]["blend_sha256"],
        "corrected_003c_source_hash_count": len(inputs["corrected_c_source_sha256"]),
        "corrected_003c_product_hash_count": len(inputs["corrected_c_product_sha256"]),
        "scientific_sha256": verification["scientific_sha256"],
        "prepared_npz_sha256": verification["provenance"]["prepared_npz_sha256"],
        "inputs_sha256": inputs["files"],
        "corrected_003c_source_sha256": inputs["corrected_c_source_sha256"],
        "corrected_003c_product_sha256": inputs["corrected_c_product_sha256"],
        "source_sha256": source_hashes,
        "tools": _tool_versions(root),
        "render_configuration": config,
        "video": decoded,
        "schedule": {"frame_count": 720, "fps": 24, "duration_seconds": 30.0,
                     "levels_m": list(range(0, -121, -1)),
                     "milestone_frames": {str(span["level_m"]): span["start_frame"]
                                          for span in sequence["level_spans"]
                                          if span["level_m"] in (0, -38, -39, -77, -78, -120)}},
        "timings_seconds": finalization["timings_seconds"],
        "elapsed_seconds": elapsed,
    }
    sealed = seal_manifest(run, manifest, reports, products)
    if sealed.get("status") != "sealed" or len(sealed.get("product_sha256", {})) != len(products):
        raise IOError("sealed manifest failed final inventory readback")
    print(f"sealed {len(products)} product hashes; 121 renders, 720 frames; {elapsed:.1f}s elapsed")
    return sealed


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", type=Path, required=True)
    parser.add_argument("--run-dir", type=Path, required=True)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    seal_run(args.repo_root, args.run_dir)


if __name__ == "__main__":
    main()
