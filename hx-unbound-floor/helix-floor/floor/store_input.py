"""The editor's store file (`floor_emmc_art.py write --input store.json`, `icons --input store.json`).

HX Edit Unbound's "Floor look" page writes it (format 1, posted on issue #10): everything the picture and icon stores need,
so the tool imports no editor code and reads no editor memory file. Pure Python, no hardware: the tool calls `load()`.

    {
      "format": 1,
      "pictures": {"size": 256, "models_dir": "<folder with HX Edit's picture file names, or null: HX Edit's own res>"},
      "backgrounds": {"scenes_dir": "<folder of <name>.png, 800 x 480>",
                      "assign": {"scenes": [], "default": null, "category": {}, "preset": {}, "stored": {}}, "theme": null,
                      "cutout": false, "mode": 0},
      "nam": {"preset_ids": [380],
              "set": {"small_blackface_combo": "<png>", "tweed_bassman": "<png>", ...},
              "slots": {"21": {"ident": "small_blackface_combo"}, "1": {"picture": "<png>", "icon": "<png>"},
                        "2": {"picture": "<png>"}}},
      "icons": {"size": 36},
      "packs": {"by": "hx-edit-unbound 0.8.0", "names": "real",
                "gear": {"base": "3d", "overlay": {"id": "real-gear", "variant": "named", "version": "2026-12-02", "count": 270}},
                "captures": {"id": "nam-gear-art", "version": "gear-art-2026-11-22"}}
    }

Anything left out falls back to what the tool does without a file. `assign` / `theme` are inline, in the shape of
auto/assign_default.json. `nam.set` is the whole capture picture set ({ident: png}): floor_look.py send puts every one of them
on the Floor (picture and chain icon, from the same png), so a look can point any capture slot at any of them later.
`nam.slots` keys are capture slots "1".."128"; a slot is either {"ident": a key of the set} (it takes the set's png as
picture and icon), {"picture": png, "icon": png} (a picture of its own, sent as well), or null. A send gives a slot left
out (or null, or without `picture` / `icon`) the model's picture; a look changes only the slots listed: one left out
keeps what it shows on the Floor, and null (or no `picture` / `icon`) takes its picture off. `nam.preset_ids` is a list so the pedal block (768) can share the table later; the firmware takes one id
today, so the first is used. `packs` is what the editor knows of the art packs it sends (floor_look.py keeps it in the
Floor's manifest, auto/floor_manifest.py): `gear` ({base, overlay} or null), `names` ("real" / "helix"), `by`, and of `captures` only
the set's `id` and `version`; anything else in it (the editor's capture slots and scenes) is ignored, because the tool records
what it really sent. `format` changes only when a key changes meaning. Unknown keys are ignored.
"""
import json
import os

FORMAT = 1
# What the editor may rely on, beyond FORMAT (HX Edit Unbound's floor_send.TOOLS_CONTRACT and setup.ps1 read this line;
# the tools of #48 read nam.set and name no number, contract 1): 2, a look changes only the capture slots its file lists
# and null unlinks one.
CONTRACT = 2
MAX_PICTURE_SIZE = 256          # the picture store's limit (docs/PICTURE_STORE.md)
MAX_ICON_SIZE = 44              # the signal-flow frame's inside


class StoreInputError(ValueError):
    pass


def _path(value, what, check_files):
    if not isinstance(value, str) or not value:
        raise StoreInputError(f"{what}: a path is expected, got {value!r}")
    if check_files and not os.path.exists(value):
        raise StoreInputError(f"{what}: {value} does not exist")
    return value


def _size(value, what, limit):
    if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= limit:
        raise StoreInputError(f"{what}: a size from 1 to {limit} is expected, got {value!r}")
    return value


def _assign(value, what):
    if not isinstance(value, dict) or not isinstance(value.get("scenes"), list):
        raise StoreInputError(f"{what}: an assignment {{scenes: [...], default, category, preset}} is expected")
    out = {"scenes": [str(x) for x in value["scenes"]], "default": value.get("default"),
           "category": dict(value.get("category") or {}), "preset": dict(value.get("preset") or {}),
           "stored": {str(k): v for k, v in dict(value.get("stored") or {}).items()}}
    return out


def _packs(value):
    if not isinstance(value, dict):
        raise StoreInputError("packs: an object is expected")
    out = {}
    if "gear" in value:
        gear = value["gear"]
        if gear is not None:
            overlay = gear.get("overlay") if isinstance(gear, dict) else None
            if not isinstance(gear, dict) or not isinstance(gear.get("base"), str) or not (
                    overlay is None or isinstance(overlay, dict) and isinstance(overlay.get("id"), str)):
                raise StoreInputError("packs.gear: {base, overlay: {id, variant, version, count} or null} is expected")
            gear = {"base": gear["base"][:32], "overlay": None if overlay is None else {
                "id": overlay["id"][:32], "variant": _short(overlay.get("variant")), "version": _short(overlay.get("version")),
                "count": overlay.get("count") if isinstance(overlay.get("count"), int) and not isinstance(overlay.get("count"), bool) else None}}
        out["gear"] = gear
    if value.get("names") is not None:
        if value["names"] not in ("real", "helix"):
            raise StoreInputError("packs.names must be \"real\" or \"helix\"")
        out["names"] = value["names"]
    if value.get("by") is not None:
        out["by"] = _short(value["by"], 64)
    if isinstance(value.get("captures"), dict) and isinstance(value["captures"].get("id"), str):    # the set's name (nam.set)
        out["captures"] = {"id": _short(value["captures"].get("id")), "version": _short(value["captures"].get("version"))}
    return out


def _ident(value, what):
    if not isinstance(value, str) or not 1 <= len(value) <= 64 or not all(c.isalnum() or c in "_-." for c in value):
        raise StoreInputError(f"{what}: a picture name (1..64 letters, digits, _ - .) is expected, got {value!r}")
    return value


def _short(value, n=32):
    return value[:n] if isinstance(value, str) else None


def normalize(obj, check_files=True):
    """The file's content as the tool uses it: {size, models_dir, scenes_dir, assign, theme, nam_pid, nam: {slot: {picture,
    icon, ident}}, nam_set: {ident: png} or None, nam_given (the file has nam.slots), icon_size, cutout, mode, packs}; None where the file says nothing. A slot
    naming an ident of the set gets the set's png as its picture and icon (None when the file has no set: a look checks
    the ident against what is on the Floor)."""
    if not isinstance(obj, dict):
        raise StoreInputError("the file must hold one JSON object")
    if obj.get("format") != FORMAT:
        raise StoreInputError(f"format {obj.get('format')!r}: this tool reads format {FORMAT}")
    pic = obj.get("pictures") or {}
    bg = obj.get("backgrounds") or {}
    nam = obj.get("nam") or {}
    out = {"size": None, "models_dir": None, "scenes_dir": None, "assign": None, "theme": None, "nam_pid": None,
           "nam": {}, "nam_set": None, "nam_given": False, "icon_size": None, "cutout": False, "mode": 0, "packs": None}
    if pic.get("size") is not None:
        out["size"] = _size(pic["size"], "pictures.size", MAX_PICTURE_SIZE)
    if pic.get("models_dir") is not None:
        out["models_dir"] = _path(pic["models_dir"], "pictures.models_dir", check_files)
    if bg.get("scenes_dir") is not None:
        out["scenes_dir"] = _path(bg["scenes_dir"], "backgrounds.scenes_dir", check_files)
        if bg.get("assign") is None:
            raise StoreInputError("backgrounds.scenes_dir needs backgrounds.assign")
        out["assign"] = _assign(bg["assign"], "backgrounds.assign")
        if bg.get("theme") is not None:
            out["theme"] = _assign(bg["theme"], "backgrounds.theme")
        if bg.get("cutout") is not None:
            if not isinstance(bg["cutout"], bool):
                raise StoreInputError("backgrounds.cutout must be true or false")
            out["cutout"] = bg["cutout"]
        if bg.get("mode") is not None:              # which set the Floor shows: 0 = assign (set A), 1 = theme (set B)
            if bg["mode"] not in (0, 1) or isinstance(bg["mode"], bool):
                raise StoreInputError("backgrounds.mode must be 0 (assign) or 1 (theme)")
            if bg["mode"] == 1 and bg.get("theme") is None:
                raise StoreInputError("backgrounds.mode 1 needs backgrounds.theme")
            out["mode"] = bg["mode"]
    elif bg.get("assign") is not None or bg.get("theme") is not None:
        raise StoreInputError("backgrounds.assign / theme need backgrounds.scenes_dir")
    ids = nam.get("preset_ids")
    if ids is not None:
        if not isinstance(ids, list) or not ids or not all(isinstance(i, int) and not isinstance(i, bool) and 0 < i < 1000 for i in ids):
            raise StoreInputError("nam.preset_ids: a non-empty list of preset ids (1..999) is expected")
        out["nam_pid"] = ids[0]
    if nam.get("set") is not None:
        if not isinstance(nam["set"], dict):
            raise StoreInputError("nam.set: an object {picture name: png} is expected")
        out["nam_set"] = {_ident(k, "nam.set"): _path(v, f"nam.set[{k}]", check_files) for k, v in nam["set"].items()}
    out["nam_given"] = "slots" in nam                   # a look changes the capture slots only when the file lists them
    for key, entry in (nam.get("slots") or {}).items():
        try:
            slot = int(key)
        except (TypeError, ValueError):
            raise StoreInputError(f"nam.slots: key {key!r} is not a capture slot") from None
        if not 1 <= slot <= 128 or not (entry is None or isinstance(entry, dict)):
            raise StoreInputError(f"nam.slots[{key}]: slots are 1..128, each an object with ident, or picture / icon, or null")
        if entry is None:                               # (a look takes the slot's picture off: the model's own shows)
            out["nam"][slot] = {"picture": None, "icon": None, "ident": None}
            continue
        if entry.get("ident") is not None:
            if entry.get("picture") is not None or entry.get("icon") is not None:
                raise StoreInputError(f"nam.slots[{key}]: either an ident of nam.set, or picture / icon, not both")
            ident = _ident(entry["ident"], f"nam.slots[{key}].ident")
            if out["nam_set"] is not None and ident not in out["nam_set"]:
                raise StoreInputError(f"nam.slots[{key}].ident: {ident} is not in nam.set")
            png = (out["nam_set"] or {}).get(ident)
            out["nam"][slot] = {"picture": png, "icon": png, "ident": ident}
            continue
        out["nam"][slot] = {k: _path(entry[k], f"nam.slots[{key}].{k}", check_files) if entry.get(k) is not None else None
                            for k in ("picture", "icon")}
        out["nam"][slot]["ident"] = None
    if (obj.get("icons") or {}).get("size") is not None:
        out["icon_size"] = _size(obj["icons"]["size"], "icons.size", MAX_ICON_SIZE)
    if obj.get("packs") is not None:
        out["packs"] = _packs(obj["packs"])
    return out


def load(path, check_files=True):
    try:
        with open(path, encoding="utf-8") as f:
            obj = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        raise StoreInputError(f"{path}: {e}") from None
    return normalize(obj, check_files)
