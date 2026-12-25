"""The live Workbench server (workbench_demo --live): the page it serves, the banner's status, and the demo fallback
when no unit answers. No hardware: the session is a demo session or a fake live one."""
import contextlib
import json
import subprocess
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

import floor_usb
import workbench_demo


def catalog():
    return {
        "models": {
            "HD2_AmpUSDeluxeVib": {"name": "US Deluxe Vib", "key": "amp", "bypass": True, "params": [
                {"id": "Drive", "default": 0.5, "min": 0.0, "max": 10.0}]},
            "HD2_DelaySimpleDelay": {"name": "Simple Delay", "key": "delay", "params": []},
        },
        "nam": [], "loads": {"HD2_AmpUSDeluxeVib": 22.2}, "scenes": {}, "lists": [],
    }


@contextlib.contextmanager
def running(live=True, embedded=True, session=None):
    """The Workbench's HTTP server on a free port, for the length of a `with` block."""
    server = workbench_demo.DemoServer(("127.0.0.1", 0), session or workbench_demo.DemoSession(catalog()), {},
                                       embedded=embedded, live=live)
    server.live_error = ""
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def page(url):
    return urllib.request.urlopen(url, timeout=5).read().decode("utf-8")


def status(url):
    return json.loads(urllib.request.urlopen(url + "api/live", timeout=5).read())


class LivePageTests(unittest.TestCase):
    """The page a live session serves: the real words (nothing is demoed) and the banner naming the unit."""

    def test_the_live_page_has_the_live_banner_and_the_pages_own_words(self):
        source = workbench_demo.UI.joinpath("workbench.html").read_text(encoding="utf-8")
        page_text = workbench_demo.live_page(source)
        self.assertTrue("live-banner" in page_text, "no live banner")
        self.assertTrue("/api/live" in page_text, "the banner does not ask for the unit's status")
        self.assertTrue("document.addEventListener('DOMContentLoaded', liveBanner)" in page_text,
                        "the live banner is never started")
        # the demo's own rewording of the page is not applied: it speaks of the Floor and its slots
        self.assertTrue("OFFLINE DEMO" not in page_text, "the offline demo banner is still there")
        self.assertTrue("Offline sample tones; no audio" not in page_text, "the demo's own words are still there")
        self.assertTrue("Find captures and send them to the Floor" in page_text, "the page's own words are gone")
        self.assertTrue("const OLD_PAGES = new Set(['tone']);" in page_text, "the TONE3000 pane was switched off")

    def test_the_live_banner_loads_the_new_state_after_a_unit_change(self):
        probe = Path(__file__).with_name('live_banner_probe.cjs')
        result = subprocess.run(['node', str(probe)], input=workbench_demo._LIVE_BANNER_JS,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_the_app_s_live_page_leaves_the_host_to_the_preload(self):
        source = workbench_demo.UI.joinpath("workbench.html").read_text(encoding="utf-8")
        page_text = workbench_demo.live_page(source, embedded=True)
        self.assertTrue("live-banner" in page_text, "no live banner")
        self.assertTrue("banner.className = 'demo-banner'" not in page_text, "the browser banner is in the app's page")
        self.assertTrue("banner.className = 'live-banner'" in page_text, "the app's page never makes the live banner")
        self.assertTrue("window.chrome.webview = webview" not in page_text, "the app's preload is not the host")

    def test_the_browser_s_live_page_has_its_own_host(self):
        source = workbench_demo.UI.joinpath("workbench.html").read_text(encoding="utf-8")
        page_text = workbench_demo.live_page(source, embedded=False)
        self.assertTrue("live-banner" in page_text, "no live banner")
        self.assertTrue("window.chrome.webview = webview" in page_text, "a browser page has no host of its own")


class LiveServerTests(unittest.TestCase):
    def test_a_live_server_serves_the_live_page_and_asks_for_the_status(self):
        with running(live=True, embedded=True) as url:
            served = page(url)
            self.assertTrue("live-banner" in served, "the live banner is missing")
            self.assertTrue("banner.className = 'demo-banner'" not in served, "the demo banner is in a live page")
            self.assertEqual(status(url), {"live": False, "error": "no Helix answered on USB"})

    def test_a_demo_server_keeps_the_demo_page_and_says_it_is_not_live(self):
        with running(live=False, embedded=False) as url:
            served = page(url)
            self.assertTrue("banner.className = 'demo-banner'" in served, "the demo banner is missing")
            self.assertTrue("live-banner" not in served, "a live banner is in a demo page")
            self.assertEqual(status(url), {"live": False, "error": "no Helix answered on USB"})

    def test_the_status_comes_from_the_live_session(self):
        class LiveFake(workbench_demo.DemoSession):
            def device_status(self):
                return {"live": True, "model": "Helix Floor", "name": "US Double Nrm", "preset": 0, "setlist": 0,
                        "modified": True, "changed": True}

        with running(live=True, session=LiveFake(catalog())) as url:
            self.assertEqual(status(url)["name"], "US Double Nrm")
            self.assertTrue(status(url)["live"])
            self.assertTrue(status(url)["changed"])

    def test_focus_view_is_served_live_as_well(self):
        with running(live=True, embedded=True) as url:
            focus = page(url + "focus")
            self.assertTrue("live-banner" in focus, "the live banner is missing from Focus view")
            self.assertTrue("OFFLINE DEMO" not in focus, "the offline demo's words are in the live Focus view")


class LiveFallbackTests(unittest.TestCase):
    """--live with no unit answering (or HX Edit holding its USB interface) keeps the demo session and says why."""

    def test_the_server_falls_back_to_the_demo_with_the_units_reason(self, ):
        import floor_live
        import msgpack

        def refuse(catalog_value, resources, editor=None, trace=None):
            raise floor_usb.FloorUsbError("HX Edit (or another program) is using the Helix on USB. Close HX Edit.")

        saved_session, saved_catalog = floor_live.LiveSession, workbench_demo.make_catalog
        with tempfile.TemporaryDirectory() as workspace:
            folder = Path(workspace)
            (folder / "HelixModelDefs.bin").write_bytes(msgpack.packb([]))
            (folder / "HX_ModelCatalog.bin").write_bytes(msgpack.packb({"categories": []}))
            (folder / "HelixControls.json").write_text("{}", encoding="utf-8")
            floor_live.LiveSession = refuse
            workbench_demo.make_catalog = lambda resources: (catalog(), {})
            try:
                server = workbench_demo.create_server(folder, 0, live=True)
            finally:
                floor_live.LiveSession, workbench_demo.make_catalog = saved_session, saved_catalog
            try:
                self.assertTrue(server.live)
                self.assertIsInstance(server.session, workbench_demo.DemoSession)
                self.assertIn("Close HX Edit", server.live_error)
                self.assertEqual(server.live_status()["live"], False)
                self.assertIn("Close HX Edit", server.live_status()["error"])
            finally:
                server.server_close()


if __name__ == "__main__":
    unittest.main()
