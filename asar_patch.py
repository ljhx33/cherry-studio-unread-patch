"""Small standard-library ASAR reader/repacker for safe copy-on-write patches.

Only regular packed files named in ``replacements`` are changed. Directory
metadata and unpacked entries are retained; packed offsets and integrity
metadata are rebuilt for the new archive.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import struct
import tempfile
from pathlib import Path
from typing import Dict, Tuple


def _read_header(path: os.PathLike[str] | str) -> Tuple[dict, int, bytes]:
    with open(path, "rb") as f:
        prefix = f.read(16)
        if len(prefix) != 16:
            raise ValueError("Truncated ASAR header")
        size_prefix, pickle_size, payload_size, json_size = struct.unpack("<IIII", prefix)
        if (size_prefix != 4 or pickle_size != 4 + payload_size
                or payload_size < 4 + json_size or json_size > 64 * 1024 * 1024):
            raise ValueError("Invalid ASAR header lengths")
        raw_json = f.read(json_size)
        if len(raw_json) != json_size:
            raise ValueError("Truncated ASAR header payload")
        header = json.loads(raw_json.decode("utf-8"))
        return header, 8 + pickle_size, raw_json


def _walk(header: dict, prefix: str = ""):
    for name, entry in header.get("files", {}).items():
        path = f"{prefix}/{name}" if prefix else name
        if "files" in entry:
            yield from _walk(entry, path)
        else:
            yield path, entry


def archive_paths(source: os.PathLike[str] | str):
    """Yield the paths of the regular packed files in an ASAR archive."""
    header, _, _ = _read_header(source)
    for name, entry in _walk(header):
        if "offset" in entry and not entry.get("unpacked"):
            yield name


def read_archive_assets(source: os.PathLike[str] | str, paths=None) -> Dict[str, bytes]:
    """Read selected packed assets (or all packed assets) by archive path."""
    header, data_start, _ = _read_header(source)
    selected = None if paths is None else set(paths)
    result = {}
    with open(source, "rb") as f:
        for name, entry in _walk(header):
            if entry.get("unpacked") or (selected is not None and name not in selected):
                continue
            size = int(entry["size"])
            offset = data_start + int(entry["offset"])
            f.seek(offset)
            payload = f.read(size)
            if len(payload) != size:
                raise ValueError(f"Truncated ASAR entry: {name}")
            result[name] = payload
    if selected is not None:
        missing = selected - result.keys()
        if missing:
            raise KeyError(f"Missing or unpacked ASAR entries: {sorted(missing)}")
    return result


def _integrity(data: bytes, algorithm: str) -> dict:
    block_size = 4 * 1024 * 1024
    chunks = [data[i:i + block_size] for i in range(0, len(data), block_size)]
    return {"algorithm": algorithm,
            "hash": hashlib.new(algorithm, data).hexdigest(),
            "blockSize": block_size,
            "blocks": [hashlib.new(algorithm, chunk).hexdigest() for chunk in chunks]}


def replace_archive(source: os.PathLike[str] | str,
                    destination: os.PathLike[str] | str,
                    replacements: Dict[str, bytes]) -> None:
    """Write a new ASAR with selected packed files replaced; never edit source."""
    src, dst = Path(source).resolve(), Path(destination).resolve()
    if src == dst:
        raise ValueError("Source and destination must be distinct")
    if not replacements:
        raise ValueError("At least one replacement is required")
    if any(not isinstance(v, bytes) for v in replacements.values()):
        raise TypeError("Replacement values must be bytes")
    header, data_start, _ = _read_header(src)
    new_header = copy.deepcopy(header)
    entries = dict(_walk(new_header))
    for name in replacements:
        if name not in entries:
            raise KeyError(f"ASAR entry not found: {name}")
        if entries[name].get("unpacked"):
            raise ValueError(f"Cannot replace unpacked ASAR entry: {name}")

    tmp_name = None
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        payloads = []
        offset = 0
        with open(src, "rb") as inp:
            for name, entry in _walk(new_header):
                if entry.get("unpacked"):
                    continue
                if name in replacements:
                    payload = replacements[name]
                else:
                    inp.seek(data_start + int(entry["offset"]))
                    payload = inp.read(int(entry["size"]))
                    if len(payload) != int(entry["size"]):
                        raise ValueError(f"Truncated ASAR entry: {name}")
                entry["size"] = len(payload)
                entry["offset"] = str(offset)
                if name in replacements and "integrity" in entry:
                    algorithm = entry["integrity"].get("algorithm", "SHA256")
                    entry["integrity"] = _integrity(payload, algorithm)
                payloads.append(payload)
                offset += len(payload)
        raw = json.dumps(new_header, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        padding = (-len(raw)) % 4
        pickle_size = 4 + len(raw) + padding
        with tempfile.NamedTemporaryFile(dir=dst.parent, prefix=dst.name + ".", delete=False) as out:
            tmp_name = out.name
            out.write(struct.pack("<IIII", 4, 4 + pickle_size, pickle_size, len(raw)))
            out.write(raw)
            out.write(b"\0" * padding)
            for payload in payloads:
                out.write(payload)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp_name, dst)
    except Exception:
        if tmp_name and os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
