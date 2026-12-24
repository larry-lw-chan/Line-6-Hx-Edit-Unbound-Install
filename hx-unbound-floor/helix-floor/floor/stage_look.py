#!/usr/bin/env python3
"""Add Look A (header, screens, level meters, keyboard) to a built Helix Floor image. PC only, never shared.

  python stage_look.py BASE.hxf OUT.hxf --donor STOCK.hxf     (BASE.hxf.live.json beside BASE, or HX_LIVE_JSON)
  python stage_look.py --l6ia IN.l6ia OUT.l6ia --live LIVE.json   a build stage (the browser builder's), before packing
  python stage_look.py --prebuild BASE.hxf [BASE.hxf ...]          recompile the parts into m4/ for these builds' layouts
                                                                   (zig and LOOK_FONT needed; live.json beside each)

BASE is a Floor 3.80.0 build with the DSP meter and the Focus View pictures. Only Entry 0 changes:
  - segment 1 grows to hold the header module, the reset copy (m4/look_reset.s) and the screen module;
  - segment 2 gets the SDRAM parts appended (font, screen module's far part, meters, boot code), which the reset copy
    puts in place before the reset code zeroes there;
  - segment 3 (the audio core) gets the receive hooks (m4/m0_idle.s) and their three branches;
  - two words: the reset code's call of its zeroing goes by the copy, and the system delay's branch by the boot code
    (m4/look_boot.c), which switches the screens on once the home screen is up, with the RAM loaders' checks.
The output goes through floor_hxf.pack, so the partition guard runs on it.

The parts are compiled ahead of time (--prebuild, listed in m4/look_a.json) so that a build needs no compiler: the
browser builder has none. The boot code carries the DSP meter's address (dm_cfg) and the places of the build's own
modules it changes (look_layout.py), so it is compiled once per layout the builder's mixes have (two: with and without
NAM Pedal / Lite), and each build's layout is found again and checked against it. LOOK_COMPILE=1 compiles everything
fresh instead (needs zig and the font, as --prebuild)."""
import hashlib
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from upstream import TOOLS  # noqa: E402
sys.path.insert(0, TOOLS)
import l6ia  # noqa: E402
import patch_amp as pa  # noqa: E402
import floor_hxf  # noqa: E402
import hxf  # noqa: E402,F401
import stage_main  # noqa: E402
import look_layout  # noqa: E402

M4 = os.path.join(HERE, "m4")
MANIFEST = os.path.join(M4, "look_a.json")
# Segments 0 and 1 are the builds' own (NAM Pedal / Lite and the options change their sizes); Look A starts above
# segment 1's end. Segments 2 and 3 must be these, since Look A's parts follow them at fixed addresses.
SEG01_BASES = (0x10000000, 0x10088A30)
SEG23 = ((0x28000000, 0x156D20), (0x20000000, 0x66C4))
RESET_CALL = (0x10000118, 0x10000144)       # the instruction, and the zeroing it calls
DELAY_SLOT, DELAY_STOCK = 0x28156AF4, 0x1008971D
M0_START_CALL, M0_START_STOCK = 0x200034B4, 0x200007A8          # the stream start's mutex take
M0_STOP_LITERAL, M0_STOP_STOCK = 0x200009B8, 0x200045C9         # the I2S stop pointer the start-up hands out
M0_END_AT, M0_END_STOCK = 0x200009A6, bytes.fromhex("012003b0")  # movs r0, #1; add sp, #12
# What the parts are made from: m4/look_a.json records their MD5s, and test_look_prebuilt.py says when they are stale
SOURCES = ("look_layout.py", "m4/look_header.c", "m4/look_panel.c", "m4/io_meter.c", "m4/look_boot.c", "m4/look_reset.s", "m4/m0_idle.s",
           "look_header.py", "look_panel.py", "io_meter.py", "look_boot.py", "auto/look_header_live.py",
           "auto/look_panel_live.py", "auto/io_meter_live.py")
PART_FILES = {"header": "look_header.bin", "font": "look_font.bin", "panel": "look_panel.bin", "far": "look_panel_far.bin",
              "meter": "io_meter.bin"}


def md5(data):
    return hashlib.md5(data).hexdigest()


def sources_md5():
    return {s: md5(open(os.path.join(HERE, s), "rb").read().replace(b"\r\n", b"\n")) for s in SOURCES}


def bl(at, to):
    """The Thumb-2 BL at `at` to `to`."""
    off = to - (at + 4)
    assert off % 2 == 0 and -(1 << 24) <= off < (1 << 24), (hex(at), hex(to))
    s = off >> 24 & 1
    j1, j2 = (off >> 23 & 1) ^ 1 ^ s, (off >> 22 & 1) ^ 1 ^ s
    return struct.pack("<2H", 0xF000 | s << 10 | off >> 12 & 0x3FF, 0xD000 | j1 << 13 | j2 << 11 | off >> 1 & 0x7FF)


def compiled(dm_cfg, layout):
    """Everything compiled now (zig, LOOK_FONT): the same shape as prebuilt()."""
    import look_boot as lb
    look_layout.apply(layout)
    built = lb.parts()
    boot, syms = lb.boot(dm_cfg, built)
    m0, m0_syms = lb.audio()
    return {"built": built, "boot": boot, "symbols": syms, "reset": lb.reset(), "m0": m0, "m0_symbols": m0_syms,
            "boot_va": lb.VA, "reset_va": lb.RESET_VA, "reset_end": lb.RESET_END, "blob_at": lb.BLOB_AT, "magic": lb.MAGIC,
            "m0_at": lb.M0_AT, "m0_end": lb.M0_END}


def prebuild(bases):
    """Compile the parts for these builds' layouts into m4/ and list them in m4/look_a.json."""
    font = os.environ.get("LOOK_FONT")
    assert font and os.path.exists(font), "set LOOK_FONT to Roboto-Bold.ttf (look_header.font_path)"
    layouts = {}
    for path in bases:
        lay, live = look_layout.of_build(path)
        dm = int(live["dm_cfg"], 16)
        assert layouts.setdefault(dm, lay) == lay, f"{path}: another layout with the same dm_cfg {dm:#x}"
    man = None
    for dm, lay in sorted(layouts.items()):
        p = compiled(dm, lay)
        if man is None:
            parts = {}
            for name, (at, data) in p["built"].items():
                open(os.path.join(M4, PART_FILES[name]), "wb").write(data)
                parts[name] = {"at": hex(at), "file": PART_FILES[name], "md5": md5(data)}
            open(os.path.join(M4, "look_reset.bin"), "wb").write(p["reset"])
            open(os.path.join(M4, "m0_idle.bin"), "wb").write(p["m0"])
            man = {"font_md5": md5(open(font, "rb").read()), "sources": sources_md5(), "parts": parts,
                   "reset": {"at": hex(p["reset_va"]), "end": hex(p["reset_end"]), "file": "look_reset.bin",
                             "md5": md5(p["reset"])},
                   "m0": {"at": hex(p["m0_at"]), "end": hex(p["m0_end"]), "file": "m0_idle.bin", "md5": md5(p["m0"]),
                          "symbols": {k: hex(v) for k, v in p["m0_symbols"].items()}},
                   "boot_va": hex(p["boot_va"]), "blob_at": hex(p["blob_at"]), "magic": hex(p["magic"]), "boot": {}}
        f = f"look_boot_{dm:08x}.bin"
        open(os.path.join(M4, f), "wb").write(p["boot"])
        man["boot"][hex(dm)] = {"file": f, "md5": md5(p["boot"]), "symbols": {k: hex(v) for k, v in p["symbols"].items()},
                                "layout": {k: hex(v) for k, v in lay.items()}}
    json.dump(man, open(MANIFEST, "w", newline="\n"), indent=1)
    open(MANIFEST, "a", newline="\n").write("\n")
    print(f"wrote {MANIFEST}: {len(man['parts'])} parts, the reset copy, the audio hooks, boot code for "
          + ", ".join(man["boot"]))


def prebuilt(dm_cfg, layout):
    """The parts m4/look_a.json lists, checked against their MD5s, with the boot code made for this layout."""
    man = json.load(open(MANIFEST))
    boot = man["boot"].get(hex(dm_cfg))
    if not boot:
        raise SystemExit(f"no Look A boot code for this build's DSP meter address {dm_cfg:#x} (it has "
                         f"{', '.join(man['boot'])}): run stage_look.py --prebuild with a build of this mix too")
    if {k: int(v, 16) for k, v in boot["layout"].items()} != layout:
        raise SystemExit(f"this build's modules are not where m4/{boot['file']} was made for: run stage_look.py --prebuild")

    def load(e):
        data = open(os.path.join(M4, e["file"]), "rb").read()
        assert md5(data) == e["md5"], f"m4/{e['file']} is not the one m4/look_a.json lists"
        return data

    h = lambda v: int(v, 16)
    return {"built": {name: (h(e["at"]), load(e)) for name, e in man["parts"].items()}, "boot": load(boot),
            "symbols": {k: h(v) for k, v in boot["symbols"].items()}, "reset": load(man["reset"]), "m0": load(man["m0"]),
            "m0_symbols": {k: h(v) for k, v in man["m0"]["symbols"].items()}, "boot_va": h(man["boot_va"]),
            "reset_va": h(man["reset"]["at"]), "reset_end": h(man["reset"]["end"]), "blob_at": h(man["blob_at"]),
            "magic": h(man["magic"]), "m0_at": h(man["m0"]["at"]), "m0_end": h(man["m0"]["end"])}


def add(e0, live, p=None):
    """Entry 0 with Look A -> (the new bytes, what went where). live: the build's live.json (meter, dm_cfg)."""
    dm_cfg = int(live["dm_cfg"], 16)
    layout = look_layout.find(e0, int(live["meter"], 16), dm_cfg)
    p = p or (compiled(dm_cfg, layout) if os.environ.get("LOOK_COMPILE") == "1" else prebuilt(dm_cfg, layout))
    built = p["built"]
    segs = stage_main.segments(e0)
    layout = tuple((d, n) for _, _, n, d, _ in segs)
    assert len(layout) == 4 and tuple(d for d, _ in layout[:2]) == SEG01_BASES and layout[2:] == SEG23, \
        "not the segments of a Floor build: " + str([(hex(d), hex(n)) for d, n in layout])
    seg1_end = layout[1][0] + layout[1][1]
    if seg1_end > built["header"][0]:
        raise SystemExit(f"this build's segment 1 ends at {seg1_end:#x}, past Look A's header module at "
                         f"{built['header'][0]:#x}: Look A does not fit this mix")
    assert segs[-1][4] == len(e0), "bytes after the last segment"
    data = [bytearray(e0[q:q + n]) for _, q, n, _, _ in segs]
    bases = [d for d, _ in layout]
    boot, syms, reset = p["boot"], p["symbols"], p["reset"]
    m0, m0_syms = p["m0"], p["m0_symbols"]

    def at(addr, n):
        for k, base in enumerate(bases):
            if base <= addr and addr + n <= base + len(data[k]):
                return data[k], addr - base
        raise SystemExit(f"{addr:#x} not in a segment")

    def swap(addr, want, new):
        seg, o = at(addr, len(want))
        assert bytes(seg[o:o + len(want)]) == want, f"{addr:#x} is not as expected: {bytes(seg[o:o + len(want)]).hex()}"
        seg[o:o + len(new)] = new

    def append(k, addr, code, limit):
        """code at addr, at or after segment k's end, the gap zero."""
        end = bases[k] + len(data[k])
        assert end <= addr and addr + len(code) <= limit, f"{addr:#x} + {len(code)}: segment {k} ends at {end:#x}"
        data[k] += bytes(addr - end) + code

    # segment 1: header, reset copy, screens (spare local SRAM the live trials ran in; the top 4 KB stay free)
    append(1, *built["header"], p["reset_va"])
    append(1, p["reset_va"], reset, p["reset_end"])
    append(1, *built["panel"], 0x10091000)
    # segment 2: the SDRAM parts after the program, for the reset copy
    sdram = [built["font"], built["far"], built["meter"], (p["boot_va"], boot)]
    spans = sorted((a, a + len(b)) for a, b in sdram)
    assert all(x[1] <= y[0] for x, y in zip(spans, spans[1:])), spans
    assert all(len(b) % 4 == 0 and a % 4 == 0 and 0x29F00000 <= a < 0x2A000000 for a, b in sdram)
    blob = struct.pack("<2I", p["magic"], len(sdram)) + b"".join(struct.pack("<2I", a, len(b) // 4) + b for a, b in sdram)
    assert p["blob_at"] == SEG23[0][0] + SEG23[0][1] and p["blob_at"] + len(blob) < 0x285A3210
    data[2] += blob
    # segment 3: the audio core's hooks
    append(3, p["m0_at"], m0, p["m0_end"])
    # the branches
    swap(RESET_CALL[0], bl(*RESET_CALL), bl(RESET_CALL[0], p["reset_va"]))
    swap(DELAY_SLOT, struct.pack("<I", DELAY_STOCK), struct.pack("<I", syms["lb_delay"] | 1))
    swap(M0_START_CALL, bl(M0_START_CALL, M0_START_STOCK), bl(M0_START_CALL, m0_syms["pre"]))
    swap(M0_STOP_LITERAL, struct.pack("<I", M0_STOP_STOCK), struct.pack("<I", m0_syms["idle"] | 1))
    swap(M0_END_AT, M0_END_STOCK, bl(M0_END_AT, m0_syms["boot"]))
    out = bytearray(e0[:0x34])
    for k, base in enumerate(bases):
        out += struct.pack("<3I", len(data[k]), base, len(out) + 12 + len(data[k])) + data[k]
    struct.pack_into("<I", out, 4, len(out))
    out = l6ia.fix_internal_crcs(bytes(out))
    info = {"boot": p["boot_va"], "symbols": syms, "m0": m0_syms, "blob": len(blob),
            "segments": [(base, len(d)) for base, d in zip(bases, data)]}
    return out, info


def with_look(data, live):
    """An unpacked image (l6ia bytes) -> the same with Look A in Entry 0, every other entry unchanged."""
    e0 = pa.get_entry_swapped(data, 0)
    new, info = add(e0, live)
    img, _, _ = l6ia.rebuild_archive(data, {0: new})
    assert pa.get_entry_swapped(img, 0) == new and pa.get_entry_swapped(img, 1) == pa.get_entry_swapped(data, 1)
    count = len(l6ia.parse(data))
    assert len(l6ia.parse(img)) == count
    for i in range(1, count):
        assert pa.get_entry_swapped(img, i) == pa.get_entry_swapped(data, i), f"Entry {i} changed"
    for base_, n in info["segments"]:
        print(f"  segment {base_:#x}: {n:#x} bytes")
    print(f"Entry 0 {len(e0):#x} -> {len(new):#x}; SDRAM parts {info['blob']} bytes; boot code at {info['boot']:#x}")
    return img


def main():
    a = sys.argv[1:]
    if a[:1] == ["--prebuild"] and len(a) > 1:
        return prebuild(a[1:])
    if len(a) == 5 and a[0] == "--l6ia" and a[3] == "--live":
        img = with_look(open(a[1], "rb").read(), json.load(open(a[4])))
        open(a[2], "wb").write(img)
        print(f"wrote {a[2]}")
        return
    if len(a) != 4 or a[2] != "--donor":
        sys.exit(__doc__)
    base, out, stock = a[0], a[1], a[3]
    live = json.load(open(os.environ.get("HX_LIVE_JSON") or base + ".live.json"))
    raw = open(base, "rb").read()
    assert hashlib.md5(raw).hexdigest() == live["hxf_md5"], "the live.json is not this base build's"
    donor = open(stock, "rb").read()
    assert hashlib.md5(donor).hexdigest() == floor_hxf.FLOOR_MD5, "the donor must be the stock Floor 3.80.0 .hxf"
    data, _ = pa.load_l6ia_from_any(base)
    img = with_look(data, live)
    packed = floor_hxf.pack(img, donor)
    open(out, "wb").write(packed)
    live = dict(live, hxf_md5=hashlib.md5(packed).hexdigest())
    json.dump(live, open(out + ".live.json", "w"), indent=1)
    print(f"wrote {out}\nPersonal build. MD5 {hashlib.md5(packed).hexdigest()}")


if __name__ == "__main__":
    main()
