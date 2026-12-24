import unittest

import contextlib
import json
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

import msgpack

import workbench_demo


def catalog():
    return {
        "models": {
            "HD2_In": {"name": "Input", "params": []},
            "HD2_Out": {"name": "Output", "params": []},
            "HD2_AmpUSDeluxeVib": {"name": "US Deluxe Vib", "key": "amp", "bypass": True, "params": [
                {"id": "Drive", "default": 0.5, "min": 0.0, "max": 10.0}]},
            "HD2_AmpPlacaterClean": {"name": "Placater Clean", "key": "amp", "bypass": True, "params": [
                {"id": "Drive", "default": 1.0, "min": 0.0, "max": 10.0}]},
            "HD2_Cab1x12USDeluxe": {"name": "1x12 US Deluxe", "key": "cab", "params": []},
            "HD2_DelaySimpleDelay": {"name": "Simple Delay", "key": "delay", "params": []},
            "HD2_ReverbPlate": {"name": "Plate", "key": "reverb", "params": []},
            "HD2_AmpNAMLite": {"name": "NAM A2 Lite", "key": "amp", "bypass": True, "params": []},
            "HD2_ImpulseResponse1024": {"name": "IR 1024", "key": "ir", "params": []},
        },
        "nam": ["HD2_AmpNAMLite"],
        "loads": {"HD2_AmpUSDeluxeVib": 22.2, "HD2_AmpPlacaterClean": 26.0,
              "HD2_Cab1x12USDeluxe": 8.0, "HD2_DelaySimpleDelay": 3.32, "HD2_ReverbPlate": 10.0,
              "HD2_AmpNAMLite": 43.0, "HD2_ImpulseResponse1024": 3.0},
        "scenes": {"studio": {"name": "Studio", "pictures": []}},
        "lists": [{"folders": [{"models": ["HD2_AmpUSDeluxeVib", "HD2_AmpPlacaterClean", "HD2_Cab1x12USDeluxe",
                            "HD2_DelaySimpleDelay", "HD2_ReverbPlate"]}]}],
    }


class DemoStateTests(unittest.TestCase):
    def test_builds_a_fake_preset_from_catalog_models(self):
        state = workbench_demo.demo_state(catalog())
        self.assertEqual(state["preset"]["name"], "US Deluxe - Offline Demo")
        self.assertEqual(state["selected"], {"dsp": 0, "id": "block0"})
        self.assertEqual([block["model"] for block in state["blocks"] if block["id"].startswith("block")],
                         ["HD2_AmpUSDeluxeVib", "HD2_Cab1x12USDeluxe", "HD2_DelaySimpleDelay", "HD2_ReverbPlate"])

    def test_model_and_parameter_edits_stay_in_memory_and_floor_writes_are_refused(self):
        session = workbench_demo.DemoSession(catalog())
        result = session.handle({"name": "model", "value": {"dsp": 0, "id": "block0", "symbol": "HD2_AmpPlacaterClean"}})
        self.assertEqual(result[0]["type"], "state")
        self.assertEqual(session.state["blocks"][1]["model"], "HD2_AmpPlacaterClean")
        self.assertEqual(session.handle({"name": "set", "value": {"dsp": 0, "id": "block0", "key": "Drive", "value": 7.0}})[0]["type"], "state")
        before = session.state["values"]["Drive"]
        self.assertEqual(session.handle({"name": "floor", "value": {"do": "refresh"}})[0]["type"], "floor")
        for request in ({"name": "save"}, {"name": "floor", "value": {"do": "send"}}, {"name": "tray", "value": {"do": "save"}}):
            self.assertEqual(session.handle(request)[0]["type"], "notice")
            self.assertEqual(session.state["values"]["Drive"], before)

    def test_selecting_a_block_answers_with_its_state_not_a_refusal(self):
        session = workbench_demo.DemoSession(catalog())
        blocks = [block for block in session.state["blocks"] if block["id"].startswith("block")]
        for block in blocks:
            messages = session.handle({"name": "select", "value": {"dsp": block["dsp"], "id": block["id"]}})
            self.assertEqual([message["type"] for message in messages], ["state", "dsp"])
            self.assertEqual(session.state["selected"], {"dsp": block["dsp"], "id": block["id"]})
        self.assertEqual(session.handle({"name": "select", "value": {"dsp": 0, "id": "block99"}})[0]["type"], "notice")

    def test_chain_bypass_snapshots_and_history_are_simulated(self):
        session = workbench_demo.DemoSession(catalog())
        session.handle({"name": "assign", "value": {"dsp": 0, "id": "block0", "field": "controller", "key": "Drive", "value": 1}})
        self.assertEqual(session.state["assign"]["controls"]["Drive"]["controller"], 1)
        session.handle({"name": "undo"})
        self.assertEqual(session.state["assign"]["controls"]["Drive"]["controller"], 19)
        session.handle({"name": "redo"})
        self.assertEqual(session.state["assign"]["controls"]["Drive"]["controller"], 1)

        self.assertEqual(session.handle({"name": "set", "value": {"dsp": 0, "id": "block0", "key": "@enabled", "value": False, "phase": "single"}})[0]["type"], "state")
        self.assertFalse(session.state["blocks"][1]["enabled"])
        session.handle({"name": "undo"})
        self.assertTrue(session.state["blocks"][1]["enabled"])
        session.handle({"name": "redo"})
        self.assertFalse(session.state["blocks"][1]["enabled"])

        start = session.state["values"]["Drive"]
        for phase, value in (("begin", 2.0), ("move", 4.0), ("move", 6.0), ("end", 8.0)):
            session.handle({"name": "set", "value": {"dsp": 0, "id": "block0", "key": "Drive", "value": value, "phase": phase}})
        session.handle({"name": "undo"})
        self.assertEqual(session.state["values"]["Drive"], start)

        before = session.state["values"]["Drive"]
        session.handle({"name": "snapshot", "value": 1})
        self.assertNotEqual(session.state["values"]["Drive"], before)
        session.handle({"name": "snapValue", "value": {"dsp": 0, "id": "block0", "snapshot": 1, "key": "Drive", "value": 9.0}})
        self.assertEqual(session.state["values"]["Drive"], 9.0)

        session.handle({"name": "tempo", "value": 128.0})
        self.assertEqual(session.state["tempo"], 128.0)
        self.assertEqual(session.handle({"name": "tempo", "value": 500})[0]["type"], "notice")
        self.assertEqual(session.state["tempo"], 128.0)

        session.state["topology"] = ["SABJ", "A"]
        session.state["blocks"].append({"dsp": 0, "id": "split", "model": "HD2_AppDSPFlowSplitY", "position": 2, "path": 0, "enabled": True})
        session.state["blocks"].append({"dsp": 0, "id": "join", "model": "HD2_AppDSPFlowJoin", "position": 6, "path": 0, "enabled": True})
        split = session.handle({"name": "splitType", "value": {"dsp": 0, "symbol": "HD2_AppDSPFlowSplitAB"}})
        self.assertEqual(split[0]["type"], "state")
        self.assertEqual(next(block for block in session.state["blocks"] if block["id"] == "split")["model"], "HD2_AppDSPFlowSplitAB")

        result = session.handle({"name": "add", "value": {"dsp": 1, "lane": 0, "place": 0, "symbol": "HD2_DelaySimpleDelay"}})
        self.assertEqual(result[0]["type"], "state")
        added = next(block for block in session.state["blocks"] if block["dsp"] == 1 and block["id"].startswith("block"))
        session.handle({"name": "move", "value": {"dsp": 1, "id": added["id"], "lane": 0, "place": 1}})
        self.assertEqual(next(block for block in session.state["blocks"] if block["id"] == added["id"] and block["dsp"] == 1)["position"], 1)
        session.handle({"name": "remove", "value": {"dsp": 1, "id": added["id"]}})
        self.assertFalse(any(block["dsp"] == 1 and block["id"].startswith("block") for block in session.state["blocks"]))

    def test_demo_json_round_trips_and_rejects_unknown_models(self):
        session = workbench_demo.DemoSession(catalog())
        session.handle({"name": "set", "value": {"dsp": 0, "id": "block0", "key": "Drive", "value": 6.5}})
        session.handle({"name": "assign", "value": {"dsp": 0, "id": "block0", "field": "controller", "key": "Drive", "value": 1}})
        session.handle({"name": "look", "value": {"scope": "default", "category": "default", "scene": "studio"}})
        document = session.preset_document()
        restored = workbench_demo.DemoSession(catalog())
        result = restored.import_document(document)
        self.assertEqual(result[0]["type"], "state")
        self.assertEqual(restored.state["values"]["Drive"], 6.5)
        self.assertEqual([block["model"] for block in restored.state["blocks"] if block["id"].startswith("block")],
                         [block["model"] for block in session.state["blocks"] if block["id"].startswith("block")])
        self.assertEqual(restored.state["assign"]["controls"]["Drive"]["controller"], 1)
        self.assertEqual(restored.look["assign"]["default"], "studio")
        document["blocks"][0]["model"] = "HD2_UnknownWriteTarget"
        self.assertEqual(restored.import_document(document)[0]["type"], "notice")

    def test_side_views_work_with_memory_captures_irs_library_and_looks(self):
        session = workbench_demo.DemoSession(catalog())
        boot = {message["type"]: message for message in session.boot_messages()}
        self.assertEqual(len(boot["state"]["state"]["captures"]), 3)
        self.assertEqual(len(boot["state"]["state"]["irs"]), 2)
        self.assertEqual(len(boot["library"]["library"]["rows"]), 3)
        self.assertIn("categories", boot["look"]["look"])
        status = session.handle({"name": "levels", "value": {"do": "open", "page": "library"}})
        self.assertTrue(status[0]["data"]["navigation"])
        self.assertTrue(status[0]["data"]["can_install"])

        session.handle({"name": "capture", "value": {"dsp": 0, "id": "block0", "slot": 2}})
        self.assertEqual(session.state["blocks"][1]["model"], "HD2_AmpNAMLite")
        self.assertEqual(session.state["blocks"][1]["slot"], 2)
        self.assertEqual(session.handle({"name": "add", "value": {"dsp": 1, "lane": 0, "place": 0,
                                                                          "symbol": "HD2_ImpulseResponse1024", "slot": 10}})[0]["type"], "state")
        ir_block = next(block for block in session.state["blocks"] if block["dsp"] == 1 and block["id"].startswith("block"))
        self.assertEqual(session.handle({"name": "ir", "value": {"dsp": 1, "id": ir_block["id"], "slot": 11}})[0]["type"], "state")

        identity = next(iter(session.demo_library_entries))
        self.assertEqual(session.handle({"name": "library", "value": {"do": "gear", "id": identity, "value": "cab"}})[0]["type"], "library")
        self.assertEqual(session.demo_library_entries[identity]["gear"], "cab")
        before = len(session.state["captures"])
        self.assertEqual(session.handle({"name": "levels", "value": {"do": "use", "arg": identity}})[0]["type"], "state")
        self.assertGreaterEqual(len(session.state["captures"]), before)
        look = session.handle({"name": "look", "value": {"scope": "default", "category": "default", "scene": "studio"}})
        self.assertEqual(look[0]["type"], "look")
        self.assertIn("Demo session", session.handle({"name": "levels", "value": {"do": "open", "page": "library"}})[0]["data"]["text"])

        data = b'{"architecture":"WaveNet","config":{},"weights":[0.0]}'
        imported = session.import_nam_data(data, "Temporary capture.nam")
        self.assertEqual(imported[0]["type"], "library")
        self.assertTrue(any(row["name"] == "Temporary capture" for row in session._library_view()["rows"]))

    def test_offline_page_keeps_side_rails_and_uses_a_local_tone_catalog(self):
        page = workbench_demo.offline_page((workbench_demo.ROOT / "workbench.html").read_text(encoding="utf-8"))
        self.assertIn("const OLD_PAGES = new Set();", page)
        self.assertIn("TONE3000 · demo selection", page)
        self.assertIn("demoTone", page)
        self.assertIn("Microphone tuner", page)
        self.assertIn("navigator.mediaDevices.getUserMedia", page)
        self.assertIn("Download the demo preset as JSON", page)
        self.assertNotIn("nav[aria-label=\"Library\"] button", page)

    def test_embedded_page_is_the_app_s_page_without_the_browser_banner_or_file_inputs(self):
        page = workbench_demo.embedded_page((workbench_demo.ROOT / "workbench.html").read_text(encoding="utf-8"))
        self.assertIn("const OLD_PAGES = new Set();", page)
        self.assertIn("TONE3000 · demo selection", page)
        self.assertIn("demoTone", page)
        self.assertNotIn("disableHardwareNavigation", page)       # (Focus Mode's switch leads to the Focus view)
        self.assertNotIn("focusButton.disabled", page)
        self.assertIn("window.chrome && window.chrome.webview", page)
        # the app's preload is the page's host: no banner, no file inputs, no Tuner of its own
        self.assertNotIn("demo-banner", page)
        self.assertNotIn("window.chrome.webview = webview", page)
        self.assertNotIn("Microphone tuner", page)
        self.assertNotIn("webkitdirectory", page)

    def test_focus_mode_s_switch_leads_to_the_focus_view_and_back(self):
        # The Focus view is Focus Mode's own page (focus_view.html), the same demo session behind it: the Workbench's
        # Editor | Focus switch and Focus view's Editor button are navigation messages, and the server serves both pages.
        import urllib.request
        session = workbench_demo.DemoSession(catalog())
        self.assertEqual(session.handle({"name": "menu", "value": "focus"}), [{"type": "demoNavigate", "href": "/focus"}])
        self.assertEqual(session.handle({"name": "exit"}), [{"type": "demoNavigate", "href": "/"}])
        self.assertEqual(session.handle({"name": "menu", "value": "classic"})[0]["type"], "notice")
        source = (workbench_demo.ROOT / "focus_view.html").read_text(encoding="utf-8")
        self.assertIn("ask('exit')", source)                       # (its Editor button)
        # the browser demo's host navigates on that message, and its notices reach either page
        page = workbench_demo.offline_focus_page(source)
        self.assertIn("data.type === 'demoNavigate'", page)
        self.assertIn("window.workbenchReceive || window.focusReceive", page)
        self.assertIn("window.chrome.webview = webview", page)
        self.assertIn("pane_controls.js", page)
        self.assertIs(workbench_demo.embedded_focus_page(source), source)      # (the app's preload is its host)
        with running(embedded=True) as url:
            focus = urllib.request.urlopen(url + "focus", timeout=5).read().decode("utf-8")
            self.assertIn("<title>Focus Mode</title>", focus)
            self.assertIn("window.focusReceive = receive;", focus)
            workbench = urllib.request.urlopen(url, timeout=5).read().decode("utf-8")
            self.assertIn("const OLD_PAGES = new Set();", workbench)
            request = urllib.request.Request(url + "api/action", data=json.dumps({"name": "menu", "value": "focus"}).encode("utf-8"),
                                             headers={"Content-Type": "application/json"})
            self.assertEqual(json.loads(urllib.request.urlopen(request, timeout=5).read()),
                             [{"type": "demoNavigate", "href": "/focus"}])

    def test_only_local_focus_asset_urls_are_rewritten(self):
        found = workbench_demo.localize_asset_urls({"picture": "https://models.focus.example/amp.png",
                                                    "other": "https://example.com/image.png"})
        self.assertEqual(found["picture"], "/assets/models/amp.png")
        self.assertEqual(found["other"], "https://example.com/image.png")

    def test_real_hls_hlb_containers_round_trip_when_available(self):
        import tempfile
        import helix_native

        backups = workbench_demo.Path.home() / "Documents" / "Line 6" / "Tones" / "Helix" / "Backups"
        hls = backups / "DENMARK.hls"
        hlb = backups / "Helix Bundle (2025-Aug-08).hlb"
        if hls.is_file():
            decoded = helix_native.decode_container(hls)
            self.assertEqual(decoded["wrapper"]["schema"], "L6Setlist")
            self.assertGreater(len(helix_native.preset_names(decoded["payload"])), 100)
            first = helix_native.first_preset(decoded["payload"])
            self.assertIsInstance(first, dict)
            with tempfile.TemporaryDirectory() as folder:
                output = helix_native.encode_container(workbench_demo.Path(folder) / "roundtrip.hls",
                                                       decoded["payload"], decoded["wrapper"])
                self.assertTrue(output)
            session = workbench_demo.DemoSession(catalog())
            imported = session.import_native_data(hls.read_bytes(), hls.name)
            self.assertEqual(imported[0]["type"], "state")
            exported = session.export_native_data(".hls")
            self.assertIsNotNone(exported)
            filename, data = exported
            self.assertTrue(filename.endswith(".hls"))
            self.assertTrue(data.startswith(b'{'))
        if hlb.is_file():
            decoded = helix_native.decode_container(hlb)
            self.assertIn(decoded["wrapper"]["schema"], ("L6Bundle", "L6PresetBundle"))
            names = helix_native.preset_names(decoded["payload"])
            self.assertGreater(len(names), 500)


def hx_edit_resources(folder):
    """A tiny HX Edit res folder: the Reverb category with HX Edit's own Mono, Stereo and Legacy folders, and the
    models the demo preset is built from. The legacy reverbs are stereo only: HX Edit's definitions give them
    load_stereo and no mono load. (Keys and strings end with a NUL, as HX Edit's msgpack files do.)"""
    res = Path(folder) / "res"
    (res / "icons_models").mkdir(parents=True)
    (res / "icons_models" / "FX_Reverb.png").write_bytes(b"png")

    def nul(value):
        if isinstance(value, dict):
            return {nul(key): nul(item) for key, item in value.items()}
        if isinstance(value, list):
            return [nul(item) for item in value]
        return value + "\0" if isinstance(value, str) else value

    def tile(symbol, name):
        return {"id": symbol, "name": name, "image": "FX_Reverb.png", "params": []}

    tree = {"categories": [
        {"name": "Reverb", "id": 7, "color": "0x00CCCC", "subcategories": [
            {"name": "Mono", "id": 4, "models": [tile("HD2_ReverbDoubleTank", "Double Tank"), tile("HD2_ReverbNonLinear", "Nonlinear")]},
            # (HX Edit points at the Mono folder's tiles for the reverbs it offers in Stereo too)
            {"name": "Stereo", "id": 5, "models": [{"id": "HD2_ReverbDoubleTank", "use_subcategory": 4},
                                                   tile("HD2_ReverbNonLinear", "Nonlinear")]},
            {"name": "Legacy", "id": 6, "models": [tile("HD2_ReverbPlate", "Plate")]}]},
        {"name": "Amp", "id": 1, "color": "0xCC0000", "subcategories": [
            {"name": "Guitar", "id": 1, "models": [tile("HD2_AmpUSDeluxeVib", "US Deluxe Vib")]}]},
        {"name": "Cab", "id": 2, "color": "0xCC8800", "subcategories": [
            {"name": "Single", "id": 7, "models": [tile("HD2_Cab1x12USDeluxe", "1x12 US Deluxe")]}]},
        {"name": "Delay", "id": 5, "color": "0x00CC00", "subcategories": [
            {"name": "Mono", "id": 4, "models": [tile("HD2_DelaySimpleDelay", "Simple Delay")]}]},
        {"name": "Input", "id": 18, "color": "0x989898", "models": [tile("HD2_In", "Input")]},
        {"name": "Output", "id": 19, "color": "0x989898", "models": [tile("HD2_Out", "Output")]}]}

    def definition(symbol, category, name, load=None, load_stereo=None, switch=False):
        entry = {"symbolicID": symbol, "name": name, "category": category, "params": []}
        if load is not None:
            entry["load"] = load
        if load_stereo is not None:
            entry["load_stereo"] = load_stereo
        if switch:                                                       # (plays in mono or in stereo: an @stereo switch)
            entry["params"] = [{"symbolicID": "@stereo", "name": "Stereo", "min": False, "max": True,
                                "default": False, "valueType": 2}]
        return entry

    definitions = [definition("HD2_AmpUSDeluxeVib", 1, "US Deluxe Vib", 25.2),
                   definition("HD2_Cab1x12USDeluxe", 2, "1x12 US Deluxe", 7.2),
                   definition("HD2_DelaySimpleDelay", 9, "Simple Delay", 3.32, 4.55, switch=True),
                   definition("HD2_ReverbNonLinear", 10, "Nonlinear", 23.0, 25.5, switch=True),
                   definition("HD2_ReverbDoubleTank", 10, "Double Tank", 13.75, 14.25, switch=True),
                   definition("HD2_ReverbPlate", 10, "Plate", None, 7.93),     # (stereo only: no mono load, no switch)
                   definition("HD2_In", 0, "Input"), definition("HD2_Out", 0, "Output")]
    (res / "HelixModelDefs.bin").write_bytes(msgpack.packb(nul(definitions), use_single_float=True))
    (res / "HX_ModelCatalog.bin").write_bytes(msgpack.packb(nul(tree), use_single_float=True))
    (res / "HelixControls.json").write_text("{}", encoding="utf-8")
    return res


class DemoCatalogTests(unittest.TestCase):
    """The catalog the Workbench demo is built from: HX Edit's own files (focus_view.catalog, workbench.extras)."""

    def test_a_reverb_has_its_stereo_version_and_a_stereo_only_one_its_dsp(self):
        with tempfile.TemporaryDirectory() as folder:
            found, _ = workbench_demo.make_catalog(hx_edit_resources(folder))
        folders = {shelf["name"]: shelf["models"] for group in found["lists"] if group["name"] == "Reverb"
                   for shelf in group["folders"]}
        # HX Edit's own Reverb folders: the reverbs that can be mono in Mono, the same ones in Stereo (that folder is
        # how a block is given a reverb's stereo version), the stereo-only legacy ones under Legacy.
        self.assertEqual(list(folders), ["Mono", "Stereo", "Legacy"])
        self.assertEqual(folders["Mono"], ["HD2_ReverbDoubleTank", "HD2_ReverbNonLinear"])
        self.assertEqual(folders["Stereo"], ["HD2_ReverbDoubleTank", "HD2_ReverbNonLinear"])
        self.assertEqual(folders["Legacy"], ["HD2_ReverbPlate"])
        # A stereo-only model costs its load_stereo (a model with both figures costs its own, @stereo off).
        self.assertAlmostEqual(found["loads"]["HD2_ReverbPlate"], 7.93, places=3)
        self.assertAlmostEqual(found["loads"]["HD2_ReverbDoubleTank"], 13.75, places=3)
        self.assertAlmostEqual(found["loadsStereo"]["HD2_ReverbDoubleTank"], 14.25, places=3)
        # (the demo preset's own reverb is a legacy one: its DSP is counted, not left out)
        session = workbench_demo.DemoSession(found)
        self.assertEqual(next(block for block in session.state["blocks"] if block["id"] == "block3")["model"], "HD2_ReverbPlate")
        self.assertAlmostEqual(session._dsp_cost(0), 25.2 + 7.2 + 3.32 + 7.93, places=3)

    def test_a_reverb_takes_its_stereo_version_from_hx_edits_stereo_folder_and_costs_load_stereo(self):
        with tempfile.TemporaryDirectory() as folder:
            found, _ = workbench_demo.make_catalog(hx_edit_resources(folder))
        session = workbench_demo.DemoSession(found)
        block = next(block for block in session.state["blocks"] if block["id"] == "block3")
        mono_cost = session._dsp_cost(0, exclude=block)
        self.assertAlmostEqual(mono_cost, 25.2 + 7.2 + 3.32, places=3)
        # HX Edit's Stereo folder gives a reverb that plays in mono or in stereo its stereo version (the block's own
        # @stereo switch on): the demo counts what HX Edit counts for it, load_stereo (14.25, not 13.75)
        changed = session.handle({"name": "model", "value": {"dsp": 0, "id": "block3", "symbol": "HD2_ReverbDoubleTank", "stereo": True}})
        self.assertEqual(changed[0]["type"], "state")
        self.assertEqual((block["model"], block.get("stereo")), ("HD2_ReverbDoubleTank", True))
        self.assertAlmostEqual(session._dsp_cost(0), mono_cost + 14.25, places=3)
        # its Mono folder's version is the same model with the switch off: 13.75
        session.handle({"name": "model", "value": {"dsp": 0, "id": "block3", "symbol": "HD2_ReverbDoubleTank", "stereo": False}})
        self.assertEqual(block.get("stereo"), False)
        self.assertAlmostEqual(session._dsp_cost(0), mono_cost + 13.75, places=3)
        # a model that has no such switch (a stereo-only legacy reverb) has no versions to pick: it is what it is
        session.handle({"name": "model", "value": {"dsp": 0, "id": "block3", "symbol": "HD2_ReverbPlate", "stereo": True}})
        self.assertEqual(block["model"], "HD2_ReverbPlate")
        self.assertNotIn("stereo", block)
        self.assertAlmostEqual(session._dsp_cost(0), mono_cost + 7.93, places=3)


@contextlib.contextmanager
def running(embedded):
    """The Workbench's HTTP server on a free port, for the length of a `with` block."""
    server = workbench_demo.DemoServer(("127.0.0.1", 0), workbench_demo.DemoSession(catalog()), {}, embedded=embedded)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


class EmbeddedServerTests(unittest.TestCase):
    """The desktop app's backend: workbench_demo --electron (frontend/src/backend.js starts it this way)."""

    def test_serves_the_app_page_and_the_demo_api(self):
        with running(embedded=True) as url:
            page = urllib.request.urlopen(url, timeout=5).read().decode("utf-8")
            self.assertIn("demoTone", page)
            self.assertNotIn("demo-banner", page)
            boot = json.loads(urllib.request.urlopen(url + "api/boot", timeout=5).read())
            self.assertEqual(boot[0]["type"], "catalog")
            request = urllib.request.Request(url + "api/action", data=json.dumps({"name": "tempo", "value": 120}).encode("utf-8"),
                                             headers={"Content-Type": "application/json"})
            messages = json.loads(urllib.request.urlopen(request, timeout=5).read())
            state = next(message for message in messages if message["type"] == "state")
            self.assertEqual(state["state"]["tempo"], 120)

    def test_browser_mode_still_serves_the_offline_page_with_its_own_host(self):
        with running(embedded=False) as url:
            page = urllib.request.urlopen(url, timeout=5).read().decode("utf-8")
            self.assertIn("demo-banner", page)
            self.assertIn("window.chrome.webview = webview", page)

    def test_the_ready_line_the_app_reads_is_one_json_line(self):
        line = workbench_demo.READY_PREFIX + json.dumps({"url": "http://127.0.0.1:51035/", "port": 51035})
        self.assertTrue(line.startswith("HX_EDIT_UNBOUND_READY "))
        self.assertEqual(json.loads(line[len(workbench_demo.READY_PREFIX):]), {"url": "http://127.0.0.1:51035/", "port": 51035})


if __name__ == "__main__":
    unittest.main()