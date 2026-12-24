"""The Helix Floor's Cortex-M4 modules in an emulator (unicorn), and the committed .bin files against their sources.

Each helix-floor/floor/test_*.py below is a plain script that asserts and prints one OK line; this runs them so CI
catches a change to a module (or its test) that the Floor build would only find on a unit. Needs unicorn (and Pillow
for the background store); the --check of the committed binaries needs zig (pip install ziglang) and is skipped
without it.
"""
import os
import subprocess
import sys

import pytest

FLOOR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "helix-floor", "floor")

EMULATOR = ["test_dsp_meter", "test_focus_emmc", "test_block_icons", "test_emmc_art", "test_clk_stop", "test_screen_mirror", "test_unbound_info", "test_floor_look",
            "test_ir_filter"]


def run(*args):
    return subprocess.run([sys.executable, *args], cwd=FLOOR, capture_output=True, text=True, timeout=300)


@pytest.mark.parametrize("name", EMULATOR)
def test_emulator_script(name):
    pytest.importorskip("unicorn")
    r = run(name + ".py")
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]


@pytest.mark.parametrize("script", ["test_bg_store.py", "test_picture_store_doc.py", "test_store_input.py"])
def test_background_store(script):
    pytest.importorskip("PIL")
    r = run(script)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]


@pytest.mark.parametrize("module", ["dsp_meter.py", "focus_emmc.py", "unbound_info.py", "ir_filter.py"])
def test_committed_binary_matches_source(module):
    pytest.importorskip("ziglang")
    r = run(module, "--check")
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]


# The pedal + meter + Look A mixes leave little room after segment 1: Look A's header module is at 0x1008cd00. Before the
# identify query (2026-12) those mixes had 52 bytes free there; the query took 44 (48 with the names list). The editor
# info module (code and table) may not grow past this without measuring those mixes again (builder mixes PML..SPMNL).
INFO_MODULE_MAX = 404
LOOK_A_ENV = {"NAM_PAIR": "1", "NAM_SCREEN_MIRROR": "1", "NAM_CLK_STOP": "1", "NAM_PEDAL": "1", "NAM_LAYERS": "1",
              "NAM_DSP_METER": "1", "NAM_FOCUS_VIEW": "1", "NAM_EMMC_ART": "1", "NAM_NAMES": "/work/names.csv"}


def test_info_module_fits_before_look_a():
    sys.path.insert(0, FLOOR)
    import unbound_info
    blocks = [(380, 3250), (381, 3250), (382, 3250), (383, 3250)]
    got = len(unbound_info.build(0x10080000, blocks, None, LOOK_A_ENV))
    assert got <= INFO_MODULE_MAX, f"the info module is {got} bytes: measure the P+M+L builder mixes (Look A) again"
