"""Serve the Workbench in a browser with a local, in-memory demo preset."""
from __future__ import annotations

import argparse
import base64
import copy
import hashlib
import json
import mimetypes
import math
import os
import re
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import focus_view
import helix_native
import ui_assets
import workbench

ROOT = Path(__file__).resolve().parent
UI = ui_assets.UI                              # the pages, their scripts and pictures (frontend/ui; ui/ in the bundle)
HOST_TO_ASSET = {host: name for name, host in focus_view.HOSTS.items()}
ASSET_URL = re.compile(r"https://([a-z]+\.focus\.example)/")
EDITABLE_ACTIONS = {"select", "set", "model", "capture", "ir", "snapshot", "snapValue", "add", "remove", "move",
                    "preset", "rename", "endpoint", "route", "assign", "undo", "redo", "look", "lookSave", "library", "levels",
                    "clear", "demoTone", "tempo", "splitType", "moveSplit"}
SPLIT_MODELS = frozenset({"HD2_AppDSPFlowSplitAB", "HD2_AppDSPFlowSplitXOver",
                           "HD2_AppDSPFlowSplitY", "HD2_AppDSPFlowSplitDyn"})
JOIN_MODEL = "HD2_AppDSPFlowJoin"
PRESET_FORMAT = "hx-edit-unbound-demo"
IR_BLOCK = "HD2_ImpulseResponse1024"


class _MemoryLibrary:
    def __init__(self, entries: dict, pictures: str | None = None):
        self._entries = entries
        self.pictures = pictures

    def entries(self):
        return self._entries


def find_resources(value: str | None = None) -> Path | None:
    candidates = [Path(value)] if value else []
    program_files = [os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                     os.environ.get("ProgramFiles", r"C:\Program Files")]
    candidates.extend(Path(folder) / "Line6" / "HX Edit" / "res" for folder in program_files)
    candidates.extend((Path(os.environ.get("LOCALAPPDATA", Path.home())) / "HX Edit NAM" / "res",
                       Path(os.environ.get("LOCALAPPDATA", Path.home())) / "HX Edit NAM" / "HX Edit" / "res",
                       Path("/Applications/Line6/HX Edit.app/Contents/Resources"),
                       Path.home() / "Applications" / "Line6" / "HX Edit.app" / "Contents" / "Resources",
                       Path.home() / "Library" / "Application Support" / "HX Edit NAM" / "res",
                       Path.home() / "Library" / "Application Support" / "HX Edit NAM" / "HX Edit" / "res"))
    return next((path.resolve() for path in candidates
                 if (path / "HelixModelDefs.bin").is_file()
                 and (path / "HX_ModelCatalog.bin").is_file()
                 and (path / "HelixControls.json").is_file()), None)


def localize_asset_urls(value):
    if isinstance(value, dict):
        return {key: localize_asset_urls(item) for key, item in value.items()}
    if isinstance(value, list):
        return [localize_asset_urls(item) for item in value]
    if isinstance(value, str):
        return ASSET_URL.sub(lambda match: f"/assets/{HOST_TO_ASSET[match.group(1)]}/", value)
    return value


def _defaults(model: dict) -> dict:
    return {param["id"]: param.get("default", 0)
            for param in model.get("params", []) if isinstance(param, dict) and param.get("id")}


def _model_for(catalog: dict, preferred: str, kind: str) -> str | None:
    models = catalog.get("models", {})
    if preferred in models:
        return preferred
    return next((symbol for symbol, model in models.items() if model.get("key") == kind), None)


def demo_state(catalog: dict, preset_number: int = 0) -> dict:
    models = catalog.get("models", {})
    preferred_amp = "HD2_AmpGermanMahadeva" if preset_number == 1 else "HD2_AmpUSDeluxeVib"
    amp = _model_for(catalog, preferred_amp, "amp")
    if not amp:
        raise ValueError("The HX Edit catalog has no amp model to build the demo preset.")

    choices = [(amp, 0),
               (_model_for(catalog, "HD2_Cab1x12USDeluxe", "cab"), 1),
               (_model_for(catalog, "HD2_DelaySimpleDelay", "delay"), 2),
               (_model_for(catalog, "HD2_ReverbPlate", "reverb"), 3)]
    blocks = []
    if "HD2_In" in models:
        blocks.append({"dsp": 0, "id": "inputA", "model": "HD2_In", "position": 0, "path": 0, "enabled": True, "input": 0})
    for symbol, _ in choices:
        if not symbol:
            continue
        position = len([block for block in blocks if block["id"].startswith("block")])
        blocks.append({"dsp": 0, "id": f"block{position}", "model": symbol, "position": position,
                       "path": 0, "enabled": True})
    if "HD2_Out" in models:
        blocks.append({"dsp": 0, "id": "outputA", "model": "HD2_Out", "position": 9, "path": 0, "enabled": True, "output": 0})

    selected = next(block for block in blocks if block["id"].startswith("block"))
    values = _defaults(models[selected["model"]])
    preset_names = ["US Deluxe - Offline Demo", "German Lead - Offline Demo"]
    return {
        "blocks": blocks,
        "selected": {"dsp": 0, "id": selected["id"]},
        "values": values,
        "preset": {"setlist": 0, "number": preset_number, "name": preset_names[preset_number]},
        "presets": preset_names,
        "snapshots": ["Clean", "Edge", "Lead", "Ambient"],
        "snapshot": 0,
        "tempo": 112.0,
        "topology": ["A", "A"],
        "captures": [],
        "irs": [],
        "versionCaptures": [],
        "undoAt": 0,
        "redo": False,
    }


class DemoSession:
    """A deliberately small Workbench host; edits exist only in this process's memory."""

    def __init__(self, catalog: dict):
        self.catalog = catalog
        self._ensure_nam_models()
        self.state = demo_state(catalog)
        self.demo_settings = {}
        self.demo_pictures: dict[str, str] = {}
        self.demo_nam_bytes: dict[str, bytes] = {}
        self.demo_library_entries = self._seed_library()
        self.tone_preview = None
        self._attach_side_slots()
        self.look = focus_view.look_view(self.demo_settings)
        self.snapshot_values = self._make_snapshot_values(self.state["blocks"], len(self.state["snapshots"]))
        self._undo: list[tuple[dict, list[dict], dict]] = []
        self._redo: list[tuple[dict, list[dict], dict]] = []
        self._gesture = None
        self.demo_assignments: dict[str, dict] = {}
        self.native_original: dict[str, Any] | None = None
        self.native_wrapper: dict[str, Any] | None = None
        self._lock = threading.RLock()
        self._sync_selected()

    def _ensure_nam_models(self):
        models = self.catalog.setdefault("models", {})
        loads = self.catalog.setdefault("loads", {})
        amp = next((model for model in models.values() if model.get("key") == "amp"), None)
        names = {"HD2_AmpNAMLite": "NAM A2 Lite", "HD2_AmpNAMPedal": "NAM Pedal",
                 "HD2_AmpNAMLite16": "NAM Lite 16", "HD2_AmpNAMLite14": "NAM Lite 14"}
        costs = {"HD2_AmpNAMLite": 36.0, "HD2_AmpNAMPedal": 7.5,
                 "HD2_AmpNAMLite16": 28.0, "HD2_AmpNAMLite14": 25.75}
        for symbol in self.catalog.get("nam", []):
            if symbol not in models and amp is not None:
                model = copy.deepcopy(amp)
                model.update(name=names.get(symbol, "NAM capture"), category="NAM", key="amp",
                             tint=list(focus_view.NAM_TINT), bypass=True)
                models[symbol] = model
            if symbol not in loads and symbol in costs:
                loads[symbol] = costs[symbol]

    def boot_messages(self) -> list[dict]:
        return [{"type": "catalog", "catalog": self.catalog},
                {"type": "dspCosts", "costs": {}},
                {"type": "state", "state": copy.deepcopy(self.state)},
            {"type": "dsp", "dsp": self._dsp_state()},
                {"type": "look", "look": copy.deepcopy(self.look)},
                {"type": "library", "library": self._library_view()},
                {"type": "options", "options": {"layout": "stage"}},
                {"type": "shown", "shown": True}]

    def handle(self, request: object) -> list[dict]:
        with self._lock:
            return self._handle(request)

    def _handle(self, request: object) -> list[dict]:
        if not isinstance(request, dict) or not isinstance(request.get("name"), str):
            return self._notice("Invalid demo request.")
        name, value = request["name"], request.get("value")
        if name == "menu":
            # The Workbench's Editor | Focus switch (and its Unbound menu): the Focus view is the demo's second page,
            # /focus (focus_view.html), the same session behind it (preset, selected block, undo).
            if value == "focus":
                return [{"type": "demoNavigate", "href": "/focus"}]
            return self._notice("This action is not available in the offline demo.")
        if name == "exit":
            # Focus view's Editor button: back to the Workbench, the same session.
            return [{"type": "demoNavigate", "href": "/"}]
        if name == "floor":
            if isinstance(value, dict) and value.get("do") == "refresh":
                return [{"type": "floor", "floor": {"demo": True, "packs": [], "choice": None}}]
            return self._notice("Floor art packs are not applied to the hardware in demo mode.")
        if name not in EDITABLE_ACTIONS:
            if name == "save":
                return self._notice("Saving is disabled in the offline demo: nothing is written to the Floor.")
            if name in {"floor", "tray", "levels", "library", "choose", "clear", "export"}:
                return self._notice("Use the import and export commands; this hardware action is disabled in the offline demo.")
            return self._notice("This action is not available in the offline demo.")

        if name == "undo":
            return self._history_step(undo=True)
        if name == "redo":
            return self._history_step(undo=False)
        if name == "preset":
            return self._load_demo_preset(value)
        if name == "rename":
            return self._rename(value)
        if name == "tempo":
            return self._set_tempo(value)
        if name == "splitType":
            return self._set_split_type(value)
        if name == "moveSplit":
            return self._move_split(value)
        if name == "look":
            return self._change_look(value)
        if name == "lookSave":
            return self._notice("Floor look is kept in the demo session only.")
        if name == "library":
            return self._edit_library(value)
        if name == "levels":
            return self._library_floor_action(value)
        if name == "clear":
            return self._clear_demo_slots(value)
        if name == "demoTone":
            return self._demo_tone(value)
        if name == "assign":
            return self._edit_assignment(value)
        if name == "snapshot":
            if isinstance(value, int) and not isinstance(value, bool) and 0 <= value < len(self.state["snapshots"]):
                if value == self.state["snapshot"]:
                    return self._messages()
                self._begin_edit()
                self.state["snapshot"] = value
                self._apply_snapshot()
                self._commit_edit()
                return self._messages()
            return self._notice("Invalid demo snapshot.")

        if name == "add":
            return self._add_block(value)
        if name == "remove":
            return self._remove_block(value)
        if name == "move":
            return self._move_block(value)
        if name == "snapValue":
            return self._set_snapshot_value(value)
        if name == "endpoint":
            return self._set_endpoint(value)
        if name == "route":
            return self._change_route(value)
        if name == "capture":
            return self._set_capture(value)
        if name == "ir":
            return self._set_ir(value)

        block = self._find_block(value, chain_only=name != "select")
        if block is None:
            return self._notice("The block is not in the demo preset.")
        if name == "select":
            self.state["selected"] = {"dsp": block["dsp"], "id": block["id"]}
            self._sync_selected()
            return self._messages()
        elif name == "model":
            symbol = value.get("symbol") if isinstance(value, dict) else None
            if not isinstance(symbol, str) or symbol not in self._offered_models():
                return self._notice("The model is not in the local HX Edit catalog.")
            version = self._stereo_version(symbol, value)
            if symbol == block["model"] and (version is None or version == (block.get("stereo") is True)):
                return self._messages()
            replacement = {**block, "model": symbol}
            if version is None:
                replacement.pop("stereo", None)
            else:
                replacement["stereo"] = version
            if self._dsp_cost(block["dsp"], extra=replacement, exclude=block) > 75:
                return self._notice("That model would exceed the demo’s simulated DSP budget of 75 units.")
            self._begin_edit()
            block["model"] = symbol
            if version is None:
                block.pop("stereo", None)
            else:
                block["stereo"] = version
            self.state["selected"] = {"dsp": block["dsp"], "id": block["id"]}
            self._reset_block_snapshots(block)
            self._sync_selected()
            self._commit_edit()
            return self._messages()
        elif name == "set":
            if not isinstance(value, dict) or self.state["selected"] != {"dsp": block["dsp"], "id": block["id"]}:
                return self._notice("Select the block before editing its parameters.")
            return self._set_value(block, value)
        return self._notice("This action is not available in the offline demo.")

    def _find_block(self, value: object, chain_only: bool = True) -> dict | None:
        if not isinstance(value, dict):
            return None
        dsp, ident = value.get("dsp"), value.get("id")
        return next((block for block in self.state["blocks"]
                     if block.get("dsp") == dsp and block.get("id") == ident
                     and (not chain_only or str(block.get("id", "")).startswith("block"))), None)

    def _offered_models(self) -> set[str]:
        offered = {symbol for group in self.catalog.get("lists", [])
                   for folder in group.get("folders", []) for symbol in folder.get("models", [])}
        return offered or {symbol for symbol, model in self.catalog.get("models", {}).items()
                           if model.get("key") and symbol not in {"HD2_In", "HD2_Out"}}

    def _stereo_version(self, symbol: str, value: object) -> bool | None:
        """The version of a model picked from HX Edit's Stereo folder (true) or its Mono folder (false), or None for a
        model that has no @stereo switch of its own: a stereo-only model is stereo, a mono one cannot be."""
        if not isinstance(value, dict) or not isinstance(value.get("stereo"), bool):
            return None
        model = self.catalog.get("models", {}).get(symbol) or {}
        return value["stereo"] if model.get("stereo") else None

    def _stereo_figure(self, symbol: object, stereo: object) -> float:
        """What a model costs as a block: its own figure (loads), or for a stereo version its load_stereo."""
        loads = self.catalog.get("loads", {})
        figure = self.catalog.get("loadsStereo", {}).get(symbol) if stereo is True else None
        return float(figure if figure is not None else loads.get(symbol, 0.0))

    def _seed_library(self) -> dict:
        import nam_library

        entries = {}
        for name, gear, slot in (("Brit Gold Demo", "amp", 1), ("US Deluxe Demo", "amp", 2), ("Warm Bass Demo", "amp", 3)):
            data = json.dumps({"architecture": "WaveNet", "config": {}, "weights": [0.0],
                               "metadata": {"gear_type": gear, "demo_name": name}}).encode("utf-8")
            identity = hashlib.sha256(data).hexdigest()
            self.demo_nam_bytes[identity] = data
            nam_library.check_nam(data)
            entries[identity] = {"name": name, "irName": name[:20], "gear": gear, "source": "file",
                                 "added": "2026-12-07", "irSlots": [slot], "versionSlots": {}, "versions": {},
                                 "defaultVersion": "original", "slotState": "verified", "rememberedSlots": [slot],
                                 "pendingSlots": [], "canTrain": False}
        return entries

    def _library_view(self) -> dict:
        view = workbench.library_view(_MemoryLibrary(self.demo_library_entries))
        view["pictures"].update(self.demo_pictures)
        if self.demo_pictures:
            view["groups"].insert(0, {"label": "Demo pictures", "ids": list(self.demo_pictures)[::-1], "uploaded": True})
        return view

    def import_nam_data(self, data: bytes, filename: str) -> list[dict]:
        import nam_library
        from nam_convert import convert_batch

        name = Path(filename).name
        if not name.lower().endswith(".nam") or not data:
            return self._notice("Choose a valid .nam file.")
        try:
            nam_library.check_nam(data)
        except ValueError as error:
            return self._notice(f"NAM file refused: {error}")

        identity = hashlib.sha256(data).hexdigest()
        if identity not in self.demo_library_entries:
            title = Path(name).stem[:100] or "NAM Demo"
            gear = nam_library.data_gear(data)
            self.demo_library_entries[identity] = {"name": title, "irName": title[:20], "gear": gear,
                "source": "file", "added": "2026-12-07", "irSlots": [], "versionSlots": {}, "versions": {},
                "defaultVersion": "original", "slotState": "unverified", "rememberedSlots": [],
                "pendingSlots": [], "canTrain": False}
            self.demo_nam_bytes[identity] = data

        converter = ROOT.parent / "lib" / "nam2ir.py"
        converter = converter if converter.is_file() else None
        if converter is None:
            return self._library_message() + self._notice(
                f"{name} was added to the temporary demo library. Floor conversion is unavailable: nam2ir.py is missing.")

        import tempfile
        try:
            with tempfile.TemporaryDirectory(prefix="workbench-nam-") as folder:
                source = Path(folder) / name
                source.write_bytes(data)
                converted = convert_batch([str(source)], Path(folder), converter)
                wav_data = Path(converted[0]).read_bytes()
        except (OSError, ValueError, FileNotFoundError) as error:
            detail = str(error)
            if "no 3-channel WaveNet" in detail:
                detail = ("This full NAM is not directly compatible with the A2 Lite converter, which accepts "
                          "3-channel WaveNet models only. Refining to Lite needs torch and "
                          "neural-amp-modeler, which are not in this environment.")
            return self._library_message() + self._notice(
                f"{name} was added to the temporary demo library but was not converted for the Floor. {detail}")
        self.demo_nam_bytes[identity + ".wav"] = wav_data
        return self._library_message() + self._notice(
            f"{name} was added to the temporary demo library; the A2 Lite conversion was tested as a 48 kHz WAV. "
            "The demo does not write to the Floor.")

    def import_demo_picture(self, value: object) -> list[dict]:
        if not isinstance(value, dict) or not isinstance(value.get("id"), str) or value["id"] not in self.demo_library_entries:
            return self._notice("That demo capture was not found for this picture.")
        try:
            data = base64.b64decode(value.get("data", ""), validate=True)
        except (ValueError, TypeError):
            return self._notice("Invalid image.")
        if not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data) > 4 * 1024 * 1024:
            return self._notice("Choose a PNG image under 4 MB.")
        identity = "demo_pic_" + hashlib.sha256(data).hexdigest()[:16]
        self.demo_pictures[identity] = "data:image/png;base64," + base64.b64encode(data).decode("ascii")
        self.demo_library_entries[value["id"]]["icon"] = identity
        return self._library_message()

    def export_nam_data(self, identity: str) -> tuple[str, bytes] | None:
        entry = self.demo_library_entries.get(identity)
        data = self.demo_nam_bytes.get(identity)
        return (Path(str(entry.get("name") or "demo")).name + ".nam", data) if entry and data else None

    def _attach_side_slots(self):
        rows = {row["id"]: row for row in self._library_view()["rows"]}
        captures = []
        if self.catalog.get("nam"):
            for identity, entry in self.demo_library_entries.items():
                row = rows.get(identity, {})
                for slot in entry.get("irSlots", []):
                    captures.append({"slot": slot, "id": identity, "name": entry["name"], "gear": entry["gear"],
                                     "icon": row.get("icon", "")})
        self.state["captures"] = captures
        self.state["irs"] = ([{"slot": 10, "name": "Studio 1x12 IR"}, {"slot": 11, "name": "Vintage 4x12 IR"}]
                             if IR_BLOCK in self.catalog.get("models", {}) else [])
        self.state["otherCaptures"] = []

    def _library_message(self) -> list[dict]:
        return [{"type": "library", "library": self._library_view()}]

    def _change_look(self, value: object) -> list[dict]:
        changed = focus_view.look_change(self.demo_settings, value, self.state.get("preset"),
                                         self.catalog.get("scenes", {}), self.catalog.get("pictures", {}),
                                         self.catalog.get("models", {}))
        if not changed:
            return self._notice("That scene change is not available for this preset.")
        self.demo_settings.update(changed)
        self.look = focus_view.look_view(self.demo_settings)
        return [{"type": "look", "look": copy.deepcopy(self.look)}]

    def _edit_library(self, value: object) -> list[dict]:
        if isinstance(value, dict) and value.get("do") == "iconDelete" and value.get("value") in self.demo_pictures:
            self.demo_pictures.pop(value["value"], None)
            for entry in self.demo_library_entries.values():
                if entry.get("icon") == value["value"]:
                    entry.pop("icon", None)
            return self._library_message()
        checked = workbench.checked_library(value, self.demo_library_entries)
        if checked is None:
            return self._notice("That library change does not apply to the local demo sample.")
        action, identity, choice = checked
        if action == "remove":
            self.demo_library_entries.pop(identity, None)
            self.demo_nam_bytes.pop(identity, None)
        elif action == "gear":
            self.demo_library_entries[identity]["gear"] = choice
        elif action == "instrument":
            if choice:
                self.demo_library_entries[identity]["instrument"] = choice
            else:
                self.demo_library_entries[identity].pop("instrument", None)
        elif action == "icon":
            if choice:
                self.demo_library_entries[identity]["icon"] = choice
            else:
                self.demo_library_entries[identity].pop("icon", None)
        elif action == "iconDelete":
            self.demo_pictures.pop(choice, None)
            for entry in self.demo_library_entries.values():
                if entry.get("icon") == choice:
                    entry.pop("icon", None)
        else:
            return self._notice("That library action is for the demo’s local content only.")
        return self._library_message()

    def _sync_capture_slot(self, identity: str, slot: int):
        entry = self.demo_library_entries[identity]
        entry["irSlots"] = sorted(set(entry.get("irSlots", []) + [slot]))
        self.state["captures"] = [capture for capture in self.state.get("captures", []) if capture.get("slot") != slot]
        row = next((item for item in self._library_view()["rows"] if item["id"] == identity), {})
        self.state["captures"].append({"slot": slot, "id": identity, "name": entry["name"], "gear": entry["gear"],
                                        "icon": row.get("icon", "")})

    def _apply_library_capture(self, identity: str) -> list[dict]:
        entry = self.demo_library_entries.get(identity)
        if entry is None:
            return self._notice("The capture is not in the demo library.")
        selected = self.state.get("selected")
        block = self._find_block(selected) if isinstance(selected, dict) else None
        if block is None:
            return self._notice("Select a block in the chain to assign a capture to it.")
        slot = next(iter(entry.get("irSlots", [])), None)
        if slot is None:
            used = {item.get("slot") for item in self.state.get("captures", []) + self.state.get("irs", [])}
            slot = next(number for number in range(1, 128) if number not in used)
            self._sync_capture_slot(identity, slot)
        return self._set_capture({"dsp": block["dsp"], "id": block["id"], "slot": slot})

    def _library_floor_action(self, value: object) -> list[dict]:
        if not isinstance(value, dict):
            return self._notice("Invalid library action.")
        doing, identity = value.get("do"), value.get("arg")
        if doing == "open" and value.get("page") == "library":
            return [{"type": "session", "kind": "status", "data": {
                "navigation": True, "can_install": True, "can_audition": True, "busy": False, "trial": None,
                "replace": [], "can_train": False, "can_optimize": False, "levelPage": False,
                "text": "Demo session: changes stay in memory; no Floor or audio connection."}}]
        if doing == "close":
            return [{"type": "session", "kind": "closed", "data": {}}]
        if doing in ("load", "use") and isinstance(identity, str):
            result = self._apply_library_capture(identity)
            if result and result[0].get("type") == "state":
                return result + self._library_message()
            return result
        if doing == "pick" and isinstance(identity, str) and identity in self.demo_library_entries:
            self.tone_preview = identity
            return self._notice("Visual preview selected. The demo plays no sound.")
        if doing == "end":
            self.tone_preview = None
            return self._notice("Demo preview ended.")
        if doing == "floorRemove" and isinstance(identity, str) and identity in self.demo_library_entries:
            entry = self.demo_library_entries[identity]
            slots = list(entry.get("irSlots", []))
            used = {block.get("slot") for block in self.state["blocks"] if isinstance(block.get("slot"), int)}
            if used.intersection(slots):
                return self._notice("A block in the demo preset still uses this slot.")
            self.state["captures"] = [capture for capture in self.state["captures"] if capture.get("slot") not in slots]
            entry["irSlots"], entry["rememberedSlots"] = [], []
            return self._messages() + self._library_message()
        return self._notice("That action needs the Floor or the audio engine.")

    def _clear_demo_slots(self, value: object) -> list[dict]:
        slots = value.get("slots") if isinstance(value, dict) else None
        if not isinstance(slots, list) or not slots or any(isinstance(slot, bool) or not isinstance(slot, int) for slot in slots):
            return self._notice("Invalid demo slots.")
        used = {block.get("slot") for block in self.state["blocks"] if isinstance(block.get("slot"), int)}
        if used.intersection(slots):
            return self._notice("A block in the demo preset still uses this slot.")
        self.state["captures"] = [item for item in self.state["captures"] if item.get("slot") not in slots]
        self.state["irs"] = [item for item in self.state["irs"] if item.get("slot") not in slots]
        for entry in self.demo_library_entries.values():
            entry["irSlots"] = [slot for slot in entry.get("irSlots", []) if slot not in slots]
        return self._messages() + self._library_message()

    @staticmethod
    def _identity(block: dict) -> str:
        return f"{block['dsp']}:{block['id']}"

    def _make_snapshot_values(self, blocks: list[dict], count: int) -> list[dict]:
        result = []
        for snapshot in range(count):
            records = {}
            for block in blocks:
                model = self.catalog.get("models", {}).get(block.get("model"), {})
                values = _defaults(model)
                if snapshot:
                    for param in model.get("params", []):
                        key = param.get("id")
                        value = values.get(key)
                        low, high = param.get("min"), param.get("max")
                        if isinstance(value, (int, float)) and not isinstance(value, bool) and isinstance(low, (int, float)) and isinstance(high, (int, float)):
                            values[key] = min(high, max(low, value + (high - low) * snapshot * 0.06))
                records[self._identity(block)] = {"enabled": block.get("enabled", True), "values": values}
            result.append(records)
        return result

    def _record(self, block: dict, snapshot: int | None = None) -> dict:
        index = self.state.get("snapshot", 0) if snapshot is None else snapshot
        identity = self._identity(block)
        return self.snapshot_values[index].setdefault(identity, {"enabled": block.get("enabled", True), "values": _defaults(self.catalog.get("models", {}).get(block.get("model"), {}))})

    def _sync_selected(self):
        selected = self.state.get("selected")
        block = self._find_block(selected, chain_only=False) if isinstance(selected, dict) else None
        if block is None:
            self.state["selected"], self.state["values"], self.state["assign"] = None, {}, None
            return
        record = self._record(block)
        block["enabled"] = record["enabled"]
        self.state["values"] = copy.deepcopy(record["values"])
        model = self.catalog.get("models", {}).get(block["model"], {})
        saved = self.demo_assignments.get(self._identity(block), {})
        controls = {param["id"]: {"controller": 19, "min": 0.0, "max": 1.0, "cc": 0}
                for param in model.get("params", []) if param.get("id")}
        controls.update({key: copy.deepcopy(item) for key, item in saved.get("controls", {}).items() if key in controls})
        snapshots = []
        for index in range(len(self.state["snapshots"])):
            value = self._record(block, index)
            snapshots.append({"on": value["enabled"], "values": copy.deepcopy(value["values"])})
        footswitch = {"index": None, "color": 0, "label": "", "momentary": False, "enabled": True, "cc": 0}
        footswitch.update(copy.deepcopy(saved.get("footswitch", {})))
        self.state["assign"] = {"dsp": block["dsp"], "id": block["id"], "controls": controls,
                     "footswitch": footswitch,
                                 "snapshots": snapshots}
        self.demo_assignments[self._identity(block)] = copy.deepcopy(self.state["assign"])

    def _apply_snapshot(self):
        for block in self.state["blocks"]:
            block["enabled"] = self._record(block)["enabled"]
        self._sync_selected()

    def _reset_block_snapshots(self, block: dict):
        model = self.catalog.get("models", {}).get(block.get("model"), {})
        defaults = _defaults(model)
        for index, records in enumerate(self.snapshot_values):
            records[self._identity(block)] = {"enabled": block.get("enabled", True), "values": copy.deepcopy(defaults)}
            if index:
                for param in model.get("params", []):
                    key, value = param.get("id"), defaults.get(param.get("id"))
                    low, high = param.get("min"), param.get("max")
                    if isinstance(value, (int, float)) and not isinstance(value, bool) and isinstance(low, (int, float)) and isinstance(high, (int, float)):
                        records[self._identity(block)]["values"][key] = min(high, max(low, value + (high - low) * index * 0.06))

    def _begin_edit(self):
        if self._gesture is None:
            self._undo.append((copy.deepcopy(self.state), copy.deepcopy(self.snapshot_values), copy.deepcopy(self.demo_assignments)))
            self._undo = self._undo[-40:]
            self._redo.clear()

    def _commit_edit(self):
        self.state["undoAt"] = int(self.state.get("undoAt", 0)) + 1
        self.state["redo"] = False
        self._gesture = None
        self._sync_selected()

    def _history_step(self, undo: bool) -> list[dict]:
        source, target = (self._undo, self._redo) if undo else (self._redo, self._undo)
        if not source:
            return self._notice("There is no demo change to undo." if undo else "There is no demo change to redo.")
        target.append((copy.deepcopy(self.state), copy.deepcopy(self.snapshot_values), copy.deepcopy(self.demo_assignments)))
        self.state, self.snapshot_values, self.demo_assignments = source.pop()
        self.state["undoAt"] = max(0, int(self.state.get("undoAt", 0)) - 1) if undo else int(self.state.get("undoAt", 0)) + 1
        self.state["redo"] = bool(self._redo)
        self._sync_selected()
        return self._messages()

    def _edit_assignment(self, value: object) -> list[dict]:
        if not isinstance(value, dict):
            return self._notice("Invalid demo assignment.")
        block = self._find_block(value, chain_only=False)
        if block is None or self.state.get("selected") != {"dsp": block["dsp"], "id": block["id"]}:
            return self._notice("Select the block before editing its assignments.")
        field, key, new_value = value.get("field"), value.get("key"), value.get("value")
        assignment = copy.deepcopy(self.state.get("assign") or {})
        if assignment.get("id") != block["id"] or assignment.get("dsp") != block["dsp"]:
            return self._notice("The block’s assignments are unavailable.")
        controls = assignment.setdefault("controls", {})
        footswitch = assignment.setdefault("footswitch", {})
        target = footswitch if field.startswith("fs") else controls.get(key)
        if field in ("fsIndex", "fsColor", "fsCc"):
            whole = isinstance(new_value, int) and not isinstance(new_value, bool)
            if field == "fsIndex" and (not whole or not 1 <= new_value <= 12):
                return self._notice("Choose a demo footswitch between 1 and 12.")
            if field == "fsColor" and (not whole or not 0 <= new_value < len(self.catalog.get("ledColors", []))):
                return self._notice("Invalid LED color.")
            if field == "fsCc" and (not whole or not 0 <= new_value <= 127):
                return self._notice("Invalid CC number.")
            key_map = {"fsIndex": "index", "fsColor": "color", "fsCc": "cc"}
            target[key_map[field]] = new_value
        elif field == "fsLabel":
            if not isinstance(new_value, str) or len(new_value) > 16 or any(ord(char) < 32 or ord(char) > 126 for char in new_value):
                return self._notice("The footswitch label must be at most 16 ASCII characters.")
            footswitch["label"] = new_value
        elif field == "fsMomentary":
            if not isinstance(new_value, bool):
                return self._notice("Invalid footswitch mode.")
            footswitch["momentary"] = new_value
        elif field == "controller":
            allowed = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 13, 14, 15, 16, 18, 19}
            if key not in controls or isinstance(new_value, bool) or new_value not in allowed:
                return self._notice("Invalid demo controller.")
            controls[key]["controller"] = new_value
        elif field in ("min", "max"):
            if key not in controls or isinstance(new_value, bool) or not isinstance(new_value, (int, float)) or not 0 <= new_value <= 1:
                return self._notice("Invalid control value.")
            controls[key][field] = float(new_value)
        elif field == "cc":
            if key not in controls or isinstance(new_value, bool) or not isinstance(new_value, int) or not 0 <= new_value <= 127:
                return self._notice("Invalid CC number.")
            controls[key]["cc"] = new_value
        else:
            return self._notice("That assignment is not available in demo mode.")
        self._begin_edit()
        self.demo_assignments[self._identity(block)] = copy.deepcopy(assignment)
        self.state["assign"] = copy.deepcopy(assignment)
        self._commit_edit()
        return self._messages()

    def _set_value(self, block: dict, request: dict) -> list[dict]:
        key, value = request.get("key"), request.get("value")
        phase = request.get("phase", "single")
        model = self.catalog.get("models", {}).get(block.get("model"), {})
        record = self._record(block)
        if key == "@enabled":
            if not model.get("bypass") or not isinstance(value, bool):
                return self._notice("Bypass is not available for this model.")
            self._edit_start(block, key, phase)
            record["enabled"] = value
            block["enabled"] = value
        else:
            param = next((item for item in model.get("params", []) if item.get("id") == key), None)
            if param is None:
                return self._notice("Invalid demo parameter.")
            if param.get("kind") == "switch":
                if not isinstance(value, bool):
                    return self._notice("Invalid switch value.")
            elif isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                return self._notice("Invalid parameter value.")
            self._edit_start(block, key, phase)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                low, high = param.get("min"), param.get("max")
                if isinstance(low, (int, float)) and isinstance(high, (int, float)):
                    value = min(high, max(low, value))
                if param.get("whole"):
                    value = round(value)
            record["values"][key] = value
        self._sync_selected()
        if phase in (None, "single", "end"):
            self._commit_edit()
        return self._messages()

    def _edit_start(self, block: dict, key: str, phase: str):
        if phase in ("begin", "move", "end"):
            gesture = (self._identity(block), key)
            if self._gesture != gesture:
                self._gesture = None
                self._begin_edit()
                self._gesture = gesture
        else:
            self._gesture = None
            self._begin_edit()

    def _set_snapshot_value(self, value: object) -> list[dict]:
        if not isinstance(value, dict) or not isinstance(value.get("snapshot"), int) or isinstance(value.get("snapshot"), bool):
            return self._notice("Invalid snapshot value.")
        index = value["snapshot"]
        block = self._find_block(value)
        if block is None or not 0 <= index < len(self.state["snapshots"]):
            return self._notice("The block or snapshot is not in the demo.")
        if self.state.get("selected") != {"dsp": block["dsp"], "id": block["id"]}:
            return self._notice("Select the block before editing its snapshots.")
        key, new_value = value.get("key"), value.get("value")
        if key == "@enabled":
            if not isinstance(new_value, bool):
                return self._notice("Invalid bypass value.")
        else:
            model = self.catalog.get("models", {}).get(block.get("model"), {})
            param = next((item for item in model.get("params", []) if item.get("id") == key), None)
            if param is None or isinstance(new_value, bool) or not isinstance(new_value, (int, float)) or not math.isfinite(new_value):
                return self._notice("Invalid snapshot parameter.")
            low, high = param.get("min"), param.get("max")
            if isinstance(low, (int, float)) and isinstance(high, (int, float)):
                new_value = min(high, max(low, new_value))
        self._begin_edit()
        record = self._record(block, index)
        if key == "@enabled":
            record["enabled"] = new_value
        else:
            record["values"][key] = new_value
        if index == self.state["snapshot"]:
            self._apply_snapshot()
        self._commit_edit()
        return self._messages()

    def _add_block(self, value: object) -> list[dict]:
        if not isinstance(value, dict):
            return self._notice("Invalid block position.")
        dsp, lane, place, symbol = (value.get(key) for key in ("dsp", "lane", "place", "symbol"))
        slot = value.get("slot")

        # --- Split / join nodes (special IDs, position = gap 0-8, no lane) ---
        if isinstance(symbol, str) and (symbol in SPLIT_MODELS or symbol == JOIN_MODEL):
            if isinstance(dsp, bool) or dsp not in (0, 1):
                return self._notice("Invalid DSP for this node.")
            node_id = "split" if symbol in SPLIT_MODELS else "join"
            gap = value.get("place", 0)
            if isinstance(gap, bool) or not isinstance(gap, int) or not 0 <= gap <= 8:
                return self._notice("Invalid split or mixer position (gap 0-8).")
            if any(b.get("id") == node_id and b.get("dsp") == dsp for b in self.state["blocks"]):
                return self._notice("This DSP already has a " + ("split" if node_id == "split" else "mixer") + ".")
            self._begin_edit()
            if node_id == "join" and not self._has_split(dsp):
                split_sym = "HD2_AppDSPFlowSplitY"
                if split_sym in self.catalog.get("models", {}):
                    split_node = {"dsp": dsp, "id": "split", "model": split_sym, "position": 0,
                                  "path": 0, "enabled": True,
                                  "values": _defaults(self.catalog["models"][split_sym])}
                    self.state["blocks"].append(split_node)
                    for records in self.snapshot_values:
                        records[self._identity(split_node)] = {"enabled": True, "values": copy.deepcopy(split_node["values"])}
            node = {"dsp": dsp, "id": node_id, "model": symbol, "position": gap,
                    "path": 0, "enabled": True,
                    "values": _defaults(self.catalog.get("models", {}).get(symbol, {}))}
            self.state["blocks"].append(node)
            for records in self.snapshot_values:
                records[self._identity(node)] = {"enabled": True, "values": copy.deepcopy(node["values"])}
            self._commit_edit()
            return self._messages()

        # --- Regular chain blocks ---
        if (any(isinstance(item, bool) or not isinstance(item, int) for item in (dsp, lane, place))
                or dsp not in (0, 1) or lane not in (0, 1) or not 0 <= place <= 7):
            return self._notice("Adding is not available for that position or model.")
        if lane == 1 and not self._has_split(dsp):
            return self._notice("Add a Split first to create lane B.")
        if symbol is None and isinstance(slot, int) and not isinstance(slot, bool) and any(item["slot"] == slot for item in self.state.get("captures", [])):
            symbol = (self.catalog.get("nam") or [None])[0]
        elif symbol == IR_BLOCK and isinstance(slot, int) and not isinstance(slot, bool) and any(item["slot"] == slot for item in self.state.get("irs", [])):
            symbol = IR_BLOCK
        elif not isinstance(symbol, str) or symbol not in self._offered_models():
            return self._notice("Choose a catalog model or an available demo slot.")
        if symbol is None or symbol not in self.catalog.get("models", {}):
            return self._notice("That kind of block is not in the local catalog.")
        if any(block["dsp"] == dsp and block.get("path", 0) == lane and block.get("position") == place
               for block in self.state["blocks"] if str(block.get("id", "")).startswith("block")):
            return self._notice("That position is already taken.")
        if sum(1 for block in self.state["blocks"] if block["dsp"] == dsp and str(block.get("id", "")).startswith("block")) >= 8:
            return self._notice("This demo chain already has eight blocks.")
        used_ids = {block["id"] for block in self.state["blocks"] if block["dsp"] == dsp}
        ident = next(f"block{index}" for index in range(16) if f"block{index}" not in used_ids)
        block = {"dsp": dsp, "id": ident, "model": symbol, "position": place, "path": lane, "enabled": True}
        version = self._stereo_version(symbol, value)
        if version is not None:
            block["stereo"] = version
        if isinstance(slot, int) and not isinstance(slot, bool):
            block["slot"] = slot
        if self._dsp_cost(dsp, extra=block) > 75:
            return self._notice("That block would exceed the demo’s simulated DSP budget of 75 units.")
        self._begin_edit()
        self.state["blocks"].append(block)
        for records in self.snapshot_values:
            records[self._identity(block)] = {"enabled": True, "values": _defaults(self.catalog["models"][symbol])}
        self.state["selected"] = {"dsp": dsp, "id": ident}
        self._sync_selected()
        self._commit_edit()
        return self._messages()

    def _remove_block(self, value: object) -> list[dict]:
        block = self._find_block(value)
        if block is None:
            return self._notice("Only chain blocks can be removed.")
        self._begin_edit()
        identity, dsp = self._identity(block), block["dsp"]
        self.state["blocks"].remove(block)
        for records in self.snapshot_values:
            records.pop(identity, None)
        if self.state.get("selected") == {"dsp": dsp, "id": block["id"]}:
            next_block = next((item for item in self.state["blocks"] if item["dsp"] == dsp and str(item.get("id", "")).startswith("block")), None)
            self.state["selected"] = {"dsp": dsp, "id": next_block["id"]} if next_block else None
        # If lane B is now empty, clean up orphan split/join nodes
        has_b = any(b.get("path") == 1 and str(b.get("id", "")).startswith("block") for b in self.state["blocks"] if b.get("dsp") == dsp)
        if not has_b:
            orphans = [b for b in self.state["blocks"] if b.get("dsp") == dsp and b.get("id") in ("split", "join")]
            for orphan in orphans:
                self.state["blocks"].remove(orphan)
                for records in self.snapshot_values:
                    records.pop(self._identity(orphan), None)
        self._commit_edit()
        return self._messages()

    def _move_block(self, value: object) -> list[dict]:
        block = self._find_block(value)
        if block is None or not isinstance(value, dict):
            return self._notice("The block to move was not found.")
        dsp, lane, place = value.get("to", block["dsp"]), value.get("lane"), value.get("place")
        if (any(isinstance(item, bool) or not isinstance(item, int) for item in (dsp, lane, place))
                or dsp not in (0, 1) or lane not in (0, 1) or not 0 <= place <= 7):
            return self._notice("That move leaves the simulated area.")
        if lane == 1 and not self._has_split(dsp):
            return self._notice("Add a Split first to create lane B.")
        if any(other is not block and other["dsp"] == dsp and other.get("path", 0) == lane and other.get("position") == place
               for other in self.state["blocks"] if str(other.get("id", "")).startswith("block")):
            return self._notice("That position is already taken.")
        old_dsp = block["dsp"]
        if self._dsp_cost(dsp, moving=block) > 75:
            return self._notice("That move would exceed the demo’s simulated DSP budget of 75 units.")
        self._begin_edit()
        old_identity = self._identity(block)
        block.update(dsp=dsp, path=lane, position=place)
        if any(other["dsp"] == dsp and other["id"] == block["id"] for other in self.state["blocks"] if other is not block):
            used_ids = {other["id"] for other in self.state["blocks"] if other is not block and other["dsp"] == dsp}
            block["id"] = next(f"block{index}" for index in range(16) if f"block{index}" not in used_ids)
        new_identity = self._identity(block)
        for records in self.snapshot_values:
            record = records.pop(old_identity, {"enabled": block.get("enabled", True), "values": _defaults(self.catalog["models"].get(block["model"], {}))})
            records[new_identity] = record
        if self.state.get("selected") == {"dsp": old_dsp, "id": value.get("id")}:
            self.state["selected"] = {"dsp": dsp, "id": block["id"]}
        self._commit_edit()
        return self._messages()

    def _dsp_cost(self, dsp: int, extra: dict | None = None, moving: dict | None = None,
                  exclude: dict | None = None) -> float:
        total = 0.0
        for block in self.state["blocks"]:
            if not str(block.get("id", "")).startswith("block") or block is moving or block is exclude or block["dsp"] != dsp:
                continue
            total += self._stereo_figure(block.get("model"), block.get("stereo"))
        if extra is not None:
            total += self._stereo_figure(extra.get("model"), extra.get("stereo"))
        if moving is not None:
            total += self._stereo_figure(moving.get("model"), moving.get("stereo"))
        return total

    def _change_route(self, value: object) -> list[dict]:
        if not isinstance(value, dict):
            return self._notice("Invalid demo route.")
        dsp, node_id = value.get("dsp"), value.get("id")
        if dsp not in (0, 1) or node_id not in ("split", "join", "inputB", "outputB"):
            return self._notice("The routing node is not in the demo.")
        topology = list(self.state.get("topology") or ["A", "A"])
        word = topology[dsp] if dsp < len(topology) else "A"
        if "B" not in word:
            return self._notice("Add a parallel lane before changing this routing.")
        self._begin_edit()
        if node_id == "split":
            self.state["blocks"] = [b for b in self.state["blocks"] if not (b.get("dsp") == dsp and b.get("id") == "split")]
            split_index = next((i for i, b in enumerate(self.state["blocks"]) if b.get("dsp") == dsp and b.get("id") == "inputB"), None)
            if split_index is None:
                self.state["blocks"].append({"dsp": dsp, "id": "inputB", "model": "HD2_In", "position": 0, "path": 1, "enabled": True, "input": 0})
        elif node_id == "join":
            self.state["blocks"] = [b for b in self.state["blocks"] if not (b.get("dsp") == dsp and b.get("id") == "join")]
            if not any(b.get("dsp") == dsp and b.get("id") == "outputB" for b in self.state["blocks"]):
                self.state["blocks"].append({"dsp": dsp, "id": "outputB", "model": "HD2_Out", "position": 9, "path": 1, "enabled": True, "output": 0})
        elif node_id == "inputB":
            self.state["blocks"] = [b for b in self.state["blocks"] if not (b.get("dsp") == dsp and b.get("id") == "inputB")]
            if not any(b.get("dsp") == dsp and b.get("id") == "split" for b in self.state["blocks"]):
                self.state["blocks"].append({"dsp": dsp, "id": "split", "model": "HD2_AppDSPFlowSplitY", "position": 2, "path": 0, "enabled": True})
        elif node_id == "outputB":
            self.state["blocks"] = [b for b in self.state["blocks"] if not (b.get("dsp") == dsp and b.get("id") == "outputB")]
            if not any(b.get("dsp") == dsp and b.get("id") == "join" for b in self.state["blocks"]):
                self.state["blocks"].append({"dsp": dsp, "id": "join", "model": "HD2_AppDSPFlowJoin", "position": 6, "path": 0, "enabled": True})
        self._refresh_topology()
        self._commit_edit()
        return self._messages()

    def _refresh_topology(self):
        for dsp in (0, 1):
            lane_b = any(b.get("dsp") == dsp and b.get("path") == 1 and str(b.get("id", "")).startswith("block") for b in self.state["blocks"])
            has_split = self._has_split(dsp)
            has_join = self._has_join(dsp)
            if lane_b:
                word = ("S" if has_split else "") + "AB" + ("J" if has_join else "")
            elif has_split or has_join:
                word = ("S" if has_split else "") + "AB" + ("J" if has_join else "")
            else:
                word = "A"
            if len(self.state["topology"]) == 2:
                self.state["topology"][dsp] = word

    def _set_endpoint(self, value: object) -> list[dict]:
        block = self._find_block(value, chain_only=False)
        if block is None or block.get("id") not in ("inputA", "inputB", "outputA", "outputB") or not isinstance(value, dict):
            return self._notice("The demo input or output was not found.")
        route = value.get("value")
        kind = "input" if block["id"].startswith("input") else "output"
        limit = len(self.catalog.get("inputs" if kind == "input" else "outputs", []))
        if isinstance(route, bool) or not isinstance(route, int) or not 0 <= route < limit:
            return self._notice("That route is not in the local HX Edit catalog.")
        self._begin_edit()
        block[kind] = route
        self._commit_edit()
        return self._messages()

    def _set_capture(self, value: object) -> list[dict]:
        block = self._find_block(value)
        slot = value.get("slot") if isinstance(value, dict) else None
        capture = next((item for item in self.state.get("captures", []) if item.get("slot") == slot), None)
        engine = next(iter(self.catalog.get("nam", [])), None)
        if block is None or capture is None or engine not in self.catalog.get("models", {}):
            return self._notice("The capture or block is not in the demo library.")
        if block.get("model") == engine and block.get("slot") == slot:
            return self._messages()
        replacement = {**block, "model": engine}
        if self._dsp_cost(block["dsp"], extra=replacement, exclude=block) > 75:
            return self._notice("That capture would exceed the simulated DSP budget.")
        self._begin_edit()
        block["model"], block["slot"] = engine, slot
        self.state["selected"] = {"dsp": block["dsp"], "id": block["id"]}
        self._reset_block_snapshots(block)
        self._commit_edit()
        return self._messages()

    def _set_ir(self, value: object) -> list[dict]:
        block = self._find_block(value)
        slot = value.get("slot") if isinstance(value, dict) else None
        if (block is None or IR_BLOCK not in self.catalog.get("models", {})
                or not any(item.get("slot") == slot for item in self.state.get("irs", []))):
            return self._notice("The IR or block is not in the demo library.")
        if block.get("model") == IR_BLOCK and block.get("slot") == slot:
            return self._messages()
        replacement = {**block, "model": IR_BLOCK}
        if self._dsp_cost(block["dsp"], extra=replacement, exclude=block) > 75:
            return self._notice("That IR would exceed the simulated DSP budget.")
        self._begin_edit()
        block["model"], block["slot"] = IR_BLOCK, slot
        block["enabled"] = True
        self.state["selected"] = {"dsp": block["dsp"], "id": block["id"]}
        self._reset_block_snapshots(block)
        self._commit_edit()
        return self._messages()

    def _demo_tone(self, value: object) -> list[dict]:
        identity = value.get("id") if isinstance(value, dict) else None
        entry = self.demo_library_entries.get(identity) if isinstance(identity, str) else None
        slot = value.get("slot") if isinstance(value, dict) else None
        if entry is not None:
            slot = next(iter(entry.get("irSlots", [])), None)
        if slot is None:
            return self._notice("Choose a demo tone.")
        if isinstance(value, dict) and value.get("preview") is True:
            self.tone_preview = identity or str(slot)
            return self._notice("Tone selected for show only; no sound is played in the offline demo.")
        selected = self.state.get("selected")
        if not isinstance(selected, dict):
            return self._notice("Select a chain block before assigning this tone.")
        return self._set_capture({**selected, "slot": slot})

    def _rename(self, value: object) -> list[dict]:
        if not isinstance(value, dict):
            return self._notice("Invalid rename.")
        what = value.get("what")
        if what == "preset":
            name = value.get("name")
            if not isinstance(name, str) or not name.strip() or len(name) > 40:
                return self._notice("Invalid preset name (1–40 characters).")
            self._begin_edit()
            self.state["preset"]["name"] = name.strip()
            number = self.state["preset"].get("number", 0)
            if isinstance(number, int) and 0 <= number < len(self.state.get("presets", [])):
                self.state["presets"][number] = name.strip()
            self._commit_edit()
            return self._messages()
        if what == "snapshot":
            index, name = value.get("index"), value.get("name")
            if (isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(self.state["snapshots"])
                    or not isinstance(name, str) or not name.strip() or len(name) > 16):
                return self._notice("Invalid snapshot name.")
            self._begin_edit()
            self.state["snapshots"][index] = name.strip()
            self._commit_edit()
            return self._messages()
        return self._notice("Only preset and snapshot names can be changed in the demo.")

    def _rename_snapshot(self, value: object) -> list[dict]:
        return self._rename(value)

    def _set_tempo(self, value: object) -> list[dict]:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 20 <= value <= 300:
            return self._notice("Invalid tempo: use a value between 20 and 300 BPM.")
        new_tempo = float(value)
        if self.state.get("tempo") == new_tempo:
            return self._messages()
        self._begin_edit()
        self.state["tempo"] = new_tempo
        self._commit_edit()
        return self._messages()

    def _has_split(self, dsp: int) -> bool:
        return any(b.get("id") == "split" and b.get("dsp") == dsp for b in self.state["blocks"])

    def _has_join(self, dsp: int) -> bool:
        return any(b.get("id") == "join" and b.get("dsp") == dsp for b in self.state["blocks"])

    def _topology_word(self, dsp: int) -> str:
        has_b = any(b.get("path") == 1 and str(b.get("id", "")).startswith("block") for b in self.state["blocks"] if b.get("dsp") == dsp)
        has_split = self._has_split(dsp)
        has_join = self._has_join(dsp)
        if not has_b and not has_split and not has_join:
            return "A"
        s = "S" if has_split else ""
        j = "J" if has_join else ""
        return f"{s}AB{j}" if (has_b or has_split or has_join) else "A"

    def _set_split_type(self, value: object) -> list[dict]:
        if not isinstance(value, dict):
            return self._notice("Invalid splitType parameter.")
        dsp, symbol = value.get("dsp"), value.get("symbol")
        if dsp not in (0, 1) or not isinstance(symbol, str) or symbol not in SPLIT_MODELS:
            return self._notice("The split model is not in the catalog.")
        split_block = next((b for b in self.state["blocks"] if b.get("dsp") == dsp and b.get("id") == "split"), None)
        if split_block is None:
            return self._notice("There is no split on this DSP.")
        if split_block["model"] == symbol:
            return self._messages()
        self._begin_edit()
        split_block["model"] = symbol
        # Reset snapshot values for the split node
        for records in self.snapshot_values:
            records[self._identity(split_block)] = {"enabled": True, "values": _defaults(self.catalog.get("models", {}).get(symbol, {}))}
        self._commit_edit()
        return self._messages()

    def _move_split(self, value: object) -> list[dict]:
        if not isinstance(value, dict):
            return self._notice("Invalid moveSplit parameter.")
        dsp, node_id, place = value.get("dsp"), value.get("id"), value.get("place")
        if dsp not in (0, 1) or node_id not in ("split", "join") or isinstance(place, bool) or not isinstance(place, int) or not 0 <= place <= 8:
            return self._notice("Invalid split or mixer position.")
        node = next((b for b in self.state["blocks"] if b.get("dsp") == dsp and b.get("id") == node_id), None)
        if node is None:
            return self._notice(f"Node {node_id} is not in this DSP.")
        if node.get("position") == place:
            return self._messages()
        # Validate: split must stay before join; lane B blocks must stay between them
        split_pos = place if node_id == "split" else next((b["position"] for b in self.state["blocks"] if b.get("dsp") == dsp and b.get("id") == "split"), 0)
        join_pos = place if node_id == "join" else next((b["position"] for b in self.state["blocks"] if b.get("dsp") == dsp and b.get("id") == "join"), 8)
        b_places = [b["position"] for b in self.state["blocks"] if b.get("dsp") == dsp and b.get("path") == 1 and str(b.get("id", "")).startswith("block")]
        if b_places and (split_pos > min(b_places) or join_pos < max(b_places) + 1):
            return self._notice("The split or mixer cannot straddle the lane B blocks.")
        if split_pos >= join_pos:
            return self._notice("The split must stay before the mixer.")
        self._begin_edit()
        node["position"] = place
        self._commit_edit()
        return self._messages()

    def _load_demo_preset(self, value: object) -> list[dict]:
        now = self.state["preset"]["number"]
        if value == "previous":
            number = (now - 1) % 2
        elif value == "next":
            number = (now + 1) % 2
        elif isinstance(value, int) and not isinstance(value, bool):
            number = value
        else:
            return self._notice("Invalid demo preset.")
        if not 0 <= number < 2 or number == now:
            return self._messages()
        self.state = demo_state(self.catalog, number)
        self._attach_side_slots()
        self.snapshot_values = self._make_snapshot_values(self.state["blocks"], len(self.state["snapshots"]))
        self.demo_assignments.clear()
        self._undo.clear()
        self._redo.clear()
        self._sync_selected()
        return self._messages()

    def preset_document(self) -> dict:
        with self._lock:
            identities = {self._identity(block) for block in self.state["blocks"]
                          if str(block.get("id", "")).startswith("block")}
            return {"format": PRESET_FORMAT, "version": 1,
                    "preset": {"name": self.state["preset"]["name"], "tempo": self.state["tempo"]},
                    "blocks": [copy.deepcopy(block) for block in self.state["blocks"] if str(block.get("id", "")).startswith("block")],
                    "snapshots": list(self.state["snapshots"]), "snapshot": self.state["snapshot"],
                    "snapshotValues": [{key: copy.deepcopy(record) for key, record in records.items() if key in identities}
                                       for records in self.snapshot_values],
                    "settings": copy.deepcopy(self.demo_settings),
                    "assignments": {key: copy.deepcopy(value) for key, value in self.demo_assignments.items() if key in identities}}

    def import_native_data(self, data: bytes, filename: str) -> list[dict]:
        suffix = Path(filename).suffix.lower()
        if suffix not in (".hlx", ".hls", ".hlb"):
            return self._notice("Choose a .hlx preset, a .hls setlist or a .hlb bundle.")
        import tempfile
        with tempfile.TemporaryDirectory(prefix="workbench-native-") as folder:
            path = Path(folder) / ("import" + suffix)
            path.write_bytes(data)
            try:
                decoded = helix_native.decode_container(path)
            except helix_native.HelixFormatError as error:
                return self._notice(str(error))
        preset = helix_native.first_preset(decoded["payload"])
        if preset is None:
            return self._notice("The native file holds no usable preset.")
        name = str(preset.get("meta", {}).get("name") or Path(filename).stem)
        self.native_original = decoded["payload"]
        self.native_wrapper = decoded["wrapper"]
        self.state["preset"] = {"setlist": 0, "number": 0, "name": name[:40]}
        self.state["presets"] = [name[:40], "German Lead - Offline Demo"]
        self._sync_selected()
        return self._messages() + [{"type": "notice", "text": f"{filename}: {name} loaded from the native container in a conservative read."}]

    def export_native_data(self, suffix: str = ".hls") -> tuple[str, bytes] | None:
        suffix = suffix.lower()
        if suffix not in (".hlx", ".hls", ".hlb") or self.native_original is None:
            return None
        payload = copy.deepcopy(self.native_original)
        name = str(self.state["preset"].get("name") or "WorkBench Demo")
        if "presets" in payload:
            presets = payload["presets"]
            if presets:
                first = next((preset for preset in presets if isinstance(preset, dict) and preset), None)
                if isinstance(first, dict):
                    first.setdefault("meta", {})["name"] = name[:40]
        elif "setlists" in payload:
            setlists = payload["setlists"]
            if setlists:
                first_setlist = next((setlist for setlist in setlists if isinstance(setlist, dict) and setlist), None)
                if isinstance(first_setlist, dict):
                    presets = first_setlist.get("presets", [])
                    if presets:
                        first = next((preset for preset in presets if isinstance(preset, dict) and preset), None)
                        if isinstance(first, dict):
                            first.setdefault("meta", {})["name"] = name[:40]
        import tempfile
        with tempfile.TemporaryDirectory(prefix="workbench-native-") as folder:
            path = Path(folder) / ("export" + suffix)
            helix_native.encode_container(path, payload, self.native_wrapper, helix_native.SCHEMAS.get(suffix))
            data = path.read_bytes()
        return (name[:40].replace("/", "-") + suffix, data)

    def import_native_data(self, data: bytes, filename: str) -> list[dict]:
        suffix = Path(filename).suffix.lower()
        if suffix not in (".hlx", ".hls", ".hlb"):
            return self._notice("Choose a .hlx preset, a .hls setlist or a .hlb bundle.")
        import tempfile
        with tempfile.TemporaryDirectory(prefix="workbench-native-") as folder:
            path = Path(folder) / ("import" + suffix)
            path.write_bytes(data)
            try:
                decoded = helix_native.decode_container(path)
            except helix_native.HelixFormatError as error:
                return self._notice(str(error))
        preset = helix_native.first_preset(decoded["payload"])
        if preset is None:
            return self._notice("The native file holds no usable preset.")
        name = str(preset.get("meta", {}).get("name") or Path(filename).stem)
        self.native_original = decoded["payload"]
        self.native_wrapper = decoded["wrapper"]
        self.state["preset"] = {"setlist": 0, "number": 0, "name": name[:40]}
        self.state["presets"] = [name[:40], "German Lead - Offline Demo"]
        self._sync_selected()
        return self._messages() + [{"type": "notice", "text": f"{filename}: {name} loaded from the native container in a conservative read."}]

    def export_native_data(self, suffix: str = ".hls") -> tuple[str, bytes] | None:
        suffix = suffix.lower()
        if suffix not in (".hlx", ".hls", ".hlb") or self.native_original is None:
            return None
        payload = copy.deepcopy(self.native_original)
        name = str(self.state["preset"].get("name") or "WorkBench Demo")
        if "presets" in payload:
            presets = payload["presets"]
            first = next((preset for preset in presets if isinstance(preset, dict) and preset), None)
            if isinstance(first, dict):
                first.setdefault("meta", {})["name"] = name[:40]
        elif "setlists" in payload:
            setlists = payload["setlists"]
            first_setlist = next((setlist for setlist in setlists if isinstance(setlist, dict) and setlist), None)
            if isinstance(first_setlist, dict):
                presets = first_setlist.get("presets", [])
                first = next((preset for preset in presets if isinstance(preset, dict) and preset), None)
                if isinstance(first, dict):
                    first.setdefault("meta", {})["name"] = name[:40]
        import tempfile
        with tempfile.TemporaryDirectory(prefix="workbench-native-") as folder:
            path = Path(folder) / ("export" + suffix)
            helix_native.encode_container(path, payload, self.native_wrapper, helix_native.SCHEMAS.get(suffix))
            data = path.read_bytes()
        return (name[:40].replace("/", "-") + suffix, data)

    def import_native_data(self, data: bytes, filename: str) -> list[dict]:
        suffix = Path(filename).suffix.lower()
        if suffix not in (".hlx", ".hls", ".hlb"):
            return self._notice("Choose a .hlx preset, a .hls setlist or a .hlb bundle.")
        import tempfile
        with tempfile.TemporaryDirectory(prefix="workbench-native-") as folder:
            path = Path(folder) / ("import" + suffix)
            path.write_bytes(data)
            try:
                decoded = helix_native.decode_container(path)
            except helix_native.HelixFormatError as error:
                return self._notice(str(error))
        preset = helix_native.first_preset(decoded["payload"])
        if preset is None:
            return self._notice("The native file holds no usable preset.")
        name = str(preset.get("meta", {}).get("name") or Path(filename).stem)
        self.native_original = decoded["payload"]
        self.native_wrapper = decoded["wrapper"]
        self.state["preset"] = {"setlist": 0, "number": 0, "name": name[:40]}
        self.state["presets"] = [name[:40], "German Lead - Offline Demo"]
        self._sync_selected()
        return self._messages() + [{"type": "notice", "text": f"{filename}: {name} loaded from the native container in a conservative read."}]

    def export_native_data(self, suffix: str = ".hls") -> tuple[str, bytes] | None:
        suffix = suffix.lower()
        if suffix not in (".hlx", ".hls", ".hlb") or self.native_original is None:
            return None
        payload = copy.deepcopy(self.native_original)
        name = str(self.state["preset"].get("name") or "WorkBench Demo")
        if "presets" in payload:
            presets = payload["presets"]
            first = next((preset for preset in presets if isinstance(preset, dict) and preset), None)
            if isinstance(first, dict):
                first.setdefault("meta", {})["name"] = name[:40]
        elif "setlists" in payload:
            setlists = payload["setlists"]
            first_setlist = next((setlist for setlist in setlists if isinstance(setlist, dict) and setlist), None)
            if isinstance(first_setlist, dict):
                presets = first_setlist.get("presets", [])
                first = next((preset for preset in presets if isinstance(preset, dict) and preset), None)
                if isinstance(first, dict):
                    first.setdefault("meta", {})["name"] = name[:40]
        import tempfile
        with tempfile.TemporaryDirectory(prefix="workbench-native-") as folder:
            path = Path(folder) / ("export" + suffix)
            helix_native.encode_container(path, payload, self.native_wrapper, helix_native.SCHEMAS.get(suffix))
            data = path.read_bytes()
        return (name[:40].replace("/", "-") + suffix, data)

    def import_document(self, document: object) -> list[dict]:
        with self._lock:
            return self._import_document(document)

    def _import_document(self, document: object) -> list[dict]:
        if not isinstance(document, dict) or document.get("format") != PRESET_FORMAT or document.get("version") != 1:
            return self._notice("Unsupported JSON: import a preset exported by the Workbench demo.")
        preset = document.get("preset")
        name = preset.get("name") if isinstance(preset, dict) else None
        tempo = preset.get("tempo", 112) if isinstance(preset, dict) else 112
        snapshots = document.get("snapshots")
        selected_snapshot = document.get("snapshot", 0)
        raw_blocks = document.get("blocks")
        raw_settings = document.get("settings", {})
        if not isinstance(raw_settings, dict):
            return self._notice("Invalid preset JSON: malformed look preferences.")
        imported_settings = {key: copy.deepcopy(raw_settings[key]) for key in ("floorLook", "presetLooks") if key in raw_settings}
        offered = self._offered_models()
        if (not isinstance(name, str) or not name.strip() or len(name) > 40
                or isinstance(tempo, bool) or not isinstance(tempo, (int, float)) or not math.isfinite(tempo) or not 20 <= tempo <= 300
                or not isinstance(snapshots, list) or not 1 <= len(snapshots) <= 8
                or any(not isinstance(item, str) or not item.strip() or len(item) > 16 for item in snapshots)
                or isinstance(selected_snapshot, bool) or not isinstance(selected_snapshot, int) or not 0 <= selected_snapshot < len(snapshots)
                or not isinstance(raw_blocks, list) or len(raw_blocks) > 16):
            return self._notice("Invalid preset JSON: check the name, tempo, snapshots and blocks.")

        blocks, identities, places = [], set(), set()
        for raw in raw_blocks:
            if not isinstance(raw, dict):
                return self._notice("Invalid preset JSON: malformed block.")
            dsp, ident, model = raw.get("dsp"), raw.get("id"), raw.get("model")
            lane, place, enabled = raw.get("path", 0), raw.get("position"), raw.get("enabled", True)
            slot = raw.get("slot")
            identity = (dsp, ident)
            slot = (dsp, lane, place)
            sample_capture = model in (self.catalog.get("nam") or []) and any(item.get("slot") == raw.get("slot") for item in self.state.get("captures", []))
            sample_ir = model == IR_BLOCK and any(item.get("slot") == raw.get("slot") for item in self.state.get("irs", []))
            model_ok = model in offered or sample_capture or sample_ir
            if (isinstance(dsp, bool) or dsp not in (0, 1) or not isinstance(ident, str) or not re.fullmatch(r"block\d{1,2}", ident)
                    or not model_ok or isinstance(lane, bool) or lane not in (0, 1)
                    or isinstance(place, bool) or not isinstance(place, int) or not 0 <= place <= 7
                    or not isinstance(enabled, bool) or identity in identities or slot in places
                    or (sample_capture or sample_ir) and (isinstance(raw.get("slot"), bool) or not isinstance(raw.get("slot"), int))):
                return self._notice("Invalid preset JSON: block model or position refused.")
            identities.add(identity)
            places.add(slot)
            block = {"dsp": dsp, "id": ident, "model": model, "position": place, "path": lane, "enabled": enabled}
            if sample_capture or sample_ir:
                block["slot"] = raw["slot"]
            version = self._stereo_version(model, raw)             # (its stereo version, for a model that has both)
            if version is not None:
                block["stereo"] = version
            blocks.append(block)
        if any(sum(1 for block in blocks if block["dsp"] == dsp) > 8 for dsp in (0, 1)):
            return self._notice("Invalid preset JSON: at most eight blocks per DSP.")
        for dsp in (0, 1):
            if sum(self._stereo_figure(block["model"], block.get("stereo")) for block in blocks if block["dsp"] == dsp) > 75:
                return self._notice("Invalid preset JSON: the 75-unit DSP budget is exceeded.")
        imported_assignments = self._validate_assignments(blocks, document.get("assignments", {}))
        if imported_assignments is None:
            return self._notice("Invalid preset JSON: controller assignments refused.")

        base = demo_state(self.catalog)
        endpoints = [block for block in base["blocks"] if not str(block.get("id", "")).startswith("block")]
        new_state = demo_state(self.catalog)
        new_state.update(blocks=endpoints + blocks, snapshots=list(snapshots), snapshot=selected_snapshot,
                         tempo=float(tempo), preset={"setlist": 0, "number": 0, "name": name.strip()},
                         presets=[name.strip(), "German Lead - Offline Demo"], undoAt=0, redo=False)
        raw_values = document.get("snapshotValues")
        if raw_values is None:
            new_snapshot_values = self._make_snapshot_values(new_state["blocks"], len(snapshots))
        elif isinstance(raw_values, list) and len(raw_values) == len(snapshots):
            new_snapshot_values = self._make_snapshot_values(new_state["blocks"], len(snapshots))
            for index, source in enumerate(raw_values):
                if not isinstance(source, dict):
                    return self._notice("Invalid preset JSON: malformed snapshot values.")
                for block_key, record in source.items():
                    block = next((item for item in blocks if self._identity(item) == block_key), None)
                    if block is None or not isinstance(record, dict) or not isinstance(record.get("enabled"), bool) or not isinstance(record.get("values"), dict):
                        return self._notice("Invalid preset JSON: a value belongs to an unknown block.")
                    params = {param.get("id"): param for param in self.catalog["models"][block["model"]].get("params", [])}
                    values = {}
                    for key, value in record["values"].items():
                        param = params.get(key)
                        if param is None or isinstance(value, bool) and param.get("kind") != "switch" or not isinstance(value, (int, float, bool)):
                            return self._notice("Invalid preset JSON: parameter value refused.")
                        if isinstance(value, (int, float)) and not isinstance(value, bool):
                            low, high = param.get("min"), param.get("max")
                            if isinstance(low, (int, float)) and isinstance(high, (int, float)) and not low <= value <= high:
                                return self._notice("Invalid preset JSON: parameter out of range.")
                        values[key] = value
                    new_snapshot_values[index][block_key] = {"enabled": record["enabled"], "values": values}
        else:
            return self._notice("Invalid preset JSON: inconsistent snapshot count.")

        self.state, self.snapshot_values = new_state, new_snapshot_values
        self.demo_settings = imported_settings
        self.look = focus_view.look_view(self.demo_settings)
        self.demo_assignments = imported_assignments
        self._attach_side_slots()
        self.state["selected"] = ({"dsp": blocks[0]["dsp"], "id": blocks[0]["id"]} if blocks else None)
        self._undo.clear()
        self._redo.clear()
        self._sync_selected()
        return self._messages()

    def _validate_assignments(self, blocks: list[dict], raw: object) -> dict | None:
        if not isinstance(raw, dict):
            return None
        known = {self._identity(block): block for block in blocks}
        controllers = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 13, 14, 15, 16, 18, 19}
        result = {}
        for identity, assignment in raw.items():
            block = known.get(identity)
            if block is None or not isinstance(assignment, dict):
                return None
            model = self.catalog.get("models", {}).get(block.get("model"), {})
            params = {param.get("id") for param in model.get("params", [])}
            controls_raw = assignment.get("controls", {})
            if not isinstance(controls_raw, dict):
                return None
            controls = {}
            for key, value in controls_raw.items():
                if key not in params or not isinstance(value, dict):
                    return None
                controller = value.get("controller", 19)
                if isinstance(controller, bool) or controller not in controllers:
                    return None
                control = {"controller": controller}
                for field in ("min", "max"):
                    if field in value:
                        number = value[field]
                        if isinstance(number, bool) or not isinstance(number, (int, float)) or not 0 <= number <= 1:
                            return None
                        control[field] = float(number)
                if "cc" in value:
                    cc = value["cc"]
                    if isinstance(cc, bool) or not isinstance(cc, int) or not 0 <= cc <= 127:
                        return None
                    control["cc"] = cc
                controls[key] = control
            foot = assignment.get("footswitch", {})
            if not isinstance(foot, dict):
                return None
            index, color, label, momentary, enabled, cc = (foot.get(key) for key in ("index", "color", "label", "momentary", "enabled", "cc"))
            if index is not None and (isinstance(index, bool) or not isinstance(index, int) or not 1 <= index <= 12):
                return None
            if isinstance(color, bool) or not isinstance(color, int) or color < 0:
                return None
            if not isinstance(label, str) or len(label) > 16 or any(ord(char) < 32 or ord(char) > 126 for char in label):
                return None
            if not isinstance(momentary, bool) or not isinstance(enabled, bool):
                return None
            if isinstance(cc, bool) or not isinstance(cc, int) or not 0 <= cc <= 127:
                return None
            result[identity] = {"dsp": block["dsp"], "id": block["id"], "controls": controls,
                                "footswitch": {"index": index, "color": color, "label": label,
                                               "momentary": momentary, "enabled": enabled, "cc": cc}}
        return result

    def _dsp_state(self) -> list[dict]:
        # (to one decimal, as the Floor's own meter reads: 43.7 of 75, not the sum of the models' float figures)
        return [{"used": round(self._dsp_cost(dsp), 1), "budget": 75, "level": "over" if self._dsp_cost(dsp) > 75 else ""}
                for dsp in (0, 1)]

    def _messages(self) -> list[dict]:
        self.state["topology"] = [self._topology_word(dsp) for dsp in (0, 1)]
        return [{"type": "state", "state": copy.deepcopy(self.state)}, {"type": "dsp", "dsp": self._dsp_state()}]

    @staticmethod
    def _notice(text: str) -> list[dict]:
        return [{"type": "notice", "text": text}]


# ---- the offline Workbench page ---------------------------------------------------------------------------------
# workbench_demo serves workbench.html with the demo's own words and its sample Tone list. Two hosts show it: a plain
# browser (the script below stands in for HX Edit's pane: it makes window.chrome.webview from the server's /api) and the
# Electron app (frontend/src/preload.js is the page's host; only the demo's words and Tone list are added here).

_DEMO_TONE_STYLE = """<style>
    .demo-tone { padding: 22px; color: #eceef2; height: 100%; overflow: auto; }
    .demo-tone h2 { margin: 0 0 6px; font-size: 22px; }
    .demo-tone p { color: #9aa2b4; margin: 0 0 18px; }
    .demo-tones { display: grid; grid-template-columns: repeat(auto-fill, minmax(210px, 1fr)); gap: 10px; }
    .demo-tone-card { padding: 14px; border: 1px solid #2a2e38; border-radius: 8px; background: #14161b; }
    .demo-tone-card b { display: block; margin-bottom: 5px; }
    .demo-tone-card small { display: block; min-height: 34px; color: #8d93a0; }
    .demo-tone-card button { margin: 10px 6px 0 0; padding: 6px 10px; border: 1px solid #343946; border-radius: 5px; }
    .demo-tone-card button:hover { background: #252933; }
    .demo-tone-status { margin-top: 16px; color: #d7ed65; }
    .t3v > .tray { display: none !important; }
</style>
"""

_OFFLINE_BANNER_STYLE = """
<style>
    .app { height: calc(100% - 36px); margin-top: 36px; }
    .demo-banner { position: fixed; z-index: 10000; inset: 0 0 auto; height: 36px; display: flex; align-items: center;
                justify-content: space-between; gap: 12px; padding: 0 12px; background: #17191e; color: #e8eaee;
                border-bottom: 1px solid #343946; box-shadow: 0 2px 8px rgb(0 0 0 / .24); font: 600 11px/1.2 'Segoe UI', sans-serif;
                letter-spacing: 0; white-space: nowrap; }
        .demo-label { min-width: 0; overflow: hidden; color: #b7bdc8; text-overflow: ellipsis; }
        .demo-label::before { content: ''; display: inline-block; width: 6px; height: 6px; margin: 0 8px 1px 0;
                border-radius: 50%; background: #d7ed65; vertical-align: middle; }
        .demo-tools { display: flex; flex: 0 0 auto; gap: 5px; }
        .demo-tools button { padding: 5px 9px; border: 1px solid #343946; border-radius: 4px; background: #20232a;
                color: #f5f6f7; font: 600 11px/1.2 'Segoe UI', sans-serif; letter-spacing: 0; }
        .demo-tools button:hover { border-color: #687344; background: #292d35; }
    @media (max-width: 720px) {
        .app { height: calc(100% - 68px); margin-top: 68px; }
        .demo-banner { height: 68px; align-items: flex-start; flex-direction: column; justify-content: center; gap: 5px; padding: 5px 10px; }
        .demo-tools { max-width: 100%; flex-wrap: wrap; gap: 4px; }
        .demo-tools button { padding: 4px 7px; }
    }
  .tuner-overlay { position: fixed; z-index: 12000; inset: 70px 20px 20px; display: grid; place-items: center;
    background: rgb(12 13 16 / .96); border: 1px solid #2a2e38; border-radius: 8px; }
  .tuner-box { width: min(520px, calc(100vw - 40px)); text-align: center; }
  .tuner-note { min-height: 132px; display: grid; place-items: center; font: 700 96px/1 'Segoe UI Variable',sans-serif; }
  .tuner-readout { color: #9aa2b4; font: 500 18px/1.4 'Segoe UI',sans-serif; }
  .tuner-actions { display: flex; justify-content: center; gap: 8px; margin-top: 20px; }
</style>
"""

# What both hosts add to the page: the sample Tone list in place of the TONE3000 pane. `host` is the page's host
# (window.chrome.webview), set by the host script. Focus Mode's switch stays live: it leads to the Focus view (/focus).
_DEMO_HELPERS_JS = r"""
    const renderOfflineTone = () => {
        const web = document.querySelector('#vbody .t3web');
        if (!web || web.dataset.offlineTone === 'ready') return;
        web.dataset.offlineTone = 'ready';
        const page = document.createElement('section'); page.className = 'demo-tone';
        const heading = document.createElement('h2'); heading.textContent = 'TONE3000 · demo selection';
        const intro = document.createElement('p'); intro.textContent = 'Three sample captures to assign to the selected block. Visual preview only: no audio and no network.';
        const cards = document.createElement('div'); cards.className = 'demo-tones';
        const status = document.createElement('div'); status.className = 'demo-tone-status'; status.setAttribute('role', 'status');
        const samples = [
            {slot: 1, name: 'Brit Gold Demo', detail: 'Amp · crunchy British combo'},
            {slot: 2, name: 'US Deluxe Demo', detail: 'Amp · clean American vintage'},
            {slot: 3, name: 'Warm Bass Demo', detail: 'Amp · round studio bass'}
        ];
        for (const sample of samples) {
            const card = document.createElement('article'); card.className = 'demo-tone-card';
            const name = document.createElement('b'); name.textContent = sample.name;
            const detail = document.createElement('small'); detail.textContent = sample.detail;
            const preview = document.createElement('button'); preview.type = 'button'; preview.textContent = 'Preview';
            preview.onclick = () => { status.textContent = 'Visual preview only: no sound in the offline demo.'; };
            const use = document.createElement('button'); use.type = 'button'; use.textContent = 'Assign to block';
            use.onclick = () => { if (host) host.postMessage(JSON.stringify({name: 'demoTone', value: {slot: sample.slot}})); };
            card.append(name, detail, preview, use); cards.append(card);
        }
        page.append(heading, intro, cards, status); web.replaceChildren(page);
    };
"""


def _offline_script(label_text: str = "OFFLINE DEMO · NO AUDIO · NO CONNECTION OR FLOOR SAVE") -> str:
    """The page's host in a plain browser: window.chrome.webview, file inputs for the library's choose requests, the
    demo's Tuner and the banner with the demo's own tools (the Electron app puts these in its preload and menus).
    label_text: what the banner says; a live session names its unit instead (LIVE_LABEL_TEXT)."""
    return r"""
(() => {
  const listeners = new Set();
    let actionQueue = Promise.resolve();
    // (the page's own receive, for the host's notices: the Workbench's or Focus view's)
    const notify = message => { const receive = window.workbenchReceive || window.focusReceive; if (receive) receive(message); };
    const deliver = messages => messages.forEach(data => {
        if (data && data.type === 'demoNavigate') { window.location.href = data.href; return; }   // (/focus, or back)
        if (data && data.type === 'state') window.__demoState = data.state;
        listeners.forEach(callback => callback({data}));
    });
    const send = (path, body) => fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)})
        .then(response => response.json()).then(messages => { deliver(messages); return messages; });
    let namInput = null, folderInput = null, pictureInput = null;
    const uploadNamFiles = files => {
        actionQueue = actionQueue.then(async () => {
            for (const file of files) {
                if (!file.name.toLowerCase().endsWith('.nam')) continue;
                const name = file.webkitRelativePath || file.name;
                const response = await fetch('/api/library/import?name=' + encodeURIComponent(name), {
                    method: 'POST', headers: {'Content-Type': 'application/octet-stream'}, body: file
                });
                deliver(await response.json());
            }
        }).catch(() => notify({type: 'notice', text: 'Could not import the NAM file into the demo.'}));
    };
    const chooseDemoFile = request => {
        if (!request || request.name !== 'choose') return false;
        const choice = request.value || {};
        if (choice.kind === 'nam') { if (namInput) namInput.click(); return true; }
        if (choice.kind === 'namFolder') { if (folderInput) folderInput.click(); return true; }
        if (choice.kind === 'picture') {
            if (pictureInput) { pictureInput.dataset.captureId = choice.id || ''; pictureInput.click(); }
            return true;
        }
        if (choice.kind === 'export' && /^[0-9a-f]{64}$/.test(String(choice.id || ''))) {
            const link = document.createElement('a'); link.href = '/api/library/' + choice.id + '.nam';
            link.download = 'hx-demo-capture.nam'; link.click(); return true;
        }
        notify({type: 'notice', text: 'File dialogs are not available in this view.'});
        return true;
    };
    const uploadDemoPicture = async file => {
        const bytes = new Uint8Array(await file.arrayBuffer()); let binary = '';
        for (let offset = 0; offset < bytes.length; offset += 32768) binary += String.fromCharCode(...bytes.subarray(offset, offset + 32768));
        await send('/api/library/picture', {id: pictureInput.dataset.captureId, data: btoa(binary)});
    };
    const startTuner = () => {
        const existing = document.getElementById('demo-tuner');
        if (existing) { existing.remove(); return; }
        const overlay = document.createElement('div'); overlay.id = 'demo-tuner'; overlay.className = 'tuner-overlay';
        const box = document.createElement('div'); box.className = 'tuner-box';
        const title = document.createElement('h2'); title.textContent = 'Microphone tuner';
        const note = document.createElement('div'); note.className = 'tuner-note'; note.textContent = '—';
        const readout = document.createElement('div'); readout.className = 'tuner-readout'; readout.textContent = 'Microphone permission needed';
        const actions = document.createElement('div'); actions.className = 'tuner-actions';
        const close = document.createElement('button'); close.className = 'btn'; close.textContent = 'Close';
        close.onclick = () => { overlay.remove(); if (window.__demoTunerStop) window.__demoTunerStop(); };
        actions.append(close); box.append(title, note, readout, actions); overlay.append(box); document.body.append(overlay);
        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
            readout.textContent = 'No microphone available in this browser'; return;
        }
        navigator.mediaDevices.getUserMedia({audio:{echoCancellation:false,noiseSuppression:false,autoGainControl:false}}).then(stream => {
            const context = new (window.AudioContext || window.webkitAudioContext)();
            const analyser = context.createAnalyser(); analyser.fftSize = 4096;
            context.createMediaStreamSource(stream).connect(analyser);
            const buffer = new Float32Array(analyser.fftSize);
            let frame = 0;
            const stop = () => { stream.getTracks().forEach(track => track.stop()); context.close(); cancelAnimationFrame(frame); };
            window.__demoTunerStop = stop;
            const names = ['C','C#','D','D#','E','F','F#','G','G#','A','A#','B'];
            const detect = input => {
                let rms = 0; for (let i=0;i<input.length;i++) rms += input[i]*input[i];
                rms = Math.sqrt(rms/input.length); if (rms < 0.01) return null;
                let size=input.length, bestOffset=-1, bestCorrelation=0, lastCorrelation=1;
                for (let offset=32;offset<size/2;offset++) {
                    let correlation=0; for (let i=0;i<size/2;i++) correlation += input[i]*input[i+offset];
                    correlation /= size/2;
                    if (correlation > bestCorrelation && correlation > lastCorrelation) { bestCorrelation=correlation; bestOffset=offset; }
                    if (correlation < lastCorrelation) bestCorrelation = correlation;
                    lastCorrelation=correlation;
                }
                if (bestOffset < 0) return null;
                const frequency=context.sampleRate/bestOffset;
                if (frequency < 50 || frequency > 1500) return null;
                const midi=69+12*Math.log2(frequency/440), rounded=Math.round(midi);
                const cents=Math.round((midi-rounded)*100);
                return {name:names[(rounded%12+12)%12], octave:Math.floor(rounded/12)-1, frequency,cents};
            };
            const update = () => {
                analyser.getFloatTimeDomainData(buffer);
                const found=detect(buffer);
                if (found) {
                    note.textContent=found.name+(found.octave>=0?found.octave:'');
                    readout.textContent=found.frequency.toFixed(1)+' Hz · '+(found.cents>=0?'+'+found.cents:found.cents)+' cents';
                    note.style.color=Math.abs(found.cents)<=5?'#d7ed65':Math.abs(found.cents)<=15?'#f0c94a':'#eceef2';
                } else { note.textContent='—'; readout.textContent='Play a note'; note.style.color='#eceef2'; }
                frame=requestAnimationFrame(update);
            }; update();
        }).catch(() => { readout.textContent='Microphone refused or unavailable'; });
    };
""" + _DEMO_HELPERS_JS + r"""
  const webview = {
    addEventListener(type, callback) { if (type === 'message') listeners.add(callback); },
    postMessage(raw) {
      let request;
      try { request = typeof raw === 'string' ? JSON.parse(raw) : raw; }
      catch (_) { return; }
            if (chooseDemoFile(request)) return;
            actionQueue = actionQueue.then(() => send('/api/action', request))
        .catch(() => notify({type: 'notice', text: 'The local demo server is not responding.'}));
    }
  };
  const host = webview;
  window.chrome = window.chrome || {};
  window.chrome.webview = webview;
  document.addEventListener('DOMContentLoaded', () => {
    const banner = document.createElement('div');
    banner.className = 'demo-banner';
        const label = document.createElement('span');
        label.className = 'demo-label';
        label.textContent = __BANNER_LABEL__;
        const tools = document.createElement('span');
        tools.className = 'demo-tools';
        const file = document.createElement('input');
        file.type = 'file'; file.accept = '.json,application/json'; file.hidden = true;
        const nativeFile = document.createElement('input');
        nativeFile.type = 'file'; nativeFile.accept = '.hlx,.hls,.hlb'; nativeFile.hidden = true;
        const button = (text, action) => { const item = document.createElement('button'); item.type = 'button'; item.textContent = text; item.onclick = action; return item; };
            const downloadPreset = () => {
                const link = document.createElement('a');
                link.href = '/api/preset.json'; link.download = 'hx-edit-unbound-demo.json'; link.click();
                notify({type: 'notice', text: 'Preset JSON downloaded; nothing is sent to the Floor.'});
            };
            tools.append(button('Tuner', startTuner),
                         button('Import NAM', () => namInput.click()),
                         button('Open HLS/HLB', () => nativeFile.click()),
                         button('Import JSON', () => file.click()),
                         button('Export HLS · demo', async () => {
                             try {
                                 const response = await fetch('/api/native/export.hls');
                                 if (!response.ok) { deliver(await response.json()); return; }
                                 const link = document.createElement('a');
                                 link.href = URL.createObjectURL(await response.blob());
                                 link.download = 'hx-edit-unbound-demo.hls'; link.click();
                                 URL.revokeObjectURL(link.href);
                             } catch (_) { notify({type: 'notice', text: 'Could not export the demo HLS.'}); }
                         }));
            const saveButton = document.getElementById('save');
            if (saveButton) {
                saveButton.title = 'Download the demo preset as JSON';
                saveButton.addEventListener('click', event => { event.preventDefault(); event.stopImmediatePropagation(); downloadPreset(); }, true);
            }
            document.addEventListener('keydown', event => {
                if ((event.ctrlKey || event.metaKey) && !event.shiftKey && !event.altKey && String(event.key).toLowerCase() === 's') {
                    event.preventDefault(); event.stopImmediatePropagation(); downloadPreset();
                }
            }, true);
        file.onchange = async () => {
            const selected = file.files && file.files[0]; file.value = '';
            if (!selected) return;
            try {
                const document = JSON.parse(await selected.text());
                const messages = await send('/api/preset', document);
                if (messages.some(message => message.type === 'notice')) return;
                notify({type: 'notice', text: 'Preset JSON loaded into the demo memory.'});
            } catch (_) { notify({type: 'notice', text: 'Import refused: the JSON file is not valid.'}); }
        };
        namInput = document.createElement('input'); namInput.type = 'file'; namInput.accept = '.nam'; namInput.multiple = true; namInput.hidden = true;
        folderInput = document.createElement('input'); folderInput.type = 'file'; folderInput.accept = '.nam'; folderInput.multiple = true;
        folderInput.setAttribute('webkitdirectory', ''); folderInput.hidden = true;
        pictureInput = document.createElement('input'); pictureInput.type = 'file'; pictureInput.accept = 'image/png'; pictureInput.hidden = true;
        namInput.onchange = () => { const files = Array.from(namInput.files || []); namInput.value = ''; uploadNamFiles(files); };
        folderInput.onchange = () => { const files = Array.from(folderInput.files || []); folderInput.value = ''; uploadNamFiles(files); };
        pictureInput.onchange = async () => {
            const selected = pictureInput.files && pictureInput.files[0]; pictureInput.value = '';
            if (!selected) return;
            try { await uploadDemoPicture(selected); }
            catch (_) { notify({type: 'notice', text: 'Could not import the temporary PNG.'}); }
        };
        nativeFile.onchange = async () => {
            const selected = nativeFile.files && nativeFile.files[0]; nativeFile.value = '';
            if (!selected) return;
            try {
                const response = await fetch('/api/native/import?name=' + encodeURIComponent(selected.name), {
                    method: 'POST', headers: {'Content-Type': 'application/octet-stream'}, body: selected
                });
                const messages = await response.json();
                deliver(messages);
            } catch (_) { notify({type: 'notice', text: 'Could not import the native Helix file.'}); }
        };
        banner.append(label, tools, file, nativeFile);
        document.body.append(namInput, folderInput, pictureInput);
    document.body.prepend(banner);
        const navObserver = new MutationObserver(() => { renderOfflineTone(); });
        navObserver.observe(document.body, {childList: true, subtree: true});
        renderOfflineTone();
        fetch('/api/boot').then(response => response.json()).then(deliver)
            .catch(() => { label.textContent = __BANNER_ERROR__; });
  });
})();
""".replace("__BANNER_LABEL__", json.dumps(label_text)).replace("__BANNER_ERROR__", json.dumps(label_text.split("·")[0].strip() + " · CATALOG LOAD ERROR"))


def _embedded_script() -> str:
    """The page inside the Electron app: frontend/src/preload.js has already made the host (window.chrome.webview). Here
    only the sample Tone list is added: no banner, no file inputs, no Tuner of its own (the page has one)."""
    return r"""
(() => {
  const host = window.chrome && window.chrome.webview;
""" + _DEMO_HELPERS_JS + r"""
  document.addEventListener('DOMContentLoaded', () => {
    const navObserver = new MutationObserver(() => { renderOfflineTone(); });
    navObserver.observe(document.body, {childList: true, subtree: true});
    renderOfflineTone();
  });
})();
"""


def _demo_source(source: str) -> str:
    """workbench.html as the offline Workbench shows it: the same page, with the demo's own words (nothing is on the
    Floor) and its own sample Tone list (there is no TONE3000 pane to load the site in). The script insertion point is
    left for the caller."""
    old_pages = "const OLD_PAGES = new Set(['tone']);"
    if source.count(old_pages) != 1:
        raise ValueError("Could not find the TONE3000 host switch.")
    source = source.replace(old_pages, "const OLD_PAGES = new Set();", 1)
    source = source.replace("The captures on the Floor: drag one onto the chain", "Demo NAM captures: drag one onto the chain")
    source = source.replace("No captures on the Floor yet. Add some with the NAM library (in the rail).", "No demo captures are loaded yet.")
    source = source.replace("The Floor's IRs (without the captures' slots): drag one onto the chain", "Demo IR slots: drag one onto the chain")
    source = source.replace("No IRs on the Floor besides the captures. Import IRs on HX Edit's own screen (its IR list).", "No demo IR slots are loaded yet.")
    source = source.replace("all.length + ' on the Floor'", "all.length + ' in the demo'")
    source = source.replace("On the Floor and in Focus Mode", "Visible in this demo")
    source = source.replace("el('h5', '', 'On the Floor')", "el('h5', '', 'In demo memory')")
    source = source.replace("verified ? 'Use on the selected block' : 'Put on the Floor'", "verified ? 'Use on selected block' : 'Add to demo chain'")
    source = source.replace("trial ? 'End preview' : 'Preview'", "trial ? 'End preview' : 'Preview (no audio)'")
    source = source.replace("sub: 'Find captures and send them to the Floor'", "sub: 'Offline sample tones; no audio'")
    click_rule = "if (!block || !isChain(block) || !kind.fits(block)) { toast(kind.select); return; }"
    if source.count(click_rule) != 1:
        raise ValueError("Could not find the drawer click rule.")
    source = source.replace("if (!block || !isChain(block) || !kind.fits(block)) { toast(kind.select); return; }",
                            "if (!block || !isChain(block)) { toast(kind.select); return; }", 1)
    source = source.replace("'On the Floor'", "'In this demo'")
    source = source.replace("'Put on the Floor'", "'Add to demo chain'")
    source = source.replace("'Save for the Floor'", "'Keep in demo session'")
    source = source.replace("Every capture you have, on the Floor or only on this PC", "Offline captures and IRs in demo memory")
    source = source.replace("Floor slots", "Demo slots")
    source = source.replace("Floor · slot ", "Demo · slot ")
    source = source.replace("On the Floor: slot ", "In demo: slot ")
    source = source.replace("Remove from Floor", "Remove from demo")
    source = source.replace("Versions \u00b7 Put on the Floor uses the ticked one", "Versions \u00b7 demo uses the selected one")
    source = source.replace("Put on the Floor uses the original", "Demo uses the original")
    source = source.replace("verified ? 'Use on the selected block' : 'Put on the Floor'", "verified ? 'Use on selected block' : 'Add to demo chain'")
    source = source.replace("Captures and IRs share the Floor’s 128 IR slots.", "Captures and IRs share 128 demo slots.")
    return source


def _with_demo_script(source: str, style: str, script: str) -> str:
    marker = "<script>\n'use strict';"
    if source.count(marker) != 1:
        raise ValueError("Could not find the Workbench script insertion point.")
    source = source.replace("</head>", style + "</head>", 1)
    return source.replace(marker, "<script>\n" + script + "\n'use strict';", 1)


def offline_page(source: str) -> str:
    """The page in a plain browser: workbench_demo's own script is the page's host, with the demo's banner and tools."""
    return _with_demo_script(_demo_source(source), _DEMO_TONE_STYLE + _OFFLINE_BANNER_STYLE, _offline_script())


def embedded_page(source: str) -> str:
    """The page in the Electron app: frontend/src/preload.js is the page's host, and the app's own menus are its tools."""
    return _with_demo_script(_demo_source(source), _DEMO_TONE_STYLE, _embedded_script())


def live_page(source: str, embedded: bool = False) -> str:
    """The page with a Helix on USB: the unit's own preset, the real words (nothing is demoed), and a banner naming
    the unit and the preset the edit buffer holds. In a plain browser the offline host script stands in for the
    desktop app's preload; the Electron app's own preload is the host."""
    script = (_embedded_script() if embedded else _offline_script(LIVE_LABEL_TEXT)) + _LIVE_BANNER_JS
    return _with_demo_script(source, _DEMO_TONE_STYLE + _LIVE_BANNER_STYLE, script)


def live_focus_page(source: str, embedded: bool = False) -> str:
    """Focus view with a Helix on USB: the same live session behind it as the Workbench."""
    script = _embedded_script() if embedded else _offline_script(LIVE_LABEL_TEXT)
    return _with_demo_script(source, _LIVE_BANNER_STYLE, script + _LIVE_BANNER_JS)


def offline_focus_page(source: str) -> str:
    """Focus view in a plain browser: Focus Mode's own page (focus_view.html), with the demo's host and banner. It is
    the same demo session as the Workbench: the preset, the block you picked and the undo history are the same."""
    return _with_demo_script(source, _OFFLINE_BANNER_STYLE, _offline_script())


def embedded_focus_page(source: str) -> str:
    """Focus view in the Electron app: frontend/src/preload.js is the page's host, nothing is added."""
    return source


# ---- the live Workbench page (a Helix on USB: floor_live.LiveSession) --------------------------------------------
# The same page, with the unit's own words (nothing is demoed) and a banner naming the unit and the preset the edit
# buffer holds. It reads /api/live, which floor_live.LiveSession.device_status answers.
LIVE_LABEL_TEXT = "LIVE · HELIX ON USB · READING THE EDIT BUFFER…"
_LIVE_BANNER_STYLE = """
<style>
    .app { height: calc(100% - 36px); margin-top: 36px; }
    .live-banner { position: fixed; z-index: 10000; inset: 0 0 auto; height: 36px; display: flex; align-items: center;
                gap: 10px; padding: 0 12px; background: #101a12; color: #e8eaee; border-bottom: 1px solid #2f4a33;
                font: 600 11px/1.2 'Segoe UI', sans-serif; letter-spacing: 0; white-space: nowrap;
                box-shadow: 0 2px 8px rgb(0 0 0 / .24); }
        .live-label { min-width: 0; overflow: hidden; color: #cfe7d2; text-overflow: ellipsis; }
        .live-label::before { content: ''; display: inline-block; width: 6px; height: 6px; margin: 0 8px 1px 0;
                border-radius: 50%; background: #5fd07a; vertical-align: middle; }
        .live-label.offline::before { background: #d7ed65; }
    @media (max-width: 720px) { .app { height: calc(100% - 68px); margin-top: 68px; }
        .live-banner { height: 68px; align-items: flex-start; flex-direction: column; justify-content: center; padding: 5px 10px; } }
</style>
"""

_LIVE_BANNER_JS = r"""
    const liveBanner = () => {
        // (a plain browser already has the offline script's own banner: only its label changes; the desktop app's page
        // has none, so the live banner is made here)
        let label = document.querySelector('.live-banner .live-label') || document.querySelector('.demo-banner .demo-label');
        if (!label) {
            const banner = document.createElement('div');
            banner.className = 'live-banner';
            label = document.createElement('span');
            label.className = 'live-label';
            label.textContent = 'HELIX · reading the edit buffer…';
            banner.append(label);
            document.body.prepend(banner);
        }
        const loadState = () => {
            const receive = window.workbenchReceive || window.focusReceive;
            if (typeof receive !== 'function') { window.location.reload(); return; }
            fetch('/api/boot').then(response => response.json()).then(messages => {
                for (const message of Array.isArray(messages) ? messages : []) receive(message);
            }).catch(() => { window.location.reload(); });
        };
        const refresh = () => fetch('/api/live').then(response => response.json()).then(status => {
            if (status && status.live) {
                label.className = 'live-label';
                label.textContent = `LIVE · ${status.model || 'Helix'} · setlist ${(status.setlist || 0) + 1} preset ${(status.preset || 0) + 1}`
                    + ` · ${status.name || '(unnamed)'}${status.modified ? ' · edited' : ''}`;
                if (status.changed) loadState();             // (the unit's own preset switch or knob move: catch up)
            } else {
                label.className = 'live-label offline';
                label.textContent = `NOT CONNECTED${status && status.error ? ' · ' + status.error : ''}`;
            }
        }).catch(() => { label.className = 'live-label offline'; label.textContent = 'NOT CONNECTED · the unit is not answering'; });
        refresh();
        setInterval(refresh, 5000);
    };
    document.addEventListener('DOMContentLoaded', liveBanner);
"""


class DemoServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, session: DemoSession, asset_folders: dict[str, Path], embedded: bool = False,
                 live: bool = False):
        self.session = session
        self.asset_folders = asset_folders
        # (embedded: the desktop app serves the page: its preload script is the page's host, with no browser banner)
        self.embedded = embedded
        # (live: the session is a Helix on USB, floor_live.LiveSession; the page shows the unit's own words and a banner)
        self.live = live
        super().__init__(address, DemoHandler)


def _live_status(server: "DemoServer") -> dict:
    """What the live banner asks for: the unit and its preset when the session is live, else why it is not.
    A live session's `changed` flag asks the banner to load the page's fresh state after a unit-side change."""
    status = getattr(server.session, "device_status", None)
    if callable(status):
        return status()
    return {"live": False, "error": getattr(server, "live_error", "") or "no Helix answered on USB"}


DemoServer.live_status = lambda self: _live_status(self)


class DemoHandler(BaseHTTPRequestHandler):
    server: DemoServer

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/workbench.html"):
            source = (UI / "workbench.html").read_text(encoding="utf-8")
            if self.server.live:
                page = live_page(source, self.server.embedded)
            else:
                page = embedded_page(source) if self.server.embedded else offline_page(source)
            self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")
        elif path in ("/focus", "/focus_view.html"):
            source = (UI / "focus_view.html").read_text(encoding="utf-8")
            if self.server.live:
                page = live_focus_page(source, self.server.embedded)
            else:
                page = embedded_focus_page(source) if self.server.embedded else offline_focus_page(source)
            self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")
        elif path == "/api/boot":
            self._json(200, self.server.session.boot_messages())
        elif path == "/api/live":
            self._json(200, self.server.live_status())
        elif path == "/api/preset":
            self._json(200, self.server.session.preset_document())
        elif path == "/api/preset.json":
            self._json(200, self.server.session.preset_document(), attachment="hx-edit-unbound-demo.json")
        elif path == "/api/native/export.hls":
            found = self.server.session.export_native_data(".hls")
            if found is None:
                self._json(409, DemoSession._notice("Import a native HLS, HLB or HLX file first, before the conservative export."))
            else:
                filename, data = found
                self._send(200, data, "application/octet-stream", attachment=filename)
        elif re.fullmatch(r"/api/library/[0-9a-f]{64}\.nam", path):
            identity = path.rsplit("/", 1)[-1][:-4]
            found = self.server.session.export_nam_data(identity)
            if found is None:
                self._send(404, b"Not found", "text/plain; charset=utf-8")
            else:
                filename, data = found
                self._send(200, data, "application/octet-stream", attachment=filename)
        elif path.startswith("/assets/"):
            self._asset(path)
        else:
            self._static(path)

    def do_POST(self):
        parsed = urlparse(self.path)
        route = parsed.path
        if route == "/api/native/import":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 16 * 1024 * 1024:
                    raise ValueError("invalid native size")
                data = self.rfile.read(length)
                filename = parse_qs(parsed.query).get("name", ["preset.hls"])[0]
            except ValueError:
                self._json(400, DemoSession._notice("Invalid or oversized Helix container."))
                return
            self._json(200, self.server.session.import_native_data(data, filename))
            return
        if route == "/api/library/import":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 64 * 1024 * 1024:
                    raise ValueError("invalid NAM size")
                data = self.rfile.read(length)
                filename = parse_qs(parsed.query).get("name", ["capture.nam"])[0]
            except ValueError:
                self._json(400, DemoSession._notice("Invalid or oversized NAM file."))
                return
            self._json(200, self.server.session.import_nam_data(data, filename))
            return
        if route == "/api/library/picture":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 6 * 1024 * 1024:
                    raise ValueError("invalid picture size")
                request = json.loads(self.rfile.read(length))
            except (ValueError, json.JSONDecodeError):
                self._json(400, DemoSession._notice("Invalid image."))
                return
            self._json(200, self.server.session.import_demo_picture(request))
            return
        if route not in ("/api/action", "/api/preset"):
            self._send(404, b"Not found", "text/plain; charset=utf-8")
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            limit = 2 * 1024 * 1024 if route == "/api/preset" else 65536
            if not 0 < length <= limit:
                raise ValueError("invalid request size")
            request = json.loads(self.rfile.read(length))
        except (ValueError, json.JSONDecodeError):
            self._json(400, DemoSession._notice("Invalid demo request."))
            return
        messages = self.server.session.import_document(request) if route == "/api/preset" else self.server.session.handle(request)
        self._json(200, messages)

    def _asset(self, url_path: str):
        parts = url_path.split("/", 3)
        if len(parts) != 4:
            self._send(404, b"Not found", "text/plain; charset=utf-8")
            return
        folder = self.server.asset_folders.get(parts[2])
        self._serve_file(folder, parts[3])

    def _static(self, url_path: str):
        self._serve_file(UI, url_path.lstrip("/"))

    def _serve_file(self, folder: Path | None, relative: str):
        if folder is None:
            self._send(404, b"Not found", "text/plain; charset=utf-8")
            return
        path = (folder / unquote(relative)).resolve()
        try:
            path.relative_to(folder.resolve())
        except ValueError:
            self._send(404, b"Not found", "text/plain; charset=utf-8")
            return
        if not path.is_file():
            self._send(404, b"Not found", "text/plain; charset=utf-8")
            return
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if content_type in ("text/javascript", "application/javascript"):
            content_type = "text/javascript"
        self._send(200, path.read_bytes(), f"{content_type}; charset=utf-8" if content_type.startswith("text/") else content_type)

    def _json(self, status: int, value, attachment: str | None = None):
        self._send(status, json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8"),
                   "application/json; charset=utf-8", attachment=attachment)

    def _send(self, status: int, body: bytes, content_type: str, attachment: str | None = None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if attachment:
            filename = re.sub(r"[^A-Za-z0-9._ -]", "_", Path(attachment).name)
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Content-Security-Policy", "default-src 'self' data:; connect-src 'self'; img-src 'self' data: blob:; media-src 'none'; object-src 'none'; frame-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; font-src 'self' data:")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        return


def make_catalog(resources: Path) -> tuple[dict, dict[str, Path]]:
    found = focus_view.catalog(resources, {})
    found.update(workbench.extras(resources))
    folders = focus_view.art_folders(resources, {})
    return localize_asset_urls(found), folders


def create_server(resources: Path, port: int = 0, *, embedded: bool = False, live: bool = False) -> DemoServer:
    """The Workbench's local server on 127.0.0.1:port (0: any free port), with the catalog HX Edit's own files make.
    embedded: the desktop app (frontend/src/main.js) is the host and its preload script the page's window.chrome.webview.
    live: the session is the Helix on USB (floor_live.LiveSession); when no unit answers (or HX Edit holds its USB
    interface) the demo session stands in and the banner says why."""
    catalog, folders = make_catalog(resources)
    session, error = DemoSession(catalog), ""
    if live:
        import floor_live
        try:
            session = floor_live.LiveSession(catalog, resources)
        except Exception as failure:                                  # (no unit, HX Edit holding the interface, …)
            error = str(failure)
            session = DemoSession(catalog)
    server = DemoServer(("127.0.0.1", port), session, folders, embedded=embedded, live=live)
    server.live_error = error
    return server


# The desktop app reads this line on stdout to learn the address it listens on (frontend/src/backend.js).
READY_PREFIX = "HX_EDIT_UNBOUND_READY "


def _stop_when_stdin_closes(server: DemoServer) -> None:
    """The desktop app holds this process's stdin open while it runs: when that closes (the app quit or crashed), stop
    serving instead of being left listening on a port nobody knows."""
    try:
        sys.stdin.buffer.read()
    except (OSError, ValueError):
        pass
    server.shutdown()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Open the HX Edit Unbound Workbench in an offline browser demo.")
    parser.add_argument("--resources", help="HX Edit 3.82 res folder; discovered automatically when omitted")
    parser.add_argument("--port", type=int, default=0, help="local port (default: choose an available port)")
    parser.add_argument("--no-browser", action="store_true", help="serve the demo without opening a browser")
    parser.add_argument("--electron", action="store_true",
                        help="serve the desktop app's page, print one ready line on stdout and stop when stdin closes")
    parser.add_argument("--live", action="store_true",
                        help="serve the Helix on USB (floor_live.LiveSession) instead of the demo preset; HX Edit must be closed")
    args = parser.parse_args(argv)
    resources = find_resources(args.resources)
    if resources is None:
        parser.error("HX Edit resources were not found; pass --resources PATH_TO_RES")
    try:
        server = create_server(resources, args.port, embedded=args.electron, live=args.live)
    except (OSError, ValueError, KeyError) as error:
        parser.error(f"could not build the local demo catalog: {error}")
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    if args.electron:
        print(READY_PREFIX + json.dumps({"url": url, "port": server.server_address[1]}), flush=True)
        if args.live and server.live_error:
            print(f"live session unavailable: {server.live_error}", file=sys.stderr, flush=True)
        threading.Thread(target=_stop_when_stdin_closes, args=(server,), daemon=True).start()
    else:
        print(f"Workbench demo: {url}")
        print("Offline and in-memory only. Stop with Ctrl+C.")
        if not args.no_browser:
            webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping the offline demo.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
