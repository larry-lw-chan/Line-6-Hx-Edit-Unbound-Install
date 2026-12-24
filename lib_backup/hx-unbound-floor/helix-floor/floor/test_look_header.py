"""Emulator test of m4/look_header.bin (build it first: python look_header.py). Run directly:

  python test_look_header.py [preview.png]

No memory-write or in-module code hooks (unicorn loses its IT-block state under them). Every drawn frame is compared pixel for pixel with the same header drawn here in Python. The stock calls are stubs
(each must come at an 8-byte aligned sp); writes may only reach the frame's title rows, the stack and the module's
drawn bits. With a path: also saves the widest-name case as a picture.
"""
import struct
import sys

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6,
                               UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_LR, UC_ARM_REG_SP)

import look_header as lh

CODE = open(lh.BIN, "rb").read()
AT = lh.atlases()
PRESET, SNAPSHOT, DIGIT, LABEL, SMALL = AT[:5]
BLOB = lh.font_blob(AT)
DIGIT_DX, CENTRE = lh.offsets_for(AT)
FB0, FB1 = 0x285A3F50, 0x285A3F50 + 0xBB800
VIEW = 0x2818C21C
OLD, RET = 0x20000200, 0x20000100
MODEL, NODES = 0x28300000, 0x28310000
STUBS = {0x2813E63C: "lock", 0x2813E654: "unlock", 0x28150828: "get", 0x2808EE38: "wlock", 0x2808EE44: "wunlock", 0x2808EE28: "dirty", 0x28156C78: "tick", 0x281043E8: "sel", 0x28114A1C: "preset", 0x28148CCC: "desc",
         0x28139A24: "intype", 0x28139BB0: "outtype"}
TEXTS = [VIEW + 0x16C0 + 0x30 * k for k in range(4)]            # number, name, bypass assign, controller assign
EDITED, CAM, SNAPNUM = VIEW + 0x1820, VIEW + 0x1870, VIEW + 0x18BC
SURFACES = [0x28400000 + 0x40 * k for k in range(7)]


def c555(r, g, b):
    return (r >> 3) << 10 | (g >> 3) << 5 | b >> 3


CARD, INK, DIM = c555(37, 41, 51), c555(236, 238, 242), c555(150, 156, 170)
TRACK, EDGE, DOT = c555(62, 68, 82), c555(70, 76, 90), c555(240, 201, 74)
GREEN, YELLOW, RED = c555(63, 197, 107), c555(227, 182, 58), c555(226, 72, 60)
BADGE_INK = c555(13, 14, 18)


class Ref:
    """The header as it should look, over a frame (a list of 800 x 480 pixels), drawn layer on layer."""

    def __init__(self, p):
        self.p = p

    def rect(self, x, y, w, h, c, r=0):
        for j in range(h):
            for i in range(w):
                if r:
                    dx, dy = max(r - i, i - (w - 1 - r), 0), max(r - j, j - (h - 1 - r), 0)
                    if dx * dx + dy * dy > r * r:
                        continue
                self.p[(y + j) * 800 + x + i] = c

    def text(self, k, x, dy, s, c, limit=800, room=None):
        a = AT[k]
        y = 30 + dy - CENTRE[k]
        wide = a.width(s)
        scale = room * 256 // wide if room is not None and wide > room else 256
        for ch in s:
            adv, w, alpha = a.g.get(ch, a.g["?"])
            adv, out = adv * scale >> 8, (w * scale + 255) >> 8
            if x + adv > limit:
                break
            for j in range(max(0, -y), min(a.h, 300 - y)):
                row = alpha[j * w:(j + 1) * w]
                for d in range(min(out, 800 - x)):
                    if scale == 256:
                        v = row[d]
                    else:
                        pos = (2 * d + 1) * 32768 // scale - 128
                        at, frac = pos >> 8, pos & 255
                        left, right = (row[n] if 0 <= n < w else 0 for n in (at, at + 1))
                        v = (left * (256 - frac) + right * frac + 128) >> 8
                    if not v:
                        continue
                    n = (y + j) * 800 + x + d
                    b, mix = self.p[n], 0
                    for sh in (10, 5, 0):
                        bg, fg = b >> sh & 31, c >> sh & 31
                        mix |= (bg + ((fg - bg) * v + 7) // 15 if fg >= bg else bg - ((bg - fg) * v + 7) // 15) << sh
                    self.p[n] = mix
            x += adv
        return x

    def header(self, s):
        snap, called = s["snap"], s["snapname"][:10]
        shown = s["snapshown"] and snap < 8
        meters = s["meters"] != 0
        self.rect(0, 0, 800, 61, 0)
        self.rect(2, 3, 424, 54, CARD, 9)
        if shown:
            self.rect(430, 3, 214, 54, DOT, 9)
            self.rect(432, 5, 210, 50, CARD, 7)
        if meters:
            self.rect(648, 3, 150, 54, CARD, 9)
        x = self.text(0, 10, 0, s["number"][:3], INK) + 10
        room = 406 - x
        end = self.text(0, x, 0, s["name"][:16], INK, x + room, room)
        if s["edited"]:
            self.rect(end + 5, 25, 10, 10, DOT, 5)
        if shown:
            self.rect(437, 11, 38, 38, DOT, 6)
            self.text(2, 437 + DIGIT_DX[snap], 0, str(snap + 1), BADGE_INK, 475)
            self.text(1, 481, 0, called, INK, 638, 157)
        if meters:
            self.text(3, 655, 0, "DSP", DOT)
            self.rect(690, 11, 2, 38, EDGE)
            for p, dy in enumerate((-12, 13)):
                u = (sum((c + 50) // 100 for c in s["costs"][p]) * 100 + 37) // 75
                self.text(4, 697, dy, f"P{p + 1}", DIM)
                self.rect(718, 25 + dy, 36, 10, TRACK, 4)
                if u:
                    self.rect(718, 25 + dy, max(8, 36 * min(u, 100) // 100), 10, GREEN if u <= 60 else YELLOW if u <= 90 else RED, 4)
                pct = f"{u}%"
                self.text(4, 796 - SMALL.width(pct), dy, pct, INK)


class Floor:
    def __init__(self):
        mu = self.mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        for b, s in ((0x10000000, 0x100000), (0x28000000, 0x2000000), (0x20000000, 0x10000)):
            mu.mem_map(b, s)
        mu.mem_write(lh.VA, CODE)
        mu.mem_write(lh.VA + 4, struct.pack("<I", OLD | 1))
        mu.mem_write(lh.FONT_VA, BLOB)
        mu.mem_write(OLD, bytes.fromhex("77207047"))            # movs r0, #0x77; bx lr
        for a in STUBS:
            mu.mem_write(a, bytes.fromhex("7047"))
        self.log, self.s, self.ticks, self.selected, self.pids, self.boxes = [], None, 0, 0, {}, []
        self.types, self.asked, self.areas = {}, [], []
        mu.hook_add(UC_HOOK_CODE, self.stub, begin=0x28000000, end=0x28200000)
        mu.hook_add(UC_HOOK_CODE, self.old, begin=OLD, end=OLD + 1)
        for k, w in enumerate(TEXTS):
            mu.mem_write(w, struct.pack("<I", 0x28420000 + 0x40 * k))
            mu.mem_write(w + 0x2C, struct.pack("<I", SURFACES[k]))
        for k, w in enumerate((EDITED, CAM, SNAPNUM)):
            mu.mem_write(w + 0x20, struct.pack("<I", SURFACES[4 + k]))
        mu.mem_write(0x284E5758, struct.pack("<I", MODEL))
        mu.mem_write(MODEL + 0x5060, struct.pack("<I", NODES))
        self.set(number="018", name="DS DC30 COMP", edited=1, snap=3, snapname="SNAPSHOT 4", snapshown=1, meters=1,
                 costs=([2000, 2150, 2080], [4000, 2200]), assign=0)

    def set(self, **kw):
        mu = self.mu
        s = self.s = dict(self.s or {}, **kw)
        mu.mem_write(0x28420000, s["number"].encode() + b"\0")
        mu.mem_write(0x28420040, s["name"].encode("latin1") + b"\0")
        mu.mem_write(TEXTS[0] + 0x2A, bytes([0 if s["assign"] else 1]))
        mu.mem_write(TEXTS[1] + 0x2A, bytes([0 if s["assign"] else 1]))
        mu.mem_write(TEXTS[2] + 0x2A, bytes([1 if s["assign"] == 1 else 0]))
        mu.mem_write(TEXTS[3] + 0x2A, bytes([1 if s["assign"] == 2 else 0]))
        mu.mem_write(EDITED + 0x1D, bytes([s["edited"]]))
        mu.mem_write(SNAPNUM + 0x1D, bytes([s["snapshown"]]))
        mu.mem_write(0x2818F2B3, bytes([s["snap"]]))
        if s["snap"] < 8:
            mu.mem_write(0x2818DEAE + 0x2D4 * s["snap"], s["snapname"].encode() + b"\0")
        # the DSP model: block records of 0x54 bytes, +0x14 the node handle; node table +0x24; node +5 kind, +0x44 cost
        for i in range(32):
            mu.mem_write(MODEL + i * 0x54 + 0x14, struct.pack("<I", 0xFFFFFFFF))
        h = 0
        for p in range(2):
            for k, cost in enumerate(s["costs"][p]):
                node = 0x28320000 + 0x80 * h
                mu.mem_write(MODEL + (16 * p + k) * 0x54 + 0x14, struct.pack("<I", h))
                mu.mem_write(NODES + h * 4 + 0x24, struct.pack("<I", node))
                mu.mem_write(node + 5, b"\x01")
                mu.mem_write(node + 0x44, struct.pack("<I", cost))
                h += 1

    def memory(self):
        return [(b, bytes(self.mu.mem_read(b, n))) for b, n in ((0x10000000, 0x100000), (0x28000000, 0x2000000), (0x20000000, 0x10000))]

    def stub(self, mu, addr, size, _):
        name = STUBS.get(addr)
        if not name:
            return
        assert mu.reg_read(UC_ARM_REG_SP) % 8 == 0, f"{name}: sp not 8-byte aligned"
        r0 = mu.reg_read(UC_ARM_REG_R0)
        if name in ("intype", "outtype"):
            assert r0 == 0x28440000, "not the preset object"
            block = mu.reg_read(UC_ARM_REG_R1)
            self.asked.append((name, block))
            mu.mem_write(mu.reg_read(UC_ARM_REG_R2), bytes([self.types.get((name, block), 0)]))
            mu.reg_write(UC_ARM_REG_R0, 0)
        if name not in ("tick", "sel", "preset", "desc", "intype", "outtype"):
            self.log.append((name, r0) if name in ("dirty", "get") else name)
        if name == "get":
            mu.mem_write(mu.reg_read(UC_ARM_REG_R1) + 4, struct.pack("<I", self.s["meters"]))
            mu.reg_write(UC_ARM_REG_R0, 0)
        if name == "tick":
            self.ticks += 7
            mu.reg_write(UC_ARM_REG_R0, self.ticks)
        if name == "sel":
            mu.reg_write(UC_ARM_REG_R0, self.selected)
        if name == "preset":
            mu.reg_write(UC_ARM_REG_R0, 0x28440000)
        if name == "desc":
            pid = self.pids.get(mu.reg_read(UC_ARM_REG_R1))
            if pid is None:
                mu.reg_write(UC_ARM_REG_R0, 0xFFFFFFFF)
            else:
                d = mu.reg_read(UC_ARM_REG_R2)
                mu.mem_write(d, struct.pack("<I", pid << 8 & 0xFFFFFFFF) + bytes([pid >> 24]))
                mu.reg_write(UC_ARM_REG_R0, 0)
        for r in (UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3):
            mu.reg_write(r, 0xDEADBEEF)

    def old(self, mu, addr, size, _):
        assert mu.reg_read(UC_ARM_REG_SP) % 8 == 0
        self.log.append(("old", mu.reg_read(UC_ARM_REG_R0), mu.reg_read(UC_ARM_REG_R1), self.frame(self.fb)))

    def frame(self, fb):
        return bytes(self.mu.mem_read(fb, 800 * 480 * 2))

    def paint(self, fb=FB0, view=VIEW):
        mu = self.mu
        self.fb = fb
        self.log.clear()
        saved = (UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10,
                 UC_ARM_REG_R11)
        for k, r in enumerate(saved):
            mu.reg_write(r, 0x1000 + k)
        for r, v in ((UC_ARM_REG_R0, fb), (UC_ARM_REG_R1, view), (UC_ARM_REG_LR, RET | 1), (UC_ARM_REG_SP, 0x20008000)):
            mu.reg_write(r, v)
        before = self.memory()
        mu.emu_start(lh.VA | 1, RET, count=20_000_000)
        allowed = [(fb, fb + 800 * 61 * 2), (0x20007000, 0x20008000), (lh.VA + 12, lh.VA + 84)]
        for x, y, n in self.boxes:                  # the tiles' boxes, their pictures left alone
            allowed += [(fb + ((y + j) * 800 + x + i) * 2, fb + ((y + j) * 800 + x + i) * 2 + 2) for j in range(n) for i in range(n)
                        if not (n // 2 - 18 <= i < n // 2 + 18 and n // 2 - 18 <= j < n // 2 + 18) or
                        (i - (n - 48) // 2 < 10 and j - (n - 48) // 2 < 10)]
        for x, y, w, h in self.areas:               # the input / output tiles and the places they blank
            allowed += [(fb + ((y + j) * 800 + x) * 2, fb + ((y + j) * 800 + x + w) * 2) for j in range(h)]
        allowed.append((lh.VA + len(CODE) - 32, lh.VA + len(CODE)))         # the tiles' drawn rows
        allowed.append((0x29F8F000, 0x29F8F000 + 2 * 52 * 16))              # a lifted block's rows, kept
        for (base, was), (_, now) in zip(before, self.memory()):
            for o in range(0, len(was), 0x1000):
                if was[o:o + 0x1000] != now[o:o + 0x1000]:
                    for a in (base + k for k in range(o, o + 0x1000) if was[k] != now[k]):
                        assert any(lo <= a < hi for lo, hi in allowed), f"write at {a:#x}"
        assert mu.reg_read(UC_ARM_REG_SP) == 0x20008000
        assert [mu.reg_read(r) for r in saved] == [0x1000 + k for k in range(8)], "r4-r11 not kept"
        assert mu.reg_read(UC_ARM_REG_R0) == 0x77, "the old paint's result"
        assert [e[1:3] for e in self.log if e[0] == "old"] == [(fb, view)]
        return self.frame(fb)


def background(f, fb, seed=0x1234):
    f.mu.mem_write(fb, struct.pack("<H", seed) * (800 * 480))


def expect(f, before):
    p = list(struct.unpack("<384000H", before))
    Ref(p).header(f.s)
    return struct.pack("<384000H", *p)


def same(got, want, what):
    if got != want:
        bad = [k // 2 for k in range(0, len(got), 2) if got[k:k + 2] != want[k:k + 2]]
        raise AssertionError(f"{what}: {len(bad)} pixels differ, first at x {bad[0] % 800} y {bad[0] // 800}")


ICONS, SETTINGS = 0x29A00000, 0x28430000
GREY = lh.TILE_GREY


def slot_widget(path, slot):
    return VIEW + 0x64 + 0x4C0 * path + 0x4C * slot


def tile_ref(p, x, y, sel, colour, mark):
    """One tile over a frame's pixel list; (x, y) the 48 px frame's corner. Drawn as layers; the picture stays."""
    out = 3 if sel else 0
    n = 48 + 2 * out
    for j in range(n):
        for i in range(n):
            fi, fj = i - out, j - out                      # in the frame's own pixels
            if 6 <= fi < 42 and 6 <= fj < 42:
                continue
            if sel:
                v = lh.mix(lh.mix(0, colour, lh.coverage(i, j, 54, 54, 11)), 0, lh.coverage(i - 4, j - 4, 46, 46, 8))
            else:
                v = lh.mix(lh.mix(0, lh.TILE_EDGE, lh.coverage(i, j, 48, 48, 9)), 0, lh.coverage(i - 1, j - 1, 46, 46, 8))
            p[(y + fj) * 800 + x + fi] = v
    for w, h, r, left, top in ((36, 3, 1.5, 6, 43), (6, 6, 3, 4, 4)):
        for j in range(h):
            for i in range(w):
                k = (y + top + j) * 800 + x + left + i
                cov = lh.coverage(i, j, w, h, r)
                if cov:
                    p[k] = lh.mix(p[k], mark, cov)


def tile_floor():
    f = Floor()
    mu = f.mu
    mu.mem_write(ICONS, struct.pack("<I2H", 0x49505848, 36, 800))
    mu.mem_write(ICONS + 144, b"\xff\xff" * 800)
    mu.mem_write(ICONS + 1912, struct.pack("<H", 380))
    for pid in (10, 11, 12, 13, 14):
        mu.mem_write(ICONS + 144 + 2 * pid, struct.pack("<H", pid))
    colours = {100: c555(230, 214, 49), 101: c555(66, 189, 181), 102: c555(255, 60, 60), 103: c555(120, 80, 200), 104: c555(60, 230, 60)}
    for image, colour in colours.items():
        mu.mem_write(ICONS + 2304 + 2 * image, struct.pack("<H", colour))
    mu.mem_write(ICONS + 16 + 103 // 8, bytes([1 << 103 % 8]))          # image 103: a bypassed frame
    mu.mem_write(lh.VA + 76, struct.pack("<I", SETTINGS))
    return f, colours


def put_slot(f, path, slot, image, x, y, visible=1, size=48):
    w = slot_widget(path, slot)
    f.mu.mem_write(w, struct.pack("<I", image))
    f.mu.mem_write(w + 0xC, struct.pack("<4I", x, y, size, size))
    f.mu.mem_write(w + 0x1C, bytes([4, visible]))


def tiles_test(preview):
    f, colours = tile_floor()
    # (path, slot, image, centre x, y): slot 8 is row B (block id 11), path 1 slot 3 (block id 24)
    blocks = [(0, 0, 100, 103, 90), (0, 1, 101, 188, 90), (0, 8, 103, 358, 162), (1, 3, 102, 358, 234), (1, 15, 104, 698, 306)]
    for b in blocks:
        put_slot(f, *b)
    put_slot(f, 0, 2, 200, 273, 90)                     # an image with no category colour: not a block
    put_slot(f, 0, 3, 100, 358, 90, visible=0)
    put_slot(f, 0, 4, 100, 443, 90, size=36)
    put_slot(f, 0, 5, 100, 798, 90)                     # off the screen
    put_slot(f, 0, 6, 1500, 613, 90)
    f.pids = {1: 10, 2: 11, 11: 13, 24: 12, 38: 14}
    f.set(number="018", name="DS DC30 COMP")
    for what, selected, bypass_selected in (("first selected", 1, False), ("row B bypassed selected", 11, True), ("path 2 selected", 24, False),
                                            ("nothing selected", 60, False), ("selected without a picture", 2, False)):
        f.selected = selected
        f.pids[2] = 11 if what != "selected without a picture" else 700
        background(f, FB0, 0x2945)
        before = f.frame(FB0)
        p = list(struct.unpack("<384000H", before))
        Ref(p).header(f.s)
        f.boxes = []
        for path, slot, image, cx, cy in blocks:
            block = 10 * (2 * path + slot // 8) + slot % 8 + 1
            sel = block == selected and what != "selected without a picture"
            mark = GREY if image == 103 else colours[image]
            x, y = cx - 24, cy - 24
            tile_ref(p, x, y, sel, colours[image], mark)
            f.boxes.append((x - 3, y - 3, 54) if sel else (x, y, 48))
        got = f.paint(FB0)
        same(got, struct.pack("<384000H", *p), what)
        background(f, FB0, 0)                            # on a black home view: the Focus View leftover probes stay black
        clean = struct.unpack("<384000H", f.paint(FB0))
        assert not any(clean[180 * 800 + x] for x in range(150, 701, 50)), (what, "a lit probe pixel: the paths would be blanked")
        if what == "first selected" and preview:
            save(got, preview.replace(".png", "_tiles.png"))
    # a block lifted to be moved: what stood in its rows under the title bar is still there after the header
    lift = slot_widget(0, 6)
    f.mu.mem_write(lift + 0xC, struct.pack("<4I", 698, 88, 52, 68))
    f.mu.mem_write(lift + 0x1C, bytes([4, 1]))
    f.boxes = [(b[3] - 27, b[4] - 27, 54) for b in blocks]
    background(f, FB0, 0x2945)
    before = list(struct.unpack("<384000H", f.frame(FB0)))
    got = list(struct.unpack("<384000H", f.paint(FB0)))
    plain = list(before)
    Ref(plain).header(f.s)
    for y in range(0, 61):
        for x in range(800):
            kept = 672 <= x < 724 and y >= 54
            assert got[y * 800 + x] == (before if kept else plain)[y * 800 + x], ("lifted", x, y)
    f.mu.mem_write(lift + 0x1D, b"\x00")
    background(f, FB0, 0x2945)
    got = f.paint(FB0)
    assert got[:800 * 61 * 2] == struct.pack("<384000H", *plain)[:800 * 61 * 2], "a hidden one kept"
    # no tiles: Focus View, switched off, no picture store, another view
    f.boxes = []
    for what, at, value, undo in (("Focus View", SETTINGS + 2, b"\x01", b"\x00"), ("switched off", lh.VA + 72, bytes(4), b"\x01\0\0\0"),
                                  ("no store", ICONS, bytes(4), b"HXPI"), ("no settings address", lh.VA + 76, bytes(4), b"\0\0\x43\x28")):
        f.mu.mem_write(at, value)
        background(f, FB0)
        before = f.frame(FB0)
        got = f.paint(FB0)
        same(got, expect(f, before), what)
        f.mu.mem_write(at, undo)
    print("block tiles: selected, bypassed, rows and paths match pixel for pixel, non-blocks and guards leave the paths alone: OK")


# the stock's picture table: 17 inputs and 13 outputs, 6 pictures each (the first six are the selected one's states)
PICTURES = [[b, b + 3, b + 1, b + 2, b + 4, b + 5] for b in
            (92, 86, 74, 62)] + [[116, 125, 117, 118, 126, 127]] + [[b, b + 3, b + 1, b + 2, b + 4, b + 5] for b in
            (119, 80, 98, 98, 98, 98, 98, 98, 104, 110, 110, 110, 160, 160, 172, 178, 166, 184, 202, 190, 190, 154,
             196, 196, 196)]
IO_PICTURES_AT = 0x280D794C
IO_AT = [VIEW + 0x9E4 + 0x4C * k for k in range(8)]
ARROWS = [VIEW + 0x1908, VIEW + 0x192C]


def io_widget(f, w, k, image, x, y, area, visible=1):
    surface = 0x28450000 + 0x40 * k
    f.mu.mem_write(w, struct.pack("<I", image))
    f.mu.mem_write(w + 0xC, struct.pack("<4i", x, y, area[0], area[1]))
    f.mu.mem_write(w + 0x1C, bytes([4, visible]))
    f.mu.mem_write(w + 0x20, struct.pack("<I", surface))
    f.mu.mem_write(surface + 16, struct.pack("<4i", *area))


def io_ref(p, k, selected, name_at, arrow_area=None, area=None):
    r = Ref(p)
    cx, cy = 772 if k >= 4 else 28, (88, 149, 211, 272)[k % 4]
    for a in (area, arrow_area):
        if a:
            w, h, x, y = a
            r.rect(x, max(y, 61), w, h - (max(y, 61) - y), 0)
    edge = 3 if selected else 1
    r.rect(cx - 24, cy - 24, 48, 48, INK if selected else EDGE, 9)
    r.rect(cx - 24 + edge, cy - 24 + edge, 48 - 2 * edge, 48 - 2 * edge, CARD, 9 - edge)
    drawing, name = lh.IO[name_at]
    for atlas, dy, s, c in ((6, -15, "OUT" if k >= 4 else "IN", DIM), (7, -2, drawing, INK), (5, 13, name, INK)):
        wide = AT[atlas].width(s[:9])
        scale = 44 * 256 // wide if wide > 44 else 256
        r.text(atlas, cx - (wide * scale >> 9), cy + dy - 30, s[:9], c, cx + 24, 44)


def io_test(preview):
    assert len(PICTURES) == 30 and len(lh.IO) == 31
    f, _ = tile_floor()
    f.mu.mem_write(IO_PICTURES_AT, struct.pack("<180I", *(v for g in PICTURES for v in g)))
    f.set(number="018", name="DS DC30 COMP")
    plain = lambda k, tall=38: (36, tall, 757 if k >= 4 else 7, (88, 149, 211, 272)[k % 4] - tall // 2)
    cases = (
        # name, {widget: (picture, shown)}, arrow A shown, types, [(widget, selected, entry, arrow wiped)]
        ("the unit's preset", {0: (86, 1), 2: (92, 1), 4: (172, 1), 6: (160, 1), 1: (92, 0)}, 1, {("outtype", 29): 1},
         [(0, False, 1, False), (2, False, 30, True), (4, False, 19, False), (6, False, 18, False)]),
        ("input selected, output none", {0: (89, 1), 2: (92, 1), 4: (172, 1), 6: (163, 1)}, 0, {("outtype", 29): 0},
         [(0, True, 1, False), (2, False, 0, False), (4, False, 19, False), (6, True, 17, False)]),
        ("shared pictures asked by type", {0: (98, 1), 1: (110, 1), 2: (74, 1), 4: (190, 1), 5: (196, 1), 6: (196, 1)}, 0,
         {("intype", 0): 9, ("intype", 10): 14, ("outtype", 9): 8, ("outtype", 29): 12},
         [(0, False, 9, False), (1, False, 14, False), (2, False, 2, False), (4, False, 25, False), (5, False, 27, False),
          (6, False, 29, False)]),
    )
    for what, widgets, arrow, types, expected in cases:
        f.mu.mem_write(lh.VA + len(CODE) - 32, bytes(32))
        f.types, f.asked = types, []
        f.areas = []
        for k in range(8):
            image, shown = widgets.get(k, (0, 0))
            tall = 66 if image == 172 else 38
            io_widget(f, IO_AT[k], k, image, 775 if k >= 4 else 25, (88, 149, 211, 272)[k % 4], plain(k, tall), shown)
        io_widget(f, ARROWS[0], 8, 472, 25, 163, (26, 29, 12, 163), arrow)
        io_widget(f, ARROWS[1], 9, 472, 25, 258, (26, 29, 12, 258), 0)
        background(f, FB0, 0x2945)
        p = list(struct.unpack("<384000H", f.frame(FB0)))
        Ref(p).header(f.s)
        for k, selected, entry, wiped in expected:
            image = widgets[k][0]
            io_ref(p, k, selected, entry, (26, 29, 12, 163) if wiped else None, plain(k, 66 if image == 172 else 38))
            cx, cy = 772 if k >= 4 else 28, (88, 149, 211, 272)[k % 4]
            w, h, x, y = plain(k, 66 if image == 172 else 38)
            f.areas += [(cx - 24, cy - 24, 48, 48), (x, max(y, 61), w, h - (max(y, 61) - y))]
            if wiped:
                f.areas.append((12, 163, 26, 29))
        got = f.paint(FB0)
        same(got, struct.pack("<384000H", *p), what)
        shared = {k: (("outtype" if k >= 4 else "intype"), 20 * (k >> 1 & 1) + 10 * (k & 1) + (9 if k >= 4 else 0))
                  for k, _, _, _ in expected if widgets[k][0] in (98, 110, 160, 163, 190, 196)}
        assert sorted(f.asked) == sorted(shared.values()), (what, f.asked, shared)
        if what == "the unit's preset" and preview:
            save(got, preview.replace(".png", "_io.png"))
    # a path moved: its tile drawn at the new row, the old one wiped
    f.types, f.areas = {}, []
    f.mu.mem_write(lh.VA + len(CODE) - 32, bytes(32))
    for k in range(8):
        io_widget(f, IO_AT[k], k, 74 if k == 2 else 0, 25, 211, (36, 38, 7, 192), k == 2)
    io_widget(f, ARROWS[0], 8, 472, 25, 163, (26, 29, 12, 163), 0)
    f.areas = [(4, 187, 48, 48), (7, 192, 36, 38)]
    background(f, FB0, 0x2945)
    f.paint(FB0)
    io_widget(f, IO_AT[2], 2, 74, 25, 238, (36, 38, 7, 219), 1)
    f.areas = [(4, 187, 48, 48), (4, 214, 48, 48), (7, 219, 36, 38)]
    background(f, FB0, 0x2945)
    p = list(struct.unpack("<384000H", f.frame(FB0)))
    Ref(p).header(f.s)
    Ref(p).rect(4, 187, 48, 48, 0)
    r = Ref(p)
    r.rect(7, 219, 36, 38, 0)
    r.rect(4, 214, 48, 48, EDGE, 9)
    r.rect(5, 215, 46, 46, CARD, 8)
    for atlas, dy, s, c in ((6, -15, "IN", DIM), (7, -2, "J", INK), (5, 13, "Guitar", INK)):
        r.text(atlas, 28 - (AT[atlas].width(s) * 256 >> 9), 238 + dy - 30, s, c, 52, 44)
    same(f.paint(FB0), struct.pack("<384000H", *p), "moved")
    f.mu.mem_write(IO_AT[2] + 0x1D, b"\x00")
    f.areas = [(4, 214, 48, 48)]
    f.paint(FB0)
    # a path moved down while the row under it went: the old tiles' erasing must not cut the new tile
    f.types, f.areas = {}, []
    f.mu.mem_write(lh.VA + len(CODE) - 32, bytes(32))
    for k in range(8):
        io_widget(f, IO_AT[k], k, 74 if k in (2, 3) else 0, 25, 272 if k == 3 else 211,
                  (36, 38, 7, 253 if k == 3 else 192), k in (2, 3))
    io_widget(f, ARROWS[0], 8, 472, 25, 163, (26, 29, 12, 163), 0)
    f.areas = [(4, 187, 48, 48), (4, 248, 48, 48), (7, 192, 36, 38), (7, 253, 36, 38)]
    background(f, FB0, 0x2945)
    f.paint(FB0)
    io_widget(f, IO_AT[2], 2, 74, 25, 242, (36, 38, 7, 223), 1)
    f.mu.mem_write(IO_AT[3] + 0x1D, b"\x00")
    f.areas = [(4, 187, 48, 48), (4, 218, 48, 48), (4, 248, 48, 48), (7, 223, 36, 38)]
    background(f, FB0, 0x2945)
    p = list(struct.unpack("<384000H", f.frame(FB0)))
    r = Ref(p)
    r.header(f.s)
    r.rect(4, 187, 48, 48, 0)
    r.rect(4, 248, 48, 48, 0)
    r.rect(7, 223, 36, 38, 0)
    r.rect(4, 218, 48, 48, EDGE, 9)
    r.rect(5, 219, 46, 46, CARD, 8)
    for atlas, dy, s, c in ((6, -15, "IN", DIM), (7, -2, "J", INK), (5, 13, "Guitar", INK)):
        r.text(atlas, 28 - (AT[atlas].width(s) * 256 >> 9), 242 + dy - 30, s, c, 52, 44)
    same(f.paint(FB0), struct.pack("<384000H", *p), "moved over a gone row")
    f.mu.mem_write(IO_AT[2] + 0x1D, b"\x00")
    f.areas = [(4, 218, 48, 48)]
    f.paint(FB0)
    # a widget hidden afterwards: its tile wiped once in that buffer, then left alone
    f.types, f.areas = {("outtype", 29): 1}, []
    for k in range(8):
        io_widget(f, IO_AT[k], k, {0: 86, 1: 92, 2: 92, 4: 172, 5: 160, 6: 160}.get(k, 0), 775 if k >= 4 else 25,
                  (88, 149, 211, 272)[k % 4], plain(k), k in (0, 1, 2, 4, 5, 6))
    f.areas = [(748 if k >= 4 else 4, (88, 149, 211, 272)[k % 4] - 24, 48, 48) for k in (0, 1, 2, 4, 5, 6)]
    f.areas += [(plain(k)[2], plain(k)[3], 36, 38) for k in (0, 1, 2, 4, 5, 6)]
    background(f, FB0, 0x2945)
    f.paint(FB0)
    f.mu.mem_write(IO_AT[5] + 0x1D, b"\x00")
    for k in (0, 1, 2, 4, 6):
        f.mu.mem_write(IO_AT[k] + 0x1D, b"\x00")
    f.areas = [(772 - 24 if k >= 4 else 4, (88, 149, 211, 272)[k % 4] - 24, 48, 48) for k in (0, 1, 2, 4, 5, 6)]
    background(f, FB0, 0x2945)
    p = list(struct.unpack("<384000H", f.frame(FB0)))
    Ref(p).header(f.s)
    for x, y, w, h in f.areas:
        Ref(p).rect(x, y, w, h, 0)
    same(f.paint(FB0), struct.pack("<384000H", *p), "hidden: wiped")
    f.areas = []
    background(f, FB0, 0x2945)
    before = f.frame(FB0)
    same(f.paint(FB0), expect(f, before), "wiped once only")
    print("input / output tiles: names, drawings, selected border, shared pictures by type, hidden wiped once: OK")


def main():
    f = Floor()
    cases = {
        "real": {},
        "long": dict(number="128", name="SUNDAY WORSHIP 1", snap=7, snapname="BIG CHORUS", costs=([6300], [5850])),
        "widest": dict(number="32D", name="W" * 16, snap=7, snapname="W" * 10, costs=([7500], [3400])),
        "clean": dict(number="000", name="A", edited=0, snap=0, snapname="", costs=([], [100])),
        "over": dict(name="gjpqy |[]{}\xe9~", costs=([7500, 7500, 7500], [4500])),
        "no snapshot": dict(snapshown=0),
        "bad snapshot": dict(snapshown=1, snap=200),
        "meters off": dict(snap=1, meters=0),
        "a little too wide": dict(number="32D", name="WMWMWMWM wide", snapname="WIDE NAMEW", meters=1),
        "meters numbers": dict(meters=2),
    }
    for tag, change in cases.items():
        f.set(**change)
        background(f, FB0)
        before = f.frame(FB0)
        got = f.paint(FB0)
        same(got, expect(f, before), tag)
        assert struct.unpack("<I", bytes(f.mu.mem_read(lh.VA + 16, 4)))[0] > 0, "the drawing time"
        assert not any(e[0] == "dirty" for e in f.log if isinstance(e, tuple)), tag
        if tag == "widest" and len(sys.argv) > 1:
            save(got, sys.argv[1])
        if tag == "widest":
            assert PRESET.width("W" * 16) > 406 - 100 and SNAPSHOT.width("W" * 10) > 157, "no narrowed case"

    # leaving: each buffer that held the header is wiped before the old paint and its title widgets marked dirty, once
    f = Floor()
    for fb in (FB0, FB1):
        background(f, fb)
        f.paint(fb)
    for kind in (1, 2):
        f.set(assign=kind)
        for fb in (FB0, FB1):
            if kind == 2:
                f.set(assign=0)
                f.paint(fb)
                f.set(assign=2)
            before = f.frame(fb)
            got = f.paint(fb)
            old = [e for e in f.log if e[0] == "old"][0]
            assert old[3][:800 * 61 * 2] == bytes(800 * 61 * 2), "the old paint must see the wiped rows"
            assert old[3][800 * 61 * 2:] == before[800 * 61 * 2:] and got == old[3]
            names = [e if isinstance(e, str) else e[0] for e in f.log]
            assert names == ["wlock"] + ["dirty"] * 7 + ["wunlock", "old"], names
            assert [e[1] for e in f.log if e[0] == "dirty"] == SURFACES, f.log
            assert f.paint(fb) == got and [e[0] for e in f.log] == ["old"], "wiped once only"
    # nothing drawn: assign title, another view, no font
    f = Floor()
    for what, change, view in (("assign", dict(assign=1), VIEW), ("another view", dict(assign=0), VIEW + 4)):
        f.set(**change)
        background(f, FB0)
        before = f.frame(FB0)
        assert f.paint(FB0, view) == before and [e[0] for e in f.log] == ["old"], what
    f.mu.mem_write(lh.FONT_VA, bytes(4))
    background(f, FB0)
    before = f.frame(FB0)
    assert f.paint(FB0) == before and [e[0] for e in f.log] == ["old"], "no font"

    print(f"look header: {len(cases)} pictures match pixel for pixel, leave / wipe / dirty, guards, registers, write bounds: OK")
    tiles_test(sys.argv[1] if len(sys.argv) > 1 else None)
    io_test(sys.argv[1] if len(sys.argv) > 1 else None)
    print(f"code {len(CODE)} bytes, font {len(BLOB)} bytes")


def save(frame, path):
    from PIL import Image
    px = struct.unpack("<384000H", frame)
    im = Image.new("RGB", (800, 480))
    im.putdata([tuple((v >> sh & 31) * 255 // 31 for sh in (10, 5, 0)) for v in px])
    im.save(path)


if __name__ == "__main__":
    main()
