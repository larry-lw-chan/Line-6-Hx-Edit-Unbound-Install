"""nocaseguy's DSP rewrites at the Helix Floor's addresses (helix-floor/floor/dsp_opt_floor.json): the listed groups, and no
absolute jump in the rewritten code that the port left at the Stomp's address.

On 2026-12-08 the Non-Linear reverb froze a Floor: `dsp_opt_port.gen` had copied five VISA jumps in nonlin_taps_a / _b with
the Stomp's targets, which on the Floor lie 32305 parcels below the routine, in other code. `dsp_opt_port.jump_faults` finds
such jumps:
  - without firmware (CI): jumps whose three parcels the rewrite sets, against every group's Stomp copy
  - with the stock Floor 3.80.0 file (HX_FLOOR_HXF, marker `firmware`): every jump the rewrite touches, decoded in the patched
    program, must stay inside its own routine (or its partner's)
Both are checked on the shipped list, and on the five Non-Linear jumps (they must be caught, and pass once translated).
"""
import json
import os
import subprocess
import sys
import zlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FLOOR = ROOT / "helix-floor" / "floor"
sys.path.insert(0, str(FLOOR))
import dsp_opt_port as dop  # noqa: E402

PORT = json.loads((FLOOR / "dsp_opt_floor.json").read_text(encoding="utf-8"))

# The dropped pair: bounds and region offset as the port listed them, and the five jumps it wrote
# (parcel, the three parcels written, the Floor target the jump should have had).
NONLIN = [("nonlin_taps_a", 0x18257D, 0x18260D), ("nonlin_taps_b", 0x182640, 0x182681)]
NONLIN_OFFSET = 32305
NONLIN_JUMPS = [
    ("nonlin_taps_a", 0x182580, (0x0604, 0x0017, 0xA7DC), 0x18260D),
    ("nonlin_taps_a", 0x1825CB, (0x0602, 0x0417, 0xA80F), 0x182640),
    ("nonlin_taps_a", 0x1825D4, (0x0602, 0x0017, 0xA812), 0x182643),
    ("nonlin_taps_a", 0x182607, (0x063E, 0x0017, 0xA7DC), 0x18260D),
    ("nonlin_taps_b", 0x182670, (0x063E, 0x0017, 0xA7C7), 0x1825F8),
]


def nonlin_port(translated, stock_e2=None):
    """The pair with only the five jumps as its rewrite; `translated` writes the Floor targets instead of the Stomp's."""
    groups = []
    for name, first, end in NONLIN:
        s = []
        for g, p, (op, hi, lo), floor_t in NONLIN_JUMPS:
            if g == name:
                if translated:
                    hi, lo = (hi & 0xFF00) | floor_t >> 16, floor_t & 0xFFFF
                s += [[p, op], [p + 1, hi], [p + 2, lo]]
        sha = dop.sha(dop.Ldr(stock_e2).span(first, end)) if stock_e2 else "0" * 64
        groups.append({"name": name, "engine": "reverb", "first": first, "end": end, "offset": NONLIN_OFFSET,
                       "stock_sha256": sha, "set": s})
    return {"groups": groups, "together": [["nonlin_taps_a", "nonlin_taps_b"]]}


def test_listed_groups():
    r = subprocess.run([sys.executable, "test_dsp_opt.py"], cwd=FLOOR, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    names = {g["name"] for g in PORT["groups"]}
    assert len(names) == 24
    assert not names & {"nonlin_taps_a", "nonlin_taps_b"}, "the Non-Linear pair froze a Floor (2026-12-08)"


def test_no_jump_into_a_stomp_copy():
    assert dop.jump_faults(PORT) == []


def test_catches_the_nonlin_jumps():
    got = [(g, p, tuple(v), t) for g, p, v, t, _ in dop.jump_faults(nonlin_port(False))]
    assert got == [(g, p, v, (v[1] & 0xFF) << 16 | v[2]) for g, p, v, _ in NONLIN_JUMPS]
    assert all(t == f - NONLIN_OFFSET for (_, _, _, t), (_, _, _, f) in zip(got, NONLIN_JUMPS)), "Stomp target = Floor - offset"
    assert dop.jump_faults(nonlin_port(True)) == []


@pytest.fixture(scope="module")
def stock_e2():
    path = os.environ.get("HX_FLOOR_HXF")
    if not path:
        pytest.skip("HX_FLOOR_HXF is not set")
    import hxf
    import l6ia
    raw = open(path, "rb").read()
    img = zlib.decompress(next(b for c, _, _, b in hxf._chunks(raw) if c == b"data"))
    e = l6ia.parse(img)[2]
    return img[e["payload_off"]: e["payload_off"] + e["payload_len"]]


@pytest.mark.firmware
def test_no_jump_out_of_its_routine(stock_e2):
    assert dop.jump_faults(PORT, stock_e2) == []


@pytest.mark.firmware
def test_catches_the_nonlin_jumps_in_the_program(stock_e2):
    got = [(g, p) for g, p, *_ in dop.jump_faults(nonlin_port(False, stock_e2), stock_e2)]
    assert got == [(g, p) for g, p, _, _ in NONLIN_JUMPS]
    assert dop.jump_faults(nonlin_port(True, stock_e2), stock_e2) == []
