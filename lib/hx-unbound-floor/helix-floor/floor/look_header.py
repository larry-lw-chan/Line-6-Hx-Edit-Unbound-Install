"""Look A, stage 1 header: builds m4/look_header.c (linked at VA) and the font blob it draws with.

  python look_header.py        writes m4/look_header.bin, prints both sizes

The font is Roboto Bold from the user's fonts folder (or LOOK_FONT). Blob (little endian): u32 "LAF4", u32 size, 8 x s8
the snapshot digits' x offsets inside their square, 5 x u8 each atlas's capital centre row, 3 pad, 5 x u32 atlas offsets
(preset, snapshot, digit, label, small); an atlas: u16 height, u16 0, 95 x {u8 advance, u8 inked width, u8 first inked
row, u8 inked rows, u32 offset of its pixels}; pixels are 4-bit alpha, eight a little-endian word (low nibble first),
each row starting a new word, the rows and the right-hand columns without ink left out.
"""
import os
import struct
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "m4", "look_header.c")
BIN = os.path.join(HERE, "m4", "look_header.bin")
VA = 0x1008CD00                 # the spare local SRAM range stage 0 tested (the owner accepted it for live trials), 0x40
                                # above where it was tried: NAM Lite's builds end segment 1 at 0x1008CCCC
CODE_LIMIT = 0x1008E540 - 0x1008CD00    # up to the screen module (look_panel.py)
FONT_VA = 0x29F80000            # working memory stage 0 saw untouched
FONT_LIMIT = 0xF000             # above it the module keeps a lifted block's rows
FIRST, LAST = 32, 126
# preset, snapshot, digit, label, small, then the input / output tiles' name and tag: px, squeeze
SIZES = ((46, 0.70), (30, 0.70), (34, 0.92), (17, 0.90), (18, 0.80), (14, 0.86), (11, 0.95))
# the inputs and outputs in the stock's order (its picture table), then path 2 fed from path 1: drawing, name.
# Drawings: J a plug, M a microphone, U USB / digital, R an output, D to / from the other path, X nothing
IO = (("X", "None"), ("J", "Multi"), ("J", "Guitar"), ("J", "Aux"), ("J", "Variax"), ("J", "Mags"), ("M", "Mic"),
      ("J", "Return 1"), ("J", "Return 2"), ("J", "Return 3"), ("J", "Return 4"), ("J", "Ret 1/2"), ("J", "Ret 3/4"),
      ("U", "S/PDIF"), ("U", "USB 3/4"), ("U", "USB 5/6"), ("U", "USB 7/8"),
      ("X", "None"), ("R", "Multi"), ("D", "Path 2A"), ("D", "Path 2B"), ("D", "2A+B"), ("R", "1/4\""), ("R", "XLR"),
      ("R", "Send 1/2"), ("R", "Send 3/4"), ("U", "Digital"), ("U", "USB 1/2"), ("U", "USB 3/4"), ("U", "USB 5/6"),
      ("D", "From 1"))
DRAWINGS = "JMURDX"
PACKED = (None, None, "12345678", "DSP", "P0123456789%age of",  # the characters an atlas carries (None: all of ASCII)
          "".join(sorted(set("".join(n for _, n in IO)))), "INOUT", DRAWINGS)
SIDE = 38                                                 # as in the module: the snapshot digit's square

LD = """ENTRY(entry)
SECTIONS {
  . = %#x;
  .text : { KEEP(*(.text.entry)) *(.text*) *(.rodata*) }
  .data : { *(.data*) *(.bss*) *(COMMON) }
  /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment) *(.note*) }
}
"""


def font_path():
    return os.environ.get("LOOK_FONT") or os.path.join(os.environ["LOCALAPPDATA"], "Microsoft", "Windows", "Fonts", "Roboto-Bold.ttf")


class Atlas:
    """ASCII glyphs of one size: per character (advance, width, 4-bit alpha values row by row), all the same height."""

    def __init__(self, px, squeeze):
        f = ImageFont.truetype(font_path(), px)
        asc, desc = f.getmetrics()
        self.h = asc + desc
        self.g = {}
        for code in range(FIRST, LAST + 1):
            ch = chr(code)
            adv = f.getlength(ch)
            w = max(1, int(adv + 2))
            im = Image.new("L", (w, self.h), 0)
            ImageDraw.Draw(im).text((0, 0), ch, font=f, fill=255)
            if squeeze != 1:
                im = im.resize((max(1, round(w * squeeze)), self.h), Image.LANCZOS)
            a = [(v * 15 + 127) // 255 for v in im.tobytes()]
            self.g[ch] = (max(1, round(adv * squeeze)), im.width, a)

    def width(self, s):
        return sum(self.g.get(c, self.g["?"])[0] for c in s)

    def ink(self, ch):
        """(x0, y0, x1, y1) of a glyph's visible pixels (at least half covered), ends excluded."""
        _, w, a = self.g[ch]
        xs = [i % w for i, v in enumerate(a) if v >= 8]
        ys = [i // w for i, v in enumerate(a) if v >= 8]
        return min(xs), min(ys), max(xs) + 1, max(ys) + 1


class Drawings(Atlas):
    """The input / output tiles' small drawings as glyphs (drawn 8 times larger, then reduced)."""

    def __init__(self):
        self.h, w, k = 18, 28, 8
        self.g = {chr(c): (1, 1, [0] * self.h) for c in range(FIRST, LAST + 1)}
        for ch in DRAWINGS:
            im = Image.new("L", (w * k, self.h * k), 0)
            d = ImageDraw.Draw(im)

            def box(x0, y0, x1, y1, r=0):
                d.rounded_rectangle([x0 * k, y0 * k, x1 * k - 1, y1 * k - 1], r * k, fill=255)

            def line(*pts, width=2.4):
                d.line([(x * k, y * k) for x, y in pts], fill=255, width=int(width * k), joint="curve")

            def dot(x, y, r):
                d.ellipse([(x - r) * k, (y - r) * k, (x + r) * k, (y + r) * k], fill=255)

            if ch == "J":                                   # a 1/4" plug
                line((0, 9), (6, 9), width=2)
                box(5, 5, 17, 13, 2)
                box(17, 7, 25, 11)
                dot(25, 9, 2.8)
            elif ch == "M":
                box(10, 0, 18, 11, 4)
                d.arc([7 * k, 2 * k, 21 * k, 15 * k], 0, 180, fill=255, width=2 * k)
                line((14, 14), (14, 18), width=2)
            elif ch == "U":                                 # the USB fork
                line((14, 1), (14, 15), width=2)
                dot(14, 15.5, 2.4)
                line((14, 12), (8, 8), (8, 6), width=1.8)
                line((14, 10), (20, 7), (20, 5), width=1.8)
                dot(8, 5, 2)
                box(18, 2, 22, 6)
                d.polygon([(11 * k, 4 * k), (14 * k, 0), (17 * k, 4 * k)], fill=255)
            elif ch == "R":
                line((6, 9), (22, 9))
                line((16, 3), (22, 9), (16, 15))
            elif ch == "D":
                line((14, 1), (14, 16))
                line((8, 10), (14, 16), (20, 10))
            else:
                line((8, 3), (20, 15))
                line((8, 15), (20, 3))
            im = im.resize((w, self.h), Image.LANCZOS)
            self.g[ch] = (w, w, [(v * 15 + 127) // 255 for v in im.tobytes()])

    def ink(self, ch):
        return 0, 0, 28, self.h


def atlases():
    return [Atlas(*s) for s in SIZES] + [Drawings()]


def offsets_for(at):
    """The snapshot digits' x offsets inside their square (centred by visible pixels), and per atlas the row its capitals
    are centred on."""
    digits = []
    for ch in "12345678":
        x0, _, x1, _ = at[2].ink(ch)
        digits.append((SIDE - (x1 - x0)) // 2 - x0)
    return digits, [(a.ink("H")[1] + a.ink("H")[3]) // 2 for a in at]


def font_blob(at=None):
    at = at or atlases()
    digits, centres = offsets_for(at)
    head = 8 + 8 + 8 + 4 * (len(at) + 1)
    body, offsets = bytearray(), []
    for a, only in zip(at, PACKED):
        body += bytes(-len(body) % 4)
        offsets.append(head + len(body))
        table = len(body)
        body += struct.pack("<HH", a.h, 0) + bytes(8 * 95)
        for k in range(95):
            ch = chr(FIRST + k)
            adv, w, alpha = a.g[ch]
            ink = [i for i, v in enumerate(alpha) if v and (only is None or ch in only)]
            top, rows = (ink[0] // w, ink[-1] // w + 1 - ink[0] // w) if ink else (0, 0)
            cut = max((i % w for i in ink), default=-1) + 1          # columns up to the last inked one
            struct.pack_into("<BBBBI", body, table + 4 + 8 * k, adv, cut, top, rows, head + len(body))
            for j in range(top, top + rows):
                row = alpha[j * w:j * w + cut]
                for i in range(0, cut, 8):
                    body += struct.pack("<I", sum(v << 4 * n for n, v in enumerate(row[i:i + 8])))
    body += bytes(-len(body) % 4)
    offsets.append(head + len(body))
    for drawing, name in IO:
        assert len(name) <= 8, name
        body += (drawing + name).encode().ljust(10, b"\0")
    blob = struct.pack("<4sI", b"LAF5", head + len(body))
    blob += struct.pack("<8b8B9I", *digits, *centres, *offsets) + body
    blob += bytes(-len(blob) % 4)
    assert len(blob) <= FONT_LIMIT, len(blob)
    return blob


def c555(r, g, b):
    return (r >> 3) << 10 | (g >> 3) << 5 | b >> 3


TILE_EDGE, TILE_GREY = c555(66, 66, 66), c555(115, 115, 115)      # neutral: a bluish grey reads as a blue category


def coverage(i, j, w, h, r):
    """Of pixel (i, j) in a rounded w x h rectangle: how many of 4 x 4 samples are inside."""
    n = 0
    for sj in range(4):
        for si in range(4):
            px, py = i + (si + 0.5) / 4, j + (sj + 0.5) / 4
            if 0 <= px <= w and 0 <= py <= h:
                dx, dy = max(r - px, px - (w - r), 0), max(r - py, py - (h - r), 0)
                n += dx * dx + dy * dy <= r * r
    return n


def mix(under, over, n):
    return sum((((under >> sh & 31) * (16 - n) + (over >> sh & 31) * n + 8) >> 4) << sh for sh in (10, 5, 0))


def tile_tables():
    """look_tiles.h: the plain tile's corner (a 48 px edge round a black inside 1 px in), the selected ring's two
    coverages (54 px outside, the 46 px inside 4 px in), the underline's ends and the dot."""
    def table(kind, name, rows):
        body = ",\n".join("    { %s }" % ", ".join(str(v) for v in row) for row in rows)
        return f"static const {kind} {name}[{len(rows)}][{len(rows[0])}] = {{\n{body} }};\n"

    corner = [[mix(mix(0, TILE_EDGE, coverage(i, m, 48, 48, 9)), 0, coverage(i - 1, m - 1, 46, 46, 8)) for i in range(9)]
              for m in range(9)]
    return (f"#define TILE_EDGE {TILE_EDGE}\n#define TILE_GREY {TILE_GREY}\n"
            + table("u16", "tile_corner", corner)
            + table("u8", "ring_out", [[coverage(i, m, 54, 54, 11) for i in range(12)] for m in range(12)])
            + table("u8", "ring_in", [[coverage(i - 4, m - 4, 46, 46, 8) for i in range(12)] for m in range(12)])
            + table("u8", "line_end", [[coverage(i, j, 36, 3, 1.5) for i in range(2)] for j in range(3)])
            + table("u8", "dot", [[coverage(i, j, 6, 6, 3) for i in range(6)] for j in range(6)]))


def build():
    """Compile and link at VA -> the code bytes (also written to m4/look_header.bin)."""
    with tempfile.TemporaryDirectory() as d:
        ld, elf, binf = os.path.join(d, "m.ld"), os.path.join(d, "m.elf"), os.path.join(d, "m.bin")
        open(ld, "w").write(LD % VA)
        open(os.path.join(d, "look_tiles.h"), "w").write(tile_tables())
        zig = [sys.executable, "-m", "ziglang"]
        env = dict(os.environ, ZIG_LOCAL_CACHE_DIR=os.path.join(d, "l"), ZIG_GLOBAL_CACHE_DIR=os.path.join(d, "g"))
        subprocess.run(zig + ["cc", "-target", "thumb-freestanding-eabi", "-mcpu=cortex_m4", "-Os", "-ffreestanding", "-fno-builtin",
                              "-fno-sanitize=undefined", "-fno-unwind-tables", "-fno-asynchronous-unwind-tables", "-nostdlib", "-g0",
                              f"-DVA={VA:#x}u", "-Wall", "-Werror", "-I", d, "-Wl,-T," + ld, "-Wl,-e,entry", SRC, "-o", elf], check=True, timeout=180, env=env)
        subprocess.run(zig + ["objcopy", "-O", "binary", elf, binf], check=True, timeout=60, env=env)
        code = open(binf, "rb").read()
    code += bytes(-len(code) % 4)
    assert len(code) <= CODE_LIMIT, f"code {len(code)} bytes, limit {CODE_LIMIT}"
    open(BIN, "wb").write(code)
    return code


if __name__ == "__main__":
    code, blob = build(), font_blob()
    print(f"code {len(code)} of {CODE_LIMIT} bytes at {VA:#x}; font {len(blob)} of {FONT_LIMIT} bytes at {FONT_VA:#x}")
