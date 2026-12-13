"""Fail-closed validation for explicitly resumed level renders."""

import hashlib
import json
import math
import struct
import zlib
from pathlib import Path


def configuration_digest(configuration):
    encoded = json.dumps(configuration, sort_keys=True, separators=(",", ":"),
                         allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def validate_session(run_dir, expected_configuration, resume_requested):
    """Start a new open render session or validate an explicit continuation."""
    run = Path(run_dir)
    if (run / "manifest.json").exists():
        raise ValueError("closed render directory cannot be resumed")
    state_path = run / "render_state.json"
    expected_digest = configuration_digest(expected_configuration)
    if state_path.exists():
        if not resume_requested:
            raise ValueError("existing render session requires explicit resume")
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"),
                               parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            raise ValueError("render session state is invalid") from exc
        if state.get("status") != "in_progress":
            raise ValueError("closed render directory cannot be resumed")
        if state.get("configuration_sha256") != expected_digest:
            raise ValueError("render session configuration mismatch")
        return state
    if resume_requested:
        raise ValueError("explicit resume requested but no render session exists")
    for dirname in ("physical_states", "composites"):
        artifact_dir = run / dirname
        if artifact_dir.exists() and any(artifact_dir.iterdir()):
            raise ValueError("render artifacts exist without resumable session metadata")
    return {"schema": "paleoearth.003d-render-session/v1", "status": "in_progress",
            "configuration_sha256": expected_digest,
            "configuration": expected_configuration, "completed_levels": []}


def _read_png(path):
    data = Path(path).read_bytes()
    signature = b"\x89PNG\r\n\x1a\n"
    if not data.startswith(signature):
        raise ValueError("truncated or invalid PNG: signature")
    offset, chunks, seen_ihdr, seen_idat, seen_iend = len(signature), [], False, False, False
    width = height = bit_depth = color_type = None
    while offset < len(data):
        if offset + 12 > len(data):
            raise ValueError("truncated or invalid PNG: chunk header")
        length = struct.unpack_from(">I", data, offset)[0]
        end = offset + 12 + length
        if end > len(data):
            raise ValueError("truncated or invalid PNG: chunk payload")
        kind = data[offset + 4:offset + 8]
        payload = data[offset + 8:offset + 8 + length]
        stored_crc = struct.unpack_from(">I", data, offset + 8 + length)[0]
        if zlib.crc32(kind + payload) & 0xFFFFFFFF != stored_crc:
            raise ValueError("truncated or invalid PNG: CRC mismatch")
        if not seen_ihdr:
            if kind != b"IHDR" or length != 13:
                raise ValueError("truncated or invalid PNG: IHDR missing")
            width, height, bit_depth, color_type, compression, filtering, interlace = struct.unpack(">IIBBBBB", payload)
            if (width <= 0 or height <= 0 or compression != 0 or filtering != 0
                    or interlace != 0):
                raise ValueError("truncated or invalid PNG: unsupported header")
            seen_ihdr = True
        elif kind == b"IHDR":
            raise ValueError("truncated or invalid PNG: duplicate IHDR")
        if kind == b"IDAT":
            if seen_iend:
                raise ValueError("truncated or invalid PNG: IDAT after IEND")
            seen_idat = True
            chunks.append(payload)
        elif kind == b"IEND":
            if length != 0 or not seen_idat:
                raise ValueError("truncated or invalid PNG: invalid IEND")
            seen_iend = True
            offset = end
            break
        offset = end
    if not seen_iend or offset != len(data):
        raise ValueError("truncated or invalid PNG: missing IEND or trailing bytes")
    channels_by_type = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
    channels = channels_by_type.get(color_type)
    legal_depths = {0: {1, 2, 4, 8, 16}, 2: {8, 16}, 3: {1, 2, 4, 8},
                    4: {8, 16}, 6: {8, 16}}
    if channels is None or bit_depth not in legal_depths[color_type]:
        raise ValueError("truncated or invalid PNG: unsupported pixel format")
    expected_size = height * (1 + math.ceil(width * channels * bit_depth / 8))
    inflater = zlib.decompressobj()
    decoded = inflater.decompress(b"".join(chunks)) + inflater.flush()
    if not inflater.eof or len(decoded) != expected_size:
        raise ValueError("truncated or invalid PNG: incomplete image data")
    row_size = expected_size // height
    if any(decoded[row * row_size] > 4 for row in range(height)):
        raise ValueError("truncated or invalid PNG: invalid scanline filter")
    return [width, height]


def validate_resume(image_path, metadata, expected_configuration, resume_requested):
    """Accept only an explicit resume whose full PNG and config match."""
    if not resume_requested:
        raise ValueError("existing render requires explicit resume")
    path = Path(image_path)
    if not path.is_file():
        raise ValueError("cached render is missing")
    digest = configuration_digest(expected_configuration)
    if metadata.get("configuration_sha256") != digest:
        raise ValueError("render cache configuration mismatch")
    dimensions = _read_png(path)
    if metadata.get("dimensions") != dimensions:
        raise ValueError("render cache dimensions mismatch")
    image_digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if metadata.get("image_sha256") != image_digest:
        raise ValueError("render cache image checksum mismatch")
    return dimensions
