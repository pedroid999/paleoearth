"""Extract exact MP4 key frames and produce a publication review sheet."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from time import perf_counter

from PIL import Image, ImageDraw, ImageFont

try:
    from .decode_animation import FFMPEG
    from .encode_animation import sha256
    from .overlay import FONT_BOLD, FONT_REGULAR, PALETTE
    from .render_cache import _read_png
except ImportError:
    from decode_animation import FFMPEG
    from encode_animation import sha256
    from overlay import FONT_BOLD, FONT_REGULAR, PALETTE
    from render_cache import _read_png


CANVAS_WIDTH = 1920
BACKDROP = PALETTE["ink"]
PAPER = PALETTE["paper"]
STOPS = ((0, 1, "Inicio · 0 m"), (-38, 197, "Mallorca–Cabrera · −38 m"),
         (-39, 233, "Mallorca–Cabrera · −39 m"), (-77, 417, "Mallorca–Menorca · −77 m"),
         (-78, 453, "Mallorca–Menorca · −78 m"), (-120, 661, "Las tres · −120 m"))
BOUNDARIES = (
    ("Entrada en el descenso · frames 47–50", (47, 48, 49, 50)),
    ("Mallorca–Cabrera · separadas → −38 m · frames 195–198", (195, 196, 197, 198)),
    ("Mallorca–Cabrera · −38 → −39 m · frames 231–234", (231, 232, 233, 234)),
    ("Mallorca–Menorca · separadas → −77 m · frames 415–418", (415, 416, 417, 418)),
    ("Mallorca–Menorca · −77 → −78 m · frames 451–454", (451, 452, 453, 454)),
    ("Nivel final · frames 659–662", (659, 660, 661, 662)),
)


def _font(size, bold=False):
    return ImageFont.truetype(str(FONT_BOLD if bold else FONT_REGULAR), size=size)


def extract_review_frames(run_dir):
    run = Path(run_dir).resolve()
    video = run / "PaleoEarth-003D.mp4"
    output = run / "review_frames"
    if output.exists():
        raise FileExistsError(f"refusing to overwrite review frames: {output}")
    output.mkdir()
    windows = {label: tuple(frames) for label, frames in BOUNDARIES}
    selected = sorted({frame for _level, frame, _label in STOPS}
                      | {frame for _label, window in BOUNDARIES for frame in window})
    expression = "+".join(f"eq(n\\,{frame - 1})" for frame in selected)
    pattern = output / "selected_%03d.png"
    command = [str(FFMPEG), "-hide_banner", "-loglevel", "error", "-xerror",
               "-i", str(video), "-vf", f"select={expression}", "-fps_mode", "vfr",
               "-start_number", "1", str(pattern)]
    subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                   check=True, text=True)
    images = sorted(output.glob("selected_*.png"))
    if len(images) != len(selected):
        raise ValueError(f"extracted {len(images)} frames, expected {len(selected)}")
    frame_paths = {}
    for index, frame_number in enumerate(selected, start=1):
        source = output / f"selected_{index:03d}.png"
        target = output / f"frame_{frame_number:04d}.png"
        if _read_png(source) != [1920, 1080]:
            raise ValueError(f"MP4 extraction has invalid dimensions at frame {frame_number}")
        source.replace(target)
        frame_paths[frame_number] = target
    return frame_paths, windows


def create_contact_sheet(run_dir, frame_paths, windows):
    run = Path(run_dir).resolve()
    final = run / "contact_sheet.png"
    if final.exists():
        raise FileExistsError(f"refusing to overwrite contact sheet: {final}")
    margin, gap = 36, 20
    stop_width, stop_height = 600, 338
    boundary_width, boundary_height = 900, 165
    width = CANVAS_WIDTH
    height = (75 + 2 * (stop_height + 40) + 3 * (boundary_height + 58)
              + 4 * gap + margin)
    sheet = Image.new("RGB", (width, height), BACKDROP)
    draw = ImageDraw.Draw(sheet)
    draw.text((margin, 20), "PaleoEarth · 003D | fotogramas de control", font=_font(34, True), fill=PAPER)

    for index, (level, frame, label) in enumerate(STOPS):
        col, row = index % 3, index // 3
        x = margin + col * (stop_width + 20)
        y = 74 + row * (stop_height + 40)
        with Image.open(frame_paths[frame]) as source:
            image = source.convert("RGB").resize((stop_width, stop_height), Image.Resampling.LANCZOS)
        sheet.paste(image, (x, y))
        draw.rectangle((x, y, x + stop_width - 1, y + stop_height - 1), outline=PAPER, width=2)
        caption = f"{label} · fotograma {frame} · t={(frame - 1) / 24:.3f} s"
        draw.text((x, y + stop_height + 6), caption, font=_font(19, True), fill=PAPER)

    boundaries_top = 74 + 2 * (stop_height + 40) + 18
    strip_width, strip_height = 220, 124
    for index, (label, frames) in enumerate(BOUNDARIES):
        col, row = index % 2, index // 2
        x = margin + col * (boundary_width + 20)
        y = boundaries_top + row * (boundary_height + 58)
        draw.text((x, y), label, font=_font(19, True), fill=PALETTE["limestone"])
        for cell, frame in enumerate(frames):
            frame_x = x + cell * (strip_width + 6)
            frame_y = y + 29
            with Image.open(frame_paths[frame]) as source:
                image = source.convert("RGB").resize((strip_width, strip_height), Image.Resampling.LANCZOS)
            sheet.paste(image, (frame_x, frame_y))
            draw.rectangle((frame_x, frame_y, frame_x + strip_width - 1,
                            frame_y + strip_height - 1), outline=PAPER, width=1)
            draw.text((frame_x + 6, frame_y + strip_height - 23),
                      f"f. {frame} · {((frame - 1) / 24):.3f} s",
                      font=_font(15, True), fill=PAPER, stroke_width=2, stroke_fill=BACKDROP)

    with tempfile.NamedTemporaryFile(suffix=".png", dir=run, prefix=".contact-sheet.", delete=False) as stream:
        temporary = Path(stream.name)
    sheet.save(temporary, format="PNG", optimize=False)
    if _read_png(temporary) != list(sheet.size):
        raise IOError("contact sheet PNG readback dimensions failed")
    temporary.replace(final)
    return final, windows


def build_contact_sheet(run_dir):
    started = perf_counter()
    frame_paths, windows = extract_review_frames(run_dir)
    final, _ = create_contact_sheet(run_dir, frame_paths, windows)
    run = Path(run_dir).resolve()
    report = {
        "schema": "paleoearth.003d-contact-sheet/v1",
        "status": "verified",
        "contact_sheet": final.name,
        "contact_sheet_sha256": __import__("hashlib").sha256(final.read_bytes()).hexdigest(),
        "dimensions": list(_read_png(final)),
        "stop_frames": [{"level_m": level, "frame": frame, "label": label,
                         "path": str(frame_paths[frame].relative_to(run)),
                         "sha256": __import__("hashlib").sha256(frame_paths[frame].read_bytes()).hexdigest()}
                        for level, frame, label in STOPS],
        "boundary_frames": [{"label": label,
                             "frames": [{"frame": frame, "time_s": (frame - 1) / 24,
                                         "path": str(frame_paths[frame].relative_to(run)),
                                         "sha256": __import__("hashlib").sha256(frame_paths[frame].read_bytes()).hexdigest()}
                                        for frame in frames]}
                            for label, frames in windows.items()],
        "timing_seconds": perf_counter() - started,
    }
    report_path = run / "contact_sheet_report.json"
    temporary = run / ".contact_sheet_report.partial"
    temporary.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(report_path)
    print(f"created contact sheet from {len(frame_paths)} exact MP4 frames; {report['timing_seconds']:.2f}s")
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, required=True)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    build_contact_sheet(args.run_dir)


if __name__ == "__main__":
    main()
