"""Decode the locally preserved, bounded CEDA DODS responses to NetCDF."""
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
import re
import struct

import numpy as np
from netCDF4 import Dataset


SHAPE = (720, 960)
VARIABLES = {
    "elevation": {
        "dods": "GEBCO_2026_elevation.dods",
        "metadata": "GEBCO_2026_elevation.nc.html",
        "output": "gulf_of_lion_elevation.nc",
        "xdr_type": "Int16",
        "source_variable": "elevation",
    },
    "tid": {
        "dods": "GEBCO_2026_tid.dods",
        "metadata": "GEBCO_2026_tid.nc.html",
        "output": "gulf_of_lion_tid.nc",
        "xdr_type": "Byte",
        "source_variable": "tid",
    },
}
EXPECTED_ENDPOINTS = {
    "lat": (41.50208333333333, 44.49791666666667),
    "lon": (2.002083333333333, 5.997916666666667),
}
WEST_SOUTH_EDGES = {"lat": 41.5, "lon": 2.0}
STEP = 1 / 240
TOL = 3e-6
DOI = "10.5285/4f68d5c7-45eb-f999-e063-7086abc036fa"


class _MetadataParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.active = None
        self.text = {}

    def handle_starttag(self, tag, attrs):
        if tag == "textarea":
            self.active = dict(attrs).get("name")
            if self.active:
                self.text[self.active] = []

    def handle_endtag(self, tag):
        if tag == "textarea":
            self.active = None

    def handle_data(self, data):
        if self.active:
            self.text[self.active].append(data)


def _metadata(path):
    raw = path.read_bytes()
    parser = _MetadataParser()
    parser.feed(raw.decode("utf-8"))
    text = {key: "".join(value).strip() for key, value in parser.text.items()}
    if not text.get("global_attr"):
        raise ValueError(f"Missing CEDA global metadata: {path.name}")
    return text, sha256(raw).hexdigest()


def _parse_dds(path, variable, expected_type):
    raw = path.read_bytes()
    try:
        dds, payload = raw.split(b"\nData:\n", 1)
    except ValueError as exc:
        raise ValueError(f"DODS response has no data delimiter: {path.name}") from exc
    declaration = re.compile(
        rb"Grid\s*\{\s*ARRAY:\s*" + expected_type.encode("ascii") +
        rb"\s+" + variable.encode("ascii") +
        rb"\s*\[lat\s*=\s*(\d+)\]\s*\[lon\s*=\s*(\d+)\]\s*;\s*"
        rb"MAPS:\s*Float64\s+lat\s*\[lat\s*=\s*(\d+)\]\s*;\s*"
        rb"Float64\s+lon\s*\[lon\s*=\s*(\d+)\]\s*;\s*\}\s*" +
        variable.encode("ascii") + rb"\s*;",
        re.DOTALL,
    )
    match = declaration.search(dds)
    if not match:
        raise ValueError(f"Unexpected DODS grid declaration: {path.name}")
    dims = tuple(int(value) for value in match.groups())
    if dims != (SHAPE[0], SHAPE[1], SHAPE[0], SHAPE[1]):
        raise ValueError(f"DODS crop shape differs from {SHAPE}: {dims}")
    return payload, sha256(raw).hexdigest()


def _xdr_count(payload, offset, expected, label):
    if offset + 8 > len(payload):
        raise ValueError(f"Truncated XDR count for {label}")
    first, second = struct.unpack_from(">II", payload, offset)
    if first != expected or second != expected:
        raise ValueError(f"Unexpected XDR count for {label}: {first}, {second}")
    return offset + 8


def _decode_grid(payload, variable, xdr_type):
    count = SHAPE[0] * SHAPE[1]
    offset = _xdr_count(payload, 0, count, variable)
    if xdr_type == "Int16":
        byte_count = count * 4  # DAP2 XDR represents each Int16 as a 32-bit word.
        if offset + byte_count > len(payload):
            raise ValueError("Truncated Int16 grid")
        decoded = np.frombuffer(payload, dtype=">i4", count=count, offset=offset)
        if np.any((decoded < -32768) | (decoded > 32767)):
            raise ValueError("XDR Int16 value is out of range")
        values = decoded.astype(np.int16).reshape(SHAPE)
    elif xdr_type == "Byte":
        byte_count = (count + 3) & ~3  # XDR pads byte arrays to a 4-byte boundary.
        if offset + byte_count > len(payload):
            raise ValueError("Truncated Byte grid")
        values = np.frombuffer(payload, dtype=np.int8, count=count, offset=offset).copy().reshape(SHAPE)
        if byte_count > count and any(payload[offset + count:offset + byte_count]):
            raise ValueError("Unexpected non-zero XDR padding")
    else:
        raise ValueError(f"Unsupported XDR type: {xdr_type}")
    offset += byte_count

    coordinates = {}
    for name, length in (("lat", SHAPE[0]), ("lon", SHAPE[1])):
        offset = _xdr_count(payload, offset, length, name)
        size = length * 8
        if offset + size > len(payload):
            raise ValueError(f"Truncated {name} coordinate map")
        coordinates[name] = np.frombuffer(payload, dtype=">f8", count=length,
                                            offset=offset).astype(np.float64)
        offset += size
    if offset != len(payload):
        raise ValueError(f"Unexpected trailing DODS bytes: {len(payload) - offset}")
    return values, coordinates


def _metadata_fields(text):
    fields = {}
    current = None
    for line in text.splitlines():
        if ":" in line:
            current, value = line.split(":", 1)
            fields[current.strip()] = value.strip()
        elif current and line.strip():
            fields[current] += "\n" + line.strip()
    return fields


def _numeric_global(name, value):
    if name == "node_offset":
        # 003A's shared reader requires the numerically exact cell-centre flag 1.
        # Preserve the CEDA form verbatim alongside this normalized scalar.
        return int(float(value))
    numeric = {
        "geospatial_lat_min", "geospatial_lat_max",
        "geospatial_lon_min", "geospatial_lon_max", "geospatial_lat_resolution",
        "geospatial_lon_resolution", "geospatial_vertical_min",
        "geospatial_vertical_max", "geospatial_vertical_resolution",
    }
    if name in numeric:
        return float(value)
    return value


def _set_attributes(target, fields, *, tid=False):
    for key, value in fields.items():
        if not key or key == "_FillValue":
            continue
        if tid and key in ("valid_range", "flag_values"):
            numbers = [int(item.strip()) for item in value.split(",")]
            target.setncattr(key, np.asarray(numbers, dtype=np.int8))
        else:
            target.setncattr(key, value)


def _write_subset(path, variable, values, coords, metadata, source_dods_hash, metadata_hash):
    if path.exists():
        raise FileExistsError(f"Refusing to overwrite converted NetCDF: {path}")
    global_fields = _metadata_fields(metadata["global_attr"])
    variable_fields = _metadata_fields(metadata[f"{variable}_attr"])
    with Dataset(path, "w", format="NETCDF4") as ds:
        ds.createDimension("lat", SHAPE[0])
        ds.createDimension("lon", SHAPE[1])
        for key, value in global_fields.items():
            if key:
                ds.setncattr(key, _numeric_global(key, value))
        ds.setncattr("source_dods_sha256", source_dods_hash)
        ds.setncattr("source_metadata_html_sha256", metadata_hash)
        ds.setncattr("local_conversion", "Native DODS XDR values copied to NetCDF4; no resampling")
        ds.setncattr("source_metadata_form_text", metadata["global_attr"])

        lon_meta = _metadata_fields(metadata.get("lon_attr", ""))
        lat_meta = _metadata_fields(metadata.get("lat_attr", ""))
        for name, data, attrs in (("lat", coords["lat"], lat_meta),
                                  ("lon", coords["lon"], lon_meta)):
            axis = ds.createVariable(name, "f8", (name,))
            axis[:] = data
            _set_attributes(axis, attrs)

        crs_attrs = _metadata_fields(metadata.get("crs_attr", ""))
        crs = ds.createVariable("crs", "i1")
        crs.assignValue(0)
        _set_attributes(crs, crs_attrs)

        if variable == "elevation":
            data_var = ds.createVariable(variable, "i2", ("lat", "lon"), fill_value=False)
        else:
            fill = int(variable_fields.get("_FillValue", "127"))
            if fill != 127:
                raise ValueError(f"Unexpected official TID fill value: {fill}")
            data_var = ds.createVariable(variable, "i1", ("lat", "lon"), fill_value=np.int8(fill))
        data_var[:] = values
        _set_attributes(data_var, variable_fields, tid=(variable == "tid"))

        for name in ("lat", "lon"):
            expected = np.arange(SHAPE[0] if name == "lat" else SHAPE[1], dtype=np.float64)
            low, high = EXPECTED_ENDPOINTS[name]
            edge = WEST_SOUTH_EDGES[name]
            if not np.all(np.diff(coords[name]) > 0) or not np.allclose(
                    coords[name], edge + (expected + .5) * STEP, atol=TOL, rtol=0):
                raise ValueError(f"{name} coordinates do not match exact 15-arc-second cell centres")
            if abs(float(coords[name][0]) - low) > TOL or abs(float(coords[name][-1]) - high) > TOL:
                raise ValueError(f"{name} endpoint differs from the requested crop")


def package_crop(source_dir, netcdf_dir):
    """Convert only the two exact local DODS responses into local NetCDF files."""
    source_dir, netcdf_dir = Path(source_dir), Path(netcdf_dir)
    netcdf_dir.mkdir(parents=True, exist_ok=True)
    decoded = {}
    provenance = {}
    for variable, spec in VARIABLES.items():
        dods_path = source_dir / spec["dods"]
        metadata_path = source_dir / spec["metadata"]
        metadata, metadata_hash = _metadata(metadata_path)
        payload, dods_hash = _parse_dds(dods_path, variable, spec["xdr_type"])
        values, coords = _decode_grid(payload, variable, spec["xdr_type"])
        decoded[variable] = values
        provenance[variable] = (metadata, dods_hash, metadata_hash)
        if variable == "elevation":
            elevation_coords = coords
        else:
            for name in ("lat", "lon"):
                if not np.array_equal(elevation_coords[name], coords[name]):
                    raise ValueError(f"Elevation and TID {name} maps differ")
    for name in ("lat", "lon"):
        low, high = EXPECTED_ENDPOINTS[name]
        values = elevation_coords[name]
        edge = WEST_SOUTH_EDGES[name]
        expected = edge + (np.arange(len(values), dtype=np.float64) + .5) * STEP
        if not np.allclose(values, expected, atol=TOL, rtol=0):
            raise ValueError(f"Source {name} map fails exact centre registration")
        if abs(float(values[0]) - low) > TOL or abs(float(values[-1]) - high) > TOL:
            raise ValueError(f"Source {name} map endpoints do not match the requested crop")
    for variable, spec in VARIABLES.items():
        metadata, dods_hash, metadata_hash = provenance[variable]
        _write_subset(netcdf_dir / spec["output"], variable, decoded[variable],
                      elevation_coords, metadata, dods_hash, metadata_hash)
    return {
        variable: {
            "dods_sha256": provenance[variable][1],
            "metadata_html_sha256": provenance[variable][2],
            "netcdf_sha256": sha256((netcdf_dir / VARIABLES[variable]["output"]).read_bytes()).hexdigest(),
            "native_dtype": str(decoded[variable].dtype),
            "shape": list(decoded[variable].shape),
        }
        for variable in VARIABLES
    }
