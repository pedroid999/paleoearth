"""Encode a validated 720-frame atlas as a silent, constant-rate MP4."""

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from time import perf_counter

try:
    from .overlay import frame_copy
    from .render_cache import _read_png, configuration_digest, validate_resume
    from .timeline import EXPECTED_FRAMES, FPS, level_spans
except ImportError:
    from overlay import frame_copy
    from render_cache import _read_png, configuration_digest, validate_resume
    from timeline import EXPECTED_FRAMES, FPS, level_spans


FFMPEG = Path("/opt/homebrew/bin/ffmpeg")
ATLAS_NAME = "atlas_v3"


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_frame_map(rows, composition_dir=ATLAS_NAME):
    """Expand the authoritative timeline rows into one-based source entries."""
    if len(rows) != EXPECTED_FRAMES:
        raise ValueError(f"timeline must contain exactly {EXPECTED_FRAMES} frames")
    spans = level_spans([{"frame": int(row["frame"]),
                          "level_m": int(row["level_m"])} for row in rows])
    if len(spans) != 121 or [span["level_m"] for span in spans] != list(range(0, -121, -1)):
        raise ValueError("timeline levels must descend exactly from 0 to -120 m")
    mapping = []
    for expected_frame, row in enumerate(rows, start=1):
        level = int(row["level_m"])
        if int(row["frame"]) != expected_frame or int(row["render_level_m"]) != level:
            raise ValueError("timeline frame order or render level is inconsistent")
        if row["render_reference"] != f"level_{level:+04d}m.png":
            raise ValueError("timeline render reference is inconsistent with its level")
        expected_time = (expected_frame - 1) / FPS
        if abs(float(row["time_s"]) - expected_time) > 1e-10:
            raise ValueError("timeline timestamps do not match the constant 24 fps schedule")
        mapping.append({
            "frame": expected_frame,
            "time_s": expected_time,
            "level_m": level,
            "source": f"{composition_dir}/level_{level:+04d}m/composite.png",
            "render_reference": row["render_reference"],
            "area_km2": float(row["area_km2"]),
            "area_gain_km2": float(row["area_gain_km2"]),
            "mallorca_menorca": row["mallorca_menorca"],
            "mallorca_cabrera": row["mallorca_cabrera"],
            "menorca_cabrera": row["menorca_cabrera"],
        })
    return mapping


def validate_composite_labels(row, labels):
    """Require encoded source overlays to agree with the exact timeline row."""
    expected = frame_copy(row)
    keys = ("level_label", "status_label", "area_label", "gain_label")
    return all(labels.get(key) == expected[key] for key in keys)


def _read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"),
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))


def _validate_atlas(run, mapping, composition_dir):
    sequence = _read_json(run / "sequence.json")
    spans = {int(span["level_m"]): span for span in sequence["level_spans"]}
    unique_levels = list(range(0, -121, -1))
    overlay_hash = sha256(Path(__file__).with_name("overlay.py"))
    render_hash = sha256(Path(__file__).with_name("render_states.py"))
    cache_hash = sha256(Path(__file__).with_name("render_cache.py"))
    expected_frame = {int(span["level_m"]): int(span["start_frame"]) for span in sequence["level_spans"]}
    rows_by_level = {}
    with (run / "timeline.csv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            rows_by_level.setdefault(int(row["level_m"]), row)
    for level in unique_levels:
        folder = run / composition_dir / f"level_{level:+04d}m"
        image = folder / "composite.png"
        metadata_path = folder / "composite.json"
        if not image.is_file() or not metadata_path.is_file():
            raise ValueError(f"atlas is incomplete at {level} m")
        metadata = _read_json(metadata_path)
        config = metadata.get("configuration", {})
        if (metadata.get("status") != "composited" or metadata.get("level_m") != level
                or metadata.get("frame") != expected_frame[level]
                or config.get("level_m") != level
                or config.get("overlay_sha256") != overlay_hash
                or config.get("renderer_sha256") != render_hash
                or config.get("render_cache_sha256") != cache_hash
                or config.get("sequence_sha256") != sha256(run / "sequence.json")
                or config.get("timeline_sha256") != sha256(run / "timeline.csv")):
            raise ValueError(f"atlas metadata is stale or mismatched at {level} m")
        validate_resume(image, metadata, config, resume_requested=True)
        if _read_png(image) != [1920, 1080]:
            raise ValueError(f"atlas frame dimensions are invalid at {level} m")
        if not validate_composite_labels(rows_by_level[level], metadata.get("labels", {})):
            raise ValueError(f"atlas labels disagree with timeline at {level} m")
        physical_state = run / "physical_states" / f"level_{level:+04d}m" / "state.json"
        if not physical_state.is_file():
            raise ValueError(f"verified physical state is missing at {level} m")
        state = _read_json(physical_state)
        physical_png = physical_state.parent / "render.png"
        physical_config = state.get("configuration", {})
        if (state.get("status") != "rendered" or state.get("level_m") != level
                or state.get("frame") != expected_frame[level]
                or state.get("configuration_sha256") != configuration_digest(physical_config)
                or config.get("physical_png_sha256") != state.get("image_sha256")
                or config.get("physical_config_sha256") != state.get("configuration_sha256")):
            raise ValueError(f"atlas is detached from its verified physical render at {level} m")
        validate_resume(physical_png, state, physical_config, resume_requested=True)
    if len(mapping) != EXPECTED_FRAMES or len(spans) != len(unique_levels):
        raise ValueError("timeline-to-atlas map is incomplete")


def encode(run_dir, composition_dir=ATLAS_NAME):
    started = perf_counter()
    run = Path(run_dir).resolve()
    if (run / "manifest.json").exists():
        raise ValueError("sealed animation directory cannot be encoded or changed")
    if not FFMPEG.is_file():
        raise FileNotFoundError(f"local ffmpeg executable is unavailable: {FFMPEG}")
    video_path = run / "PaleoEarth-003D.mp4"
    if video_path.exists():
        raise FileExistsError(f"refusing to overwrite encoded video: {video_path}")
    with (run / "timeline.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    mapping = build_frame_map(rows, composition_dir)
    _validate_atlas(run, mapping, composition_dir)
    temporary = run / f".PaleoEarth-003D.{os.getpid()}.partial.mp4"
    if temporary.exists():
        raise FileExistsError(f"refusing to overwrite partial MP4: {temporary}")
    command = [str(FFMPEG), "-hide_banner", "-loglevel", "error", "-nostats",
               "-f", "image2pipe", "-framerate", str(FPS), "-vcodec", "png",
               "-i", "pipe:0", "-an", "-frames:v", str(EXPECTED_FRAMES),
               "-c:v", "libx264", "-preset", "slow", "-crf", "18",
               "-pix_fmt", "yuv420p", "-movflags", "+faststart",
               "-f", "mp4", str(temporary)]
    process = subprocess.Popen(command, stdin=subprocess.PIPE,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for entry in mapping:
            process.stdin.write((run / entry["source"]).read_bytes())
        process.stdin.close()
        result = process.wait()
    except BaseException:
        process.kill()
        process.wait()
        raise
    if result != 0:
        raise RuntimeError(f"ffmpeg encoding failed with exit status {result}; temporary preserved")
    if not temporary.is_file() or temporary.stat().st_size == 0:
        raise RuntimeError("ffmpeg did not produce a non-empty temporary MP4")
    temporary.replace(video_path)
    report = {
        "schema": "paleoearth.003d-encode/v1",
        "status": "encoded",
        "video": video_path.name,
        "video_sha256": sha256(video_path),
        "frame_count": len(mapping),
        "frame_rate": FPS,
        "duration_seconds": len(mapping) / FPS,
        "codec": "h264",
        "pixel_format": "yuv420p",
        "audio": False,
        "composition_directory": composition_dir,
        "encoding_command": command[:-1] + ["<atomic-temporary-output>"],
        "timing_seconds": perf_counter() - started,
    }
    report_path = run / "encoding_report.json"
    temp_report = run / f".encoding_report.{os.getpid()}.partial"
    temp_report.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temp_report.replace(report_path)
    print(f"encoded {len(mapping)} frames at {FPS} fps; {report['timing_seconds']:.2f}s")
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--composition-dir", default=ATLAS_NAME)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    encode(args.run_dir, args.composition_dir)


if __name__ == "__main__":
    main()
