"""Where Look A's boot code finds the build's own modules, per build.

The boot code (m4/look_boot.c) changes a few places in modules the build itself lays out: the meter module's paint and
its Focus View fill, and the block picture module's literals, its Focus View probe, wipe and picture row. Their
addresses move with the mix (NAM Pedal / Lite, for one, moves the meter module), so they are found here in the built
Entry 0 by what the boot code expects to find there, and checked against each other's spacing in the installed build
the screens were tried on (aee26983).

  find(e0, meter, dm_cfg) -> {name: address}       meter, dm_cfg: the build's live.json values
  apply(layout)                                      points look_panel_live / look_header_live at a layout
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import stage_main  # noqa: E402

# the installed build the screens were tried on (aee26983), as auto/look_panel_live.py and auto/look_header_live.py have it
INSTALLED = {"HOME_PAINT": 0x1001F2DD, "FILL_AT": 0x1001F704, "FE_CFG": 0x1008C2B8, "PROBE_AT": 0x1008C484,
             "WIPE_AT": 0x1008C460, "WIPE_WORD": 0x1008C42C, "PICTURE_AT": 0x1008C0BC}
FILL_OLD = bytes.fromhex("40f22013")                   # movw r3, #288 (the meter module's black fill, at FILL_AT + 2)
WIPE_OLD = bytes.fromhex("4ff4e122")                   # mov.w r2, #288 * 1600 (fe_pre's cleanup)
PICTURE_OLD = bytes.fromhex("c422a2eb")                # movs r2, #196 (focus_emmc's centre row), and what follows
PROBE_OLD = 180 * 1600 + 300                           # fe_pre's PROBE0


def segments(e0):
    return {d: e0[p:p + n] for _, p, n, d, _ in stage_main.segments(e0)}


def one(seg, base, pattern, step=1, delta=0):
    hits = [base + i + delta for i in range(0, len(seg) - len(pattern) + 1, step) if seg[i:i + len(pattern)] == pattern]
    if len(hits) != 1:
        raise SystemExit(f"Look A: {pattern.hex()} found {len(hits)} times, not once: not a build Look A knows")
    return hits[0]


def find(e0, meter, dm_cfg):
    """-> the layout of this build (INSTALLED's names), after checking it is laid out as the installed build was."""
    s = segments(e0)
    (b0, s0), (b1, s1) = [(b, s[b]) for b in sorted(s) if b < 0x20000000]
    out = {"HOME_PAINT": meter | 1,
           "FILL_AT": one(s0, b0, FILL_OLD, 2, -2),
           "FE_CFG": one(s1, b1, struct.pack("<I", dm_cfg), 4),
           "PROBE_AT": one(s1, b1, struct.pack("<I", PROBE_OLD), 4),
           "WIPE_AT": one(s1, b1, WIPE_OLD, 2),
           "PICTURE_AT": one(s1, b1, PICTURE_OLD, 2)}
    out["WIPE_WORD"] = ((out["WIPE_AT"] + 4) & ~3) - 0x38   # what the new `ldr.w r2, [pc, #-0x38]` reads
    i = INSTALLED
    assert out["FILL_AT"] - meter == i["FILL_AT"] - (i["HOME_PAINT"] & ~1), "the meter module is not laid out as installed"
    for k in ("PROBE_AT", "WIPE_AT", "WIPE_WORD", "PICTURE_AT"):
        assert out[k] - out["FE_CFG"] == i[k] - i["FE_CFG"], f"the block picture module is not laid out as installed ({k})"
    assert s1[out["WIPE_WORD"] - b1:out["WIPE_WORD"] - b1 + 4] == bytes(4), "the spare word before fe_pre is in use"
    return out


def apply(layout):
    """Point the live tools' constants (which the boot code's config and the emulator tests read) at this layout."""
    if os.path.join(HERE, "auto") not in sys.path:
        sys.path.insert(0, os.path.join(HERE, "auto"))
    import look_header_live as hl
    import look_panel_live as pl
    for k in ("PROBE_AT", "FILL_AT", "WIPE_AT", "WIPE_WORD", "PICTURE_AT"):
        setattr(pl, k, layout[k])
    hl.HOME_PAINT, hl.FE_CFG = layout["HOME_PAINT"], layout["FE_CFG"]
    hl.DIM = {1: hl.FE_CFG + 0x14, 3: hl.FE_CFG + 0x24}


def of_build(path, live_path=None):
    """A built .hxf (its live.json beside it, or at live_path) -> (its layout, its live.json)."""
    import json
    from upstream import TOOLS
    sys.path.insert(0, TOOLS)
    import patch_amp as pa
    live = json.load(open(live_path or path + ".live.json"))
    e0 = pa.get_entry_swapped(pa.load_l6ia_from_any(path)[0], 0)
    return find(e0, int(live["meter"], 16), int(live["dm_cfg"], 16)), live


def apply_from(path):
    """Point the live tools' constants at this built .hxf's layout (for the emulator tests). -> the layout"""
    lay, _ = of_build(path, os.environ.get("HX_LIVE_JSON"))
    apply(lay)
    return lay


if __name__ == "__main__":
    for path in sys.argv[1:]:
        lay, live = of_build(path)
        print(os.path.basename(path), live["dm_cfg"], " ".join(f"{k}={v:#x}" for k, v in lay.items()))
