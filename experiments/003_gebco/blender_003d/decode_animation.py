"""Probe, decode, and frame-align the finished MP4 against its atlas sources."""

import argparse
import csv
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter

import numpy as np
from PIL import Image

try:
    from .encode_animation import build_frame_map, sha256
    from .timeline import EXPECTED_FRAMES
except ImportError:
    from encode_animation import build_frame_map, sha256
    from timeline import EXPECTED_FRAMES


FFMPEG = Path("/opt/homebrew/bin/ffmpeg")
FFPROBE = Path("/opt/homebrew/bin/ffprobe")
FPS = 24
RESOLUTION = (1920, 1080)
HEADER_CROP = (0, 0, 1920, 214)


def probe(video_path):
    command = [str(FFPROBE), "-v", "error", "-count_frames", "-select_streams", "v:0",
               "-show_entries", "stream=codec_name,width,height,pix_fmt,r_frame_rate,avg_frame_rate,nb_frames,nb_read_frames,duration:format=format_name,duration",
               "-of", "json", str(video_path)]
    result = subprocess.run(command, capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


def mp4_atom_order(path):
    atoms = []
    size = Path(path).stat().st_size
    with Path(path).open("rb") as stream:
        offset = 0
        while offset + 8 <= size:
            stream.seek(offset)
            header = stream.read(8)
            atom_size, atom_type = int.from_bytes(header[:4], "big"), header[4:8].decode("ascii", errors="replace")
            header_size = 8
            if atom_size == 1:
                extended = stream.read(8)
                if len(extended) != 8:
                    raise ValueError("truncated MP4 extended atom header")
                atom_size, header_size = int.from_bytes(extended, "big"), 16
            elif atom_size == 0:
                atom_size = size - offset
            if atom_size < header_size or offset + atom_size > size:
                raise ValueError("invalid or truncated MP4 atom")
            atoms.append({"type": atom_type, "offset": offset, "size": atom_size})
            offset += atom_size
        if offset != size:
            raise ValueError("trailing bytes after MP4 atoms")
    return atoms


def validate_probe_data(data, atoms):
    streams = data.get("streams", [])
    if len(streams) != 1:
        raise ValueError("MP4 must contain exactly one video stream and no audio")
    stream = streams[0]
    fmt = data.get("format", {})
    if (stream.get("codec_name") != "h264" or stream.get("pix_fmt") != "yuv420p"
            or [stream.get("width"), stream.get("height")] != list(RESOLUTION)
            or stream.get("r_frame_rate") != "24/1"
            or stream.get("avg_frame_rate") != "24/1"
            or int(stream.get("nb_frames", -1)) != EXPECTED_FRAMES
            or int(stream.get("nb_read_frames", -1)) != EXPECTED_FRAMES
            or abs(float(stream.get("duration", -1)) - 30.0) > 1e-6
            or abs(float(fmt.get("duration", -1)) - 30.0) > 1e-6
            or "mp4" not in fmt.get("format_name", "")):
        raise ValueError("MP4 stream metadata does not meet 24 fps Full HD H.264 contract")
    types = [atom["type"] for atom in atoms]
    if "moov" not in types or "mdat" not in types or types.index("moov") > types.index("mdat"):
        raise ValueError("MP4 is not faststart: moov must precede mdat")
    return {"codec": stream["codec_name"], "pixel_format": stream["pix_fmt"],
            "dimensions": [stream["width"], stream["height"]],
            "frame_rate": stream["avg_frame_rate"], "frame_count": int(stream["nb_frames"]),
            "duration_seconds": float(fmt["duration"]), "has_audio": False,
            "faststart": True, "atoms": types}


def decode_full(video_path):
    command = [str(FFMPEG), "-hide_banner", "-loglevel", "error", "-xerror",
               "-i", str(video_path), "-map", "0:v:0", "-f", "null", "-"]
    subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                   check=True, text=True)


def _read_exact(stream, size):
    chunks = []
    remaining = size
    while remaining:
        chunk = stream.read(remaining)
        if not chunk:
            break
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def compare_header_frames(video_path, mapping, run_dir):
    """Compare every decoded frame's level/status/area region with its exact source."""
    run = Path(run_dir)
    command = [str(FFMPEG), "-hide_banner", "-loglevel", "error", "-xerror",
               "-i", str(video_path), "-map", "0:v:0", "-vf", "crop=1920:214:0:0",
               "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    frame_bytes = HEADER_CROP[2] * HEADER_CROP[3] * 3
    source_cache = {}
    mean_errors = []
    for entry in mapping:
        level = entry["level_m"]
        if level not in source_cache:
            source_path = run / entry["source"]
            with Image.open(source_path) as image:
                source_cache[level] = np.asarray(image.crop(HEADER_CROP).convert("RGB"), dtype=np.uint8)
        raw = _read_exact(process.stdout, frame_bytes)
        if len(raw) != frame_bytes:
            process.kill()
            process.wait()
            raise ValueError(f"decoded video ended before timeline frame {entry['frame']}")
        actual = np.frombuffer(raw, dtype=np.uint8).reshape((214, 1920, 3))
        expected = source_cache[level]
        error = float(np.abs(actual.astype(np.int16) - expected.astype(np.int16)).mean())
        mean_errors.append(error)
    trailing = process.stdout.read(1)
    stderr = process.stderr.read().decode("utf-8", errors="replace")
    result = process.wait()
    if result != 0:
        raise RuntimeError(f"video frame extraction failed with status {result}: {stderr[:300]}")
    if trailing:
        raise ValueError("decoded video contains more than 720 frames")
    return {"frames_compared": len(mean_errors), "mean_header_mae": float(np.mean(mean_errors)),
            "max_header_mae": float(np.max(mean_errors)), "frame_mae_limit": 18.0,
            "frames_within_limit": int(np.count_nonzero(np.asarray(mean_errors) <= 18.0))}


def verify_video(run_dir, composition_dir="atlas_v3"):
    started = perf_counter()
    run = Path(run_dir).resolve()
    video_path = run / "PaleoEarth-003D.mp4"
    if not video_path.is_file():
        raise FileNotFoundError(video_path)
    with (run / "timeline.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    mapping = build_frame_map(rows, composition_dir)
    probed = probe(video_path)
    metadata = validate_probe_data(probed, mp4_atom_order(video_path))
    decode_full(video_path)
    comparison = compare_header_frames(video_path, mapping, run)
    if comparison["frames_compared"] != EXPECTED_FRAMES or comparison["frames_within_limit"] != EXPECTED_FRAMES:
        raise ValueError("one or more decoded frames differ beyond the source-header tolerance")
    report = {
        "schema": "paleoearth.003d-video-verification/v1",
        "status": "verified",
        "video_sha256": sha256(video_path),
        **metadata,
        "full_decode": "ffmpeg -xerror succeeded",
        "frame_source_alignment": comparison,
        "composition_directory": composition_dir,
        "timing_seconds": perf_counter() - started,
    }
    report_path = run / "decode_report.json"
    temporary = run / ".decode_report.partial"
    temporary.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(report_path)
    print(f"verified {metadata['frame_count']} frames, H.264 {metadata['frame_rate']}; "
          f"mean header MAE {comparison['mean_header_mae']:.3f}; {report['timing_seconds']:.2f}s")
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--composition-dir", default="atlas_v3")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    verify_video(args.run_dir, args.composition_dir)


if __name__ == "__main__":
    main()
