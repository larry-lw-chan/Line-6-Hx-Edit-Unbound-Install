"""Build the code that puts Look A into a firmware build (stage_look.py adds it to an image):

  m4/look_boot.c    the three RAM loaders as one routine on the unit, with their addresses and tables (SDRAM, VA)
  m4/look_reset.s   copies the SDRAM parts into place at reset (spare local SRAM between the header and screen modules)
  m4/m0_idle.s      the audio core's hooks that keep USB audio's receive running for the level meters

  python look_boot.py LIVE.json      builds all three for the image the live.json is of (prints sizes)

Every address and table comes from the modules the RAM trials use, so the build writes what was tried."""
import json
import os
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "auto"))
sys.path.insert(1, os.path.join(HERE, "auto", "hx"))
try:
    import hx_ctl  # noqa: E402,F401
except ImportError:                      # the live tools' USB link (auto/hx, not in the repository): only their constants
    import types                         # are read here
    sys.modules["hx_ctl"] = types.ModuleType("hx_ctl")
import io_meter as im  # noqa: E402
import io_meter_live as ml  # noqa: E402
import look_header as lh  # noqa: E402
import look_header_live as hl  # noqa: E402
import look_panel as lp  # noqa: E402
import look_panel_live as pl  # noqa: E402

M4 = os.path.join(HERE, "m4")
VA = 0x29F60000                 # SDRAM, beside the live tools' stubs and under the meters: nothing else names it
LIMIT = 0x8000
METER_VA = im.VA
RESET_VA, RESET_END = 0x1008E4E0, lp.VA                 # the gap the header module leaves
BLOB_AT = 0x28156D20            # the end of segment 2, and the start of what the reset code zeroes
ZERO = 0x10000145               # the reset code's zeroing routine (thumb)
MAGIC = 0x3141414C              # "LAA1"
M0_AT, M0_END = 0x200066D0, 0x20006800                  # up to the audio core's zeroed data
LOOPS = (0x280A1F95, 0x280A1FFF)                        # as m4/io_meter.c: the foot switch loop's delay calls
SYMBOLS = ("lb_status", "lb_ticks", "lb_background", "lb_delay")

LD = """ENTRY(entry)
SECTIONS {
  . = %#x;
  .text : { KEEP(*(.text.entry)) *(.text*) *(.rodata*) }
  .data : { *(.data*) *(.bss*) *(COMMON) }
  /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment) *(.note*) }
}
"""


def word(data):
    return struct.unpack_from("<I", data, 0)[0]


def parts():
    """The modules the build carries, built now: name -> (address, bytes)."""
    header, font = lh.build(), lh.font_blob()
    panel = lp.build()
    far = open(lp.FAR_BIN, "rb").read()
    meter = im.build()
    return {"header": (lh.VA, header), "font": (lh.FONT_VA, font), "panel": (lp.VA, panel), "far": (lp.FAR_VA, far),
            "meter": (METER_VA, meter)}


def config(dm_cfg, built):
    """look_boot_cfg.h's text."""
    kinds = ("text", "image", "rect", "size", "slider")
    names = list(lp.HOOKS)
    assert tuple(names[:5]) == kinds, names
    assert ml.PANEL_OLD_PRESENT == lp.VA + 24 and hl.ENTRY == lh.VA | 1
    c = open(lp.SRC).read()                     # the screen module names the header module's place itself
    assert f"#define LH {lh.VA:#x}u " in c and f"#define LH_END {lp.VA:#x}u" in c, "m4/look_panel.c's LH, LH_END"
    out = []

    def d(name, v):
        out.append(f"#define {name} {v:#010x}u")

    def table(name, rows, kind="u32"):
        body = ",\n".join("    { %s }" % ", ".join(f"{v:#x}u" for v in r) for r in rows)
        out.append(f"static const {kind} {name}[{len(rows)}][{len(rows[0])}] = {{\n{body} }};")

    def array(name, values, kind="u32"):
        out.append(f"static const {kind} {name}[{len(values)}] = {{ {', '.join(f'{v:#x}u' for v in values)} }};")

    # the header
    for name, v in (("NODE_PTR", hl.NODE_PTR), ("HANDLER_STOCK", hl.HANDLER), ("HOME_VIEW", hl.OBJECT),
                    ("HOME_PAINT", hl.HOME_PAINT), ("HEADER_ENTRY", hl.ENTRY), ("HEADER_VA", lh.VA), ("FE_CFG", hl.FE_CFG),
                    ("DM_CFG", dm_cfg), ("FONT_VA", lh.FONT_VA)):
        d(name, v)
    assert hl.HALF == struct.pack("<2I", 1, 0x3DEF)
    array("DIM_AT", [hl.DIM[k] for k in sorted(hl.DIM)])
    # the screens
    assert pl.HOME_VIEW == hl.OBJECT and pl.HANDLER_STOCK == hl.HANDLER and pl.NODE_AT == hl.NODE_PTR
    for name in ("PRESENT_LITERAL", "PROBE_AT", "PROBE_OLD", "PROBE_NEW", "PICTURE_AT", "WIPE_AT", "WIPE_WORD", "SLOT_AT",
                 "LABEL", "TEXT_FN", "TEXT_LITERAL", "POST_LITERAL", "FILL_AT", "BG_AT", "ARROW", "HOME_SIZE"):
        d(name, getattr(pl, name))
    for name, v in (("PICTURE_OLD", pl.PICTURE_OLD), ("PICTURE_NEW", pl.PICTURE_NEW), ("WIPE_OLD", pl.WIPE_OLD),
                    ("WIPE_NEW", pl.WIPE_NEW), ("WIPE_SIZE", pl.WIPE_SIZE), ("FILL_OLD", pl.FILL_OLD),
                    ("FILL_NEW", pl.FILL_NEW)):
        d(name, word(v))
    d("NO_SETTING", struct.unpack("<H", pl.NO_SETTING)[0])
    assert pl.SLOT_AT % 2 == 0 and [e[2] for e in pl.ENTRIES] == [pl.SLOT_AT, pl.SLOT_AT + 2]
    array("SETTING_ID", [e[0] for e in pl.ENTRIES])
    table("SETTING_LABEL", [list(e[1]) for e in pl.ENTRIES], "u8")
    array("LABEL_TABLE", list(pl.LABEL_TABLES))
    d("PANEL_VA", lp.VA)
    d("PANEL_FAR", lp.FAR_VA)
    for name in ("PRESENT_AT", "HANDLER_AT", "HOME_AT", "POST_AT", "TEXT_AT", "OLD_POST_AT", "OLD_HOME_AT",
                 "SETTINGS_BYTES_AT", "OLD_TEXT_AT", "OLD_HANDLER_AT"):
        d(name, getattr(lp, name))
    d("HOOKS", len(names))
    array("HOOK_AT", [lp.HOOKS[n][0] for n in names])
    array("HOOK_OFF", [lp.HOOKS[n][1] for n in names])
    table("HOOK_STOCK", [list(struct.unpack("<2I", bytes.fromhex(pl.STOCK[n]))) for n in names])
    array("ORDER", [names.index(n) for n in pl.ORDER])
    d("PAINTS", len(pl.PAINTS))
    table("PAINT", [[slot, stock, view or 0, mine, old] for slot, stock, view, mine, old in pl.PAINTS])
    d("KIND_IMAGE", kinds.index("image"))
    d("KIND_RECT", kinds.index("rect"))
    d("KIND_SIZE", kinds.index("size"))
    array("SURFACE", [pl.SURFACE.get(k, 0) for k in kinds])
    for name, rows in (("PANEL", pl.PANEL), ("CATEGORY", pl.CATEGORY), ("PRESET_LIST", pl.PRESET_LIST)):
        table(name, [[r[0], r[1], r[2], kinds.index(r[3]), r[4], *r[5:]] for r in rows])
    d("MOVES_MAX", 192)
    # the meters and the delay
    d("METER_VA", METER_VA)
    for name, v in (("METER_PRESENT_AT", im.PRESENT_AT), ("METER_OLD_PRESENT_AT", im.OLD_PRESENT_AT),
                    ("METER_TICK_AT", im.TICK_AT), ("METER_OLD_TICK_AT", im.OLD_TICK_AT), ("DELAY_SLOT", ml.DELAY_SLOT),
                    ("DELAY_STOCK", ml.DELAY_STOCK), ("LOOP_A", LOOPS[0]), ("LOOP_B", LOOPS[1])):
        d(name, v)
    # the first word of every part: a build that lost one stays stock
    for name, key in (("HEADER_WORD", "header"), ("PANEL_WORD", "panel"), ("FAR_WORD", "far"), ("METER_WORD", "meter"),
                      ("FONT_WORD", "font")):
        d(name, word(built[key][1]))
    return "\n".join(out) + "\n"


def zig(args, d):
    env = dict(os.environ, ZIG_LOCAL_CACHE_DIR=os.path.join(d, "l"), ZIG_GLOBAL_CACHE_DIR=os.path.join(d, "g"))
    subprocess.run([sys.executable, "-m", "ziglang"] + args, check=True, timeout=180, env=env)


def symbols(elf, names):
    shoff, = struct.unpack_from("<I", elf, 0x20)
    size, count = struct.unpack_from("<2H", elf, 0x2E)
    sections = [struct.unpack_from("<10I", elf, shoff + size * k) for k in range(count)]
    out = {}
    for s in sections:
        if s[1] != 2:                                   # SHT_SYMTAB
            continue
        strings = sections[s[6]][4]
        for at in range(s[4], s[4] + s[5], 16):
            name, value = struct.unpack_from("<2I", elf, at)
            text = elf[strings + name:elf.index(bytes(1), strings + name)].decode()
            if text in names:
                out[text] = value & ~1                      # (a function's address carries the thumb bit)
    assert sorted(out) == sorted(names), out
    return out


def compile_(src, flags, at, names=(), ld=LD):
    """src linked at `at` -> (bytes, {name: address})."""
    with tempfile.TemporaryDirectory() as d:
        script, elf, binf = os.path.join(d, "m.ld"), os.path.join(d, "m.elf"), os.path.join(d, "m.bin")
        open(script, "w").write(ld % at)
        zig(["cc", "-target", "thumb-freestanding-eabi", "-nostdlib", "-g" if names else "-g0", "-fno-sanitize=undefined",
             "-Wl,-T," + script] + flags + [src, "-o", elf], d)
        zig(["objcopy", "-O", "binary", elf, binf], d)
        data = open(binf, "rb").read()
        found = symbols(open(elf, "rb").read(), names) if names else {}
    return data + bytes(-len(data) % 4), found


def boot(dm_cfg, built):
    """-> (the boot module's bytes, its symbols)."""
    with tempfile.TemporaryDirectory() as d:
        open(os.path.join(d, "look_boot_cfg.h"), "w").write(config(dm_cfg, built))
        code, syms = compile_(os.path.join(M4, "look_boot.c"),
                              ["-mcpu=cortex_m4", "-mfloat-abi=soft", "-Os", "-ffreestanding", "-fno-builtin",
                               "-fno-unwind-tables", "-fno-asynchronous-unwind-tables", "-fno-vectorize", "-Wall", "-Werror",
                               "-Wno-unused-const-variable", "-I", d, "-Wl,-e,entry"], VA, SYMBOLS)
    assert len(code) <= LIMIT and VA + LIMIT <= METER_VA, len(code)
    return code, syms


ASM_LD = """SECTIONS {
  . = %#x;
  .text : { *(.text*) }
  /DISCARD/ : { *(.ARM.exidx*) *(.ARM.attributes) *(.comment) *(.note*) }
}
"""


def reset():
    code, _ = compile_(os.path.join(M4, "look_reset.s"),
                       ["-mcpu=cortex_m4", "-x", "assembler-with-cpp", f"-DSRC={BLOB_AT:#x}", f"-DMAGIC={MAGIC:#x}",
                        f"-DZERO={ZERO:#x}", "-Wl,-e,look_reset"], RESET_VA, ld=ASM_LD)
    assert len(code) <= RESET_END - RESET_VA, len(code)
    return code


def audio():
    """-> (the audio core's hooks, {pre, idle, boot: address})."""
    with tempfile.TemporaryDirectory() as d:
        src = os.path.join(d, "m0.s")
        text = open(os.path.join(M4, "m0_idle.s")).read()
        open(src, "w").write(text.replace("pre:   ", "        .global pre\npre:   ", 1))
        code, syms = compile_(src, ["-mcpu=cortex_m0", "-Wl,-e,pre"], M0_AT, ("pre", "idle", "boot"), ASM_LD)
    assert len(code) <= M0_END - M0_AT and syms["pre"] == M0_AT, (len(code), syms)
    return code, syms


if __name__ == "__main__":
    dm = int(json.load(open(sys.argv[1]))["dm_cfg"], 16)
    built = parts()
    code, syms = boot(dm, built)
    print(f"boot {len(code)} of {LIMIT} bytes at {VA:#x}; reset copy {len(reset())} of {RESET_END - RESET_VA} bytes; "
          f"audio hooks {len(audio()[0])} of {M0_END - M0_AT} bytes")
