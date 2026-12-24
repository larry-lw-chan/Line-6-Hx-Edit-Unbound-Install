"""Issue #21: a build may not count a NAM block cheaper than it measures (helix-floor/floor/nam_cost.py).

On 2026-11-24 a Floor stopped answering after a second running NAM block was added to one DSP and removed again. Its
firmware counted a NAM block as 2700 units where the block took about 35% of the DSP, so the Floor's budget let the
preset in. The first half checks the guard; the second runs the Floor's own budget routine (stock code, in unicorn;
needs HX_FLOOR_HXF at Helix_Floor_v3.80.0_0x7d01f5efb.hxf) on that preset's blocks at 2700, 3250 and 3600.
"""
import io
import os
import re
import struct
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FLOOR = ROOT / "helix-floor" / "floor"
sys.path.insert(0, str(FLOOR))
import nam_cost  # noqa: E402

WORKER = (ROOT / "floor-web/floor-worker.js").read_text(encoding="utf-8")
PAIR = {"NAM_PAIR": "1", "NAM_NOSENT": "1"}
ALL_BLOCKS = {**PAIR, "NAM_PEDAL": "1", "NAM_LAYERS": "1"}


def js_env(name):
    """The NAM_* settings of one object in floor-worker.js."""
    body = WORKER.split(f"var {name} = {{", 1)[1].split("};", 1)[0]
    return dict(re.findall(r'(NAM_\w+): "([^"]*)"', body))


def refused(env):
    with pytest.raises(SystemExit) as e:
        nam_cost.check(env)
    return str(e.value)


def test_the_floors_are_the_measured_shares():
    assert nam_cost.floor("NAM_DSP_COST", {}) == 3520                       # 52,800 of 150,000 cycles
    assert [nam_cost.floor(v, ALL_BLOCKS) for v in nam_cost.built(ALL_BLOCKS)] == [3162, 660, 2711, 2490]
    assert nam_cost.floor("NAM_PEDAL_COST", {}) is None                     # never measured without PAIR (nor buildable)


def test_default_costs_pass_on_both_layouts():
    assert nam_cost.problems({}) == []                                      # 3600 on the default kernel
    assert nam_cost.problems(ALL_BLOCKS) == []                              # 3600, 750, 2800, 2575 on PAIR
    nam_cost.check({})


def test_every_builder_mix_passes():
    base, toggles = js_env("BASE_ENV"), js_env("TOGGLE_ENV")
    assert base["NAM_PAIR"] == "1" and base["NAM_DSP_COST"] == "3250"
    for env in (base, {**base, **toggles}):
        assert nam_cost.problems(env) == [], env


def test_the_issue_21_cost_is_refused():
    for env in ({"NAM_DSP_COST": "2700"}, {**PAIR, "NAM_DSP_COST": "2700"}):
        text = refused(env)
        assert "NAM_DSP_COST=2700" in text and "issue #21" in text and "NAM_COST_UNSAFE=1" in text
    assert "3520" in refused({"NAM_DSP_COST": "2700"}) and "3162" in refused({**PAIR, "NAM_DSP_COST": "2700"})


def test_the_pair_cost_without_the_pair_kernel_is_refused():
    assert "no NAM_PAIR=1" in refused({"NAM_DSP_COST": "3250"})
    nam_cost.check({**PAIR, "NAM_DSP_COST": "3250"})
    nam_cost.check({"NAM_DSP_COST": "3520"})                                # the floor itself is allowed


def test_the_other_blocks_only_count_when_built():
    low = {"NAM_PEDAL_COST": "500", "NAM_LITE16_COST": "2000", "NAM_LITE14_COST": "2000"}
    nam_cost.check({**PAIR, **low})                                         # no pedal, no Lite blocks in this build
    text = refused({**ALL_BLOCKS, **low})
    assert all(name in text for name in ("NAM Pedal", "NAM Lite 16", "NAM Lite 14")) and "NAM A2 Lite" not in text


def test_the_override_builds_with_a_warning():
    out = io.StringIO()
    nam_cost.check({"NAM_DSP_COST": "2700", "NAM_COST_UNSAFE": "1"}, out)
    assert out.getvalue().startswith("WARNING, NAM_COST_UNSAFE=1") and "2700" in out.getvalue()
    out = io.StringIO()
    nam_cost.check({"NAM_COST_UNSAFE": "1"}, out)
    assert out.getvalue() == ""                                             # nothing to warn about


def test_the_message_names_the_tested_cost_and_the_lower_bound():
    text = refused({**PAIR, "NAM_DSP_COST": "3000"})
    assert "3162 is a lower bound" in text and "tested on a Floor for this layout is 3250" in text and "CYCLES" in text
    for lay, costs in nam_cost.TESTED.items():
        env = PAIR if lay == "pair" else {}
        assert all(int(c) >= nam_cost.floor(v, env) for v, c in costs.items()), lay


def test_stage_main_writes_the_defaults_the_guard_checks():
    """One source: stage_main's costs with no NAM_*_COST set are nam_cost.DEFAULTS (a default edited in stage_main
    alone would otherwise ship unchecked)."""
    pytest.importorskip("capstone")
    clean = {k: v for k, v in os.environ.items() if not k.startswith("NAM_")}
    probe = ("import stage_main as s; print(s.DSP_COST, s.PEDAL_COST, s.LITE_MODELS[0][3], s.LITE_MODELS[1][3])")
    r = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, cwd=FLOOR,
                       env={**clean, "PYTHONUTF8": "1", "NAM_PEDAL": "1", "NAM_LAYERS": "1", **PAIR})
    assert r.returncode == 0, r.stderr[-2000:]
    d = nam_cost.DEFAULTS
    assert r.stdout.split() == [str(d[v]) for v in ("NAM_DSP_COST", "NAM_PEDAL_COST", "NAM_LITE16_COST", "NAM_LITE14_COST")]
    src = (FLOOR / "stage_main.py").read_text(encoding="utf-8")
    assert not re.search(r'NAM_(DSP|PEDAL|LITE16|LITE14)_COST",\s*"\d+"', src)   # no literal default left beside it


@pytest.mark.parametrize("script", ["stage_main.py", "build_floor2.py"])
def test_the_build_scripts_stop_before_reading_anything(script, tmp_path):
    pytest.importorskip("capstone")
    clean = {k: v for k, v in os.environ.items() if not k.startswith("NAM_")}
    r = subprocess.run([sys.executable, str(FLOOR / script), str(tmp_path / "missing.in"), str(tmp_path / "out")],
                       capture_output=True, text=True, cwd=ROOT, env={**clean, "PYTHONUTF8": "1", "NAM_DSP_COST": "2700"})
    assert r.returncode != 0 and "NAM_DSP_COST=2700" in r.stderr and "Traceback" not in r.stderr, r.stderr[-2000:]
    assert not (tmp_path / "out").exists()


# ---- the Floor's own arithmetic for the preset of 2026-11-24 -------------------------------------------------------

TOTAL, TOTAL_END = 0x2811CE6C, 0x2811D024      # stock: a DSP's total = 1500 + its blocks' costs, kept at DSP + 0xa88
BUDGET = 9000                                  # stock 0x28135070: admitted while the total is <= 9000
KINKY_BOOST_PID = 388


@pytest.fixture(scope="module")
def stock_e0():
    stock = os.environ.get("HX_FLOOR_HXF")
    if not stock:
        pytest.skip("HX_FLOOR_HXF is not set")
    pytest.importorskip("capstone")
    import stage_main as sm
    return sm, sm.Image(sm.pa.get_entry_swapped(sm.pa.load_l6ia_from_any(stock)[0], sm.E_MAIN))


def floor_total(im, costs):
    """Run the stock total routine on a DSP holding blocks of these costs."""
    unicorn = pytest.importorskip("unicorn")
    from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_SP
    uc = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB | unicorn.UC_MODE_MCLASS)
    dsp, stack, ret = 0x20000000, 0x20100000, 0x28100000
    uc.mem_map(0x28100000, 0x100000)
    uc.mem_map(dsp, 0x20000)
    uc.mem_map(stack, 0x10000)
    uc.mem_write(TOTAL, im.rd(TOTAL, TOTAL_END - TOTAL))
    uc.mem_write(ret, b"\xfe\xe7")
    for k, cost in enumerate(costs):           # block records: stride 0x9f4 from +0xaf0; +0x24 in use, +0x44 its cost
        uc.mem_write(dsp + 0xAF0 + 0x9F4 * k + 0x24, struct.pack("<I", 1))
        uc.mem_write(dsp + 0xAF0 + 0x9F4 * k + 0x44, struct.pack("<I", cost))
    uc.mem_write(dsp + 0xAC4, bytes([len(costs)]))
    uc.reg_write(UC_ARM_REG_R0, dsp)
    uc.reg_write(UC_ARM_REG_SP, stack + 0x8000)
    uc.reg_write(UC_ARM_REG_LR, ret | 1)
    uc.emu_start(TOTAL | 1, ret, count=20000)
    return struct.unpack("<I", uc.mem_read(dsp + 0xA88, 4))[0]


def test_the_floor_admitted_the_issue_21_preset_only_at_the_low_cost(stock_e0):
    sm, im = stock_e0
    tab1 = im.u32(sm.TAB1_BASE_PTRS[0])
    rows = [struct.unpack("<IHHI", im.rd(tab1 + 12 * i, 12)) for i in range(823)]
    boost = next(r[3] for r in rows if r[1] == KINKY_BOOST_PID)
    assert boost == 509
    assert floor_total(im, []) == 1500 and floor_total(im, [2700]) == 4200
    # DSP 1 on 2026-11-24: two running NAM blocks and a Kinky Boost
    assert floor_total(im, [2700, 2700, boost]) == 7409 <= BUDGET           # that firmware's cost: let in
    assert floor_total(im, [3600, 3600, boost]) == 9209 > BUDGET            # the same kernel's honest cost: refused
    assert floor_total(im, [3250, 3250, boost]) == 8509 <= BUDGET           # today's PAIR builds: let in, at ~31.6% a block
    # at the floors the budget still refuses what the default kernel cannot run
    low = nam_cost.floor("NAM_DSP_COST", {})
    assert floor_total(im, [low, low, boost]) > BUDGET
