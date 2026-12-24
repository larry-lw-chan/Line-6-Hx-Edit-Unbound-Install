"""Emulator test of m4/io_meter.bin (build it first: python io_meter.py). Needs the owner's own built image:

  python test_io_meter.py BUILT.hxf

The stock picture table is read from the image; the three stock routines asked for a preset's input / output type are
replaced by stubs. Checks where meters appear, what they draw, that nothing else is written, and the two hooks."""
import struct
import sys

import capstone as cs
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5,
                               UC_ARM_REG_LR, UC_ARM_REG_SP, UC_ARM_REG_PC)

import io_meter as im
from test_look_panel import segments

CODE = open(im.BIN, "rb").read()
FB0, FB_SIZE = 0x285A3F50, 0xBB800
FBS = (FB0, FB0 + FB_SIZE)
HOME, MODELS_NODE, KEYS = 0x2818C21C, 0x28175358, 0x28188EB8
PICTURES = 0x280D794C
CTX, RING, DATA = 0x20006AF8, 0x20007BA0, 0x200058C4
RET, SP, OLD = 0x20000200, 0x2000BF00, 0x2000B000
LOOPS = (0x280A1F95, 0x280A1FFF)


def c5(r, g, b):
    return r << 10 | g << 5 | b


CARD, EDGE, INK, SCARD, CHOSEN = c5(4, 5, 6), c5(8, 9, 11), c5(29, 29, 30), c5(2, 3, 4), c5(22, 14, 28)
GREEN, RED, TRACK = c5(7, 25, 12), c5(28, 8, 7), c5(5, 6, 9)


class Unit:
    def __init__(self, segs):
        mu = self.mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        for base, size in ((0x10000000, 0x100000), (0x20000000, 0x10000), (0x28000000, 0x2000000)):
            mu.mem_map(base, size)
        for dst, seg in segs:
            if dst != 0x20000000:
                mu.mem_write(dst, bytes(seg))
        mu.mem_write(im.VA, CODE)
        self.types = {0: 1, 9: 2, 20: 0, 29: 1}      # path 1 Multi -> Path 2A; path 2 From 1 -> Multi
        for fn in (0x28114A1C, 0x28139A24, 0x28139BB0):
            mu.mem_write(fn, bytes.fromhex("00207047"))
        mu.hook_add(UC_HOOK_CODE, self.type_stub, begin=0x28139A24, end=0x28139A25)
        mu.hook_add(UC_HOOK_CODE, self.type_stub, begin=0x28139BB0, end=0x28139BB1)
        mu.mem_write(HOME, bytes(0x1A00))
        mu.mem_write(MODELS_NODE, bytes(4))
        for fb in FBS:
            mu.mem_write(fb, bytes(FB_SIZE))
        for e in range(8):
            mu.mem_write(RING + 32 * e, struct.pack("<8I", 0, 0, 0, 0, DATA + 0xE0 * e, 0, 0xC0, 0))
        self.count = 0

    def type_stub(self, mu, addr, size, _):
        mu.mem_write(mu.reg_read(UC_ARM_REG_R2), bytes([self.types.get(mu.reg_read(UC_ARM_REG_R1), 0)]))

    def word(self, a):
        return struct.unpack("<I", self.mu.mem_read(a, 4))[0]

    def put(self, a, v, fmt="<I"):
        self.mu.mem_write(a, struct.pack(fmt, v))

    def pixel(self, fb, x, y, v=None):
        if v is None:
            return struct.unpack("<H", self.mu.mem_read(fb + 2 * (y * 800 + x), 2))[0]
        self.put(fb + 2 * (y * 800 + x), v, "<H")

    def tile(self, k, g, cy, shown=1, draw=True):
        w = HOME + 0x9E4 + 0x4C * k
        self.put(w, self.word(PICTURES + 4 * 6 * g))
        self.put(w + 0x10, cy)
        self.put(w + 0x1D, shown, "<B")
        cx = 772 if k >> 2 else 28
        for fb in FBS if draw else ():
            for y in range(cy - 24, cy + 24):
                self.mu.mem_write(fb + 2 * (y * 800 + cx - 24), struct.pack("<H", EDGE if y == cy - 24 else CARD) * 48)

    def home(self):
        self.put(HOME, 1)
        self.tile(0, 1, 119)            # path 1 input: Multi
        self.tile(4, 19, 119)           # path 1 output: Path 2A
        self.tile(2, 0, 211)            # path 2 input: From 1
        self.put(HOME + 0x1908 + 0x1D, 1, "<B")
        self.tile(6, 18, 211)           # path 2 output: Multi

    def tick_once(self):
        self.run(im.VA + im.TICK_AT, lr=LOOPS[0])

    def run(self, at, r0=0, lr=RET | 1):
        mu = self.mu
        mu.reg_write(UC_ARM_REG_R0, r0)
        mu.reg_write(UC_ARM_REG_SP, SP)
        mu.reg_write(UC_ARM_REG_LR, lr)
        mu.emu_start(at | 1, lr & ~1, count=2_000_000)
        assert mu.reg_read(UC_ARM_REG_PC) == lr & ~1, hex(mu.reg_read(UC_ARM_REG_PC))
        assert mu.reg_read(UC_ARM_REG_SP) == SP

    def present(self, fb=FB0):
        self.run(im.VA + im.PRESENT_AT, fb)

    def tick(self, n=1, main=0, guitar=0, live=True):
        for _ in range(n):
            if live:
                self.count += 48
                self.put(CTX + 0x50, self.count)
                for e in range(8):
                    frame = [main, -main, 0, 0, 0, 0, guitar, 0]
                    self.mu.mem_write(DATA + 0xE0 * e, struct.pack("<48i", *(frame * 6)))
            self.tick_once()

    def bar(self, fb, x, y, w, h):
        """-> (lit pixels in the first row, its fill colour); every row alike."""
        rows = [struct.unpack("<%dH" % w, self.mu.mem_read(fb + 2 * ((y + j) * 800 + x), 2 * w)) for j in range(h)]
        assert all(r == rows[0] for r in rows), rows
        lit = sum(p in (GREEN, RED) for p in rows[0])
        assert all(p in (GREEN, RED) for p in rows[0][:lit]) and all(p == TRACK for p in rows[0][lit:]), rows[0]
        return lit, rows[0][0] if lit else None

    def blank(self, fb, x, y, w, h, bg=0):
        return all(self.pixel(fb, x + i, y + j) == bg for j in range(h) for i in range(w))


G, M = (4, 147, 48, 5), (748, 239, 48, 5)       # guitar under path 1's input, main under path 2's output


def main(path):
    segs = list(segments(path))
    u = Unit(segs)
    old = struct.pack("<H", 0x4770)
    u.mu.mem_write(OLD, old)
    u.put(im.VA + im.OLD_PRESENT_AT, OLD | 1)
    u.put(im.VA + im.OLD_TICK_AT, OLD | 1)

    # the stock code this relies on: the delay's branch, and the two calls of it in the foot switch task's loop
    assert u.mu.mem_read(0x28156AF0, 8) == bytes.fromhex("5ff800f0") + struct.pack("<I", 0x1008971D)
    md = cs.Cs(cs.CS_ARCH_ARM, cs.CS_MODE_THUMB | cs.CS_MODE_MCLASS)
    for ret in LOOPS:
        i = next(md.disasm(bytes(u.mu.mem_read(ret - 5, 4)), ret - 5))
        assert (i.mnemonic, i.op_str) == ("bl", "#0x28156af0"), (hex(ret), i.mnemonic, i.op_str)

    u.home()
    for fb in FBS:
        before = bytes(u.mu.mem_read(fb, FB_SIZE))
        u.present(fb)
        after = bytes(u.mu.mem_read(fb, FB_SIZE))
        changed = {((i // 2) % 800, (i // 2) // 800) for i in range(FB_SIZE) if before[i] != after[i]}
        inside = lambda p, r: r[0] <= p[0] < r[0] + r[2] and r[1] <= p[1] < r[1] + r[3]
        assert changed and all(inside(p, G) or inside(p, M) for p in changed), sorted(changed)[:10]
        assert u.bar(fb, *G)[0] == 0 and u.bar(fb, *M)[0] == 0
    print("home: meters under the guitar input and the main output only")

    moved = Unit(segs)                                    # another preset: the output tile sits higher
    moved.mu.mem_write(OLD, old)
    moved.put(im.VA + im.OLD_PRESENT_AT, OLD | 1)
    moved.put(im.VA + im.OLD_TICK_AT, OLD | 1)
    moved.home()
    moved.tile(6, 18, 241)
    for fb in FBS:
        moved.present(fb)
    for fb in FBS:                                        # the stock repaints the old card, not the bar under it
        moved.mu.mem_write(fb + 2 * 800 * 217, bytes(2 * 800 * 48))
    moved.tile(6, 18, 211)
    moved.present(FB0)
    for fb in FBS:
        assert moved.blank(fb, 748, 269, 48, 5), "bar left where the tile was"
    assert moved.bar(FB0, *M)[0] == 0
    print("a tile that moved: no bar left behind")

    full = 0x7FFFFF00
    u.tick(1, main=full >> 6, guitar=full >> 1)           # -36 dB main, -6 dB guitar
    regions = ((0x10000000, 0x100000), (0x20000000, 0x10000), (0x28000000, 0x2000000))
    before = [bytes(u.mu.mem_read(*r)) for r in regions]
    for _ in range(65):
        u.put(CTX + 0x50, u.word(CTX + 0x50))
        u.tick_once()
    for (base, size), old_bytes in zip(regions, before):
        new = bytes(u.mu.mem_read(base, size))
        for page in range(0, size, 4096):
            if new[page:page + 4096] == old_bytes[page:page + 4096]:
                continue
            for i in range(page, page + 4096):
                a = base + i
                if new[i] == old_bytes[i] or im.VA <= a < im.VA + im.LIMIT or SP - 0x200 <= a < SP:
                    continue
                fb = next((f for f in FBS if f <= a < f + FB_SIZE), None)
                assert fb is not None, hex(a)
                x, y = (a - fb) // 2 % 800, (a - fb) // 1600
                assert any(r[0] <= x < r[0] + r[2] and r[1] <= y < r[1] + r[3] for r in (G, M)), (x, y)
    for fb in FBS:
        (a, ca), (b, cb) = u.bar(fb, *G), u.bar(fb, *M)
        assert ca == cb == GREEN and 41 <= a <= 45 and 16 <= b <= 22, (a, b)
    print("levels: -6 dB %d of 48, -36 dB %d of 48, green" % (a, b))
    u.tick(34, main=full >> 6, guitar=full)
    assert u.bar(FB0, *G) == (48, RED) and u.bar(FB0, *M)[1] == GREEN
    u.tick(33 * 20, main=full >> 6, guitar=full >> 1)
    assert u.bar(FB0, *G) == (48, RED), "red not held"
    u.tick(33 * 15, main=full >> 6, guitar=full >> 1)
    assert u.bar(FB0, *G)[1] == GREEN
    print("clipping: red, held about a second, then green")
    u.tick(33 * 40)
    assert u.bar(FB0, *G)[0] == 0 and u.bar(FB0, *M)[0] == 0
    u.tick(66, guitar=full >> 1)
    u.tick(33 * 40, live=False)                           # the stream stops with samples left in the ring
    assert u.bar(FB0, *G)[0] == 0, "stale samples drawn"
    print("silence and a stopped stream: empty")

    u.tick(66, guitar=full >> 1)                          # another screen: tiles gone from both frames
    for fb in FBS:
        u.mu.mem_write(fb + 2 * 800 * 61, bytes(2 * 800 * 86))
        u.mu.mem_write(fb + 2 * 800 * 152, bytes(2 * 800 * 80))
        u.mu.mem_write(fb + 2 * (150 * 800), struct.pack("<H", 0x1234) * 3)
    u.put(HOME, 0)
    frame = bytes(u.mu.mem_read(FB0, FB_SIZE))
    u.tick(66, guitar=full)
    assert bytes(u.mu.mem_read(FB0, FB_SIZE)) == frame, "drawn on another screen"
    for fb in FBS:
        u.present(fb)
        assert u.blank(fb, *G) and u.blank(fb, *M), ("bars left behind", u.pixel(fb, G[0], G[1]), [(x, y, hex(u.pixel(fb, x, y))) for r in (G, M) for y in range(r[1], r[1] + r[3]) for x in range(r[0], r[0] + r[2]) if u.pixel(fb, x, y)][:6])
    u.tick(66, guitar=full)
    assert u.blank(FB0, *G)
    print("another screen: nothing drawn, leftovers wiped")

    u.home()
    u.present(FB0)
    u.present(FB0 + FB_SIZE)
    u.pixel(FB0, G[0] + 3, G[1] + 1, 0x7FFF)              # something of the stock's over a bar
    frame = bytes(u.mu.mem_read(FB0, FB_SIZE))
    u.tick(66, guitar=full >> 1)
    assert u.pixel(FB0, G[0] + 3, G[1] + 1) == 0x7FFF
    assert bytes(u.mu.mem_read(FB0 + 2 * 800 * G[1], 800 * 2 * 5)) == frame[2 * 800 * G[1]:2 * 800 * (G[1] + 5)]
    assert u.bar(FB0 + FB_SIZE, *G)[0] > 30
    print("covered bar: left alone")
    u.tile(0, 1, 119, shown=0, draw=False)                # a tile hidden: its bar wiped, no longer drawn
    for fb in FBS:
        u.pixel(fb, G[0] + 3, G[1] + 1, TRACK)
        u.present(fb)
        assert u.blank(fb, *G), "bar of a hidden tile left"
    u.tick(66, guitar=full >> 1)
    assert u.blank(FB0, *G) and u.blank(FB0 + FB_SIZE, *G)

    u = Unit(segs)
    u.mu.mem_write(OLD, old)
    u.put(im.VA + im.OLD_PRESENT_AT, OLD | 1)
    u.put(im.VA + im.OLD_TICK_AT, OLD | 1)
    S = (13, 466, 104, 6)
    u.put(MODELS_NODE, 1)
    for fb in FBS:
        for y in range(60, 476):
            u.mu.mem_write(fb + 2 * (y * 800 + 3), struct.pack("<H", SCARD) * 124)
        u.pixel(fb, 9, 250, CHOSEN)
    for column, index, source in ((4, 1, "guitar"), (5, 1, "main"), (4, 3, None), (5, 5, None), (3, 1, None)):
        u.put(KEYS + 0x43, column, "<B")
        u.put(KEYS + 0x4F, index, "<B")
        u.present(FB0)
        u.present(FB0 + FB_SIZE)
        u.tick(66, main=full >> 6, guitar=full >> 1)
        if source:
            lit = u.bar(FB0, *S)[0]
            assert (85 <= lit <= 99) if source == "guitar" else (35 <= lit <= 48), (source, lit)
        else:
            assert u.blank(FB0, *S, bg=SCARD), (column, index)
    print("strips: a meter on the guitar input's and main output's first strip only")
    u.put(KEYS + 0x43, 4, "<B")
    u.present(FB0)
    for y in range(160, 356):
        u.pixel(FB0, 9, y, SCARD)                        # another page: no type strip
    u.present(FB0)
    assert u.blank(FB0, *S, bg=SCARD)

    # the hooks: registers kept, the old routine reached
    mu = u.mu
    seen = []
    mu.hook_add(UC_HOOK_CODE, lambda *a: seen.append([mu.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_LR)]), begin=OLD, end=OLD + 1)
    regs = [FB0, 0x11, 0x22, 0x33, 0x44]
    for r, v in zip((UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4), regs[1:]):
        mu.reg_write(r, v)
    mu.ctl_flush_tb()
    u.present(FB0)
    assert seen[-1] == regs + [RET | 1], seen[-1]
    # the delay: r0 and the caller's address reach the stock one; a tick only from the loop's calls
    phase = im.symbols()["phase"]
    for lr, ticks in ((LOOPS[0], 1), (LOOPS[1], 1), (RET | 1, 0), (0x280A1F97, 0)):
        seen.clear()
        was = u.word(phase)
        mu.mem_write(OLD, old)
        for r, v in ((UC_ARM_REG_R4, 0x44), (UC_ARM_REG_R5, 0x55)):
            mu.reg_write(r, v)
        u.run(im.VA + im.TICK_AT, 1000, lr=lr)
        assert len(seen) == 1 and seen[0][0] == 1000 and seen[0][5] == lr and seen[0][4] == 0x44, (hex(lr), seen)
        assert mu.reg_read(UC_ARM_REG_R5) == 0x55 and u.word(phase) == (was + ticks) % 33, hex(lr)
    n = [0]
    mu.hook_add(UC_HOOK_CODE, lambda *a: n.__setitem__(0, n[0] + 1))     # counting only: nothing is checked after
    mu.ctl_flush_tb()
    counts = []
    for _ in range(34):
        n[0] = 0
        u.tick(guitar=full >> 1)
        counts.append(n[0])
    print("hooks ok; tick: about %d instructions usually, %d when drawing" % (sorted(counts)[17], max(counts)))
    print("PASS")


if __name__ == "__main__":
    main(sys.argv[1])
