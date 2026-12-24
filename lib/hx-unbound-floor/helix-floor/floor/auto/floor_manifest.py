"""The Floor's manifest (HXMF): what the last finished send put on the Floor, kept on the Floor itself, so HX Edit Unbound's
Art packs tab can say what is on *this* Floor instead of what this PC last sent (docs/PICTURE_STORE.md "Manifest").

8 sectors at SECTOR (0x45fff0), just below the scene table (0x45fffe). Nothing else reads or writes there: the icon store's
firmware read ends by 0x442800 (10 header + at most 10230 picture sectors), the scene table is 0x45fffe..0x45ffff and the
backgrounds start at 0x460000. Layout, little-endian:

    0  "HXMF"
    4  u16 format (1)
    6  u16 n, the JSON's length (at most MAX_JSON)
    8  n bytes of UTF-8 JSON
    8 + n  u32 CRC-32 (zlib) of bytes 0 .. 8 + n
    then zeros to the end of the 8 sectors

floor_look.py send clears it with the store's headers and writes it last, after the read-back check, so a manifest means
a finished send. `pictures_sha` ties it to the picture store's header: a manifest whose hash is not the header's (the store
was rewritten by another tool) is "stale" and not believed. The other tools that rewrite the pictures (floor_emmc_art.py
write / bg-test / bg-off / erase, pedal_picture.py) clear it. `look` leaves it alone: a look is not a pack.

Pure Python apart from read() / write() / invalidate(), which take a floor_poke.Poke and floor_emmc.
"""
import datetime
import hashlib
import json
import os
import struct
import zlib

SECTOR = 0x45FFF0
SECTORS = 8
SIZE = SECTORS * 512
MAGIC = b"HXMF"
FORMAT = 1
MAX_JSON = SIZE - 12
STATES = ("ok", "none", "bad", "foreign", "stale", "unread")
SLOTS_AT = 1792                 # the picture store header's capture slot table (u16[128]): a look changes it


def pictures_sha(header):
    """The hash a manifest and floor_look's record keep of the picture store header's first 1792 bytes: the pictures, the
    maps and the NAM block's preset id; not the capture slot table (1792..2047) nor the background section, which a look
    changes."""
    return hashlib.sha256(bytes(header[:SLOTS_AT])).hexdigest()


def matches(header, sha):
    """Whether sha is this header's pictures_sha: today's, or the one sends made before the capture set (the first 2048
    bytes, slot table included; those stores never change their slots by a look, so it still holds for them)."""
    return bool(sha) and header is not None and sha in (pictures_sha(header), hashlib.sha256(bytes(header[:2048])).hexdigest())


def file_sha(path):
    """A capture picture's short hash: the first 12 hex digits of the SHA-256 of the file as sent (HX Edit Unbound's
    floor_send._sha computes the same), None when it cannot be read."""
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()[:12]
    except (OSError, TypeError, ValueError):
        return None


def ids_sha(ids):
    return hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest()[:12]


def gear_from_models_dir(models_dir):
    """The gear pack a models folder made by HX Edit Unbound (floor_send: "models-<variant>") holds: {base, overlay}, or None
    when the folder says nothing (a CLI send from some other folder)."""
    name = os.path.basename(os.path.normpath(str(models_dir or "")))
    if not name.startswith("models-"):
        return None
    variant = name[len("models-"):]
    return {"base": "3d", "overlay": None if variant == "3d" else
            {"id": "real-gear", "variant": variant, "version": None, "count": None}}


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def build(record, packs=None, written=None, backfill=None):
    """The manifest's JSON object for a store floor_look's record describes. packs: the editor's facts (store_input "packs":
    gear, names, by), or the packs a record kept from its send (with captures). Captures not given are hashed from the
    record's capture pictures; the scenes are always the record's (what was sent)."""
    packs = packs or {}
    gear = packs.get("gear") if "gear" in packs else gear_from_models_dir(record.get("models_dir"))
    if isinstance(record.get("captures"), dict):         # floor_look.py's record since the capture set: what is on the Floor
        captures = captures_of(record["captures"])
    elif isinstance(packs.get("captures"), dict) and "count" in packs["captures"]:
        captures = packs["captures"]
    else:
        slots = {str(k): file_sha(v) for k, v in sorted((record.get("nam") or {}).items(), key=lambda kv: int(kv[0]))}
        captures = {"count": len(slots), "slots": slots}
    scenes = list(record.get("scenes") or [])
    return {"v": FORMAT, "written": written or now(), "by": packs.get("by") or "floor_look",
            "pictures_sha": record["pictures_sha"],
            "store": {"pictures": record.get("pictures"), "size": record.get("size"), "backgrounds": len(scenes),
                      "icons": record.get("icons"), "cutout": record.get("cutout"), "look_a": record.get("look_a")},
            "packs": {"gear": gear, "captures": captures,
                      "scenes": {"count": len(scenes), "ids": scenes, "ids_sha": ids_sha(scenes)}},
            "names": packs.get("names") if packs.get("names") in ("real", "helix") else None,
            "backfill": backfill}


def captures_of(cap):
    """The manifest's packs.captures from a record's captures (floor_look.py): the slots in use with their picture's short
    hash (as the editor's floor_send._sha), and the capture set on the Floor, {id, version, count, ids_sha}, or null."""
    slots = {str(k): v["picture"] for k, v in sorted(cap.get("slots", {}).items(), key=lambda kv: int(kv[0]))}
    st = cap.get("set")
    return {"count": len(slots), "slots": slots,
            "set": None if not st else {"id": st.get("id"), "version": st.get("version"), "count": len(st.get("ids", [])),
                                        "ids_sha": ids_sha(st.get("ids", []))}}


def _dump(obj):
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def fit(obj):
    """The JSON bytes, shrunk to MAX_JSON when they would not fit: first the scene names go (their count and hash stay), then
    the per-slot capture hashes (their count stays; the editor then says it cannot tell which slots changed)."""
    raw = _dump(obj)
    if len(raw) <= MAX_JSON:
        return raw
    obj = json.loads(raw)
    obj["packs"]["scenes"].pop("ids", None)
    raw = _dump(obj)
    if len(raw) <= MAX_JSON:
        return raw
    caps = obj["packs"]["captures"]
    caps["sha"] = hashlib.sha256(_dump(caps.pop("slots", None))).hexdigest()[:12]
    raw = _dump(obj)
    if len(raw) > MAX_JSON:
        raise ValueError(f"the manifest is {len(raw)} bytes even without scene names and slot hashes")
    return raw


def pack(obj):
    """The 8 sectors (SIZE bytes) holding obj."""
    raw = fit(obj)
    head = MAGIC + struct.pack("<HH", FORMAT, len(raw)) + raw
    blob = head + struct.pack("<I", zlib.crc32(head) & 0xFFFFFFFF)
    return blob + bytes(SIZE - len(blob))


def parse(blob):
    """(state, manifest or None, why) for the bytes read at SECTOR (all 8 sectors, as the eMMC way and the firmware's
    identify query "mf" give them, or only up to the CRC). state: "ok"; "none" (blank: no manifest); "bad" (HXMF, but cut,
    a CRC that does not match, or not a JSON object); "foreign" (something else is there)."""
    blob = bytes(blob or b"")
    if blob[:4] != MAGIC:
        if not blob.strip(b"\0") or not blob.strip(b"\xff"):
            return "none", None, "no manifest"
        return "foreign", None, "the manifest's sectors hold something else"
    if len(blob) < 12:
        return "bad", None, "cut short"
    fmt, n = struct.unpack_from("<HH", blob, 4)
    if n > MAX_JSON or len(blob) < 12 + n:
        return "bad", None, f"length {n} does not fit"
    want, = struct.unpack_from("<I", blob, 8 + n)
    if zlib.crc32(blob[:8 + n]) & 0xFFFFFFFF != want:
        return "bad", None, "CRC does not match"
    try:
        obj = json.loads(blob[8:8 + n].decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return "bad", None, "not JSON"
    if not isinstance(obj, dict) or not isinstance(obj.get("pictures_sha"), str):
        return "bad", None, "not a manifest object"
    if fmt != FORMAT:
        obj.setdefault("v", fmt)
    return "ok", obj, ""


def check(state, manifest, header):
    """parse()'s state against the picture store header read from the same Floor: an ok manifest whose pictures_sha is not
    the header's becomes "stale" (another tool rewrote the store, or there is no store)."""
    if state == "ok" and (header is None or bytes(header[:4]) != b"HXPC" or not matches(header, manifest["pictures_sha"])):
        return "stale"
    return state


def from_store(header, icon_header, record=None):
    """A manifest for a store sent before manifests existed (floor_look.py status --backfill): from this PC's record when
    its pictures_sha is the header's (backfill "record"), else from the header alone (backfill "store": what can be counted,
    not what the pictures are)."""
    sha = pictures_sha(header)
    if record and matches(header, record.get("pictures_sha")):
        # (the record's own hash, today's or the older 2048-byte one: status compares the manifest's with the record's as
        # text when it comes by the identify query, which has no header to hash)
        return build(record, record.get("packs") or {}, backfill="record")
    pictures, size = struct.unpack_from("<HH", header, 6)[0], struct.unpack_from("<H", header, 16)[0]
    bg = header[2048:2052] == b"HXBG"
    backgrounds = struct.unpack_from("<H", header, 2052)[0] if bg else 0
    nam = struct.unpack_from("<H", header, 1784)[0]
    slots = [k + 1 for k in range(128) if nam and struct.unpack_from("<H", header, 1792 + 2 * k)[0] != 0xFFFF]
    return {"v": FORMAT, "written": now(), "by": "floor_look --backfill", "pictures_sha": sha,
            "store": {"pictures": pictures, "size": size, "backgrounds": backgrounds,
                      "icons": bytes(icon_header[:4]) == b"HXPI", "cutout": None, "look_a": None},
            "packs": {"gear": None, "captures": {"count": len(slots)}, "scenes": {"count": backgrounds}},
            "names": None, "backfill": "store"}


# ---- on the Floor ------------------------------------------------------------------------------------------------------

def read(p, floor_emmc):
    return floor_emmc.read(p, SECTOR, SECTORS)


def write(p, floor_emmc, obj):
    """Write obj's 8 sectors and read them back: the parsed manifest, or SystemExit when the read-back differs."""
    blob = pack(obj)
    floor_emmc.write(p, SECTOR, blob)
    got = floor_emmc.read(p, SECTOR, SECTORS)
    state, manifest, why = parse(got)
    if got != blob or state != "ok":
        raise SystemExit(f"the manifest read back differs ({why or 'bytes'})")
    return manifest


def invalidate(p, floor_emmc):
    """Clear the manifest (all 8 sectors: a cleared magic over the old JSON would read as something else and stop the next
    send's probe): for the tools that rewrite the pictures some other way."""
    floor_emmc.write(p, SECTOR, bytes(SIZE))
