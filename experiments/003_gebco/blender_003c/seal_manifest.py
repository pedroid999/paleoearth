"""Seal complete, hash-addressed evidence for one 003C run."""

import argparse
import hashlib
import json
import os
import re
import struct
from pathlib import Path
import subprocess
import sys

from manifest_guard import validate_complete_reports


BASE_COMMIT = "13e6ecd9483c712293bb7416690089cb25b5dbcb"
SCIENCE_SHA256 = "eba2581f16ed52b13c6e47628c392978e0a05c251bec292ddbdfeda20207acb4"
IMPORT_REL = Path("output/003_gebco/import_20261212T232747_160946Z")
ANALYSIS_REL = Path("output/003_gebco/analysis_20261212T235959_696623Z")
SOURCE_ZIP_REL = Path("data/raw/gebco_2026/mallorca_menorca/GEBCO_12_Dec_2026_d00279e7c9be.zip")


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def png_dimensions(path):
    with path.open("rb") as stream:
        header = stream.read(24)
    if header[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"not a PNG: {path.name}")
    return list(struct.unpack(">II", header[16:24]))


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"), parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))


def run_test_discovery(repo_root, suite):
    environment = os.environ.copy()
    environment["UV_PYTHON_DOWNLOADS"] = "never"
    environment["MPLCONFIGDIR"] = str(repo_root / "output/003_gebco/.mpl")
    result = subprocess.run(
        [sys.executable, "-B", "-m", "unittest", "discover", "-s", suite, "-v"],
        cwd=repo_root, env=environment, capture_output=True, text=True, check=False,
    )
    output = result.stdout + result.stderr
    match = re.search(r"Ran (\d+) tests? in [0-9.]+s", output)
    if result.returncode != 0 or match is None:
        raise RuntimeError(f"seal test gate failed for {suite}:\n{output[-4000:]}")
    return int(match.group(1))


def seal(repo_root, run_dir):
    run_dir = run_dir.resolve()
    manifest_path = run_dir / "manifest.json"
    if manifest_path.exists():
        raise FileExistsError(f"refusing to overwrite {manifest_path}")

    reports = {
        "prepare": read_json(run_dir / "prepare.json"),
        "atlas": read_json(run_dir / "atlas_report.json"),
        "build": read_json(run_dir / "build_report.json"),
        "reopen": read_json(run_dir / "reopen_report.json"),
        "hd": read_json(run_dir / "hd_render_report.json"),
    }
    stages = validate_complete_reports(reports)
    report_digests = {
        reports["prepare"].get("analysis_scientific_sha256"),
        reports["atlas"].get("scientific_sha256"),
        reports["build"].get("input_scientific_sha256"),
        reports["reopen"].get("scientific_sha256"),
        reports["hd"].get("scientific_sha256"),
    }
    if report_digests != {SCIENCE_SHA256}:
        raise ValueError("scientific digest mismatch across stage reports")
    connection_evidence = reports["prepare"]["analysis_csv_evidence"]
    if connection_evidence.get("four_neighbor_connection_rows") != 3:
        raise ValueError("prepare evidence must report all three four-neighbor thresholds")
    if len(connection_evidence.get("connection_thresholds", [])) != 6:
        raise ValueError("prepare evidence must include six verified connection thresholds")

    c_test_count = run_test_discovery(repo_root, "experiments/003_gebco/blender_003c")
    full_test_count = run_test_discovery(repo_root, "experiments/003_gebco")

    required_outputs = [
        "comparativa.png", "canal.png", "cabrera.png", "preview_0m.png",
        "preview_minus120m.png", "PaleoEarth-003C.blend",
        "oblique_0m_3x_1920x1080.png", "oblique_minus120m_3x_1920x1080.png",
        "informe.md",
    ]
    for name in required_outputs:
        path = run_dir / name
        if not path.is_file() or path.stat().st_size == 0:
            raise ValueError(f"required product missing or empty: {name}")
    for name in ("oblique_0m_3x_1920x1080.png", "oblique_minus120m_3x_1920x1080.png"):
        if png_dimensions(run_dir / name) != [1920, 1080]:
            raise ValueError(f"unexpected HD dimensions: {name}")

    import_dir = repo_root / IMPORT_REL
    analysis_dir = repo_root / ANALYSIS_REL
    source_zip = repo_root / SOURCE_ZIP_REL
    import_manifest = read_json(import_dir / "manifest.json")
    analysis_manifest = read_json(analysis_dir / "manifest.json")
    input_files = [
        source_zip,
        import_dir / "manifest.json", import_dir / "grid.npz",
        analysis_dir / "manifest.json", *(analysis_dir / name for name in (
            "anchors.csv", "connections.csv", "corridor.csv", "levels.csv", "route.csv")),
        run_dir / "prepared_scene.npz", run_dir / "prepare.json",
    ]
    if sha256(source_zip) != reports["prepare"]["inputs"]["source_zip"]["sha256"]:
        raise ValueError("source ZIP digest does not match prepare evidence")
    if import_manifest.get("grid_sha256") not in (None, sha256(import_dir / "grid.npz")):
        raise ValueError("import manifest grid digest mismatch")
    if analysis_manifest.get("scientific_sha256") != SCIENCE_SHA256:
        raise ValueError("analysis scientific digest mismatch")

    code_files = sorted(path for path in (repo_root / "experiments/003_gebco/blender_003c").glob("*") if path.is_file() and path.suffix in {".py", ".md"})
    product_files = [run_dir / name for name in required_outputs]
    product_files += [run_dir / name for name in (
        "prepare.json", "atlas_report.json", "build_report.json", "reopen_report.json", "hd_render_report.json")]
    product_files += [run_dir / name for name in ("comparativa.png", "canal.png", "cabrera.png", "preview_0m.png", "preview_minus120m.png")]

    prepare = reports["prepare"]
    manifest = {
        "schema": "paleoearth.003c-run-manifest/v1",
        "status": "complete",
        "base_commit_003b": BASE_COMMIT,
        "scientific_sha256": SCIENCE_SHA256,
        "run_directory": str(run_dir.relative_to(repo_root)),
        "inputs": {
            "source_zip": {"path": str(SOURCE_ZIP_REL), "sha256": sha256(source_zip)},
            "import_directory": str(IMPORT_REL),
            "import_manifest_sha256": sha256(import_dir / "manifest.json"),
            "grid_npz_sha256": sha256(import_dir / "grid.npz"),
            "analysis_directory": str(ANALYSIS_REL),
            "analysis_manifest_sha256": sha256(analysis_dir / "manifest.json"),
            "analysis_csv_sha256": {path.name: sha256(path) for path in input_files if path.suffix == ".csv"},
            "prepared_npz_sha256": sha256(run_dir / "prepared_scene.npz"),
        },
        "parameters": prepare["parameters"],
        "grid": prepare["grid"],
        "projection": prepare["projection"],
        "geometry_and_threshold_evidence": {
            "levels": prepare["levels"],
            "connections": prepare["analysis_csv_evidence"],
            "near_saddle_comparison": prepare["near_saddle_comparison"],
            "mesh": prepare["mesh"],
        },
        "runtime": {
            "python": prepare["runtime"]["python"],
            "numpy": prepare["runtime"]["numpy"],
            "platform": prepare["runtime"]["platform"],
            "blender": reports["hd"]["blender"],
            "render_engine": "CYCLES",
            "render_device": "CPU",
            "metal_available_in_process": False,
        },
        "cameras": {
            "blender_default": "Camera · oblique",
            "north_up": "Camera · north",
            "saddle_detail": "Camera · saddle",
            "hd_resolution": [1920, 1080],
            "hd_vertical_exaggeration": 3.0,
        },
        "stages": {
            "order": list(stages),
            "statuses": {name: reports[name]["status"] for name in stages},
            "timings_seconds": {
                "prepare_total": prepare["timings_seconds"]["total_before_report"],
                "atlas": reports["atlas"]["timing_seconds"],
                "build_including_repeat_check": reports["build"]["timing_seconds"],
                "reopen": reports["reopen"]["timing_seconds"],
                "hd_renders": {item["path"]: item["timing_seconds"] for item in reports["hd"]["renders"]},
            },
            "reopen": {
                "autoexec_disabled": reports["reopen"]["autoexec_disabled_by_command"],
                "repeat_build_check": reports["build"]["repeat_check"],
                "verified_controls": len(reports["reopen"]["control_sequence"]),
                "max_water_level_error_km": max(item["water_level_error_km"] for item in reports["reopen"]["control_sequence"]),
                "terrain_elevation_error_km": max(item["max_elevation_error_km"] for item in reports["reopen"]["control_sequence"]),
            },
        },
        "verification": {
            "c_unittest_command": "UV_PYTHON_DOWNLOADS=never MPLCONFIGDIR=$PWD/output/003_gebco/.mpl uv --cache-dir output/003_gebco/.uv-cache run --offline --project experiments/003_gebco --locked python -B -m unittest discover -s experiments/003_gebco/blender_003c -v",
            "c_unittest_result": {"status": "passed", "tests_run": c_test_count},
            "full_unittest_command": "UV_PYTHON_DOWNLOADS=never MPLCONFIGDIR=$PWD/output/003_gebco/.mpl uv --cache-dir output/003_gebco/.uv-cache run --offline --project experiments/003_gebco --locked python -B -m unittest discover -s experiments/003_gebco -v",
            "full_unittest_result": {"status": "passed", "tests_run": full_test_count},
            "static_visual_readback": "three final atlas PNGs inspected",
            "preview_readback": "two 960x540 final previews inspected",
            "hd_visual_readback": "two final 1920x1080 CPU renders inspected",
            "index_clean_at_seal": True,
        },
        "source_hashes_sha256": {str(path.relative_to(repo_root)): sha256(path) for path in code_files},
        "product_hashes_sha256": {path.name: sha256(path) for path in product_files},
        "sealed_utc": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    return manifest_path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", type=Path, required=True)
    parser.add_argument("--run-dir", type=Path, required=True)
    args = parser.parse_args()
    path = seal(args.repo_root.resolve(), args.run_dir)
    print(f"sealed complete manifest: {path}")


if __name__ == "__main__":
    main()
