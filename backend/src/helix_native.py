"""Read and write HX Edit Helix setlist/bundle container formats."""

from __future__ import annotations

import base64
import json
import zlib
from pathlib import Path
from typing import Any

SCHEMAS = {".hlx": "L6Preset", ".hls": "L6Setlist", ".hlb": "L6PresetBundle"}


class HelixFormatError(ValueError):
    pass


def decode_container(path: str | Path) -> dict[str, Any]:
    path = Path(path)
    if path.suffix.lower() not in SCHEMAS:
        raise HelixFormatError("Expected .hlx, .hls or .hlb")
    try:
        wrapper = json.loads(path.read_bytes().decode("utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise HelixFormatError("This is not a readable Helix container") from error
    if not isinstance(wrapper, dict) or "encoded_data" not in wrapper:
        raise HelixFormatError("The Helix container has no encoded_data field")
    if wrapper.get("encoding") not in (None, "Base64", "base64"):
        raise HelixFormatError("Unsupported Helix container encoding")
    compression = wrapper.get("compression") or {}
    if compression.get("type") not in (None, "zlib"):
        raise HelixFormatError("Unsupported Helix compression")
    try:
        encoded = str(wrapper["encoded_data"])
        zipped = base64.b64decode(encoded + "=" * ((4 - len(encoded) % 4) % 4), validate=True)
        payload = zlib.decompress(zipped) if compression.get("type") == "zlib" else zipped
        document = json.loads(payload.decode("utf-8"))
    except (ValueError, zlib.error, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise HelixFormatError("The Helix data could not be decoded") from error
    if not isinstance(document, dict):
        raise HelixFormatError("The decoded Helix document is not an object")
    return {"wrapper": wrapper, "payload": document}


def encode_container(path: str | Path, payload: dict[str, Any], wrapper: dict[str, Any] | None = None,
                    schema: str | None = None) -> bytes:
    path = Path(path)
    schema = schema or SCHEMAS.get(path.suffix.lower(), "L6Setlist")
    payload_bytes = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    zipped = zlib.compress(payload_bytes)
    old_meta = wrapper.get("meta") if isinstance(wrapper, dict) else None
    meta = dict(old_meta) if isinstance(old_meta, dict) else {}
    meta.setdefault("application", "HX Edit")
    meta.setdefault("name", path.stem)
    wrapper_out = {
        "compression": {"crc32": zlib.crc32(payload_bytes) & 0xFFFFFFFF,
                         "decompressed_size": len(payload_bytes), "type": "zlib"},
        "encoded_data": base64.b64encode(zipped).decode("ascii"),
        "encoding": "Base64",
        "meta": meta,
        "schema": schema,
        "version": int(wrapper.get("version", 2)) if isinstance(wrapper, dict) else 2,
    }
    data = json.dumps(wrapper_out, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    path.write_bytes(data)
    return data


def preset_names(document: dict[str, Any]) -> list[str]:
    if "presets" in document:
        return [str((preset or {}).get("meta", {}).get("name") or "")
                for preset in document.get("presets", [])]
    names = []
    for setlist in document.get("setlists", []):
        if not isinstance(setlist, dict):
            continue
        setlist_name = str(setlist.get("meta", {}).get("name") or "")
        for preset in setlist.get("presets", []):
            name = str((preset or {}).get("meta", {}).get("name") or "")
            names.append(f"{setlist_name}: {name}" if setlist_name else name)
    return names


def first_preset(document: dict[str, Any]) -> dict[str, Any] | None:
    if "presets" in document:
        for preset in document.get("presets", []):
            if isinstance(preset, dict) and preset:
                return preset
        return None
    for setlist in document.get("setlists", []):
        if not isinstance(setlist, dict):
            continue
        for preset in setlist.get("presets", []):
            if isinstance(preset, dict) and preset:
                return preset
    return None
