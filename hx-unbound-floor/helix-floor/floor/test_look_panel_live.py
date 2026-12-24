"""Emulator test of auto/look_panel_live.py: its on and off over a stand-in Floor holding a built image, with the real
atomic-patch stub run as code. Run directly:

  python test_look_panel_live.py BUILT.hxf
"""
import os
import struct
import sys
import tempfile

import capstone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "auto"))
sys.path.insert(0, os.path.join(HERE, "auto", "hx"))
import floor_poke  # noqa: E402
import look_header as lh  # noqa: E402
import look_panel as lp  # noqa: E402
import look_panel_live as live  # noqa: E402
import test_look_panel as t  # noqa: E402


class Stand(floor_poke.Poke):
    """floor_poke's Poke with the emulator's memory behind it: patch_atomic is the real one."""

    def __init__(self, floor):
        self.f, self.bulk, self.patched = floor, False, []

    def enable_bulk(self):
        self.bulk = True

    def write(self, addr, data):
        self.f.mu.mem_write(addr, bytes(data))

    def write_bulk(self, addr, data):
        self.check(addr, len(data))
        self.f.mu.mem_write(addr, bytes(data))

    def call(self, addr, arg=0):
        self.f.mu.ctl_flush_tb()
        self.f.call(addr, arg)

    def patch_atomic(self, addr, data, **kw):
        super().patch_atomic(addr, data, **kw)
        assert bytes(self.f.mu.mem_read(addr, len(data))) == data, f"the stub did not write {addr:#x}"
        self.patched.append((addr, bytes(data)))
        self.f.mu.ctl_flush_tb()


class Look:
    def __init__(self, f):
        self.f = f

    def read(self, addr, n):
        return bytes(self.f.mu.mem_read(addr, n))

    def screen(self):
        pass


def main(path):
    import look_layout
    look_layout.apply_from(path)               # the build's own modules' places
    segs = list(t.segments(path))
    f = t.Floor(segs, False)
    f.mu.mem_write(lp.VA, bytes(len(t.CODE)))
    p, pk = Stand(f), Look(f)

    def read_local(_, __, addr, n):
        assert 0 < n <= 0x2000 and n % 4 == 0, f"the real read_local refuses {n} bytes"
        return pk.read(addr, n)

    node = 0x28175310                                   # the home view's layer node, shown
    f.mu.mem_write(live.NODE_AT, struct.pack("<I", node))
    f.mu.mem_write(node, struct.pack("<4I", 1, (lh.VA | 1), live.HANDLER_STOCK, live.HOME_VIEW))
    f.mu.mem_write(live.HOME_VIEW, struct.pack("<I", 1))
    f.mu.mem_write(live.PRESETS_SLOT - 4, struct.pack("<4I", 0, live.PRESETS_PAINT, 0x280D1391, live.PRESETS_VIEW))
    f.mu.mem_write(live.SETTINGS_SLOT - 4, struct.pack("<4I", 0, live.SETTINGS_PAINT, 0x280C4131, live.SETTINGS_VIEW))
    f.mu.mem_write(live.GS_SLOT, struct.pack("<I", live.GS_STOCK))
    f.mu.mem_write(live.MODELS_SLOT - 4, struct.pack("<4I", 0, live.MODELS_PAINT, 0x280CBA0D, live.MODELS_VIEW))
    watched = [(live.POST_LITERAL, 4), (node + 4, 4), (node + 8, 4), (live.PRESETS_SLOT, 4), (live.SETTINGS_SLOT, 4), (live.MODELS_SLOT, 4), (live.GS_SLOT, 4), (live.PL_SLOT, 4), (live.ML_SLOT, 4), (live.KEYS_SLOT, 4), (live.PKEYS_SLOT, 4)] + [(at, 8) for at, _ in lp.HOOKS.values()] + [(live.PRESENT_LITERAL, 4), (live.PROBE_AT, 4),
                                                          (live.WIPE_AT, 4), (live.WIPE_WORD, 4), (live.PICTURE_AT, 4)]
    entry = [(live.SLOT_AT, 2)] + [(table + live.LABEL * lp.GRID_ID, live.LABEL) for table in live.LABEL_TABLES]
    watched += entry + [(live.TEXT_LITERAL, 4)]         # the Grid switch on Preferences, and its words
    before = [pk.read(*w) for w in watched]
    assert [pk.read(*w) for w in entry] == [live.NO_SETTING, bytes(27), bytes(27)], "the image's slot or labels are taken"
    code = lp.build()
    saved = os.path.join(tempfile.mkdtemp(), "positions.json")
    f.call(t.LAYOUT)                                    # the stock panel as it stands before `on`
    panel = (t.PANEL_LO, t.PANEL_HI - t.PANEL_LO)
    stock_panel = pk.read(*panel)
    line, arrow = live.LINES[0], live.ARROW
    f.call(lp.HOOKS["rect"][0], line, 61, 126)          # (no hooks yet: the stock setters)
    f.call(lp.HOOKS["size"][0], line, 2, 36)
    f.mu.mem_write(arrow + 0xC, struct.pack("<2i", 25, 186))
    f.mu.mem_write(line + 0x18, struct.pack("<I", line + 0x1C))
    wild = live.LINES[1]                                # looks like a line, but its surface pointer is not one
    f.mu.mem_write(wild, struct.pack("<7I", 0, 61, 126, 2, 36, 0, 0x00123456))
    label = live.CATEGORY[0][0] + 0x30 * 3              # a Global Settings category's name, placed at start-up
    f.mu.mem_write(label + 8, struct.pack("<2i", 199, 283))
    row, upright = 0x2818BDB8 + 0x30, 0x2818C0E0         # a preset list name and its upright line, placed at start-up
    f.mu.mem_write(row + 8, struct.pack("<2i", 414, 64))
    f.mu.mem_write(upright + 4, struct.pack("<4i", 333, 0, 1, 350))
    f.mu.mem_write(live.BG_AT, struct.pack("<4s8xHH", b"HXBG", 52, 288))
    fill_stock = pk.read(live.FILL_AT, 8)
    f.mu.mem_write(lp.FAR_VA, bytes(len(t.FAR)))
    live.switch(p, pk, "on", code, read_local, saved)
    assert pk.read(lp.FAR_VA, len(t.FAR)) == open(lp.FAR_BIN, "rb").read(), "the SDRAM part is not there"
    assert pk.read(live.FILL_AT + 2, 4) == live.FILL_NEW and pk.read(live.BG_AT + 14, 2) == struct.pack("<H", 248)
    assert f.word(t.VALUES + 0xC) == 411 and f.word(t.SLIDERS + 4) == 369, "on did not move the standing panel"
    assert f.word(t.NAMES + 0xC) == 457
    assert (f.word(line + 8), f.word(line + 0x10)) == (119, 30), (f.word(line + 8), f.word(line + 0x10))
    assert f.word(arrow + 0x10) == 163
    assert f.word(wild + 8) == 126, "a record with a wild surface pointer was set"
    moved_one = f.word(t.SLIDERS + 0x58)
    if moved_one:
        assert pk.read(moved_one, 16) == pk.read(moved_one + 16, 16), "the slider's surface still covers its old place"
    assert f.word(label + 0xC) == 283, "the loader moved a category (the module does, as it shows)"
    for n, (at, _) in lp.HOOKS.items():
        assert pk.read(at, 8) == live.hook(n), n
    assert f.word(live.PRESENT_LITERAL) == (lp.VA + lp.PRESENT_AT) | 1
    assert f.word(lp.VA + 24) == struct.unpack("<I", before[watched.index((live.PRESENT_LITERAL, 4))])[0], "the old present was not kept"
    assert f.word(live.PROBE_AT) == live.PROBE_NEW
    order = [a for a, _ in p.patched]
    assert f.word(node + 4) == (lp.VA + lp.HOME_AT) | 1 and f.word(lp.VA + lp.OLD_HOME_AT) == (lh.VA | 1)
    assert f.word(lp.VA + lp.SETTINGS_BYTES_AT) == floor_poke.live()["dm_cfg"]
    assert f.word(live.POST_LITERAL) == (lp.VA + lp.POST_AT) | 1
    assert f.word(lp.VA + lp.OLD_POST_AT) == struct.unpack("<I", before[0])[0], "the old event target was not kept"
    assert order[-15:] == [live.PRESENT_LITERAL, node + 8, node + 4, live.POST_LITERAL, live.MODELS_SLOT, live.PRESETS_SLOT, live.SETTINGS_SLOT, live.GS_SLOT, live.PL_SLOT, live.ML_SLOT, live.TEXT_LITERAL, live.PICTURE_AT, live.WIPE_WORD, live.WIPE_AT, live.FILL_AT], \
        "the present and the handler go after the setters"
    assert f.word(node + 8) == (lp.VA + lp.HANDLER_AT) | 1 and f.word(lp.VA + lp.OLD_HANDLER_AT) == live.HANDLER_STOCK
    assert f.word(lp.VA + lp.LIFTED_AT) == 1
    assert f.word(live.PRESETS_SLOT) == (lp.VA + lp.PRESETS_AT) | 1
    assert f.word(lp.VA + lp.OLD_PRESETS_AT) == live.PRESETS_PAINT
    assert f.word(live.SETTINGS_SLOT) == (lp.VA + lp.SETTINGS_AT) | 1
    assert f.word(lp.VA + lp.OLD_SETTINGS_AT) == live.SETTINGS_PAINT
    assert f.word(live.MODELS_SLOT) == (lp.VA + lp.MODELS_AT) | 1
    assert f.word(live.GS_SLOT) == (lp.VA + lp.GS_AT) | 1 and f.word(lp.VA + lp.OLD_GS_AT) == live.GS_STOCK
    assert f.word(lp.VA + lp.OLD_MODELS_AT) == live.MODELS_PAINT
    assert f.word(live.PL_SLOT) == (lp.VA + lp.PL_AT) | 1 and f.word(lp.VA + lp.OLD_PL_AT) == live.PL_STOCK
    assert f.word(live.KEYS_SLOT) == 0 and f.word(live.PKEYS_SLOT) == 0, "the loader set the lists' keys"
    for at, _, mine_at in live.KEY_SLOTS:               # as the module takes them while the lists show
        f.mu.mem_write(at, struct.pack("<I", (lp.VA + mine_at) | 1))
    assert f.word(live.ML_SLOT) == (lp.VA + lp.ML_AT) | 1 and f.word(lp.VA + lp.OLD_ML_AT) == live.ML_STOCK
    assert pk.read(live.WIPE_AT, 4) == live.WIPE_NEW and f.word(live.WIPE_WORD) == 248 * 1600
    assert [pk.read(*w) for w in entry] == [struct.pack("<H", 118)] + [live.GRID_LABEL] * 2
    assert live.GRID_LABEL.startswith(b"Model List") and len(live.GRID_LABEL) == 27
    # what the settings page asks for the switch, through the hooks as written: words (never the stock's endless call),
    # the meter's own entries and a stock one as before
    value, out = 0x28700200, 0x28700300
    for sid, number, want in ((118, 1, b"Grid"), (118, 0, b"List"), (119, 1, b"QWERTY"), (119, 0, b"Wheel"), (74, 1, b"Off"),
                              (136, 0, b"Off")):
        f.mu.mem_write(value, struct.pack("<II", 2, number))
        f.mu.mem_write(out, bytes(32))
        f.mu.ctl_flush_tb()
        assert f.call(live.TEXT_FN, sid, value, out, 32, count=400_000) == 0, sid
        got = bytes(f.mu.mem_read(out, 32)).split(bytes(1))[0]
        assert got == want, (sid, number, got)
    f.mu.mem_write(out, bytes([7]) * 8)
    f.mu.ctl_flush_tb()
    f.call(live.TEXT_FN, 118, value, out, 3)
    assert bytes(f.mu.mem_read(out, 4)) == b"Li" + bytes([0, 7]), "the words ran past their room"
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB | capstone.CS_MODE_MCLASS)
    ins = next(md.disasm(pk.read(live.WIPE_AT, 4), live.WIPE_AT))
    assert (ins.mnemonic, ins.op_str) == ("ldr.w", "r2, [pc, #-0x38]"), ins
    assert ((live.WIPE_AT + 4) & ~3) - 0x38 == live.WIPE_WORD
    f.call(t.LAYOUT)                                    # the stock layout through the hooks the loader wrote
    assert f.word(t.VALUES + 0xC) == 411 and f.word(t.SLIDERS + 4) == 369
    try:
        live.switch(p, pk, "on", code, read_local, saved)
        raise AssertionError("a second on was not refused")
    except SystemExit:
        pass
    f.call(lp.HOOKS["text"][0], row, 250, 153)             # as the module places them when the list shows
    f.call(lp.HOOKS["rect"][0], upright, 232, 40)
    f.call(lp.HOOKS["size"][0], upright, 1, 310)
    live.switch(p, pk, "off", code, read_local, saved)
    for at, stock, _ in live.KEY_SLOTS:
        assert f.word(at) == stock, "off left a list's keys with the module"
        f.mu.mem_write(at, bytes(4))
    assert [pk.read(*w) for w in watched] == before, "off did not put everything back"
    assert struct.unpack("<2i", pk.read(row + 8, 8)) == (414, 64), "the preset name not back"
    assert struct.unpack("<4i", pk.read(upright + 4, 16)) == (333, 0, 1, 350), "the upright line not back"
    assert f.word(t.VALUES + 0xC) == 398 and f.word(t.SLIDERS + 4) == 425, "off did not put the panel back"
    assert pk.read(*panel) == stock_panel, "the panel is not as before on"
    assert pk.read(live.FILL_AT, 8) == fill_stock and pk.read(live.BG_AT + 14, 2) == struct.pack("<H", 288), "Focus not back"
    assert (f.word(line + 8), f.word(line + 0x10), f.word(arrow + 0x10)) == (126, 36, 186), "line or arrow not back"
    assert f.word(label + 0xC) == 283, "the category not back"
    assert not os.path.exists(saved)
    try:
        live.switch(p, pk, "off", code, read_local, saved)
        raise AssertionError("a second off was not refused")
    except SystemExit:
        pass
    live.switch(p, pk, "on", code, read_local, saved)          # half on (one setter put back by hand): off still cleans up
    p.patch_atomic(lp.HOOKS["text"][0], bytes.fromhex(live.STOCK["text"]))
    live.switch(p, pk, "off", code, read_local, saved)
    assert [pk.read(*w) for w in watched] == before
    f.mu.mem_write(lp.HOOKS["rect"][0], bytes(8))       # an unknown build: refused, nothing written
    count = len(p.patched)
    try:
        live.switch(p, pk, "on", code, read_local, saved)
        raise AssertionError("foreign bytes were not refused")
    except AssertionError as e:
        assert "not the stock ones" in str(e), e
    assert len(p.patched) == count
    f.mu.mem_write(lp.HOOKS["rect"][0], bytes.fromhex(live.STOCK["rect"]))
    f.mu.mem_write(live.SLOT_AT, struct.pack("<H", 77))     # another feature holds the slot: refused, nothing written
    try:
        live.switch(p, pk, "on", code, read_local, saved)
        raise AssertionError("a taken settings slot was not refused")
    except AssertionError as e:
        assert "slot is taken" in str(e), e
    assert len(p.patched) == count and pk.read(live.SLOT_AT, 2) == struct.pack("<H", 77)
    print("loader: on, off, half-on clean-up and refusals as intended; patches written by the real stub\nOK")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1])
