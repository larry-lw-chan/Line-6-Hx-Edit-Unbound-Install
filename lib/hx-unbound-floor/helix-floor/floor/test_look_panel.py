"""Emulator test of m4/look_panel.bin against the stock widget code of a built Floor image (build it first:
python look_panel.py). Run directly:

  python test_look_panel.py BUILT.hxf [preview.png]

Needs the owner's own image (nothing of it is shipped). Stock setters and layout routines run as they are; only the
screen lock, unlock, dirty mark and widget registration are stubbed.
"""
import os
import struct
import sys

from unicorn import Uc, UcError, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5,
                               UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11,
                               UC_ARM_REG_LR, UC_ARM_REG_SP, UC_ARM_REG_PC)

import look_panel as lp
from upstream import TOOLS

sys.path.insert(0, TOOLS)
import patch_amp as pa  # noqa: E402

CODE = open(lp.BIN, "rb").read()
FAR = open(lp.FAR_BIN, "rb").read()
FB0, FB1 = 0x285A3F50, 0x285A3F50 + 0xBB800
HOME_VIEW, SCREEN0, STATE60 = 0x2818C21C, 0x281737D8, 0x281852B4
SLIDERS, VALUES, NAMES = 0x281B9200, 0x281B8FF0, 0x281B8B5C
PANEL_LO, PANEL_HI = 0x281B8900, 0x281B97C0
LAYOUT = 0x280CE02C                     # the home knob panel's layout routine
OLD, RET, SP = 0x20000200, 0x20000100, 0x20008000
KEPT = [UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10,
        UC_ARM_REG_R11]
RAIL_PAINT = (0x2808E7BC, 0x2808E22C, 0x2808E810, 0x2808E27C)      # the stock's group draws the grid calls
STUBS = (0x2808EE38, 0x2808EE44, 0x2808EE28, 0x2808EE50, 0x28156C78) + RAIL_PAINT


def segments(path):
    data, _ = pa.load_l6ia_from_any(path)
    e0 = pa.get_entry_swapped(data, 0)
    off = 0x34
    for _ in range(struct.unpack_from("<5I", e0, 0)[4]):
        size, dst, nxt = struct.unpack_from("<3I", e0, off)
        yield dst, e0[off + 12:off + 12 + size]
        off = nxt


class Floor:
    def __init__(self, segs, hooked):
        mu = self.mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        for b, s in ((0x10000000, 0x100000), (0x28000000, 0x2000000), (0x20000000, 0x10000)):
            mu.mem_map(b, s)
        for dst, seg in segs:
            mu.mem_write(dst, bytes(seg))
        for a in STUBS:
            mu.mem_write(a, bytes.fromhex("00207047"))          # movs r0, #0; bx lr
        mu.mem_write(0x284E80AC + 40 * lp.GRID_ID + 0xC, bytes(4))                  # the view switch: List
        mu.mem_write(lp.VA, CODE)
        mu.mem_write(lp.FAR_VA, FAR)
        mu.mem_write(lp.VA + 24, struct.pack("<I", OLD | 1))
        mu.mem_write(OLD, bytes.fromhex("77207047"))            # movs r0, #0x77; bx lr
        mu.mem_write(PANEL_LO, bytes(PANEL_HI - PANEL_LO))
        mu.mem_write(HOME_VIEW, bytes(0x1A00))
        if hooked:
            for at, off in lp.HOOKS.values():
                mu.mem_write(at, bytes.fromhex("5ff800f0") + struct.pack("<I", (lp.VA + off) | 1))

    def call(self, at, r0=0, r1=0, r2=0, r3=0, count=3_000_000):
        mu = self.mu
        for reg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), (r0, r1, r2, r3)):
            mu.reg_write(reg, v & 0xFFFFFFFF)
        for k, reg in enumerate(KEPT):
            mu.reg_write(reg, 0x1111 * (k + 1))
        mu.reg_write(UC_ARM_REG_SP, SP)
        mu.reg_write(UC_ARM_REG_LR, RET | 1)
        mu.emu_start(at | 1, RET, count=count)
        assert mu.reg_read(UC_ARM_REG_PC) == RET, f"did not return from {at:#x}"
        assert mu.reg_read(UC_ARM_REG_SP) == SP, "stack not restored"
        assert [mu.reg_read(r) for r in KEPT] == [0x1111 * (k + 1) for k in range(8)], "saved registers changed"
        return mu.reg_read(UC_ARM_REG_R0)

    def word(self, a):
        return struct.unpack("<I", self.mu.mem_read(a, 4))[0]


def panel_layout(segs):
    stock, new = Floor(segs, False), Floor(segs, True)
    for f in (stock, new):
        f.call(LAYOUT)
    rows = []
    for what, base, stride, at, want_stock, want_new in (("name", NAMES, 0x30, 0xC, 457, 457),
                                                         ("slider", SLIDERS, 0x5C, 4, 425, 369),
                                                         ("value", VALUES, 0x30, 0xC, 398, 411)):
        for i in range(6):
            w = base + stride * i
            got = stock.word(w + at), new.word(w + at)
            assert got == (want_stock, want_new), f"{what} {i}: {got}"
        rows.append(f"{what} y {want_stock} -> {want_new}")
    a = bytes(stock.mu.mem_read(PANEL_LO, PANEL_HI - PANEL_LO))
    b = bytes(new.mu.mem_read(PANEL_LO, PANEL_HI - PANEL_LO))
    moved = []
    for o in range(0, len(a), 4):
        x, y = struct.unpack_from("<i", a, o)[0], struct.unpack_from("<i", b, o)[0]
        if x != y:
            assert 340 <= x <= 457 and (y in (x - 24, x - 30) or (x, y) in ((425, 369), (398, 411))), \
                f"unexpected change at {PANEL_LO + o:#x}: {x} -> {y}"
            moved.append(PANEL_LO + o)
    print("panel layout:", "; ".join(rows) + f"; {len(moved)} words moved, all as intended")


def colours(segs):
    """The rectangle routine through the hook: the greys change, everything else is drawn as the stock does."""
    plain, f = Floor(segs, False), Floor(segs, True)
    canvas = 0x28400000
    cases = ((800, 1, 0xB1B1B1, 0x262932), (4, 4, 0xB1B1B1, 0xB072E0), (1, 350, 0xB1B1B1, 0x262932),
             (800, 1, 0x979797, 0x262932), (60, 40, 0x979797, 0x979797), (91, 4, 0x6B6B6B, 0x6A4690),
             (800, 1, 0x6B6B6B, 0x262932), (118, 4, 0x4D4D4D, 0x2B2E37), (750, 2, 0x808080, 0x4A4E59),
             (400, 2, 0xFFFFFF, 0xB072E0), (4, 2, 0xFFFFFF, 0xFFFFFF), (128, 85, 0x000000, 0x000000),
             (800, 2, 0xEAD82F, 0xEAD82F))
    for w, h, colour, want in cases:
        for g, c in ((plain, want), (f, colour)):
            g.mu.mem_write(canvas, bytes(768000))
            g.mu.mem_write(SP, struct.pack("<3I", h, c, 0))
            g.call(lp.HOOKS["fill"][0], canvas, 0, 10, w)
        a, b = (bytes(g.mu.mem_read(canvas, 768000)) for g in (plain, f))
        assert a == b, f"{w}x{h} #{colour:06x}: not drawn as #{want:06x}"
        assert any(a) == bool(want), (w, h, colour)
    print(f"colours: {len(cases)} rectangles drawn as intended")


def cards(segs, shot=None):
    """The picture widget's drawing through the hook, its stock body skipped: a grey button becomes a card, once."""
    f = Floor(segs, True)
    mu = f.mu
    mu.mem_write(0x2808E574, bytes.fromhex("06b070bd"))        # add sp, #0x18; pop {r4, r5, r6, pc}
    canvas, w, surf = FB0, 0x281B8E28 + 0x24, 0x281B8F28
    mu.mem_write(w + 0xC, struct.pack("<4i", 199, 371, 128, 85))
    mu.mem_write(w + 0x1C, b"\x01\x01")
    mu.mem_write(w + 0x20, struct.pack("<I", surf))
    mu.mem_write(surf + 0x24, b"\x01")
    grey = lambda v: v << 10 | v << 5 | v
    for ground, level in ((9, 5), (4, 3)):
        mu.mem_write(canvas, bytes(768000))
        for y in range(371, 456):
            mu.mem_write(canvas + 2 * (y * 800 + 135), struct.pack("<H", grey(ground)) * 128)
        for i, v in enumerate((31, 20, 0)):                     # white lettering, its soft edge, black
            mu.mem_write(canvas + 2 * (400 * 800 + 160 + i), struct.pack("<H", grey(v)))
        f.call(lp.HOOKS["picture"][0], canvas, 0, w, count=20_000_000)
        once = bytes(mu.mem_read(canvas, 768000))
        px = lambda x, y: struct.unpack_from("<H", once, 2 * (y * 800 + x))[0]
        assert px(150, 390) == level << 10 | level << 5 | level + 2, hex(px(150, 390))
        assert px(135, 371) == 0 and px(199, 371) == 6 << 10 | 6 << 5 | 8 and px(135, 400) == px(199, 371)
        assert px(160, 400) == grey(31) and px(162, 400) == 2 and 5 < (px(161, 400) & 31) < 31
        assert px(134, 400) == 0 and px(263, 400) == 0 and px(150, 456) == 0, "drawn outside the button"
        mu.ctl_flush_tb()
        f.call(lp.HOOKS["picture"][0], canvas, 0, w, count=20_000_000)
        assert bytes(mu.mem_read(canvas, 768000)) == once, "a second drawing changed the card"
    mu.mem_write(surf + 0x24, b"\x00")                        # not to be drawn: untouched
    mu.mem_write(canvas + 2 * (390 * 800 + 150), struct.pack("<H", grey(9)))
    f.call(lp.HOOKS["picture"][0], canvas, 0, w)
    assert bytes(mu.mem_read(canvas + 2 * (390 * 800 + 150), 2)) == struct.pack("<H", grey(9))
    print("cards: grey buttons become rounded cards once; others untouched")


def corners(segs):
    """A path corner picture's greys take the lines' colour as it is drawn; other pictures stay; in move mode the line
    under a lifted block is drawn on."""
    f = Floor(segs, True)
    mu = f.mu
    mu.mem_write(0x2808E574, bytes.fromhex("06b070bd"))        # the stock body: add sp, #0x18; pop {r4, r5, r6, pc}
    grey = lambda v: v << 10 | v << 5 | v
    soft = 9 << 10 | 9 << 5 | 11
    w = HOME_VIEW + 0x11B4
    put = lambda x, y, v: mu.mem_write(FB0 + 2 * (y * 800 + x), struct.pack("<H", v))
    px = lambda x, y: struct.unpack("<H", mu.mem_read(FB0 + 2 * (y * 800 + x), 2))[0]
    for image, changed in ((567, True), (563, True), (568, True), (562, False), (569, False), (86, False)):
        mu.mem_write(w, struct.pack("<I", image))
        mu.mem_write(w + 0xC, struct.pack("<4i", 480, 91, 10, 8))
        mu.mem_write(w + 0x1C, b"\x02\x01")                   # anchored at its top right
        mu.mem_write(FB0, bytes(768000))
        for i, v in enumerate((16, 8, 31, 1)):
            put(470 + i, 91, grey(v))
        put(479, 98, grey(16))
        put(480, 91, grey(16))                                  # outside the picture
        put(469, 91, grey(16))
        put(475, 92, 0x7C00)                                    # a colour stays
        for _ in range(2):
            f.call(lp.HOOKS["picture"][0], FB0, 0, w)
        got = [px(470, 91), px(471, 91), px(472, 91), px(479, 98), px(480, 91), px(469, 91), px(475, 92)]
        want = [soft, 4 << 10 | 4 << 5 | 5, soft, soft] if changed else [grey(16), grey(8), grey(31), grey(16)]
        assert got == want + [grey(16), grey(16), 0x7C00], (image, [hex(v) for v in got])
    lifted = HOME_VIEW + 0x64 + 6 * 0x4C
    mu.mem_write(lifted + 0xC, struct.pack("<4i", 358, 88, 52, 68))
    mu.mem_write(lifted + 0x1C, b"\x04\x01")
    mu.mem_write(HOME_VIEW, struct.pack("<I", 1))
    for state, filled in ((1, True), (0, False)):
        mu.mem_write(STATE60, bytes([state]))
        mu.mem_write(FB0, bytes(768000))
        for y in (118, 119):
            put(331, y, soft)
            put(384, y, soft)
        put(340, 118, 0x7FFF)                                   # the picture's own pixel stays
        put(331, 117, soft)                                     # a line on one side only: left alone
        put(331, 100, soft)                                     # above the picture's foot: left alone
        put(384, 100, soft)
        put(332, 88 - 28, 0x7FFF)                               # the lifted outline's side under its corner
        put(332 + 10, 88, 0x1234)                               # the block's picture
        put(333, 87, soft)                                      # the path line run over the outline's side
        for y in (54, 57, 58):                                  # the title bar beside the picture's black corners
            put(331, y, 0x0A52)
            put(384, y, 0x0A53)
            put(332 + 3, y, 0x4210)                             # the outline's soft edge
            put(332 + 45, y, 0x4211)
        mu.ctl_flush_tb()
        assert f.call(lp.VA + lp.PRESENT_AT, FB0, count=20_000_000) == 0x77
        row = [px(x, 119) for x in range(332, 384)]
        assert row == [soft if filled else 0] * 52, (state, row[:5])
        assert (px(340, 118), px(350, 118)) == (0x7FFF, soft if filled else 0)
        assert (px(350, 117), px(350, 100), px(330, 119), px(385, 119)) == (0, 0, 0, 0)
        side = 0x7FFF if filled else 0
        for y in (61, 80, 98, 99):
            got = [px(332 + i, y) for i in (-1, 0, 1, 2, 49, 50, 51, 52)]
            assert got == [0, side, side, 0, 0, side, side, 0], (state, y, got)
        grey = lambda v: (v << 10 | v << 5 | v) if filled else 0
        for y, (a, b, c, d) in zip(range(101, 108), ((25, 31, 31, 25), (17, 31, 31, 17), (12, 27, 27, 14), (4, 16, 16, 6),
                                                     (0, 15, 16, 0), (0, 12, 14, 0), (0, 3, 6, 0))):
            got = [px(332 + i, y) for i in (0, 1, 2, 49, 50, 51)]
            assert got == [grey(a), grey(b), 0, 0, grey(c), grey(d)], ("curve", state, y, got)
        assert (px(333, 108), px(342, 88)) == (0, 0x1234), "below the curve, or the picture"
        assert px(333, 87) == (0x7FFF if filled else soft), "the line over the side"
        for y, inside in ((54, filled), (57, filled), (58, False)):
            got = [px(332 + i, y) for i in (0, 2, 3, 4, 46, 47, 51)]
            want = [0x0A52, 0x0A52, 0x4210, 0] if inside else [0, 0, 0x4210, 0]
            want += [0x0A53, 0x0A53, 0x0A53] if inside else [0, 0, 0]
            assert got[:4] + got[4:] == want, (state, y, [hex(v) for v in got])
    print("corners take the lines' colour; the line under a lifted block is drawn on in move mode only")


def preset_cards(segs):
    """The preset list: clears inside a card take its colour, the paint puts cards round what the stock drew, once, and
    follows the selection."""
    f = Floor(segs, True)
    mu = f.mu
    node, sets, rows = 0x28175370, 0x2818B6F0, 0x2818BDB8
    card, picked, edge, rail = 2 << 10 | 3 << 5 | 4, 5 << 10 | 3 << 5 | 7, 22 << 10 | 14 << 5 | 28, 5 << 10 | 5 << 5 | 7
    mu.mem_write(node, struct.pack("<I", 1))
    for i in range(8):
        mu.mem_write(sets + 0x30 * i + 0x18, bytes([1 if i == 2 else 3]))
        mu.mem_write(rows + 0x30 * i + 0x18, bytes([1 if i == 0 else 3]))
    mu.mem_write(lp.VA + lp.OLD_PRESETS_AT, struct.pack("<I", OLD | 1))
    mu.mem_write(FB0, bytes(768000))
    px = lambda x, y: struct.unpack("<H", mu.mem_read(FB0 + 2 * (y * 800 + x), 2))[0]

    def clear(x, y, w, h, colour=0):
        mu.mem_write(SP, struct.pack("<3I", h, colour, 0))
        f.call(lp.HOOKS["fill"][0], FB0, x, y, w)

    bar = 2 << 10 | 2 << 5 | 3
    mu.mem_write(FB0 + 2 * (85 * 800 + 400), struct.pack("<H", 0x7FFF))       # lettering
    assert f.call(lp.VA + lp.PRESETS_AT, FB0, 0, 0, count=60_000_000) == 0x77, "the old paint's result"
    assert px(400, 85) == 0x7FFF, "the lettering was painted over"
    assert (px(500, 0), px(500, 39), px(500, 40)) == (bar, bar, 0), "the header"
    assert (px(238, 85), px(236, 85), px(235, 85), px(513, 85), px(515, 85)) == (picked, edge, 0, edge, 0)
    assert (px(238, 155), px(236, 155), px(520, 85), px(795, 85), px(796, 85)) == (card, card, card, card, 0)
    assert (px(300, 115), px(300, 118), px(300, 325), px(300, 327)) == (edge, 0, card, 0)
    assert (px(6, 140), px(7, 140), px(4, 140), px(150, 125), px(6, 68)) == (rail, edge, rail, rail, 0), "the setlist pill"
    once = bytes(mu.mem_read(FB0, 768000))
    f.call(lp.VA + lp.PRESETS_AT, FB0, 0, 0, count=60_000_000)
    assert bytes(mu.mem_read(FB0, 768000)) == once, "a second paint changed the cards"
    clear(250, 153, 120, 30)                                   # the stock clears a name before drawing it
    assert px(250, 153) == card and px(369, 182) == card and px(370, 153) == card
    clear(250, 83, 120, 30)
    assert px(250, 83) == picked
    clear(50, 5, 100, 30)                                      # the title's, in the header
    assert px(50, 5) == bar
    clear(232, 40, 1, 310)                                     # the upright line: not inside a card
    assert px(232, 100) == 0
    clear(0, 0, 800, 480)
    assert not any(bytes(mu.mem_read(FB0, 768000))), "the full clear is not black"
    mu.mem_write(FB0, once)
    for i, style in ((0, 3), (3, 1)):                          # the selection moves to the second column
        mu.mem_write(rows + 0x30 * i + 0x18, bytes([style]))
    f.call(lp.VA + lp.PRESETS_AT, FB0, 0, 0, count=60_000_000)
    assert (px(238, 85), px(236, 85), px(520, 155), px(518, 155), px(400, 85)) == (card, card, picked, edge, 0x7FFF)
    for x, y, want in ((300, 98, card), (600, 134, picked), (600, 238, card), (300, 12, bar), (60, 28, bar)):
        mu.mem_write(FB0 + 2 * (y * 800 + x), bytes(16))      # a letter's black box, drawn by a later change of text
        f.call(lp.VA + lp.PRESETS_AT, FB0, 0, 0, count=60_000_000)
        assert (px(x, y), px(x + 7, y)) == (want, want), ("black box left", x, y, px(x, y))
    arrow, surf = 0x2818B39C, 0x2818B4E0                      # a hidden picture: it erases only the corner pixel
    mu.mem_write(arrow + 0x20, struct.pack("<I", surf))
    mu.mem_write(surf, struct.pack("<8i", 12, 24, 307, 103, 12, 24, 307, 103))
    f.call(lp.VA + lp.PRESETS_AT, FB0, 0, 0, count=60_000_000)
    assert struct.unpack("<8i", mu.mem_read(surf, 32)) == (1, 1, 0, 479) * 2
    mu.mem_write(node, struct.pack("<I", 0))                   # another screen: clears stay black
    clear(250, 153, 120, 30)
    assert px(250, 153) == 0
    print("preset list: header, rail and two columns of cards, the selected one purple, clears inside keep the colour")


def preset_widgets(segs):
    """The list shown: its widgets go to the rail and cards and the knob title into the header; hidden: the title goes
    back. Folder pictures and the setlist arrow are drawn as hidden widgets, and keep their own flag."""
    f = Floor(segs, True)
    mu = f.mu
    title, picture = 0x281B8ACC, 0x281B899C
    lists = ((0x2818B0AC, 50), (0x2818B6F0, 77), (0x2818BA20, 350), (0x2818BDB8, 414))
    for first, x in lists:
        for i in range(8):
            w = first + 0x30 * i
            mu.mem_write(w + 8, struct.pack("<2i", x, 25 + 39 * i))
    line = 0x2818C0E0
    mu.mem_write(line + 4, struct.pack("<4i", 333, 0, 1, 350))
    mu.mem_write(lp.VA + lp.OLD_PL_AT, struct.pack("<I", OLD | 1))
    mu.mem_write(lp.VA + lp.LIFTED_AT, bytes(4))               # the home view is hidden under the list
    f.call(lp.HOOKS["text"][0], title, 50, 359)
    f.call(lp.HOOKS["image"][0], picture, 25, 359)

    def event(kind, shown):
        mu.ctl_flush_tb()
        assert f.call(lp.VA + lp.PL_AT, kind, shown, 0x2818AD84) == 0x77, "the old handler's result was lost"

    at = lambda w, o: (f.word(w + o), f.word(w + o + 4))
    event(1, 1)                                                # another event: nothing moves
    assert at(title, 8) == (50, 359) and at(0x2818BDB8, 8) == (414, 25)
    for turn in range(2):
        event(0, 1)
        assert at(title, 8) == (50, 5) and at(picture, 0xC) == (25, 5), (at(title, 8), at(picture, 0xC))
        assert at(0x2818B0AC, 8) == (206, 53) and at(0x2818B6F0 + 0x30 * 7, 8) == (16, 305)
        assert at(0x2818BA20, 8) == (250, 57) and at(0x2818BDB8, 8) == (250, 83)
        assert at(0x2818BDB8 + 0x30 * 7, 8) == (532, 54 + 210 + 29)
        assert at(line, 4) == (232, 40) and at(line, 0xC) == (1, 310)
        assert at(0x2818B3E4, 0xC) == (506, 41) and at(0x2818B408, 0xC) == (506, 330)
        f.call(lp.HOOKS["text"][0], title, 60, 359)             # the stock sets the title again while the list shows
        assert at(title, 8) == (60, 5)
        f.call(lp.HOOKS["text"][0], title, 50, 5)               # or copies a header y
        assert at(title, 8) == (50, 5)
        event(0, 0)
        assert at(title, 8) == (50, 359) and at(picture, 0xC) == (25, 359), "the title stayed up"
        f.call(lp.HOOKS["text"][0], title, 50, 5)
        assert at(title, 8) == (50, 359)
    # the stock body replaced by: copy the shown flag it sees to the byte after it
    mu.mem_write(0x2808E574, bytes.fromhex("637fa37706b070bd"))
    for w, seen in ((0x2818ADF4, 0), (0x2818ADF4 + 0x24 * 7, 0), (0x2818B39C, 0), (0x2818B3E4, 1)):
        mu.mem_write(w + 0x1D, bytes([1, 0]))
        mu.ctl_flush_tb()
        f.call(lp.HOOKS["picture"][0], FB0, 0, w)
        assert bytes(mu.mem_read(w + 0x1D, 2)) == bytes([1, seen]), (hex(w), bytes(mu.mem_read(w + 0x1D, 2)))
    print("preset list widgets: placed as it shows, the title into the header and back, folders and arrow not drawn")


def settings_screen(segs):
    """Global Settings: a bar with the mark, six wide cards each with a black box for its picture, the chosen one purple,
    text boxes filled again."""
    f = Floor(segs, True)
    mu = f.mu
    labels = 0x28188B10
    card, picked, edge, bar = 2 << 10 | 3 << 5 | 4, 5 << 10 | 3 << 5 | 7, 22 << 10 | 14 << 5 | 28, 2 << 10 | 2 << 5 | 3
    mu.mem_write(0x281753B8, struct.pack("<I", 1))
    for i in range(6):
        mu.mem_write(labels + 0x30 * i + 0x1C, struct.pack("<I", 0xFFFFFF if i == 1 else 0x666666))
    mu.mem_write(lp.VA + lp.OLD_SETTINGS_AT, struct.pack("<I", OLD | 1))
    mu.mem_write(FB0, bytes(768000))
    px = lambda x, y: struct.unpack("<H", mu.mem_read(FB0 + 2 * (y * 800 + x), 2))[0]
    run = lambda: f.call(lp.VA + lp.SETTINGS_AT, FB0, 0, 0, count=90_000_000)
    mu.mem_write(FB0 + 2 * (120 * 800 + 62), struct.pack("<H", 0x7FFF))       # a picture's pixel, a name's
    mu.mem_write(FB0 + 2 * (115 * 800 + 180), struct.pack("<H", 0x7FFF))
    assert run() == 0x77
    assert (px(62, 120), px(180, 115)) == (0x7FFF, 0x7FFF), "painted over the picture or the name"
    assert (px(360, 2), px(700, 54), px(700, 55)) == (bar, bar, 0), "the bar"
    assert (px(14, 17), px(31, 17)) == (21 << 10 | 14 << 5 | 28, 13 << 10 | 21 << 5 | 30), "the mark"
    assert (px(120, 80), px(16, 120), px(15, 120), px(20, 68 + 104)) == (card, card, 0, 0)
    assert (px(280, 120), px(276, 120), px(120, 196), px(660, 196)) == (picked, edge, card, card)
    assert (px(37, 92), px(28, 101), px(96, 100), px(40, 148)) == (0, 0, card, card), "the picture's box"
    assert (px(28, 92), px(95, 92), px(28, 147), px(95, 147)) == (card,) * 4, "the box's corners rounded"
    once = bytes(mu.mem_read(FB0, 768000))
    run()
    assert bytes(mu.mem_read(FB0, 768000)) == once, "a second paint changed the cards"
    for x, y, want in ((130, 120, card), (400, 120, picked), (300, 28, bar)):
        mu.mem_write(FB0 + 2 * (y * 800 + x), bytes(16))       # a letter's black box, drawn by a later change
        run()
        assert (px(x, y), px(x + 7, y)) == (want, want), ("black box left", x, y)
    mu.mem_write(SP, struct.pack("<3I", 23, 0, 0))             # the stock clears a name, and a picture
    f.call(lp.HOOKS["fill"][0], FB0, 330, 108, 110)
    assert px(330, 108) == picked
    mu.mem_write(SP, struct.pack("<3I", 23, 0, 0))
    mu.ctl_flush_tb()
    f.call(lp.HOOKS["fill"][0], FB0, 32, 100, 40)
    assert px(32, 100) == 0
    mu.mem_write(labels + 0x30 + 0x1C, struct.pack("<I", 0x666666))
    mu.mem_write(labels + 0x1C, struct.pack("<I", 0xFFFFFF))
    run()
    assert (px(120, 80), px(380, 80), px(30, 100), px(290, 100)) == (picked, card, 0, 0)
    print("settings: a bar with the mark and a wide card for each category, the chosen one purple")


def settings_widgets(segs):
    """Settings shown: categories, title and version placed and resized; hidden: all as the stock has them. The page
    number beside the knobs' title."""
    import look_header as lh
    f = Floor(segs, True)
    mu = f.mu
    pictures, labels, title, version = 0x28188948, 0x28188B10, 0x281888F0, 0x28188870
    for i in range(6):
        x, y = 199 + 201 * (i % 3), 124 if i < 3 else 249
        mu.mem_write(pictures + 0x24 * i + 0xC, struct.pack("<2i", x, y))
        mu.mem_write(labels + 0x30 * i + 8, struct.pack("<2i", x, y + 34))
    mu.mem_write(title + 8, struct.pack("<2i", 4, 4) + struct.pack("<3I", 297, 50, 4))
    mu.mem_write(version + 8, struct.pack("<2i", 780, 20) + struct.pack("<3I", 374, 30, 3))
    mu.mem_write(lp.VA + lp.OLD_GS_AT, struct.pack("<I", OLD | 1))
    spans = ((pictures, 6 * 0x24), (labels, 6 * 0x30), (title, 0x30), (version, 0x30))
    stock = [bytes(mu.mem_read(*s)) for s in spans]
    at = lambda w, o: struct.unpack("<2i", mu.mem_read(w + o, 8))
    for turn in range(2):
        mu.ctl_flush_tb()
        assert f.call(lp.VA + lp.GS_AT, 0, 1, 0x2818884C, count=20_000_000) == 0x77
        assert at(pictures, 0xC) == (62, 120) and at(labels, 8) == (182, 108), (at(pictures, 0xC), at(labels, 8))
        assert at(pictures + 0x24 * 5, 0xC) == (582, 236) and at(labels + 0x30 * 5, 8) == (702, 224)
        assert at(title, 8) == (44, 12) and at(title, 0x14) == (30, 1) and at(version, 8) == (788, 16)
        assert at(version, 0x14) == (23, 0)
        mu.ctl_flush_tb()
        f.call(lp.VA + lp.GS_AT, 0, 0, 0x2818884C, count=20_000_000)
        assert [bytes(mu.mem_read(*s)) for s in spans] == stock, f"turn {turn}: not as the stock again"
    mu.mem_write(lh.FONT_VA, lh.font_blob())
    mu.mem_write(0x281753B8, struct.pack("<I", 1))
    mu.mem_write(lp.VA + lp.GS_ON_AT, struct.pack("<I", 1))
    marker = 0x281B8930
    seen = []
    for x, w, shown in ((0, 400, True), (400, 400, True), (200, 200, True), (0, 800, False)):
        mu.mem_write(marker + 4, struct.pack("<3i", x, 300, w))
        mu.mem_write(FB0, bytes(768000))
        f.call(lp.VA + lp.PRESENT_AT, FB0, count=20_000_000)
        rows = bytes(b for y in range(306, 332) for b in mu.mem_read(FB0 + 2 * (y * 800 + 660), 260))
        assert any(rows) == shown, (x, w)
        seen.append(rows)
    assert seen[0] != seen[1] != seen[2], "the page number did not follow the marker"
    mu.mem_write(lp.VA + lp.GS_ON_AT, bytes(4))
    mu.mem_write(marker + 4, struct.pack("<3i", 0, 300, 400))
    mu.mem_write(FB0, bytes(768000))
    f.call(lp.VA + lp.PRESENT_AT, FB0, count=20_000_000)
    assert not any(mu.mem_read(FB0 + 2 * (319 * 800 + 660), 260)), "a page number off the settings"
    print("settings widgets: placed while shown, stock after; the page number follows the marker")


def model_cards(segs):
    """The model list: pills and cards by the widgets' style and colour, following the selection; the rows marked to be
    drawn again just after it opens, not later."""
    f = Floor(segs, True)
    mu = f.mu
    cats, types, models = 0x281897CC, 0x28189C14, 0x28189FF4
    card, rail = 2 << 10 | 3 << 5 | 4, 5 << 10 | 5 << 5 | 7
    yellow, orange = 0xEAD82F, 0xF5911E
    tint = lambda c: ((c >> 19) // 6 + 1) << 10 | ((c >> 11 & 31) // 6 + 1) << 5 | (c >> 3 & 31) // 6 + 2
    full = lambda c: ((c >> 19) << 10 | (c >> 11 & 31) << 5 | (c >> 3 & 31)) ^ 1
    mu.mem_write(0x28175358, struct.pack("<I", 1))
    surfaces = []
    for i in range(8):
        for n, base in enumerate((cats, types, models)):
            w = base + 0x30 * i
            shown = n != 1 or i < 3
            style = 1 if (n, i) in ((0, 3), (1, 0), (2, 2)) else 3
            colour = orange if (n, i) == (0, 2) else yellow if (n, i) == (0, 3) else 0xFFFFFF
            surf = 0x28500000 + 0x40 * (3 * i + n)
            surfaces.append((surf, shown))
            mu.mem_write(w + 0x18, bytes([style]))
            mu.mem_write(w + 0x1C, struct.pack("<I", colour))
            mu.mem_write(w + 0x2A, bytes([shown]))
            mu.mem_write(w + 0x2C, struct.pack("<I", surf))
    mu.mem_write(lp.VA + lp.OLD_MODELS_AT, struct.pack("<I", OLD | 1))
    mu.mem_write(0x28780000, b"A model" + bytes(1))                 # every model row has a name
    for i in range(8):
        mu.mem_write(models + 0x30 * i, struct.pack("<I", 0x28780000))

    def run():
        assert f.call(lp.VA + lp.MODELS_AT, FB0, 0, 0, count=60_000_000) == 0x77

    mu.mem_write(FB0, bytes(768000))
    px = lambda x, y: struct.unpack("<H", mu.mem_read(FB0 + 2 * (y * 800 + x), 2))[0]
    mu.mem_write(FB0 + 2 * (150 * 800 + 100), struct.pack("<H", full(yellow) ^ 1))    # the category's name, its own colour
    run()
    assert (px(8, 160), px(4, 160), px(100, 150)) == (tint(yellow), full(yellow), full(yellow) ^ 1), "category pill"
    assert (px(8, 121), px(4, 121)) == (0, 0), "an unchosen category got a pill"
    assert (px(262, 43), px(255, 43), px(262, 82)) == (rail, 22 << 10 | 14 << 5 | 28, 0), "type pill"
    assert (px(476, 43), px(472, 43), px(476, 121), px(472, 121)) == (card, card, tint(yellow), full(yellow))
    once = bytes(mu.mem_read(FB0, 768000))
    run()
    assert bytes(mu.mem_read(FB0, 768000)) == once
    mu.mem_write(FB0 + 2 * (143 * 800 + 222), bytes(2 * 12))   # the arrow drawn again on black
    run()
    assert px(223, 143) == tint(yellow)
    for i, style in ((3, 3), (2, 1)):                          # the category moves up to Distortion
        mu.mem_write(cats + 0x30 * i + 0x18, bytes([style]))
    run()
    assert (px(8, 160), px(4, 160), px(8, 121), px(4, 121)) == (0, 0, tint(orange), full(orange)), "pill did not move"
    assert (px(476, 121), px(472, 121)) == (tint(orange), full(orange)), "the chosen model kept the old colour"
    mu.mem_write(SP, struct.pack("<3I", 30, 0, 0))             # the stock clears a name before drawing it
    f.call(lp.HOOKS["fill"][0], FB0, 483, 103, 150)
    assert px(483, 103) == tint(orange)
    row = FB0 + 2 * (310 * 800 + 50)
    for y, h, kept in ((303, 86, True), (295, 30, False)):    # the title's clear over the lowest rows; a row's own clear
        mu.mem_write(row, struct.pack("<H", 0x7FFF) * 100)
        mu.mem_write(SP, struct.pack("<3I", h, 0, 0))
        f.call(lp.HOOKS["fill"][0], FB0, 50, y, 100)
        assert (px(60, 310) == 0x7FFF) == kept, (y, h, hex(px(60, 310)))
    mu.mem_write(models + 0x30 * 4, bytes(4))                       # the joystick left of the models: the stock takes
    run()                                                       # their names away
    assert (px(476, 177), px(600, 180)) == (0, 0) or px(476, 22 + 39 * 4 + 20) == 0, "a card for an emptied row"
    print("model list: category pill and model cards in the category's colour; the title's clear spares the rows")


def settings_knobs(segs):
    """Global Settings shown: the panel lifted there too, purple dials; hidden: all back."""
    f = Floor(segs, True)
    mu = f.mu
    gs = 0x2818884C
    mu.mem_write(HOME_VIEW, struct.pack("<I", 1))
    f.call(LAYOUT)
    for k in (lp.OLD_HANDLER_AT, lp.OLD_GS_AT):
        mu.mem_write(lp.VA + k, struct.pack("<I", OLD | 1))

    def event(at, shown, home):
        mu.mem_write(HOME_VIEW, struct.pack("<I", home))
        mu.ctl_flush_tb()
        assert f.call(lp.VA + at, 0, shown, HOME_VIEW) == 0x77

    value = VALUES + 0xC
    assert f.word(value) == 411
    event(lp.HANDLER_AT, 0, 0)                                  # home hidden, then Settings shown
    assert f.word(value) == 398
    event(lp.GS_AT, 1, 0)
    assert f.word(value) == 411 and f.word(lp.VA + lp.GS_ON_AT) == 1, "not lifted on Settings"
    mu.mem_write(0x281753B8, struct.pack("<I", 1))
    purple_dial = (22 << 10 | 14 << 5 | 28) ^ 1
    for i in range(6):
        s = SLIDERS + 0x5C * i
        mu.mem_write(s + 0x1C, struct.pack("<I", 0xB1B1B1))
        mu.mem_write(s + 0x30, struct.pack("<f", 0.7))
        mu.mem_write(s + 0x3D, b"\x01")
    mu.mem_write(SCREEN0, b"\x00")
    mu.mem_write(FB0, bytes(768000))
    f.call(lp.VA + lp.PRESENT_AT, FB0, count=20_000_000)
    purple = (22 << 10 | 14 << 5 | 28) ^ 1
    frame = struct.unpack("<384000H", mu.mem_read(FB0, 768000))
    assert sum(p == purple for p in frame) > 500, "no purple dials on Settings"
    event(lp.GS_AT, 0, 0)
    assert f.word(value) == 398 and not f.word(lp.VA + lp.GS_ON_AT), "still lifted after Settings"
    mu.mem_write(0x281753B8, bytes(4))                          # Bypass / Controller Assign: the home view, a title shown
    mu.mem_write(HOME_VIEW, struct.pack("<I", 1))
    for title, drawn in ((0x174A, True), (0x177A, True), (None, False)):
        for at in (0x174A, 0x177A):
            mu.mem_write(HOME_VIEW + at, bytes([at == title]))
        mu.mem_write(FB0, bytes(768000))
        mu.mem_write(lp.VA + 28, bytes(4))
        mu.ctl_flush_tb()
        f.call(lp.VA + lp.PRESENT_AT, FB0, count=20_000_000)
        frame = struct.unpack("<384000H", mu.mem_read(FB0, 768000))
        assert (sum(p == purple_dial for p in frame) > 500) == drawn, ("assign", title)
    mu.mem_write(HOME_VIEW, bytes(4))
    mu.mem_write(0x281753B8, struct.pack("<I", 1))
    f.call(lp.VA + lp.PRESENT_AT, FB0, count=20_000_000)
    event(lp.GS_AT, 1, 0)                                       # and the other order: Settings shown before home hides
    event(lp.HANDLER_AT, 0, 0)
    assert f.word(value) == 411, "the home view's hide lowered Settings' panel"
    event(lp.GS_AT, 0, 0)
    event(lp.HANDLER_AT, 1, 1)
    assert f.word(value) == 411
    print("settings knobs: lifted panel and purple dials while shown, stock after")


def thumbnails(segs):
    """The selected block's picture over the title's icon on the home screen; gone, with the icon asked for again, for a
    block without one."""
    f = Floor(segs, True)
    mu = f.mu
    icons, widget, surf = 0x29A00000, 0x281B899C, 0x281B8A2C
    mu.mem_write(icons, struct.pack("<I2H", 0x49505848, 36, 800))
    mu.mem_write(icons + 12, struct.pack("<2H", 4, 6))                      # four pictures of six sectors
    mu.mem_write(icons + 144, b"\xff\xff" * 800)
    mu.mem_write(icons + 144 + 2 * 12, struct.pack("<H", 2))
    mu.mem_write(icons + 1912, struct.pack("<H", 380))
    art = [(i * 7 + j * 131) & 0x7FFF for j in range(36) for i in range(36)]
    mu.mem_write(icons + 5120 + 2 * 6 * 512, struct.pack("<1296H", *art))
    mu.mem_write(widget + 0x1D, b"\x01")
    mu.mem_write(widget + 0x20, struct.pack("<I", surf))
    block = {"pid": 12}
    marked = []

    def stock(m, address, size, _):
        if address == 0x28148CCC:
            d = m.reg_read(UC_ARM_REG_R2)
            m.mem_write(d, struct.pack("<I", block["pid"] << 8) + b"\x00")
        if address == 0x2808EE28:
            marked.append(m.reg_read(UC_ARM_REG_R0))
        m.reg_write(UC_ARM_REG_R0, 0 if address != 0x2808EE28 else m.reg_read(UC_ARM_REG_R0))

    for a in (0x281043E8, 0x28114A1C, 0x28148CCC):
        mu.mem_write(a, bytes.fromhex("7047"))
    for a in (0x281043E8, 0x28114A1C, 0x28148CCC, 0x2808EE28):
        mu.hook_add(UC_HOOK_CODE, stock, begin=a, end=a + 1)
    mu.mem_write(SCREEN0, b"\x01")
    mu.mem_write(HOME_VIEW, struct.pack("<I", 1))
    mu.mem_write(FB0, bytes(768000))

    def run():
        mu.ctl_flush_tb()
        f.call(lp.VA + lp.PRESENT_AT, FB0, count=20_000_000)
        return [struct.unpack("<36H", mu.mem_read(FB0 + 2 * ((303 + j) * 800 + 8), 72)) for j in range(36)]

    got = run()
    assert [v for row in got for v in row] == art, "the picture is not drawn"
    mu.mem_write(FB0 + 2 * (312 * 800 + 17), bytes(2 * 20))     # the stock draws its icon over it
    assert [v for row in run() for v in row] == art, "not drawn again over the stock icon"
    block["pid"] = 380                                          # a NAM block keeps the icon
    assert not any(v for row in run() for v in row) and marked == [surf], (marked,)
    marked.clear()
    assert not any(v for row in run() for v in row) and not marked
    block["pid"] = 12
    run()
    for k in range(6):                                          # an empty preset: the stock's hand icon, drawn before we
        mu.mem_write(FB0 + 2 * ((305 + k) * 800 + 12), struct.pack("<20H", *[0x4210] * 20))     # go, stays
    block["pid"] = 380
    got = [v for row in run() for v in row]
    assert got.count(0x4210) == 120 and sum(v != 0 for v in got) == 120, ("the stock icon was blacked", got.count(0x4210))
    marked.clear()
    mu.mem_write(FB0, bytes(768000))
    block["pid"] = 12
    run()
    mu.mem_write(SCREEN0, b"\x00")                             # a menu: ours goes, the stock's pixel stays, icon asked for
    mu.mem_write(FB0 + 2 * (305 * 800 + 10), struct.pack("<H", 0x7FFF))
    marked.clear()
    got = [v for row in run() for v in row]
    assert got.count(0x7FFF) == 1 and sum(v != 0 for v in got) == 1 and marked == [surf], (sum(v != 0 for v in got), marked)
    mu.mem_write(SCREEN0, b"\x01")                             # another screen drawn over ours: pixels like ours stay
    run()
    other = [v if k % 11 == 0 else 0x18C6 for k, v in enumerate(art)]
    for j in range(36):
        mu.mem_write(FB0 + 2 * ((303 + j) * 800 + 8), struct.pack("<36H", *other[36 * j:36 * j + 36]))
    mu.mem_write(SCREEN0, b"\x00")
    assert [v for row in run() for v in row] == other, "erased dots of another screen"
    mu.mem_write(HOME_VIEW, struct.pack("<I", 0))
    mu.mem_write(FB0, bytes(768000))
    assert not any(v for row in run() for v in row), "drawn on another screen"
    print("thumbnail: the block's picture beside its name, only on the home screen")


def titled_screens(segs):
    """Command Center, Global EQ, Rename and Assign: the title placed once from the stock's place, a bar with the mark;
    the Command Center a card behind each picture, the chosen one purple; no bar elsewhere."""
    f = Floor(segs, True)
    mu = f.mu
    card, picked, edge, bar = 2 << 10 | 3 << 5 | 4, 5 << 10 | 3 << 5 | 7, 22 << 10 | 14 << 5 | 28, 2 << 10 | 2 << 5 | 3
    command, geq, rename = 0x28175388, 0x281753A0, 0x28175328
    titles = (0x2819737C, 0x28188778, 0x2818A3DC, HOME_VIEW + 0x1720, HOME_VIEW + 0x1750)
    mu.mem_write(0x28194000, bytes(0x5000))
    for w in titles:
        mu.mem_write(w + 8, struct.pack("<2i", 4, 4) + struct.pack("<3I", 300, 50, 4))
    odd = titles[1]                                             # one the stock has set otherwise: left alone
    mu.mem_write(odd + 8, struct.pack("<2i", 100, 4))
    icons = 0x281973AC
    places = [(43 + 88 * i, 124, 28, 40, 4, 347) for i in range(6)]
    places += [(43 + 88 * (i % 6), 217 + 92 * (i // 6), 36, 40, 4, 355) for i in range(12)]
    places += [(571, 124, 36, 40, 4, 355), (571, 193, 58, 140, 1, 349), (660, 193, 56, 135, 1, 351),
               (748, 193, 56, 135, 1, 351), (660, 124, 30, 34, 4, 354), (748, 124, 30, 34, 4, 353)]
    places[0] = (43, 124, 28, 40, 4, 348)                       # chosen
    for i, (x, y, w, h, anchor, pic) in enumerate(places):
        mu.mem_write(icons + 0x24 * i, struct.pack("<I", pic) + bytes(8) + struct.pack("<4i2B", x, y, w, h, anchor, 1))
    px = lambda x, y: struct.unpack("<H", mu.mem_read(FB0 + 2 * (y * 800 + x), 2))[0]

    def run():
        mu.ctl_flush_tb()
        assert f.call(lp.VA + lp.PRESENT_AT, FB0, count=90_000_000) == 0x77

    for node in (command, geq, rename, None):
        for n in (command, geq, rename):
            mu.mem_write(n, struct.pack("<I", n == node))
        mu.mem_write(FB0, bytes(768000))
        mu.mem_write(FB0 + 2 * (124 * 800 + 43), struct.pack("<H", 0x7FFF))       # an icon's pixel, a title's
        mu.mem_write(FB0 + 2 * (25 * 800 + 60), struct.pack("<H", 0x7FFF))
        run()
        want = bar if node else 0
        assert (px(360, 2), px(700, 54), px(700, 55), px(60, 25)) == (want, want, 0, 0x7FFF), ("bar", node)
        assert px(14, 17) == (21 << 10 | 14 << 5 | 28 if node else 0), ("mark", node)
        if node != command:
            assert node == geq or px(20, 100) == 0, "cards off the Command Center"     # Global EQ has its curve
            continue
        assert (px(43, 124), px(20, 100), px(3, 124), px(2, 124)) == (0x7FFF, picked, edge, 0), "the chosen card"
        assert (px(108, 100), px(91, 124)) == (card, card)
        assert (px(540, 330), px(540, 348), px(540, 349), px(720, 200), px(20, 340)) == (card, card, 0, card, card)
        once = bytes(mu.mem_read(FB0, 768000))
        run()
        assert bytes(mu.mem_read(FB0, 768000)) == once, "a second frame changed the cards"
        mu.mem_write(icons, struct.pack("<I", 347))             # the selection moves: the stock draws both anew
        mu.mem_write(icons + 0x24, struct.pack("<I", 348))
        for x in (30, 118):
            for j in range(104, 144):
                mu.mem_write(FB0 + 2 * (j * 800 + x), bytes(2 * 26))
        run()
        assert (px(43, 120), px(3, 124), px(131, 120), px(91, 124)) == (card, card, picked, edge), "selection"
    at = lambda w: struct.unpack("<2i3I", mu.mem_read(w + 8, 20))
    assert all(at(w) == (44, 12, 300, 30, 1) for w in titles if w != odd), [at(w) for w in titles]
    assert at(odd) == (100, 4, 300, 50, 4)
    mu.mem_write(HOME_VIEW, struct.pack("<I", 1))
    for flag in (0x174A, 0x177A, None):
        for a in (0x174A, 0x177A):
            mu.mem_write(HOME_VIEW + a, bytes([a == flag]))
        mu.mem_write(FB0, bytes(768000))
        run()
        assert (px(360, 2) == bar) == (flag is not None), ("assign", flag)
    print("titled screens: titles placed once, a bar with the mark; Command Center cards follow the selection")


def tuner_screen(segs):
    """The tuner: a freshly painted bar gets rounded corners (a grey one bluish, a lit one its colour), once; the note's
    card; nothing when the tuner is not shown."""
    f = Floor(segs, True)
    mu = f.mu
    rects, card = 0x2971D7E4, 2 << 10 | 3 << 5 | 4
    bars = [(19 + 77 * i, 329, 70, 155, 6, 0x808080) for i in range(10)]
    bars += [(173 + 77 * i, 196, 70, 22, 6, 0x5A5A5A) for i in range(6)]
    bars += [(250 + 231 * i, 329, 28, 155, 7, 0xFF0000) for i in range(3)] + [(158, 196, 28, 22, 7, 0xEAD82F)]
    bars[19] = (900, 196, 28, 22, 7, 0xEAD82F)                 # off the screen: left alone
    for i, (x, y, w, h, anchor, c) in enumerate(bars):
        mu.mem_write(rects + 0x1C * i, struct.pack("<I4i2I", c, x, y, w, h, anchor | 0x100, 0))
    five = lambda c: (c >> 19 & 31) << 10 | (c >> 11 & 31) << 5 | (c >> 3 & 31)
    px = lambda x, y: struct.unpack("<H", mu.mem_read(FB0 + 2 * (y * 800 + x), 2))[0]

    def paint(x, y, w, h, c):
        for j in range(h):
            mu.mem_write(FB0 + 2 * ((y + j) * 800 + x), struct.pack("<H", five(c)) * w)

    def run():
        mu.ctl_flush_tb()
        assert f.call(lp.VA + lp.PRESENT_AT, FB0, count=90_000_000) == 0x77

    mu.mem_write(FB0, bytes(768000))
    run()
    assert not any(mu.mem_read(FB0, 768000)), "drawn off the tuner"
    mu.mem_write(0x28175340, struct.pack("<I", 1))
    paint(19, 174, 70, 155, 0x4A4E59)                          # 0x808080 as the rectangle hook draws it
    paint(236, 174, 28, 155, 0xFF0000)
    paint(380, 50, 40, 60, 0xFFFFFF)                            # the note
    run()
    grey = 10 << 10 | 10 << 5 | 13
    assert (px(19, 174), px(88, 328), px(54, 174), px(19, 250), px(54, 250)) == (0, 0, grey, grey, grey), "grey bar"
    assert (px(236, 174), px(250, 174), px(263, 328), px(250, 250)) == (0, five(0xFF0000), 0, five(0xFF0000)), "lit bar"
    assert (px(400, 80), px(330, 80), px(400, 14), px(316, 12), px(499, 167)) == (five(0xFFFFFF), card, card, 0, 0)
    once = bytes(mu.mem_read(FB0, 768000))
    run()
    assert bytes(mu.mem_read(FB0, 768000)) == once, "a second frame changed the tuner"
    paint(19, 174, 70, 155, 0x4A4E59)                           # the stock paints again, the note's box cleared
    for j in range(50, 150):
        mu.mem_write(FB0 + 2 * (j * 800 + 353), bytes(2 * 95))
    run()
    assert bytes(mu.mem_read(FB0 + 2 * (250 * 800), 1600)) == once[2 * 250 * 800:2 * 251 * 800]
    assert (px(400, 80), px(19, 174)) == (card, 0)
    print("tuner: rounded segments once per paint, a card behind the note")


def list_pictures(segs):
    """The model list: each row's picture found by its name in the stock's own model table, on the row's card colour; an
    unknown name and the NAM block get none; the names moved right once."""
    f = Floor(segs, True)
    mu = f.mu
    models, icons, card = 0x28189FF4, 0x29A00000, 2 << 10 | 3 << 5 | 4
    mu.mem_write(icons, struct.pack("<I2H", 0x49505848, 36, 833))
    mu.mem_write(icons + 12, struct.pack("<2H", 4, 6))
    mu.mem_write(icons + 144, bytes([255]) * (2 * 833))
    art = [(i * 7 + j * 131) & 0x7FFF if i % 5 else 0 for j in range(36) for i in range(36)]
    for slot, pid in ((1, 476), (2, 119), (3, 809)):                      # Xotic SP Comp, Deluxe Comp
        mu.mem_write(icons + 144 + 2 * pid, struct.pack("<H", slot))
    mu.mem_write(icons + 5120 + 1 * 6 * 512, struct.pack("<1296H", *art))
    mu.mem_write(icons + 5120 + 2 * 6 * 512, struct.pack("<1296H", *art[::-1]))
    art3 = [v ^ 0x1234 for v in art]                            # an amp: its list is in local memory
    mu.mem_write(icons + 5120 + 3 * 6 * 512, struct.pack("<1296H", *art3))
    mu.mem_write(icons + 1912, struct.pack("<H", 380))
    names = [b"Xotic SP Comp", b"Deluxe Comp", b"No Such Model", b"NAM A2 Lite", b"Xotic SP Com", b"Hiwatt DR103"]
    mu.mem_write(0x28175358, struct.pack("<I", 1))
    for i in range(8):
        w = models + 0x30 * i
        buf = 0x28700000 + 32 * i
        name = names[i] if i < len(names) else b""
        mu.mem_write(buf, name + bytes(32 - len(name)))
        mu.mem_write(w, struct.pack("<I", buf))
        mu.mem_write(w + 8, struct.pack("<2i", 483, 25 + 39 * i))
        mu.mem_write(w + 0x18, bytes([3]))
        mu.mem_write(w + 0x2A, bytes([i < 6]))
        mu.mem_write(w + 0x2C, bytes(4))
    for k in range(8):
        for base in (0x281897CC, 0x28189C14):
            mu.mem_write(base + 0x30 * k + 0x2A, bytes(1))
    mu.mem_write(lp.VA + lp.OLD_MODELS_AT, struct.pack("<I", OLD | 1))
    mu.mem_write(FB0, bytes(768000))

    def shot(i):
        return [struct.unpack("<36H", mu.mem_read(FB0 + 2 * ((24 + 39 * i + j) * 800 + 484), 72)) for j in range(32)]

    def want(src):
        return [tuple(v or card for v in src[36 * j:36 * j + 36]) for j in range(2, 34)]

    def paint():
        mu.ctl_flush_tb()
        assert f.call(lp.VA + lp.MODELS_AT, FB0, 0, 0, count=200_000_000) == 0x77

    mu.mem_write(FB0 + 2 * (30 * 800 + 521), struct.pack("<H", 0x7FFF))      # a name's leftover beside the picture
    mu.mem_write(FB0 + 2 * (30 * 800 + 524), struct.pack("<H", 0x7FFF))      # the name itself
    paint()
    edge = [struct.unpack("<H", mu.mem_read(FB0 + 2 * (30 * 800 + x), 2))[0] for x in (480, 521, 524)]
    assert edge == [card, card, 0x7FFF], edge

    assert shot(0) == want(art), "first row's picture"
    assert shot(1) == want(art[::-1]), "second row's picture"
    blank = want([0] * 1296)
    assert shot(2) == blank and shot(3) == blank and shot(4) == blank, "pictures for unknown names or the NAM block"
    assert shot(5) == want(art3), "an amp"
    assert not any(v for row in shot(6) for v in row), "a picture on a hidden row"
    mu.mem_write(0x28700000, b"Deluxe Comp" + bytes(3))         # the list scrolls
    paint()
    assert shot(0) == want(art[::-1]), "the picture did not follow the name"
    mu.mem_write(models + 8, struct.pack("<2i", 483, 25))      # the stock builds a row again: moved before it draws
    paint()
    at = [struct.unpack("<2i", mu.mem_read(models + 0x30 * i + 8, 8)) for i in range(8)]
    assert at == [(524, 25 + 39 * i) for i in range(8)], at
    print("model list pictures: found by name, follow scrolling, names moved right of them")


def model_grid(segs, shot=None):
    """The model list as a grid: a title bar with the type pills, the categories in a rail, eight cards column after column
    with the picture at twice its size and the name; a second paint changes nothing; what the stock draws over a card is
    painted away; the list layout puts the widgets back."""
    import look_header as lh
    f = Floor(segs, True)
    mu = f.mu
    cats, types, models, cat_icons = 0x281897CC, 0x28189C14, 0x28189FF4, 0x28189164
    icons = 0x29A00000
    card, rail, bar = 2 << 10 | 3 << 5 | 4, 5 << 10 | 5 << 5 | 7, 2 << 10 | 2 << 5 | 3
    yellow = 0xEAD82F
    tint = ((yellow >> 19) // 6 + 1) << 10 | ((yellow >> 11 & 31) // 6 + 1) << 5 | (yellow >> 3 & 31) // 6 + 2
    full = ((yellow >> 19) << 10 | (yellow >> 11 & 31) << 5 | (yellow >> 3 & 31)) ^ 1
    mu.mem_write(lh.FONT_VA, lh.font_blob())
    mu.mem_write(icons, struct.pack("<I2H", 0x49505848, 36, 833))
    mu.mem_write(icons + 12, struct.pack("<2H", 4, 6))
    mu.mem_write(icons + 144, bytes([255]) * (2 * 833))
    art = [0x7C00 if 8 <= i < 28 and 4 <= j < 32 else 0 for j in range(36) for i in range(36)]
    mu.mem_write(icons + 144 + 2 * 476, struct.pack("<H", 1))
    mu.mem_write(icons + 5120 + 6 * 512, struct.pack("<1296H", *art))
    mu.mem_write(icons + 1912, struct.pack("<H", 380))
    names = [b"Deluxe Comp", b"Dyna Comp (new)", b"Xotic SP Comp", b"Ampeg Octo Comp", b"Ashly CLX-52", b"LA-2A (new)",
             b"3-Band Comp"]
    type_names = [b"Mono", b"Stereo", b"Legacy"]
    mu.mem_write(0x28175358, struct.pack("<I", 1))
    for i in range(8):
        for n, base in enumerate((cats, types, models)):
            w = base + 0x30 * i
            buf = 0x28700000 + 0x400 * n + 32 * i
            text = names[i] if n == 2 and i < len(names) else type_names[i] if n == 1 and i < 3 else b""
            shown = n == 0 or bool(text)
            mu.mem_write(buf, text + bytes(32 - len(text)))
            mu.mem_write(w, struct.pack("<I", buf))
            mu.mem_write(w + 8, struct.pack("<2i", (50, 265, 483)[n], 25 + 39 * i))
            mu.mem_write(w + 0x18, bytes([1 if (n, i) in ((0, 3), (1, 0), (2, 2)) else 3]))
            mu.mem_write(w + 0x1C, struct.pack("<I", yellow if (n, i) == (0, 3) else 0xFFFFFF))
            mu.mem_write(w + 0x2A, bytes([shown]))
            mu.mem_write(w + 0x2C, bytes(4))
        mu.mem_write(cat_icons + 0x24 * i, struct.pack("<I", 470))
        mu.mem_write(cat_icons + 0x24 * i + 0xC, struct.pack("<2i", 25, 25 + 39 * i))
        mu.mem_write(cat_icons + 0x24 * i + 0x20, bytes(4))
    mu.mem_write(lp.VA + lp.OLD_MODELS_AT, struct.pack("<I", OLD | 1))
    mu.mem_write(lp.GRID_VALUE, struct.pack("<I", 1))
    mu.mem_write(0x28188EB8 + 0x43, bytes([2]))                  # the joystick in the models
    mu.mem_write(0x281043E8, bytes.fromhex("7047"))             # the selected block: DSP 0
    px = lambda x, y: struct.unpack("<H", mu.mem_read(FB0 + 2 * (y * 800 + x), 2))[0]
    xy = lambda w, o: struct.unpack("<2i", mu.mem_read(w + o, 8))

    def paint():
        mu.ctl_flush_tb()
        assert f.call(lp.VA + lp.MODELS_AT, FB0, 0, 0, count=400_000_000) == 0x77

    mu.mem_write(FB0, bytes(768000))
    paint()
    assert xy(models + 0x30 * 3, 8) == (524, 181) and xy(cats + 0x30 * 3, 8) == (39, 156)
    assert xy(types + 0x30, 8) == (516, 12) and xy(cat_icons + 0x24 * 7, 0xC) == (20, 288)
    assert (px(360, 2), px(700, 53)) == (bar, bar), "the bar"
    white = 0x7FFF
    assert any(px(x, y) == white for y in range(14, 42) for x in range(44, 240)), "no title"
    button, outline = 5 << 10 | 5 << 5 | 7, 12 << 10 | 12 << 5 | 15
    assert (px(200 + 20, 13), px(349 + 20, 13), px(498 + 20, 13)) == (tint, button, button), "the types' buttons"
    assert (px(349 + 20, 11), px(349, 27), px(647 + 20, 13)) == (outline, outline, bar), "their outlines, no fourth"
    assert (px(20, 157), px(2, 170)) == (tint, full), "the category's pill in the rail"
    cell = lambda i: (198 + 150 * (i & 3), 58 + 138 * (i >> 2))
    for i in range(7):
        x, y = cell(i)
        ground = tint if i == 2 else card
        assert (px(x + 20, y + 4), px(x, y + 60)) == (ground, full if i == 2 else card), ("card", i)
        assert any(px(x + k, y + j) == white for j in range(82, 132) for k in range(4, 142)), ("no name", i)
        assert not any(px(x + k, y + j) == 0 for j in range(12, 130, 7) for k in range(4, 142)), ("a black pixel", i)
    x, y = cell(2)
    assert (px(x + 37 + 36, y + 8 + 36), px(x + 37 + 4, y + 8 + 4)) == (0x7C00, tint), "the picture, twice as large"
    rows = lambda i: [j for j in range(82, 134) if any(px(cell(i)[0] + k, cell(i)[1] + j) == white for k in range(4, 142))]
    tops = {rows(i)[0] for i in range(7)}
    assert max(tops) - min(tops) <= 3, ("names start on different rows", [rows(i)[:1] for i in range(7)])
    assert min(tops) >= 84 and max(rows(i)[-1] for i in range(7)) <= 130, "a name outside its place"
    x, y = cell(7)
    assert px(x + 20, y + 20) == 0, "a card for a hidden row"
    for k in range(40, 120):                                    # a stock line down through the hidden card
        mu.mem_write(FB0 + 2 * ((y + k) * 800 + x + 20), struct.pack("<H", 0x2108))
    paint()
    assert not any(px(x + 20, y + k) for k in range(40, 120)), "a stock line stayed through a hidden card"
    mu.mem_write(0x28700800 + 32 * 5, bytes(1))                 # an emptied row: no card
    paint()
    x, y = cell(5)
    assert px(x + 20, y + 20) == 0, "a card for an emptied row"
    mu.mem_write(0x28700800 + 32 * 5, b"L")
    mu.mem_write(FB0 + 2 * (170 * 800 + 20), struct.pack("<H", 0x7FFF))       # an old pill left in a frame shown
    for yy in range(155, 187):
        mu.mem_write(FB0 + 2 * (yy * 800 + 7), struct.pack("<H", tint))
    mu.mem_write(cats + 0x30 * 3 + 0x18, bytes([3]))
    mu.mem_write(cats + 0x30 * 4 + 0x18, bytes([1]))
    mu.mem_write(lp.VA + 24, struct.pack("<I", OLD | 1))
    mu.ctl_flush_tb()
    f.call(lp.VA + lp.PRESENT_AT, FB0, count=400_000_000)
    assert px(7, 170) == 0, "the old pill stayed in a frame shown"
    for xx in range(100, 190):                                  # the stock's text box took the pill's left part only
        for yy in range(156, 186):
            mu.mem_write(FB0 + 2 * (yy * 800 + xx), struct.pack("<H", tint))
    mu.ctl_flush_tb()
    f.call(lp.VA + lp.PRESENT_AT, FB0, count=400_000_000)
    assert not any(px(xx, yy) for xx in range(100, 190) for yy in range(156, 186)), "the rest of the old pill stayed"
    mu.mem_write(cats + 0x30 * 3 + 0x18, bytes([1]))
    mu.mem_write(cats + 0x30 * 4 + 0x18, bytes([3]))
    paint()
    x, y = cell(7)
    mu.mem_write(FB0 + 2 * (343 * 800), struct.pack("<H", 0x1234) * 800)    # the panel's top line under the grid
    mu.mem_write(0x28700800 + 32 * 1, b"Red Squeeze" + bytes(5))
    paint()
    assert all(px(x, 343) == 0x1234 for x in range(0, 800, 7)), "the grid painted over the panel's top line"
    mu.mem_write(0x28700800 + 32 * 1, b"Dyna Comp (new)" + bytes(1))
    mu.mem_write(FB0 + 2 * (343 * 800), bytes(1600))
    paint()
    mu.mem_write(FB0 + 2 * (25 * 800 + 700), struct.pack("<H", white) * 4)  # a name the stock left on the bar (past the three pills)
    paint()
    assert px(701, 25) == bar, "a leftover on the bar"
    assert any(px(x, y) == white for y in range(14, 42) for x in range(200, 345)), "no type name"
    edge = 22 << 10 | 14 << 5 | 28
    for column, at_ in ((0, (2, 170)), (1, (200, 26)), (2, None)):
        mu.mem_write(0x28188EB8 + 0x43, bytes([column]))
        paint()
        assert (px(2, 170) == edge, px(200, 26) == edge) == (column == 0, column == 1), ("focus", column, px(2, 170), px(200, 26))
    once = bytes(mu.mem_read(FB0, 768000))
    if shot:
        from PIL import Image
        im = Image.new("RGB", (800, 480))
        im.putdata([((v >> 10 & 31) * 8, (v >> 5 & 31) * 8, (v & 31) * 8)
                    for v in struct.unpack("<384000H", once)])
        im.save(shot)
    paint()
    assert bytes(mu.mem_read(FB0, 768000)) == once, "a second paint changed the grid"
    for j in range(150, 180):                                   # the stock draws a name over the third card
        mu.mem_write(FB0 + 2 * (j * 800 + 524), bytes(2 * 200))
        mu.mem_write(FB0 + 2 * (j * 800 + 540), struct.pack("<H", white))
    paint()
    assert bytes(mu.mem_read(FB0, 768000)) == once, "the stock's drawing stayed"
    grey_ink = 12 << 10 | 12 << 5 | 13
    x, y = cell(2)
    name_pixels = lambda frame_: sum(px(x + k, y + j) == frame_ for j in range(82, 132) for k in range(4, 142))
    assert name_pixels(white) and not name_pixels(grey_ink)
    mu.mem_write(models + 0x30 * 2 + 0x1C, struct.pack("<I", 0x666666))      # no room for it on the DSP
    paint()
    assert name_pixels(grey_ink) and not name_pixels(white), "an unavailable model not greyed"
    mid = px(x + 37 + 36, y + 8 + 36)
    assert mid not in (0x7C00, tint) and 0 < mid >> 10 < 31, ("its picture not faded", hex(mid))
    mu.mem_write(models + 0x30 * 2 + 0x1C, struct.pack("<I", 0xFFFFFF))
    paint()
    assert px(x + 37 + 36, y + 8 + 36) == 0x7C00 and name_pixels(white), "not back"
    mu.mem_write(0x28700800 + 32 * 0, b"Noise Gate" + bytes(6))      # the list scrolls
    paint()
    assert bytes(mu.mem_read(FB0, 768000)) != once
    mu.mem_write(lp.GRID_VALUE, bytes(4))
    paint()
    assert xy(models + 0x30 * 3, 8) == (524, 142) and xy(cats + 0x30 * 3, 8) == (50, 142)
    assert xy(types + 0x30, 8) == (265, 64) and xy(cat_icons + 0x24 * 7, 0xC) == (25, 298)
    # the joystick in the categories: the stock empties the rows; the category's first models and its types stay, dim
    table, counts = f.word(0x28134220 + 4 * 4 * 3), f.word(0x28134350 + 4 * 4 * 3)
    assert counts >= 8
    mu.mem_write(lp.GRID_VALUE, struct.pack("<I", 1))
    mu.mem_write(0x281043E8, bytes.fromhex("7047"))
    mu.mem_write(0x28188EB8 + 0x4F, bytes([3, 0, 0, 0]))
    mu.mem_write(0x28188EB8 + 0x43, bytes([2]))
    paint()
    mu.mem_write(0x28188EB8 + 0x43, bytes([0]))
    for i in range(8):
        mu.mem_write(models + 0x30 * i, bytes(4))
        mu.mem_write(types + 0x30 * i, bytes(4))
        mu.mem_write(table + 48 * i + 0x28, bytes([i != 2]))    # the DSP has room for all but the third
    mu.mem_write(0x284E6660 + 4 * 3, struct.pack("<I", 0b011))  # and for the first two types
    assert [bytes(mu.mem_read(0x281344CC + 0x68 * 3 + 26 * i, 7)).split(bytes(1))[0] for i in range(3)] == \
        [b"Mono", b"Stereo", b"Legacy"] and f.word(0x28134480 + 4 * 3) == 3, "the stock's type table"
    mu.mem_write(0x281043E8, bytes.fromhex("00207047"))         # the selected block: the first, on DSP 0
    paint()
    for i in range(8):
        x, y = cell(i)
        assert px(x + 20, y + 4) == card, ("no preview card", i)
        seen = {px(x + k, y + j) for j in range(82, 132) for k in range(4, 142)}
        # white text's soft edges pass through the grey: only the white tells
        assert (white not in seen and grey_ink in seen) if i == 2 else white in seen, ("not greyed by the room", i)
    bar_ink = lambda t: {px(xx, yy) for yy in range(14, 42) for xx in range(200 + 149 * t, 345 + 149 * t)}
    assert [white in bar_ink(t) for t in range(3)] == [True, True, False] and grey_ink in bar_ink(2),         ("the types by their room", [(white in bar_ink(t), grey_ink in bar_ink(t)) for t in range(3)])
    for cat, shown in ((4, [True, True, False]), (12, [True, True, True]), (0, [False] * 3)):
        mu.mem_write(0x28188EB8 + 0x4F, bytes([cat, 0, 0, 0]))
        mu.mem_write(0x284E6660 + 4 * cat, struct.pack("<I", 15))
        paint()
        assert [white in bar_ink(t) for t in range(3)] == shown, ("types never seen", cat,
                                                                   [white in bar_ink(t) for t in range(3)])
    mu.mem_write(0x28188EB8 + 0x4F, bytes([3, 0, 0, 0]))
    paint()
    mu.mem_write(0x28188EB8 + 0x43, bytes([1]))                  # the joystick on the filters: the same, not all grey
    paint()
    assert white in {px(cell(0)[0] + k, cell(0)[1] + j) for j in range(82, 132) for k in range(4, 142)}, "filters grey"
    mu.mem_write(0x28188EB8 + 0x43, bytes([0]))
    paint()
    def pixels(i):
        x, y = cell(i)
        return [bytes(mu.mem_read(FB0 + 2 * ((y + k) * 800 + x), 2 * 146)) for k in range(134)]

    was = pixels(1)                                              # old pixels copied over a card, none of them black
    x, y = cell(1)
    for k in range(20, 130):
        mu.mem_write(FB0 + 2 * ((y + k) * 800 + x + 90), struct.pack("<H", white))
    paint()
    assert pixels(1) == was, "old pixels left on a card"
    obj = 0x28701800                                             # the favorites: their own names, the first one empty
    for i in range(8):
        mu.mem_write(obj + 0x150 * i + 1, (b"Weeper" if i else b"") + bytes(8))
    saved = [(a, bytes(mu.mem_read(a, 8))) for a in (0x280B2DD8, 0x280B21D0, 0x280B20F0)]
    mu.mem_write(0x280B2DD8, bytes.fromhex("00487047") + struct.pack("<I", obj))
    mu.mem_write(0x280B21D0, bytes.fromhex("1161032313737047"))  # row i: the compressors' model i
    mu.mem_write(0x280B20F0, bytes.fromhex("08207047"))
    mu.mem_write(0x28188EB8 + 0x4F, bytes([1, 0, 0, 0]))
    paint()
    inked = lambda i: any(px(cell(i)[0] + k, cell(i)[1] + j) in (white, grey_ink) for j in range(82, 132)
                          for k in range(4, 142))
    assert inked(1) and not inked(0), "the favorites' preview not by their own names"
    for a, code in saved:
        mu.mem_write(a, code)
    mu.mem_write(0x28188EB8 + 0x4F, bytes([3, 0, 0, 0]))
    mu.mem_write(0x28188EB8 + 0x43, bytes([2]))                  # back in the models, five of them: no leftovers
    for i in range(5):
        mu.mem_write(models + 0x30 * i, struct.pack("<I", 0x28700800 + 32 * i))
    for i in range(5, 8):
        mu.mem_write(models + 0x30 * i + 0x2A, bytes(1))
    x, y = cell(7)
    for k in range(20, 40):
        mu.mem_write(FB0 + 2 * ((y + k) * 800 + x + 90), struct.pack("<H", white))
    paint()
    assert not any(px(x + k, y + j) for j in range(0, 134, 3) for k in range(0, 146, 3)), "a name left in an empty place"
    assert not any(px(x + 90, y + k) for k in range(20, 40)), "a name left in an empty place"
    # out of the category column the stock does not paint it: its pending rows are painted for it
    drawn = []
    hooks = [mu.hook_add(UC_HOOK_CODE, lambda m, a, *r: drawn.append((a, m.reg_read(UC_ARM_REG_R2) - 0x28188EB8)),
                         begin=a, end=a + 1) for a in RAIL_PAINT]
    want = [(0x2808E7BC, 0x50C), (0x2808E22C, 0xBD4), (0x2808E810, 0x50C), (0x2808E27C, 0xBD4)]
    mu.mem_write(0x28175358, struct.pack("<I", 1))
    mu.mem_write(lp.GRID_VALUE, struct.pack("<I", 1))
    for column, expected in ((0, []), (1, want), (2, want)):
        mu.mem_write(0x28188EB8 + 0x43, bytes([column]))
        drawn.clear()
        paint()
        assert drawn == expected, ("the rail's paint", column, drawn)
    mu.mem_write(lp.GRID_VALUE, bytes(4))
    drawn.clear()
    paint()
    assert not drawn, ("the list's rail", drawn)
    for h in hooks:
        mu.hook_del(h)

    # the pickers as channel strips: the block's type first, then a knob's setting each (fader, toggle, arc, chooser)
    mu.mem_write(0x28175358, struct.pack("<I", 1))
    mu.mem_write(lp.GRID_VALUE, struct.pack("<I", 1))
    mu.mem_write(0x281043E8, bytes.fromhex("00207047"))
    mu.mem_write(lh.FONT_VA, lh.font_blob())
    view = 0x28188EB8
    chosen_ground, purple = 5 << 10 | 3 << 5 | 7, 22 << 10 | 14 << 5 | 28
    dark = 1 << 10 | 1 << 5 | 2
    knobs = ((b"Input Gate", b"On", 1.0), (b"Threshold", b"-60.0dB", 0.25), (b"A Pan", b"Center", 0.5),
             (b"Guitar Pad", b"Global", 0.0), (b"Level", b"0.0dB", 0.75))
    for i in range(6):
        slider, name, value = SLIDERS + 0x5C * i, 0x281B8B5C + 0x30 * i, VALUES + 0x30 * i
        here = i < len(knobs)
        mu.mem_write(slider + 0x3D, bytes([here]))
        mu.mem_write(name + 0x2A, bytes([here]))
        for w, text, at in ((name, knobs[i][0] if here else b"", 0), (value, knobs[i][1] if here else b"", 1)):
            buf = 0x28902000 + 64 * (2 * i + at)
            mu.mem_write(buf, text + bytes(16 - len(text)))
            mu.mem_write(w, struct.pack("<I", buf))
            mu.mem_write(w + 0x1C, struct.pack("<I", 0xFFFFFF))
        if here:
            mu.mem_write(slider + 0x30, struct.pack("<f", knobs[i][2]))
    mu.mem_write(view + 0x43, bytes([4]))
    mu.mem_write(view + 0x47, bytes([1]))
    mu.mem_write(view + 0x4F, bytes([2]))
    mu.mem_write(0x281B8930 + 0xC, struct.pack("<i", 800))
    mu.mem_write(0x281852B6, b"\0")                              # the knob panel's page
    mu.mem_write(FB0, bytes(768000))
    paint()
    left = lambda i: 3 + 131 * i
    column = lambda i, y0, y1, c: sum(px(left(i) + k, y) == c for y in range(y0, y1) for k in range(8, 116))
    first = left
    left = lambda i: first(i + 1)                                 # the settings one right of their knobs' columns
    for i in range(5):
        assert px(left(i) + 4, 300) == card, ("no strip", i)
        assert column(i, 66, 90, white) or column(i, 66, 90, 29 << 10 | 29 << 5 | 30), ("no name", i)
        assert column(i, 427, 461, dark) > 2000, ("no value box", i)
    assert column(0, 200, 240, purple) > 500, "the toggle on: its handle up"
    cap = 402 - 270 * 64 // 256
    assert px(left(1) + 62, cap - 1) == 29 << 10 | 29 << 5 | 30, "the fader's cap by the value"
    assert px(left(1) + 60, 390) == purple and px(left(1) + 62, 135) == dark, "the fader filled to the value"
    assert px(left(2) + 62, 250) in (white, 29 << 10 | 29 << 5 | 30) and column(2, 200, 215, dark), "the pan's arc"
    assert column(3, 218, 292, dark) > 3000, "the chooser's box"
    left = first
    assert px(left(0), 300) == card and column(0, 165, 350, dark) > 5000, "the type strip"
    assert column(0, 205, 270, purple) > 100, "no icon on the type strip"
    assert column(0, 66, 90, purple) == 0 and column(0, 66, 90, 29 << 10 | 29 << 5 | 30), "its name as the others'"
    assert px(left(0) + 5, 120) == card and column(0, 427, 461, dark) > 2000, "the type strip unlike the others"
    assert not any(px(x, y) for x in range(785, 800) for y in range(62, 478)), "a rows bar with one row"
    was = bytes(mu.mem_read(FB0, 768000))
    paint_shown = lambda: (mu.ctl_flush_tb(), f.call(lp.VA + lp.PRESENT_AT, FB0, count=400_000_000))
    for yy in range(180, 215):                                   # the stock draws over a strip
        mu.mem_write(FB0 + 2 * (yy * 800 + left(2) + 30), struct.pack("<H", white) * 40)
    paint_shown()
    assert bytes(mu.mem_read(FB0, 768000)) == was, "a strip not drawn again, or a dial drawn over the strips"
    for gap in (0, 128, 521, 797):                              # the stock's names between and under the strips
        for yy in list(range(405, 470)) + [478]:
            mu.mem_write(FB0 + 2 * (yy * 800 + min(gap, 740)), struct.pack("<H", white) * 30)      # over a strip too
    paint_shown()
    assert bytes(mu.mem_read(FB0, 768000)) == was, "the stock's drawing left between the strips"
    mu.mem_write(SLIDERS + 0x5C + 0x30, struct.pack("<f", 0.9))  # a knob turned: its strip alone redrawn
    paint_shown()
    now = bytes(mu.mem_read(FB0, 768000))
    changed = {(k // 2 % 800 - 3) // 131 for k in range(0, len(was), 2) if was[k:k + 2] != now[k:k + 2]}
    assert changed == {2}, ("redrawn beyond the turned knob's strip", changed)
    # a value changed, the stock's drawing over a strip: what is drawn again in part equals a whole drawing
    import random
    rng = random.Random(7)
    values_of = {0: (b"On", b"Off"), 1: (b"-60.0dB", b"-12.5dB", b"0.0dB"), 2: (b"Center", b"Left 40", b"Right 100"),
                 3: (b"Global", b"Off", b"On"), 4: (b"0.0dB", b"+6.0dB", b"-30.0dB")}
    shown = lambda: (mu.ctl_flush_tb(), f.call(lp.VA + lp.PRESENT_AT, FB0, count=400_000_000))
    whole = lambda: bytes(mu.mem_read(FB0 + 2 * 60 * 800, 2 * 420 * 800))
    for step in range(40):
        for k in rng.sample(range(5), rng.choice((0, 1, 1, 2))):
            text = rng.choice(values_of[k])
            mu.mem_write(0x28902000 + 64 * (2 * k + 1), text + bytes(16 - len(text)))
            mu.mem_write(SLIDERS + 0x5C * k + 0x30,
                         struct.pack("<f", rng.choice((0.0, 1.0, rng.random(), rng.random()))))
        for _ in range(rng.choice((0, 1, 2))):                      # the stock draws: low on the strips, or high
            y = rng.choice((rng.randrange(300, 465), rng.randrange(345, 435), rng.randrange(66, 290)))
            sx, off = 3 + 131 * rng.randrange(5), rng.randrange(0, 90)
            x, w = sx + off, rng.randrange(24, 125 - off)       # a box of the stock's, inside one strip
            for yy in range(y, y + rng.randrange(8 if y < 300 else 4, 16)):
                mu.mem_write(FB0 + 2 * (yy * 800 + x), struct.pack("<H", white) * w)
        shown()
        part = whole()
        paint()
        full = whole()
        if part != full:
            bad = [(k // 2 % 800, 60 + k // 1600) for k in range(0, len(part), 2) if part[k:k + 2] != full[k:k + 2]]
            raise AssertionError(("step", step, "differs from a whole drawing at", len(bad), bad[:3], bad[-3:]))
    for k, (text, level) in enumerate(((b"On", 1.0), (b"-60.0dB", 0.25), (b"Center", 0.5), (b"Global", 0.0),
                                       (b"0.0dB", 0.75))):
        mu.mem_write(0x28902000 + 64 * (2 * k + 1), text + bytes(16 - len(text)))
        mu.mem_write(SLIDERS + 0x5C * k + 0x30, struct.pack("<f", level))
    paint()
    # a two-line name; a list setting stays a picker whatever its value reads as; a value naming a thing is a picker
    def knob(i, name, value):
        mu.mem_write(0x28902000 + 64 * 2 * i, name + bytes(24 - len(name)))
        mu.mem_write(0x28902000 + 64 * (2 * i + 1), value + bytes(16 - len(value)))

    knob(1, b"Global\nThreshold", b"57 Dynamic")
    knob(3, b"Guitar In-Z", b"10k Ohm")
    paint()
    assert column(2, 62, 78, 29 << 10 | 29 << 5 | 30) and column(2, 82, 96, 29 << 10 | 29 << 5 | 30), "two lines"
    assert column(2, 218, 292, dark) > 3000 and column(4, 218, 292, dark) > 3000, "a list drawn as a fader"
    knob(1, b"Threshold", b"100 ms")
    paint()
    assert px(left(2) + 62, 135) == dark and column(2, 218, 292, dark) < 3000, "a measure not a fader"
    knob(1, b"Threshold", b"-60.0dB")
    knob(3, b"Guitar Pad", b"Global")
    split_names = [b"Split Y", b"Split A/B", b"Split Crossover", b"Split Dynamic"]
    for i in range(8):
        mu.mem_write(0x28700800 + 32 * i, (split_names[i] if i < 4 else b"") + bytes(32 - (len(split_names[i]) if i < 4 else 0)))
        mu.mem_write(models + 0x30 * i, struct.pack("<I", 0x28700800 + 32 * i))
        mu.mem_write(models + 0x30 * i + 0x2A, bytes([i < 4]))
    mu.mem_write(view + 0x43, bytes([3]))
    drawings = []
    for k in range(4):
        for i in range(8):
            mu.mem_write(models + 0x30 * i + 0x18, bytes([1 if i == k else 3]))
        paint()
        art = tuple(px(left(0) + 62 + i, 196 + j) for j in range(80) for i in range(-50, 50))
        assert sum(v != dark for v in art) > 100, ("no split drawing", k)
        drawings.append(art)
    assert len(set(drawings)) == 4, "splits drawn alike"
    # the merge: over the home screen, from a joystick press on it, till Home
    mu.mem_write(0x28175358, bytes(4))
    mu.mem_write(HOME_VIEW, struct.pack("<I", 1))
    mu.mem_write(SCREEN0, b"\x01")
    settings = 0x28901F00                                        # past the second frame, which leaving clears
    mu.mem_write(lp.VA + lp.SETTINGS_BYTES_AT, struct.pack("<I", settings))
    mu.mem_write(settings, bytes([1, 1, 1, 0]))
    title = 0x28902800
    mu.mem_write(0x281B8ACC, struct.pack("<I", title))
    for i in range(1, 3):
        mu.mem_write(0x281B8ACC + 0x30 * i, bytes(4))
    event = 0x20000300
    sent = []

    def stock(m, address, size, _):
        sent.append(bytes(m.mem_read(m.reg_read(UC_ARM_REG_R0), 8))[1])

    for at_ in (0x280D5214, 0x280CB748):
        mu.mem_write(at_, bytes.fromhex("7047"))
        mu.hook_add(UC_HOOK_CODE, stock, begin=at_, end=at_ + 1)

    def home_key(key, value=1):
        sent.clear()
        mu.mem_write(event, struct.pack("<4BI", 1, key, 0, 0, value))
        mu.ctl_flush_tb()
        f.call(lp.VA + lp.HKEYS_AT, event, HOME_VIEW, count=40_000_000)     # leaving clears two frames
        return list(sent)

    asked = []
    mu.mem_write(0x2808A060, bytes.fromhex("7047"))
    mu.hook_add(UC_HOOK_CODE, lambda m, *a: asked.append((m.reg_read(UC_ARM_REG_R0), m.reg_read(UC_ARM_REG_R1))),
                begin=0x2808A060, end=0x2808A061)
    mu.mem_write(title, b"Amp\0\0\0\0\0")
    assert home_key(19) == [19], "a joystick press on another block was taken"
    mu.mem_write(title, b"Merge\0\0\0")
    assert home_key(19, value=2) == [19] and home_key(11) == [11]
    assert home_key(19) == [], "the merge's press went on to the stock"
    assert asked == [(1, 0)], ("no paint asked as the strips go up", asked)
    mu.mem_write(FB0, bytes(768000))
    for _ in range(3):
        paint_shown()
    assert px(left(0) + 6, 260) == purple and px(left(5) + 4, 300) == card, "no strips on the merge"
    assert px(400, 30) == 0, "the strips over the header"
    assert home_key(19) == [] and home_key(2) == [] and mu.mem_read(settings + 2, 1)[0] == 1, "Home: out, Focus as before"
    assert mu.mem_read(HOME_VIEW + 0x5F, 1)[0] == 1 and asked[-1] == (1, 0), "no full repaint asked"
    panel = [(w + at, w + 0x80) for base, n, step, at in ((0x281B899C, 4, 0x24, 0x20), (0x281B8ACC, 3, 0x30, 0x2C),
                                                         (0x281B8B5C, 6, 0x30, 0x2C), (VALUES, 6, 0x30, 0x2C))
             for w in (base + step * i for i in range(n))]
    kept = [(at, bytes(mu.mem_read(at, 4))) for at, _ in panel]
    for at, surface in panel:
        mu.mem_write(at, struct.pack("<I", surface))
    marked = []
    mh = mu.hook_add(UC_HOOK_CODE, lambda m, *a: marked.append(m.reg_read(UC_ARM_REG_R0)), begin=0x2808EE28, end=0x2808EE29)
    assert home_key(19) == []
    for frame_ in (FB0, FB1):
        mu.mem_write(frame_, struct.pack("<H", 0x1234) * 384000)
    assert home_key(2) == []
    for frame_ in (FB0, FB1):                                     # both frames black under the header at once
        row_ = lambda y: struct.unpack("<H", mu.mem_read(frame_ + 2 * (y * 800 + 400), 2))[0]
        assert (row_(54), row_(55), row_(479)) == (0x1234, 0, 0), "the strips not wiped"
    assert all(s in marked for _, s in panel), "the panel not marked to be drawn again"
    mu.hook_del(mh)
    for at, was_ in kept:
        mu.mem_write(at, was_)
    mu.mem_write(FB0, bytes(768000))
    paint_shown()
    assert px(left(0), 300) != purple and px(left(5) + 4, 300) != card, "the strips stayed"
    assert home_key(19) == []
    mu.mem_write(settings + 2, bytes([0]))                       # Home pressed: the installed build turned Focus off
    paint_shown()
    assert mu.mem_read(settings + 2, 1)[0] == 1, "Focus View not put back"
    assert home_key(11) == [11] and home_key(19) == [], "the strips did not come down"
    assert home_key(11) == [11] and home_key(19) == [], "another key leaves them and goes on"
    home_key(11)
    mu.mem_write(settings + 3, bytes([2]))                       # the installed build's own repaint keys pass
    assert home_key(19) == [19]
    mu.mem_write(settings + 3, bytes([0]))
    # while strips are up: knobs follow their strips, joystick up / down go a row (within the first page, else as the
    # panel's page keys), at the event post
    seen_post = []
    mu.mem_write(lp.VA + lp.OLD_POST_AT, struct.pack("<I", OLD | 1))
    h = mu.hook_add(UC_HOOK_CODE, lambda m, *a: seen_post.append(
        (bytes(m.mem_read(m.reg_read(UC_ARM_REG_R0), 8)), m.reg_read(UC_ARM_REG_R1), m.reg_read(UC_ARM_REG_R2),
         m.reg_read(UC_ARM_REG_R3), m.reg_read(UC_ARM_REG_LR))), begin=OLD, end=OLD + 1)
    state = {"column": 4, "sixth": 0, "shown": 1, "page": 0, "pages": 1}

    def post(kind, code, value=1, **change):
        state.update(change)
        seen_post.clear()
        mu.mem_write(0x28175358, struct.pack("<I", state["shown"]))
        mu.mem_write(view + 0x43, bytes([state["column"]]))
        mu.mem_write(SLIDERS + 0x5C * 5 + 0x3D, bytes([state["sixth"]]))
        mu.mem_write(0x281852B6, bytes([state["page"]]))
        mu.mem_write(0x281B8930 + 0xC, struct.pack("<i", 800 // state["pages"]))
        mu.mem_write(event, struct.pack("<4Bi", kind, code, 0, 0, value))
        mu.ctl_flush_tb()
        assert f.call(lp.VA + lp.POST_AT, event, 0x111, 0x222, count=200_000) == 0x77
        got, r1, r2, r3, lr = seen_post[0]
        assert (r1, r2, lr) == (0x111, 0x222, RET | 1) and got[0] == kind and got[2:4] == bytes(2), seen_post
        return got[1], struct.unpack("<i", got[4:])[0]

    knobs_now = lambda: [post(2, c, -1)[0] for c in range(6)]
    presses_now = lambda: [post(1, c) for c in range(12, 18)]
    post(1, 2)
    for column in (3, 4, 5):
        assert knobs_now() if False else True
        state["column"] = column
        assert knobs_now() == [7, 0, 1, 2, 3, 4], ("knobs", column)
        assert presses_now() == [(12, 0), (12, 1), (13, 1), (14, 1), (15, 1), (16, 1)], ("knob presses", column)
    assert post(2, 7, -1) == (7, -1) and post(1, 19) == (19, 1) and post(0, 3) == (3, 1), "other events"
    assert post(1, 9) == (9, 0) and post(1, 9, 2) == (9, 0) and post(1, 8) == (8, 0), "one row: nothing to go to"
    # a sixth setting on the only page: a second row, no stock page
    assert post(1, 9, sixth=1) == (9, 0) and post(1, 9, 2) == (9, 0)
    assert knobs_now() == [5, 63, 63, 63, 63, 63], "the second row's knobs"
    assert presses_now() == [(17, 1), (13, 0), (14, 0), (15, 0), (16, 0), (17, 0)], "the second row's presses"
    mu.mem_write(view + 0x43, bytes([4]))
    asked.clear()
    sent.clear()
    mu.mem_write(event, struct.pack("<4Bi", 1, 8, 0, 0, 1))
    assert post(1, 8) == (8, 0) and knobs_now() == [7, 0, 1, 2, 3, 4], "not back on the first row"
    post(1, 9)
    asked.clear()
    f.call(lp.VA + lp.KEYS_AT, event, view, count=200_000)
    assert asked == [(1, 0)] and not sent, ("no paint asked as the picker's row changed", asked, sent)
    # left and right have nothing to do; the joystick's ring still turns a picker's type
    post(1, 2, sixth=0, pages=1, page=0)
    assert post(1, 10) == (10, 0) and post(1, 11) == (11, 0) and post(1, 11, 2) == (11, 0), "left or right did something"
    assert post(2, 7, -1) == (7, -1), "the ring"
    # a page key let go in a picker asks for a paint
    for key_, value_, wanted in ((7, 2, [(1, 0)]), (6, 2, [(1, 0)]), (7, 1, [])):
        mu.mem_write(view + 0x43, bytes([5]))
        mu.mem_write(event, struct.pack("<4Bi", 1, key_, 0, 0, value_))
        asked.clear()
        mu.ctl_flush_tb()
        f.call(lp.VA + lp.KEYS_AT, event, view, count=200_000)
        assert asked == wanted, ("page key", key_, value_, asked)
    # pages are rows after the first page's
    post(1, 2, sixth=0, pages=2)
    assert post(1, 9) == (7, 1) and post(1, 9, 2) == (7, 2), "down: the next page"
    assert knobs_now() == [7, 0, 1, 2, 3, 4], "still the first page's"
    state["page"] = 1
    assert knobs_now() == [0, 1, 2, 3, 4, 5] and presses_now() == [(c, 1) for c in range(12, 18)], "a later page's"
    assert post(1, 9) == (9, 0), "down from the last page"
    assert post(1, 8) == (6, 1) and post(1, 8, 2) == (6, 2), "up: the page before"
    post(1, 2, page=0, sixth=1)
    post(1, 9)                                                      # row 2 of 3
    assert post(1, 9) == (7, 1), "down from the second row: the next page"
    post(2, 0, -1, page=1, sixth=0)
    assert post(1, 8) == (6, 1)
    assert knobs_now.__call__ and post(2, 0, -1, page=0, sixth=1)[0] == 5, "up to the first page: its second row"
    post(1, 2, sixth=0, pages=1)
    # nowhere else
    assert post(2, 0, -1, column=2) == (0, -1) and post(1, 9, column=2) == (9, 1), "moved elsewhere"
    assert post(2, 3, -1, column=4, shown=0) == (3, -1) and post(1, 9, shown=0) == (9, 1), "moved with no strips"
    mu.mem_write(lp.GRID_VALUE, bytes(4))
    assert post(2, 3, -1, shown=1) == (3, -1), "moved in the list view"
    mu.mem_write(lp.GRID_VALUE, struct.pack("<I", 1))
    # the merge: the one type first, its sixth setting on a second row
    mu.mem_write(title, b"Merge\0\0\0")
    mu.mem_write(HOME_VIEW, struct.pack("<I", 1))
    mu.mem_write(SCREEN0, b"\x01")
    mu.mem_write(0x28175358, bytes(4))
    mu.mem_write(settings + 3, bytes([0]))
    assert home_key(19) == []
    state.update(shown=0, sixth=1, page=0, pages=1)
    assert knobs_now() == [63, 0, 1, 2, 3, 4], "the merge's knobs"
    paint_shown()
    paint_shown()
    bar_at = lambda y: px(791, y)
    track = 3 << 10 | 4 << 5 | 5
    assert px(left(0) + 6, 260) == purple and (bar_at(100), bar_at(400)) == (purple, track), "the merge's first row"
    assert post(2, 7, -1) == (63, -1), "the merge's one type turned"
    assert post(1, 11) == (11, 0) and home_key(11, value=0) == [11] and post(2, 7, -1) == (63, -1), "right left the merge"
    assert post(1, 9) == (9, 0)
    asked.clear()
    assert home_key(9, value=0) == [] and asked == [(1, 0)], "no paint asked as the merge's row changed"
    paint_shown()
    assert px(left(0) + 5, 120) == card and px(left(0), 300) == card, "the second row: the sixth setting first"
    assert px(left(1) + 62, 250) == card and px(left(5) + 62, 250) == card, "settings left over on the second row"
    assert (bar_at(100), bar_at(400)) == (track, purple), "the bar's thumb on the second row"
    assert knobs_now() == [5, 63, 63, 63, 63, 63]
    if shot:
        from PIL import Image

        pix = struct.unpack("<384000H", bytes(mu.mem_read(FB0, 768000)))
        im = Image.new("RGB", (800, 480))
        im.putdata([((v >> 10 & 31) * 8, (v >> 5 & 31) * 8, (v & 31) * 8) for v in pix])
        im.save(shot.replace(".png", "_merge2.png"))
    assert home_key(2) == []
    mu.hook_del(h)
    mu.mem_write(0x28175358, bytes(4))
    mu.mem_write(SLIDERS + 0x5C * 5 + 0x3D, bytes([0]))
    mu.mem_write(0x281852B6, b"\0")
    if shot:
        from PIL import Image

        def save(name):
            pix = struct.unpack("<384000H", bytes(mu.mem_read(FB0, 768000)))
            im = Image.new("RGB", (800, 480))
            im.putdata([((v >> 10 & 31) * 8, (v >> 5 & 31) * 8, (v & 31) * 8) for v in pix])
            im.save(shot.replace(".png", name + ".png"))

        mu.mem_write(0x28175358, struct.pack("<I", 1))
        mu.mem_write(SLIDERS + 0x5C * 5 + 0x3D, bytes([0]))
        mu.mem_write(view + 0x43, bytes([4]))
        mu.mem_write(SLIDERS + 0x5C + 0x30, struct.pack("<f", 0.3))
        paint()
        save("_in")
        mu.mem_write(view + 0x43, bytes([3]))
        paint()
        save("_split")
    mu.mem_write(0x28175358, struct.pack("<I", 1))
    mu.mem_write(HOME_VIEW, struct.pack("<I", 1))
    track, thumb = 4 << 10 | 4 << 5 | 6, 15 << 10 | 15 << 5 | 19
    mu.mem_write(0x28188EB8 + 0x43, bytes([2]))                  # the models: both columns' places, the page
    mu.mem_write(0x28188EB8 + 0x47, bytes([0]))
    mu.mem_write(0x28188EB8 + 0x4F, bytes([3, 0, 0, 0]))
    mu.mem_write(0x28188EB8 + 0x49, bytes([0]))
    mu.mem_write(0x281B8930 + 4, struct.pack("<i", 400))
    mu.mem_write(0x281B8930 + 0xC, struct.pack("<i", 400))       # the page marker: the second of two
    paint()
    assert (px(196, 58), px(196, 315)) == (thumb, track), "the categories' place"
    assert (px(797, 61), px(797, 330)) == (thumb, track), "the models' place"
    assert any(px(xx, yy) for yy in range(319, 334) for xx in range(30, 132)), "no page number"
    mu.mem_write(0x281B8930 + 0xC, struct.pack("<i", 800))       # one page: gone
    paint()
    assert not any(px(xx, yy) for yy in range(318, 335) for xx in range(2, 132)), "a page number with one page"
    # Focus View reads off while the paint of an empty block runs, and only then
    settings, seen_ = 0x28701F00, []
    mu.mem_write(lp.VA + lp.SETTINGS_BYTES_AT, struct.pack("<I", settings))
    mu.mem_write(lp.VA + lp.OLD_HOME_AT, struct.pack("<I", OLD | 1))
    hook = mu.hook_add(UC_HOOK_CODE, lambda m, *a: seen_.append(m.mem_read(settings + 2, 1)[0]), begin=OLD, end=OLD + 1)
    mu.mem_write(0x28114A1C, bytes.fromhex("7047"))
    mu.mem_write(0x28148CCC, bytes.fromhex("00207047"))          # the block's description: found; filled by the hook
    for pid, focus, during in ((0xFFFFFFFF, 1, 0), (12, 1, 1), (0xFFFFFFFF, 0, 0)):
        raw = struct.pack("<I", pid)                              # the preset id: bytes 1..4 of it
        h2 = mu.hook_add(UC_HOOK_CODE, lambda m, *a, raw=raw: m.mem_write(m.reg_read(UC_ARM_REG_R2), bytes(1) + raw + bytes(3)),
                         begin=0x28148CCC, end=0x28148CCC)
        mu.mem_write(settings + 2, bytes([focus]))
        seen_.clear()
        mu.ctl_flush_tb()
        assert f.call(lp.VA + lp.HOME_AT, FB0, 0, 0, count=1_000_000) == 0x77
        mu.hook_del(h2)
        assert (seen_, mu.mem_read(settings + 2, 1)[0]) == ([during], focus), ("Focus View", pid, focus, seen_)
    mu.hook_del(hook)
    print("pickers, places, page number, Focus View on an empty block")
    print("model grid: bar, rail and eight cards; unchanged by a second paint, repaired after the stock; list restores")


def global_eq(segs, shot=None):
    """Global EQ: a card with the curve of the twelve values, redrawn only where it changes or the stock drew over it."""
    f = Floor(segs, True)
    mu = f.mu
    values, card = 0x284E6998, 2 << 10 | 3 << 5 | 4
    purple, grey = 22 << 10 | 14 << 5 | 28, 14 << 10 | 14 << 5 | 17
    for at in (0x28175328, 0x28175388, 0x28175340):
        mu.mem_write(at, bytes(4))
    mu.mem_write(0x281753A0, struct.pack("<I", 1))
    flat = [110.0, .707, 0.0, 2000.0, .707, 0.0, 8000.0, .707, 0.0, 19.9, 20100.0, 0.0]

    def put(v, on):
        for k, x in enumerate(v):
            mu.mem_write(values + 0x2C * k, struct.pack("<f", x))
        mu.mem_write(values + 0x2C * 13, struct.pack("<I", on))

    def run():
        mu.ctl_flush_tb()
        assert f.call(lp.VA + lp.PRESENT_AT, FB0, count=200_000_000) == 0x77
        return struct.unpack("<384000H", mu.mem_read(FB0, 768000))

    def rows(frame, x, colour):
        return [y for y in range(72, 333) if frame[y * 800 + x] == colour]

    mu.mem_write(FB0, bytes(768000))
    put(flat, 0)
    got = run()
    for x in (30, 300, 400, 600, 770):           # clear of the three dots
        line = rows(got, x, grey)
        assert line and all(201 <= y <= 203 for y in line), ("flat", x, line)
    assert got[70 * 800 + 30] == card and got[345 * 800 + 400] == 0
    put(flat, 1)
    got = run()
    assert rows(got, 400, purple) and not rows(got, 400, grey), "on"
    shaped = [110.0, .707, 6.0, 2000.0, .707, -9.0, 8000.0, 2.0, 3.0, 60.0, 12000.0, 0.0]
    put(shaped, 1)
    got = run()
    import math
    at = lambda hz: 18 + int(round(math.log10(hz / 20) / 3 * 764))
    def wanted(hz):                                             # the same estimate, in floats
        total = sum(g / (1 + (math.log2(hz / f0) * q * 1.5) ** 2) for f0, q, g in zip(*[iter(shaped[:9])] * 3))
        for o in (math.log2(shaped[9] / hz), math.log2(hz / shaped[10])):
            total -= 0 if o <= -1 else 12 * o if o >= 1 else 3 * (o + 1) ** 2
        return 202 - total * 8.5
    for hz in (30, 70, 110, 400, 1000, 2400, 5000, 8000, 10000, 15000):
        line = rows(got, at(hz), purple)
        assert line, ("no curve", hz)
        assert min(line) - 8 <= max(72, min(331, wanted(hz))) <= max(line) + 8, ("height", hz, line, wanted(hz))
    assert min(rows(got, 20, purple)) > 230, "the low cut"
    assert min(rows(got, 778, purple)) > 215, "the high cut"
    if shot:
        from PIL import Image
        im = Image.new("RGB", (800, 480))
        im.putdata([((v >> 10 & 31) * 8, (v >> 5 & 31) * 8, (v & 31) * 8) for v in got])
        im.save(shot)
    once = bytes(mu.mem_read(FB0, 768000))
    run()
    assert bytes(mu.mem_read(FB0, 768000)) == once, "a second frame changed the curve"
    for j in range(134, 258):                                   # the stock clears the rack's place
        mu.mem_write(FB0 + 2 * (j * 800 + 190), bytes(840))
    run()
    assert bytes(mu.mem_read(FB0, 768000)) == once, "the cleared place stayed"
    put(flat, 1)
    got = run()
    put(flat, 1)
    mu.mem_write(FB0, bytes(768000))
    fresh = run()
    assert got[64 * 800:345 * 800] == fresh[64 * 800:345 * 800], "redrawn in parts, unlike redrawn whole"
    mu.mem_write(0x281753A0, bytes(4))
    mu.mem_write(FB0, bytes(768000))
    assert not any(run()), "drawn off Global EQ"
    print("global EQ: the curve follows the values, redrawn in parts, only on its screen")


def list_dials(segs):
    """The model list shown: the knobs lifted and drawn as dials in their colour, the top line over them, the title's
    place black; hidden: all as the stock has it."""
    f = Floor(segs, True)
    mu = f.mu
    models, line = 0x28175358, 0x281B8914
    mu.mem_write(HOME_VIEW, bytes(4))
    mu.mem_write(lp.VA + lp.LIFTED_AT, bytes(4))
    f.call(LAYOUT)
    f.call(lp.HOOKS["rect"][0], line, 0, 350)                   # the top line, as the stock places it
    value, slider = VALUES + 0xC, SLIDERS + 4
    stock = (f.word(value), f.word(slider), f.word(line + 8))
    assert stock == (398, 425, 350), stock
    mu.mem_write(lp.VA + lp.OLD_ML_AT, struct.pack("<I", OLD | 1))

    def event(shown):
        mu.ctl_flush_tb()
        assert f.call(lp.VA + lp.ML_AT, 0, shown, 0x28188EB8, count=20_000_000) == 0x77

    for turn in range(2):
        event(1)
        assert (f.word(value), f.word(slider), f.word(line + 8)) == (411, 369, 336), "not lifted"
        f.call(LAYOUT)                                          # the stock lays the panel out again meanwhile
        assert (f.word(value), f.word(slider)) == (411, 369)
        mu.mem_write(models, struct.pack("<I", 1))
        yellow = 0xEAD82F
        for i in range(6):
            s = SLIDERS + 0x5C * i
            mu.mem_write(s + 0x1C, struct.pack("<I", yellow))
            mu.mem_write(s + 0x30, struct.pack("<f", 0.7))
            mu.mem_write(s + 0x3D, bytes([i < 5]))
        mu.mem_write(SCREEN0, bytes(1))
        mu.mem_write(FB0, bytes(768000))
        for x, y in ((10, 362), (130, 370), (740, 360), (734, 400)):         # the title and the meter
            mu.mem_write(FB0 + 2 * (y * 800 + x), struct.pack("<H", 0x7FFF))
        mu.mem_write(FB0 + 2 * (343 * 800 + 300), struct.pack("<H", 0x7FFF))      # the line, and a name
        mu.mem_write(FB0 + 2 * (460 * 800 + 60), struct.pack("<H", 0x7FFF))
        mu.mem_write(lp.VA + 28, bytes(4))
        mu.ctl_flush_tb()
        assert f.call(lp.VA + lp.PRESENT_AT, FB0, count=40_000_000) == 0x77
        frame = struct.unpack("<384000H", mu.mem_read(FB0, 768000))
        dial = ((yellow >> 19 & 31) << 10 | (yellow >> 11 & 31) << 5 | (yellow >> 3 & 31)) ^ 1
        assert sum(p == dial for p in frame) > 500, "no dials in the knobs' colour"
        assert not any(frame[y * 800 + x] == 0x7FFF for x, y in ((10, 362), (130, 370), (740, 360), (734, 400)))
        assert frame[343 * 800 + 300] == 0x7FFF and frame[460 * 800 + 60] == 0x7FFF
        event(0)
        mu.mem_write(models, bytes(4))
        assert (f.word(value), f.word(slider), f.word(line + 8)) == stock, f"turn {turn}: not as the stock again"
    event(1)
    reached = []
    mu.hook_add(UC_HOOK_CODE, lambda *a: reached.append(1), begin=0x2808E574, end=0x2808E575)
    mu.mem_write(0x2808E574, bytes.fromhex("06b070bd"))        # the stock body: its frame popped, nothing drawn
    for ml, widget, drawn in ((1, 0x281B9518, False), (1, 0x281B953C, True), (0, 0x281B9518, True)):
        mu.mem_write(lp.VA + lp.ML_ON_AT, struct.pack("<I", ml))
        reached.clear()
        mu.ctl_flush_tb()
        f.call(lp.VA + lp.HOOKS["picture"][1], FB0, 0, widget, count=100_000)
        assert bool(reached) == drawn, ("the meter's scale", ml, hex(widget), reached)
    event(1)
    mu.mem_write(0x28175358, struct.pack("<I", 1))               # the list shown
    mu.mem_write(lp.GRID_VALUE, bytes(4))
    paint_once = lambda: (mu.ctl_flush_tb(), f.call(lp.VA + lp.PRESENT_AT, FB0, count=20_000_000))
    mu.mem_write(FB0, bytes(768000))
    paint_once()
    paint_once()
    box = lambda: bytes(b for yy in range(345, 377) for b in mu.mem_read(FB0 + 2 * (yy * 800 + 564), 144))
    clean = box()
    assert any(clean), "no dial on the list"
    for yy in range(355, 373):                              # the meter's bar over the fifth dial, black round a line
        mu.mem_write(FB0 + 2 * (yy * 800 + 564), struct.pack("<H", 0x2108 if yy in (369, 370) else 0) * 72)
    paint_once()
    assert box() == clean, "the meter's bar left on a dial"
    mu.mem_write(0x28175358, bytes(4))
    event(0)
    print("model list knobs: lifted and drawn as dials while shown, stock after")


def headers_and_buttons(segs):
    """The Command Center and the Assign screens call the header module's drawing, its widgets saying the screen's name
    for that call only; without that module, the plain title bar. A coloured button's corners are rounded."""
    import look_header as lh
    f = Floor(segs, True)
    mu = f.mu
    draw, font = lh.VA + 0x400, 0x29F80000
    number, name, edited, snap = (HOME_VIEW + o for o in (0x16C0, 0x16F0, 0x1820, 0x18BC))
    mu.mem_write(draw, bytes.fromhex("7047"))
    seen = []

    def drawing(m, a, *_):
        word = lambda at: struct.unpack("<I", m.mem_read(at, 4))[0]
        text = lambda at: bytes(m.mem_read(at, 32)).split(bytes(1))[0]
        seen.append((text(word(number)), text(word(name)), m.mem_read(edited + 0x1D, 1)[0], m.mem_read(snap + 0x1D, 1)[0],
                     m.reg_read(UC_ARM_REG_R0)))

    mu.hook_add(UC_HOOK_CODE, drawing, begin=draw, end=draw + 1)
    kept = struct.pack("<I", 0x28400100), struct.pack("<I", 0x28400200)
    for w, v in zip((number, name), kept):
        mu.mem_write(w, v)
    mu.mem_write(edited + 0x1D, bytes([1]))
    mu.mem_write(snap + 0x1D, bytes([0]))
    title = HOME_VIEW + 0x1750
    mu.mem_write(0x28400300, b"Controller Assign" + bytes(1))
    mu.mem_write(title, struct.pack("<I", 0x28400300))
    command = 0x28175388

    def paint(module, cc, assign):
        mu.mem_write(lh.VA + 8, struct.pack("<I", font))
        mu.mem_write(lh.VA + 88, struct.pack("<I", draw | 1 if module else 0))
        mu.mem_write(font, struct.pack("<I", 0x3546414C))
        mu.mem_write(command, struct.pack("<I", cc))
        mu.mem_write(HOME_VIEW, struct.pack("<I", assign))
        mu.mem_write(title + 0x2A, bytes([assign]))
        mu.mem_write(FB0, bytes(768000))
        seen.clear()
        mu.ctl_flush_tb()
        f.call(lp.VA + lp.PRESENT_AT, FB0, count=40_000_000)
        assert [bytes(mu.mem_read(w, 4)) for w in (number, name)] == list(kept), "the widgets not put back"
        assert (mu.mem_read(edited + 0x1D, 1)[0], mu.mem_read(snap + 0x1D, 1)[0]) == (1, 0)
        return struct.unpack("<H", mu.mem_read(FB0 + 2 * (2 * 800 + 360), 2))[0]

    for cc, assign, want in ((1, 0, b"Command Center"), (0, 1, b"Controller Assign")):
        paint(True, cc, assign)
        assert seen == [(b"", want, 0, 1, FB0)], seen
        assert paint(False, cc, assign) and not seen, "no title bar without the header module"
    paint(True, 0, 0)
    assert not seen
    f2 = Floor(segs, True)
    mu = f2.mu
    mu.mem_write(0x2808E574, bytes.fromhex("06b070bd"))           # the stock picture body: its frame popped, nothing drawn
    mu.mem_write(FB0, bytes(768000))
    green = 20 << 5
    x, y = 664, 305
    for j in range(85):
        mu.mem_write(FB0 + 2 * ((y + j) * 800 + x), struct.pack("<H", green) * 128)
    w, surf = 0x281B8E28 + 5 * 0x24, 0x28400400
    mu.mem_write(w + 0xC, struct.pack("<4i", x + 64, y, 128, 85))
    mu.mem_write(w + 0x1C, bytes([1, 1]))
    mu.mem_write(w + 0x20, struct.pack("<I", surf))
    mu.mem_write(surf + 0x24, bytes([1]))
    f2.call(lp.HOOKS["picture"][0], FB0, 0, w, count=20_000_000)
    px = lambda i, j: struct.unpack("<H", mu.mem_read(FB0 + 2 * ((y + j) * 800 + x + i), 2))[0]
    assert [px(*p) for p in ((0, 0), (127, 0), (0, 84), (127, 84))] == [0] * 4, "the green button's corners"
    assert [px(*p) for p in ((12, 0), (0, 12), (64, 40), (127, 40))] == [green] * 4
    print("headers: the home header on the Command Center and Assign screens; coloured buttons' corners rounded")


def keyboard(segs):
    """The name editor with the keyboard: drawn over the wheel, the joystick types through the stock's own routines,
    only changes drawn again; the wheel's setting leaves everything the stock's."""
    import look_header as lh
    f = Floor(segs, True)
    mu = f.mu
    shot = None
    view, node = 0x2818A380, 0x28175328
    kb_at = f.word(lp.VA + 180)                # the module's chosen row, then column
    setting = 0x284E80AC + 40 * lp.KB_ID + 0xC
    mu.mem_write(0x2808A060, bytes.fromhex("00207047"))          # a repaint asked for
    mu.mem_write(0x29F80000, lh.font_blob())
    mu.mem_write(view, bytes(0xA00))
    mu.mem_write(node, struct.pack("<I", 1))
    mu.mem_write(setting, struct.pack("<I", 1))
    event = 0x20000100
    paint = lambda fb=FB0: (mu.ctl_flush_tb(), f.call(lp.VA + lp.PRESENT_AT, fb, count=60_000_000))
    got = lambda: (bytes(mu.mem_read(view + 0x48, 16)), mu.mem_read(view + 1, 1)[0])

    def open_(name, length=16):
        mu.mem_write(view + 0x48, name.ljust(16, b" ")[:length].ljust(16, bytes(1)))
        mu.mem_write(view + 1, bytes([0]))
        mu.mem_write(view + 0x3C, bytes([length]))
        mu.mem_write(view + 0x28, struct.pack("<I", lp.EDIT_KEYS_STOCK))
        for k in range(16):
            mu.mem_write(view + 0xB4 + 0x30 * k + 0x2A, bytes([1]))
        paint()
        assert f.word(view + 0x28) == (lp.VA + lp.EKEYS_AT) | 1, "the editor's keys not taken"

    def key(code, press=1):
        mu.mem_write(event, struct.pack("<4BI", 1, code, 0, 0, press))
        mu.ctl_flush_tb()
        f.call(lp.VA + lp.EKEYS_AT, event, view, count=3_000_000)

    up, down, left, right, joy = 8, 9, 10, 11, 19
    rows = ["1234567890-=<", "qwertyuiop", "^asdfghjkl'", "~zxcvbnm,./", "{ }"]
    at = [1, 4]

    def go(row, col):
        while at[0] != row:
            key(down if row > at[0] else up)
            at[0] += 1 if row > at[0] else -1
            at[1] = None
        # the column after a row change: found by walking left to the row's start
        n = len(rows[row])
        if at[1] is None:
            for c in range(n):
                before = bytes(mu.mem_read(kb_at, 2))
                if before[1] == 0:
                    break
                key(left)
            at[1] = 0
        while at[1] != col:
            key(right)
            at[1] = (at[1] + 1) % n

    def type_(text):
        for ch in text:
            for r, line in enumerate(rows):
                if ch.lower() in line:
                    break
            else:
                r, line = next((r, x) for r, x in enumerate(["!@#$56&8()_+<", "QWERTYUIOP", '^ASDFGHJKL"', "~ZXCVBNM:.?", "{ }"]) if ch in x)
            shifted = ch.isupper() or ch not in rows[r]
            col = rows[r].index(ch.lower()) if ch.lower() in rows[r] else \
                ["!@#$56&8()_+<", "QWERTYUIOP", '^ASDFGHJKL"', "~ZXCVBNM:.?", "{ }"][r].index(ch)
            if shifted:
                go(3, 0)
                key(joy)
            go(r, col)
            key(joy)

    open_(b"")
    type_("Ab 1!?")
    name, cursor = got()
    assert (name[:6], cursor) == (b"Ab 1!?", 6), (name, cursor)
    assert all(mu.mem_read(FB0 + 2 * (800 * 160 + x), 2) == bytes(2) for x in (0, 799)), "a key past the screen"
    go(0, 12)
    key(joy)                                                      # back
    assert got()[0][:6] == b"Ab 1! " and got()[1] == 5, got()
    go(2, 0)
    key(joy)                                                      # caps
    go(1, 0)
    key(joy)
    key(joy)
    assert got()[0][:7] == b"Ab 1!QQ", got()
    go(2, 0)
    key(joy)
    key(joy, 0)                                                   # a release types nothing
    assert got()[1] == 7
    paint()
    paint(FB0 + 768000)
    once = bytes(mu.mem_read(FB0, 768000))
    paint()
    assert bytes(mu.mem_read(FB0, 768000)) == once, "an unchanged paint drew something else"
    key(right)
    paint()
    partial = bytes(mu.mem_read(FB0, 768000))
    mu.mem_write(FB0, bytes(768000))
    paint()
    assert bytes(mu.mem_read(FB0, 768000)) == partial, "a partial redraw differs from a whole one"
    assert not any(mu.mem_read(view + 0xB4 + 0x30 * k + 0x2A, 1)[0] for k in range(16)), "the stock's letters not hidden"
    # the arrows move the cursor along the name, typing goes in there
    was = got()[1]
    go(4, 0)
    key(joy)
    key(joy)
    assert got()[1] == was - 2, got()
    go(4, 2)
    key(joy)
    assert got()[1] == was - 1, got()
    type_("z")
    assert got()[0][was - 1:was] == b"z" and got()[1] == was, got()
    # a full name: the last place typed, then back takes that one
    open_(b"", 10)
    at[0], at[1] = 1, None
    mu.mem_write(kb_at, bytes([1, 0]))
    at[1] = 0
    for _ in range(11):
        go(1, 0)
        key(joy)
    assert got() == (b"q" * 10 + bytes(6), 9), got()
    go(0, 12)
    key(joy)
    trimmed = lambda: (got()[0].rstrip(bytes(1) + b" "), got()[1])
    assert trimmed() == (b"q" * 9, 9), got()
    key(joy)
    assert trimmed() == (b"q" * 8, 8), got()
    # the wheel chosen: the stock's keys, nothing drawn, its letters shown again once the editor is gone
    mu.mem_write(setting, bytes(4))
    before = got()
    key(down)
    assert got()[0] != before[0] and got()[1] == before[1], "the stock's key not passed on"
    mu.mem_write(node, bytes(4))
    paint()
    assert all(mu.mem_read(view + 0xB4 + 0x30 * k + 0x2A, 1)[0] == 1 for k in range(16))
    print("keyboard: types through the stock's editor (shift, caps, back, a full name), redraws only changes, "
          "the wheel's setting leaves the stock's keys")


def joystick(segs):
    """The grid's and the preset list's keys: what the stock routine is given, and the choice it is given it with."""
    f = Floor(segs, True)
    mu = f.mu
    view, event, count = 0x28188EB8, 0x28700000, 0x2814781C
    got = []
    keys_at = {0x280CB230: lp.KEYS_AT, 0x280D0F8C: lp.PKEYS_AT}
    state = lambda: (mu.mem_read(view + 0x43, 1)[0], f.word(view + 0x54), mu.mem_read(view + 0x49, 1)[0])

    blocked = set()

    def stock(m, address, size, _):
        e = bytes(m.mem_read(m.reg_read(UC_ARM_REG_R0), 8))
        got.append((e[1], f.word(m.reg_read(UC_ARM_REG_R0) + 4), state()[1], state()[2]))
        if address == 0x280CB230 and e[1] in (8, 9) and e[1] not in blocked:
            col, chosen = state()[0], state()[1]
            step = -1 if e[1] == 8 else 1
            if col == 1:
                m.mem_write(view + 0x51, bytes([(m.mem_read(view + 0x51, 1)[0] + step) & 255]))
            elif col in (2, 6) and chosen + step >= 0:
                m.mem_write(view + 0x54, struct.pack("<I", chosen + step))
            elif col in (4, 5):
                m.mem_write(view + 0x4F, bytes([(m.mem_read(view + 0x4F, 1)[0] + step) & 255]))

    for at in keys_at:                                          # the stock routines: only watched here
        mu.mem_write(at, bytes.fromhex("7047"))
        mu.hook_add(UC_HOOK_CODE, stock, begin=at, end=at + 1)
    mu.mem_write(0x281043E8, bytes.fromhex("7047"))             # the selected block: DSP 0
    mu.mem_write(count, bytes.fromhex("14207047"))              # twenty models
    # a frame shown while a list is up takes its keys over, only from the stock's routine
    mu.mem_write(lp.VA + 24, struct.pack("<I", OLD | 1))
    for node, slot, routine, mine in ((0x28175358, 0x28188EDC, 0x280CB231, lp.KEYS_AT),
                                      (0x28175370, 0x2818ADAC, 0x280D0F8D, lp.PKEYS_AT)):
        for shown, before, after in ((0, routine, routine), (1, 0, 0), (1, 0x12345, 0x12345),
                                     (1, routine, (lp.VA + mine) | 1)):
            mu.mem_write(node, struct.pack("<I", shown))
            mu.mem_write(slot, struct.pack("<I", before))
            mu.mem_write(FB0, bytes(768000))
            mu.ctl_flush_tb()
            f.call(lp.VA + lp.PRESENT_AT, FB0, count=400_000_000)
            assert f.word(slot) == after, (hex(slot), shown, hex(before), hex(f.word(slot)))
        mu.mem_write(node, bytes(4))
    grid = lambda on: mu.mem_write(lp.GRID_VALUE, struct.pack("<I", on))

    def press(key, col, chosen=0, top=0, cat=3, type_=0, value=1, at=lp.KEYS_AT):
        got.clear()
        mu.mem_write(view + 0x43, bytes([col]))
        mu.mem_write(view + 0x49, bytes([top]))
        mu.mem_write(view + 0x4F, bytes([cat]))
        mu.mem_write(view + 0x51, bytes([type_]))
        mu.mem_write(view + 0x54, struct.pack("<I", chosen))
        mu.mem_write(event, struct.pack("<4BI", 1, key, 0, 0, value))
        mu.ctl_flush_tb()
        f.call(lp.VA + at, event, view, count=2_000_000)
        assert bytes(mu.mem_read(event, 8)) == struct.pack("<4BI", 1, key, 0, 0, value), "the event was changed"
        return [g[0] for g in got]

    up, down, left, right = 8, 9, 10, 11
    grid(0)
    for key in (up, down, left, right, 19):
        assert press(key, 2, 5) == [key] and got[0][2] == 5, "the list's keys changed"
    grid(1)
    assert press(19, 2, 5) == [19] and press(down, 3) == [down] and press(left, 2, 5, value=2) == [left]
    assert press(right, 0) == [right, right] and press(right, 0, cat=1) == [right] and press(down, 0) == [down]
    assert press(down, 1) == [right] and press(up, 1) == []
    assert press(left, 1, type_=1) == [up] and press(left, 1) == [left] and press(right, 1) == [down]
    assert press(left, 2, 5) == [up] and press(left, 2, 4) == [left, left] and press(left, 2, 6, top=2) == [left, left]
    assert press(right, 2, 5) == [down] and press(right, 2, 7) == []
    assert press(up, 2, 2) == [left], "over the first line: the types"
    assert press(up, 2, 6) == [up] and got[0][2:] == (3, 0), got            # the stock steps from 3 to 2
    assert press(up, 2, 13, top=12) == [up] and got[0][2:] == (10, 8), got
    assert press(down, 2, 1) == [down] and got[0][2:] == (4, 0), got        # to 5
    assert press(down, 2, 5) == [down] and got[0][2:] == (8, 4), got        # from the lower line the grid scrolls a line
    assert press(down, 2, 17, top=14) == [down] and got[0][2:] == (18, 14), got   # a short line below: its last model
    assert press(down, 2, 19, top=12) == [] and press(down, 2, 16, top=12) == []
    mu.mem_write(0x280B2DD8, bytes.fromhex("00207047"))        # the favorites: ten of them
    mu.mem_write(0x280B20F0, bytes.fromhex("0a207047"))
    for column in (3, 4, 5):
        assert [press(k, column) for k in (left, right, up, down)] == [[left], [right], [up], [down]], ("a picker", column)
    assert press(left, 6, 3) == [up] and press(left, 6, 4) == [left] and press(up, 6, 2) == []
    assert press(down, 6, 1) == [down] and got[0][2:] == (4, 0), got
    assert press(up, 6, 6) == [up] and got[0][2:] == (3, 0), got
    assert press(down, 6, 6) == [down] and got[0][2:] == (8, 4), got
    assert press(down, 6, 9, top=4) == []
    final = lambda: (state()[1], state()[2])
    blocked.add(8)                                              # nothing offered before: left still gets out
    assert press(left, 1, type_=2) == [up, left], "stuck in the types"
    assert press(left, 2, 5) == [up, left, left], "stuck in the models"
    assert press(left, 6, 5) == [up, left]
    assert press(up, 2, 13, top=12) == [up, left] and final() == (13, 12), (got, final())     # put back, then types
    assert press(up, 6, 6) == [up] and final() == (6, 0), final()
    blocked.clear()
    blocked.add(9)
    assert press(down, 2, 5) == [down] and final() == (5, 0), final()       # nothing below: nothing moves
    blocked.clear()
    pv = 0x2818AD84
    rows = 0x2818BDB8

    def preset(key, row, number, mode=1):
        got.clear()
        for i in range(8):
            mu.mem_write(rows + 0x30 * i + 0x18, bytes([1 if i == row else 3]))
        mu.mem_write(pv + 0x59, bytes([number]))
        mu.mem_write(pv + 0x6C, bytes([mode]))
        mu.mem_write(event, struct.pack("<4BI", 1, key, 0, 0, 1))
        mu.ctl_flush_tb()
        f.call(lp.VA + lp.PKEYS_AT, event, pv, count=2_000_000)
        return [g[0] for g in got], mu.mem_read(pv + 0x59, 1)[0]

    # rows of two, read across: up / down two presets (the stock's own key the last step), left / right one
    for key_, number, sent, left_at in ((down, 17, [down], 18), (up, 17, [up], 16), (down, 126, [], 126), (down, 127, [], 127),
                                        (up, 0, [], 0), (up, 1, [], 1), (down, 125, [down], 126), (up, 2, [up], 1),
                                        (right, 16, [down], 16), (right, 17, [right], 17), (left, 17, [up], 17),
                                        (left, 16, [left], 16)):
        assert preset(key_, 0, number) == (sent, left_at), (key_, number, got)
    assert preset(right, 0, 0, mode=0) == ([right], 0) and preset(down, 0, 17, mode=0) == ([down], 17)
    # the first preset shown: even, the chosen one among the eight
    seen = []
    mu.mem_write(0x280D0C80, bytes.fromhex("bde8f087"))               # after the two moved instructions: return
    for number, top, want in ((0, 0, 0), (7, 0, 0), (8, 0, 2), (9, 0, 2), (9, 2, 2), (10, 2, 4), (1, 4, 0), (3, 4, 2),
                              (11, 5, 4), (127, 0, 120), (126, 120, 120), (64, 0, 58)):
        mu.mem_write(pv + 0x59, bytes([number]))
        mu.mem_write(pv + 0x5C, struct.pack("<I", top))
        mu.ctl_flush_tb()
        f.call(lp.HOOKS["window"][0], pv, count=100_000)
        now = struct.unpack("<I", mu.mem_read(pv + 0x5C, 4))[0]
        assert now == want and now % 2 == 0 and now <= number <= now + 7, ("first shown", number, top, now)
    print("joystick: grid and preset keys go to the neighbour on screen; the list's are the stock's")


def screens(segs):
    """The home view hidden: every panel widget back where the stock puts it; shown: lifted again."""
    stock, f = Floor(segs, False), Floor(segs, True)
    stock.call(LAYOUT)
    f.mu.mem_write(HOME_VIEW, struct.pack("<I", 1))
    f.mu.mem_write(lp.VA + lp.OLD_HANDLER_AT, struct.pack("<I", OLD | 1))
    f.call(LAYOUT)

    def places(g):
        b = bytes(g.mu.mem_read(PANEL_LO, PANEL_HI - PANEL_LO))
        return list(struct.unpack(f"<{len(b) // 4}i", b))

    at_stock, lifted = places(stock), places(f)
    moved = [i for i, (a, b) in enumerate(zip(at_stock, lifted)) if a != b]
    assert moved
    slider, surf = SLIDERS + 0x5C, 0x281B9450                 # its surface, grown over two places
    f.mu.mem_write(slider + 0x58, struct.pack("<I", surf))
    f.mu.mem_write(surf, struct.pack("<8i", 118, 80, 6, 360, 118, 4, 6, 378))

    def event(kind, shown):
        f.mu.mem_write(HOME_VIEW, struct.pack("<I", shown))
        f.mu.ctl_flush_tb()
        assert f.call(lp.VA + lp.HANDLER_AT, kind, shown, HOME_VIEW) == 0x77, "the old handler's result was lost"

    event(1, 0)                                                 # another event: nothing moves
    assert all(places(f)[i] == lifted[i] for i in moved)
    for turn in range(3):
        event(0, 0)
        now = places(f)
        assert [now[i] for i in moved] == [at_stock[i] for i in moved], f"turn {turn}: not back to stock"
        assert bytes(f.mu.mem_read(surf, 16)) == bytes(f.mu.mem_read(surf + 16, 16)), "surface not settled"
        f.call(LAYOUT)                                          # a view built meanwhile gets the stock layout
        assert [places(f)[i] for i in moved] == [at_stock[i] for i in moved], "lifted while home is hidden"
        event(0, 1)
        now = places(f)
        assert [now[i] for i in moved] == [lifted[i] for i in moved], f"turn {turn}: not lifted again"
    print(f"screens: {len(moved)} positions go back to stock when home is hidden and lift again when shown")


def setters(segs):
    """Each hooked setter on a widget inside and outside the ranges."""
    f = Floor(segs, True)
    blocks = HOME_VIEW + 0x64
    for y, want in ((90, 88), (162, 149), (234, 211), (306, 272), (198, 180), (30, 30), (400, 400)):
        f.call(lp.HOOKS["image"][0], blocks, 103, y)
        assert (f.word(blocks + 0xC), f.word(blocks + 0x10)) == (103, want), (y, f.word(blocks + 0x10))
    line = HOME_VIEW + 0xD74
    for top, high in ((90, 72), (162, 72), (234, 36), (90, 2)):
        f.call(lp.HOOKS["rect"][0], line, 60, top)
        f.call(lp.HOOKS["size"][0], line, 3, high)
        y, h = f.word(line + 8), f.word(line + 0x10)
        end = 88 + (top + high - 90) * 23 / 27
        assert f.word(line + 4) == 60 and f.word(line + 0xC) == 3
        assert (h == high) if high <= 6 else abs(y + h - end) <= 1, (top, high, y, h)
    arrow = HOME_VIEW + 0x1908
    f.call(lp.HOOKS["image"][0], arrow, 25, 186)
    assert f.word(arrow + 0x10) == 163, f.word(arrow + 0x10)
    other = 0x28300000
    for name, at in (("text", 8), ("image", 0xC), ("rect", 4), ("size", 0xC), ("slider", 0)):
        f.mu.mem_write(other, bytes(0x80))
        f.call(lp.HOOKS[name][0], other, 5, 400)
        assert (f.word(other + at), f.word(other + at + 4)) == (5, 400), name
    # the stock copies the title row's y to the picture beside it: moved once, not twice
    title, picture = 0x281B8AFC, 0x281B89E4
    f.call(lp.HOOKS["text"][0], title, 25, 359)
    f.mu.mem_write(0x281B8913, b"\x00")
    f.call(0x280CCE6C)
    assert (f.word(title + 0xC), f.word(picture + 0x10)) == (303, 303), (f.word(title + 0xC), f.word(picture + 0x10))
    # and the top line's y to the page marker: the marker still goes back to stock off the home view
    marker = 0x281B8930
    f.call(lp.HOOKS["rect"][0], marker, 0, 300)
    assert f.word(marker + 8) == 300, f.word(marker + 8)
    f.mu.mem_write(HOME_VIEW, struct.pack("<I", 0))
    f.mu.mem_write(lp.VA + lp.OLD_HANDLER_AT, struct.pack("<I", OLD | 1))
    f.mu.ctl_flush_tb()
    f.call(lp.VA + lp.HANDLER_AT, 0, 0, HOME_VIEW)
    assert f.word(marker + 8) == 350, f"the page marker stayed at {f.word(marker + 8)}"
    print("setters: home rows mapped, line ends follow, other widgets untouched, a copied title row moved once")


def dials(segs, preview):
    f = Floor(segs, True)
    mu = f.mu
    f.call(LAYOUT)
    values = (0.25, 0.78, 0.45, 0.57, 0.0, 1.0)
    for i, v in enumerate(values):
        s = SLIDERS + 0x5C * i
        mu.mem_write(s + 0x1C, struct.pack("<I", 0xFF9C18))
        mu.mem_write(s + 0x30, struct.pack("<f", v))
        mu.mem_write(s + 0x3D, b"\x01")
    mu.mem_write(SCREEN0, b"\x01")
    mu.mem_write(HOME_VIEW, struct.pack("<I", 1))
    mu.mem_write(STATE60, b"\x00")
    fill = struct.pack("<H", 0x1234) * (800 * 480)

    def frame():
        return list(struct.unpack("<384000H", mu.mem_read(FB0, 768000)))

    mu.mem_write(FB0, fill)
    assert f.call(lp.VA + lp.PRESENT_AT, FB0) == 0x77, "the old present did not run"
    pix = frame()
    boxes = [(64 + 134 * i - 36, 345) for i in range(6)]
    for n, p in enumerate(pix):
        if p != 0x1234:
            x, y = n % 800, n // 800
            assert any(bx <= x < bx + 72 and by <= y < by + 65 or bx - 26 <= x < bx + 98 and 366 <= y < 377
                       for bx, by in boxes), f"drawn outside a dial at {x},{y}"
    orange = ((31 << 10) | (19 << 5) | 3) ^ 1               # one step off the stock's colour
    lit = [sum(pix[(by + j) * 800 + bx + i] == orange for j in range(72) for i in range(72)) for bx, by in boxes]
    assert lit[4] < 20 < lit[0] < lit[2] < lit[3] < lit[1] < lit[5], lit
    if preview:
        from PIL import Image
        im = Image.new("RGB", (800, 480))
        im.putdata([((p >> 10 & 31) * 255 // 31, (p >> 5 & 31) * 255 // 31, (p & 31) * 255 // 31) if p != 0x1234
                    else (0, 0, 0) for p in pix])
        im.crop((0, 348, 800, 431)).resize((1600, 166), Image.NEAREST).save(preview)
    again = [0]
    h = mu.hook_add(UC_HOOK_CODE, lambda *_: again.__setitem__(0, again[0] + 1), begin=lp.VA, end=lp.VA + len(CODE))
    mu.ctl_flush_tb()
    f.call(lp.VA + lp.PRESENT_AT, FB0)                      # nothing changed: only looked at
    mu.hook_del(h)
    assert 0 < again[0] < 2000 and frame() == pix, f"redrawn when nothing changed ({again[0]} instructions)"
    mid = (345 + 36) * 800 + boxes[1][0]
    mu.mem_write(FB0 + 2 * mid, struct.pack("<H", 0x2108) * 72)     # the stock slider painted over one: drawn again
    f.call(lp.VA + lp.PRESENT_AT, FB0)
    assert frame() == pix, "not redrawn after the stock painted over it"
    for rows in ((374,), (367, 368, 373, 374)):             # it clears two rows each side of its track, which showed
        for row in rows:                                    # on the Floor as a black line across the dials
            mu.mem_write(FB0 + 2 * (row * 800 + boxes[1][0] - 23), bytes(2 * 118))
        f.call(lp.VA + lp.PRESENT_AT, FB0, count=20_000_000)
        assert frame() == pix, f"rows {rows} cleared by the stock and not drawn again"
    # a changed value redraws only some rows: the result must equal a dial drawn whole, for small and large steps
    import random
    rng = random.Random(1)
    fresh = Floor(segs, True)
    for at, size in ((PANEL_LO, PANEL_HI - PANEL_LO), (SCREEN0, 1), (HOME_VIEW, 4), (STATE60, 1)):
        fresh.mu.mem_write(at, bytes(mu.mem_read(at, size)))
    now = 0.5
    steps = [0.0, 0.004, 0.0, 1.0, 0.996, 1.0] + [None] * 150
    for k, target in enumerate(steps):
        if target is None:
            target = min(1.0, max(0.0, now + rng.choice((-1, 1)) * rng.choice((0.004, 0.01, 0.04, 0.2, 0.7))))
        now = target
        for g in (f, fresh):
            g.mu.mem_write(SLIDERS + 0x30, struct.pack("<f", now))
        if k % 2:                                           # half of them with the stock slider repainting its track
            for row in range(369, 373):
                mu.mem_write(FB0 + 2 * (row * 800 + 6), struct.pack("<H", 0x39E7) * 119)
        f.call(lp.VA + lp.PRESENT_AT, FB0)
        fresh.mu.mem_write(FB0, fill)
        fresh.mu.mem_write(lp.VA + 28, bytes(4))
        fresh.call(lp.VA + lp.PRESENT_AT, FB0, count=20_000_000)
        bx, by = boxes[0]
        for row in range(by, by + 72):
            a = bytes(mu.mem_read(FB0 + 2 * (row * 800 + bx), 144))
            b = bytes(fresh.mu.mem_read(FB0 + 2 * (row * 800 + bx), 144))
            assert a == b, f"step {k} to {now}: row {row} differs from a whole drawing"
    cost = [0]
    mu.mem_write(SLIDERS + 0x30, struct.pack("<f", values[0]))
    f.call(lp.VA + lp.PRESENT_AT, FB0, count=20_000_000)
    h = mu.hook_add(UC_HOOK_CODE, lambda *_: cost.__setitem__(0, cost[0] + 1))
    mu.ctl_flush_tb()
    mu.mem_write(SLIDERS + 0x30, struct.pack("<f", values[0] + 0.01))
    f.call(lp.VA + lp.PRESENT_AT, FB0, count=20_000_000)
    mu.hook_del(h)
    print(f"partial redraw equals a whole one over {len(steps)} steps; one small knob step: {cost[0]} instructions")
    mu.mem_write(SLIDERS + 0x30, struct.pack("<f", values[0]))
    f.call(lp.VA + lp.PRESENT_AT, FB0, count=20_000_000)
    pix = frame()
    bx, by = boxes[2]                                       # a slider goes, the stock having painted over part of its
    band, text = 0x39E7, bx + 5 + 800 * (by + 60)           # dial: all that is left of ours goes, the stock's stays
    for row in range(369, 391):
        mu.mem_write(FB0 + 2 * (row * 800 + bx), struct.pack("<H", band) * 72)
    mu.mem_write(FB0 + 2 * text, struct.pack("<H", 0x7FFF))
    mu.mem_write(SLIDERS + 0x5C * 2 + 0x3D, b"\x00")
    f.call(lp.VA + lp.PRESENT_AT, FB0, count=20_000_000)
    after = frame()
    for j in range(72):
        for i in range(72):
            at = (by + j) * 800 + bx + i
            want = 0x7FFF if at == text else band if 369 <= by + j < 391 else 0 if j < 65 else 0x1234
            assert after[at] == want, f"stale dial not wiped at {i},{j}: {after[at]:#x}"
    mu.mem_write(SLIDERS + 0x5C * 2 + 0x3D, b"\x01")
    for addr, value, band in ((SCREEN0, b"\x00", 0x39E7), (STATE60, b"\x01", 0x39E7), (SCREEN0, b"\x00", 0x7FFF),
                              (SCREEN0, b"\x00", orange ^ 1)):  # also the stock's white and the dial's category colour
        mu.mem_write(FB0, fill)                             # a menu paints over part of the panel only: no scrap of a
        mu.mem_write(lp.VA + 28, bytes(4))                  # dial stays above its buttons
        f.call(lp.VA + lp.PRESENT_AT, FB0, count=20_000_000)
        for row in range(372, 440):
            mu.mem_write(FB0 + 2 * (row * 800), struct.pack("<H", band) * 800)
        mu.mem_write(addr, value)
        f.call(lp.VA + lp.PRESENT_AT, FB0, count=20_000_000)
        after = frame()
        left = {after[(by + j) * 800 + bx + i] for bx, by in boxes for j in range(65) for i in range(72)}
        assert left <= {0, band, 0x1234}, f"scraps of a dial on another screen: {sorted(left)[:6]}"
        assert all(after[row * 800 + x] == band for row in range(372, 440) for x in range(800)), \
            f"erased what the stock drew in {band:#x}"
        mu.mem_write(addr, b"\x01" if addr == SCREEN0 else b"\x00")
    for addr, value in ((SCREEN0, b"\x00"), (STATE60, b"\x01")):
        mu.mem_write(addr, value)
        mu.mem_write(FB0, fill)
        f.call(lp.VA + lp.PRESENT_AT, FB0)
        assert bytes(mu.mem_read(FB0, 768000)) == fill, "drawn on another screen"
        mu.mem_write(addr, b"\x01" if addr == SCREEN0 else b"\x00")
    count = [0]
    g = Floor(segs, True)                       # a fresh machine: a hook added after code ran misses translated blocks
    for at, size in ((PANEL_LO, PANEL_HI - PANEL_LO), (SCREEN0, 1), (HOME_VIEW, 4), (STATE60, 1)):
        g.mu.mem_write(at, bytes(mu.mem_read(at, size)))
    for i in range(6):
        g.mu.mem_write(SLIDERS + 0x5C * i + 0x3D, b"\x01")
    g.mu.hook_add(UC_HOOK_CODE, lambda *_: count.__setitem__(0, count[0] + 1))
    g.call(lp.VA + lp.PRESENT_AT, FB0, count=20_000_000)
    assert count[0] > 6 * 72 * 65, count[0]
    print(f"dials: drawn only in their boxes, wiped when gone, none on other screens; "
          f"{count[0]} instructions for six (time on the Floor not measured)")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    import look_layout
    look_layout.apply_from(sys.argv[1])        # the build's own modules' places
    segs = list(segments(sys.argv[1]))
    panel_layout(segs)
    setters(segs)
    screens(segs)
    colours(segs)
    cards(segs)
    corners(segs)
    preset_cards(segs)
    preset_widgets(segs)
    settings_screen(segs)
    settings_widgets(segs)
    model_cards(segs)
    settings_knobs(segs)
    thumbnails(segs)
    titled_screens(segs)
    tuner_screen(segs)
    list_pictures(segs)
    model_grid(segs, os.environ.get("GRID_SHOT"))
    global_eq(segs, os.environ.get("GEQ_SHOT"))
    list_dials(segs)
    joystick(segs)
    headers_and_buttons(segs)
    keyboard(segs)
    dials(segs, sys.argv[2] if len(sys.argv) > 2 else None)
    print("OK")
