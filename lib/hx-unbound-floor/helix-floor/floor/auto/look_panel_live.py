"""Dev mode, RAM only: Look A's knob dials and closer signal chain rows (m4/look_panel.c), no install. A Floor restart
undoes it.

  look_panel_live.py on       load the code (spare local SRAM), then hook the five widget setters and the frame present
  look_panel_live.py off      put the stock instructions and the old pointers back
  look_panel_live.py focus    shorten Focus View, if `on` came before its background was loaded
  look_panel_live.py state    what is hooked, whether the code is as loaded, the drawing times

Each setter's first 8 bytes become `ldr.w pc, [pc]; .word hook`, written with interrupts masked (floor_poke.patch_atomic).
A task suspended exactly between those first instructions would resume into the new bytes and crash the Floor: a window
of three instructions, so switch it with the screen idle; a power cycle recovers. The Floor's processor (LPC43xx) has no
instruction cache over this memory. The installed picture module's Focus View leftover check moves from screen row 180 to
187, the gap between the closer rows. The stock sets most panel positions once, so `on` sets them again through the stock setters, from the stock
positions it saved beside this tool (`off` puts those back). After either, press Home twice to repaint. Needs the stock-name addresses of the build on the unit (HX_LIVE_JSON) and HX Edit
closed.
"""
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "hx"))
sys.path.insert(0, os.path.dirname(HERE))
import floor_peek  # noqa: E402
import floor_poke  # noqa: E402
import look_header_live as header_live  # noqa: E402
import look_panel as lp  # noqa: E402

LDR_PC = bytes.fromhex("5ff800f0")                      # ldr.w pc, [pc]
STOCK = {"text": "30b5044687b004ad", "image": "30b5044687b004ad", "rect": "30b5044687b004ad",
         "size": "30b5044687b004ad", "slider": "30b5044683b06d46",
         "fill": "82b02de9f04782b0", "picture": "70b5144686b00546", "window": "2de9f04700f59756"}
ORDER = ("window", "picture", "fill", "size", "rect", "image", "text", "slider")     # a line's size before its position can move
PRESENT_LITERAL = 0x28156870 + 4
# the home view's layer node (its address at NODE_AT): flags, paint, show / hide handler (+8), the view
NODE_AT, HANDLER_STOCK, HOME_VIEW = 0x2818DBD8, 0x280D735D, 0x2818C21C
HOME_SIZE = 0x16C0
# the preset list's layer node: its paint pointer (+4) and the view it must hold (+12)
PRESETS_SLOT, PRESETS_PAINT, PRESETS_VIEW = 0x28175374, 0x280D12B9, 0x2818AD84
# Global Settings' node likewise; both: (paint pointer, stock paint, view, the module's branch, its old-paint word)
SETTINGS_SLOT, SETTINGS_PAINT, SETTINGS_VIEW = 0x281753BC, 0x280C40B1, 0x2818884C
GS_SLOT, GS_STOCK = 0x281753C0, 0x280C4131              # Global Settings' show / hide handler pointer
PL_SLOT, PL_STOCK = 0x28175378, 0x280D1391              # the preset list's show / hide handler pointer
MODELS_SLOT, MODELS_PAINT, MODELS_VIEW = 0x2817535C, 0x280CB84D, 0x28188EB8
ML_SLOT, ML_STOCK = 0x28175360, 0x280CBA0D             # the model list's show / hide handler pointer
KEYS_SLOT, KEYS_STOCK = 0x28188EDC, 0x280CB231          # the model list view's key routine
PKEYS_SLOT, PKEYS_STOCK = 0x2818ADAC, 0x280D0F8D        # the preset list view's
PAINTS = ((MODELS_SLOT, MODELS_PAINT, MODELS_VIEW, lp.MODELS_AT, lp.OLD_MODELS_AT),
          (PRESETS_SLOT, PRESETS_PAINT, PRESETS_VIEW, lp.PRESETS_AT, lp.OLD_PRESETS_AT),
          (SETTINGS_SLOT, SETTINGS_PAINT, SETTINGS_VIEW, lp.SETTINGS_AT, lp.OLD_SETTINGS_AT),
          (GS_SLOT, GS_STOCK, None, lp.GS_AT, lp.OLD_GS_AT),
          (PL_SLOT, PL_STOCK, None, lp.PL_AT, lp.OLD_PL_AT),
          (ML_SLOT, ML_STOCK, None, lp.ML_AT, lp.OLD_ML_AT))
# the two lists' key routines: the module takes these over itself while a list shows (empty until one has); `off` puts
# the stock's back
POST_LITERAL = 0x2808B66C                               # the UI event post's trampoline (ldr.w pc, [pc]; .word)
HKEYS_SLOT, HKEYS_STOCK = 0x2818C248, 0x280D5215        # the home view's key routine
KEY_SLOTS = ((KEYS_SLOT, KEYS_STOCK, lp.KEYS_AT), (PKEYS_SLOT, PKEYS_STOCK, lp.PKEYS_AT),
             (HKEYS_SLOT, HKEYS_STOCK, lp.HKEYS_AT), (lp.EDIT_KEYS_SLOT, lp.EDIT_KEYS_STOCK, lp.EKEYS_AT))
PROBE_AT = 0x1008C484                                   # fe_pre's PROBE0 in the installed build (aee26983)
PROBE_OLD = PROBE_NEW = 180 * 1600 + 300           # 180 lies between these closer rows too
RELAY = 0x29F02300                                      # the repositioning stub, free SDRAM
# the panel's widgets: (first address, stride, count, setter, offset of x in the widget; y follows)
PANEL = ((0x281B899C, 0x24, 4, "image", 0xC), (0x281B8ACC, 0x30, 9, "text", 8), (0x281B8E28, 0x24, 6, "image", 0xC),
         (0x281B8FF0, 0x30, 6, "text", 8), (0x281B9200, 0x5C, 6, "slider", 0), (0x281B9630, 0x5C, 3, "slider", 0),
         (0x281B9518, 0x24, 1, "image", 0xC), (0x281B8914, 0x1C, 2, "rect", 4))   # the last two: the panel's top line
ARROW = 0x2818C21C + 0x1908                            # path 2's input arrow picture (x +0xc), stock y 186
# the home view's path line rectangle widgets: per path four, each followed by its surface (x +4, y +8, w +0xc, h +0x10)
LINES = tuple(0x2818C21C + 0xF94 + 0x110 * p + 0x44 * k for p in (0, 1) for k in range(4))
SURFACE = {"text": 0x2C, "image": 0x20, "rect": 0x18, "slider": 0x58}   # where a widget keeps its surface pointer
SAVED = os.path.join(HERE, "look_panel_positions.json")  # the stock positions, from `on` for `off`
# Focus View stops above the raised title: the meter module's black fill (its `movw r3, #288` at 0x1001F706, aee26983
# only; rows 52..339) and the picture module's background section (its header in RAM: "HXBG", +12 y0, +14 rows)
FILL_AT = 0x1001F704
FILL_OLD, FILL_NEW = bytes.fromhex("40f22013"), bytes.fromhex("40f2f803")   # movw r3, #288 / #248
BG_AT = 0x29900800
# and the picture module's cleanup on leaving Focus View (m4/fe_pre.s, aee26983): `mov.w r2, #288 * 1600` becomes
# `ldr.w r2, [pc, #-0x38]`, which reads the spare word before fe_pre, set to 248 rows
WIPE_AT, WIPE_WORD = 0x1008C460, 0x1008C42C
WIPE_OLD, WIPE_NEW = bytes.fromhex("4ff4e122"), bytes.fromhex("5ff83820")
WIPE_SIZE = struct.pack("<I", 248 * 1600)
# and its Focus View picture's centre row (m4/focus_emmc.s CENTRE_Y): `movs r2, #196` -> #177, the middle of rows 52..299
PICTURE_AT = 0x1008C0BC
PICTURE_OLD, PICTURE_NEW = bytes.fromhex("c422a2eb"), bytes.fromhex("b122a2eb")
ROWS_OLD, ROWS_NEW = 288, 248
BLOCKS = ((0x281B8900, 0xF00), (0x2818C21C, 0x1A00), (0x28188900, 0x600),   # panel, home view, Global Settings,
          (0x2818AD84, 0x1380))                                              # the preset list
# Global Settings' six categories (names, pictures), placed at start-up: the same shape as PANEL's rows
CATEGORY = ((0x28188B10, 0x30, 6, "text", 8), (0x28188948, 0x24, 6, "image", 0xC))
# the preset list's widgets the module places (first, stride, count, setter, offset of x), with their stock x
PRESET_LIST = ((0x2818B0AC, 0x30, 8, "text", 8, 50), (0x2818B6F0, 0x30, 8, "text", 8, 77),
               (0x2818BA20, 0x30, 8, "text", 8, 350), (0x2818BDB8, 0x30, 8, "text", 8, 414),
               (0x2818B3E4, 0x24, 2, "image", 0xC, 350), (0x2818C0E0, 0x1C, 1, "rect", 4, 333))
# the titles the module places on the other titled screens (m4/look_panel.c TITLES): stock x 4, y 4, height 50, style 4
TITLES = (0x2819737C, 0x28188778, 0x2818A3DC, 0x2818C21C + 0x1720, 0x2818C21C + 0x1750)
# the model list's widgets the module places, eight of each (first, stride, kind, stock x; stock y 25 + 39 i): names,
# categories, types, category pictures
MODEL_WIDGETS = ((0x28189FF4, 0x30, "text", 483), (0x281897CC, 0x30, "text", 50), (0x28189C14, 0x30, "text", 265),
                 (0x28189164, 0x24, "image", 25))
# Global Settings > Preferences, page 2: the model list's Grid switch in a slot the stock (and the DSP meter's two
# entries) leave empty: the spare setting lp.GRID_ID's long and short labels (27 bytes an id) and the slot (382: none)
LABEL_TABLES, LABEL = (0x28097C58, 0x28098ACC), 27
GRID_LABEL = b"Model List\nView".ljust(LABEL, b"\0")
KB_LABEL = b"Name Entry\nKeyboard".ljust(LABEL, b"\0")     # the keyboard's switch, the slot after
# the value-text routine starts with a jump (the DSP meter's hook, `ldr.w pc`): its target is the word at TEXT_LITERAL
TEXT_FN, TEXT_LITERAL = 0x280941C0, 0x280941C4
SLOT_AT, NO_SETTING = 0x280C3EA0, struct.pack("<H", 382)
ENTRIES = ((lp.GRID_ID, GRID_LABEL, SLOT_AT), (lp.KB_ID, KB_LABEL, SLOT_AT + 2))
KEPT = 24                                               # the module's words from here change while it runs (+24..+39)
SEEN = 96 + 64 * 4 + 72                                 # and its tables (drawn dials, known widgets) and two words


def hook(name):
    return LDR_PC + struct.pack("<I", (lp.VA + lp.HOOKS[name][1]) | 1)


def word(pk, addr):
    return struct.unpack("<I", pk.read(addr, 4))[0]


def stub(widget, x, y, setter):
    """push {r4, lr}; ldr r0, =widget; ldr r1, =x; ldr r2, =y; ldr r3, =setter; blx r3; pop {r4, pc}"""
    code = struct.pack("<8H", 0xB510, 0x4803, 0x4903, 0x4A04, 0x4B04, 0x4798, 0xBD10, 0xBF00)
    return code + struct.pack("<4I", widget, x & 0xFFFFFFFF, y & 0xFFFFFFFF, setter | 1)


def is_widget(pk, w, kind):
    """A stock setter writes through the widget's surface pointer: it must be none, or lie just behind the widget. Anything
    else is not such a widget, and setting it would write to a wild address (it froze the Floor, 2026-11-29)."""
    s = word(pk, w + SURFACE[kind])
    return s == 0 or w < s <= w + 0x400


def stock_positions(pk):
    """[widget, x, y, kind] of every panel widget now at y 340..440 (read with the hooks off: the stock's positions)."""
    out = []
    for first, stride, count, kind, at in PANEL:
        for i in range(count):
            w = first + stride * i
            x, y = struct.unpack("<2i", pk.read(w + at, 8))
            if 340 <= y <= 440 and is_widget(pk, w, kind):
                out.append([w, x, y, kind])
    for first, stride, count, kind, at in CATEGORY:
        for i in range(count):
            w = first + stride * i
            x, y = struct.unpack("<2i", pk.read(w + at, 8))
            if 90 <= y < 290 and 0 <= x < 800 and is_widget(pk, w, kind):
                out.append([w, x, y, kind])
    for first, stride, count, kind, at, stock_x in PRESET_LIST:
        for i in range(count):
            w = first + stride * i
            x, y = struct.unpack("<2i", pk.read(w + at, 8))
            if x == stock_x and 0 <= y < 340 and is_widget(pk, w, kind):
                out.append([w, x, y, kind])
                if kind == "rect":
                    wide, high = struct.unpack("<2i", pk.read(w + 0xC, 8))
                    out.append([w, wide, high, "size"])
    x, y = struct.unpack("<2i", pk.read(ARROW + 0xC, 8))
    if 150 <= y <= 240 and is_widget(pk, ARROW, "image"):
        out.append([ARROW, x, y, "image"])
    # every line of the home view (a rectangle widget with its surface just behind it), found by that shape: one not
    # set again keeps its old place, or goes on wiping it (and the panel's top line) at every repaint. An upright line's
    # height is set again too: it keeps it otherwise
    for r in range(HOME_VIEW, HOME_VIEW + HOME_SIZE, 4):
        if word(pk, r + 0x18) != r + 0x1C:
            continue
        x, y, wide, high = struct.unpack("<4i", pk.read(r + 4, 16))
        if 0 <= x < 800 and 60 <= y < 340 and 0 < wide <= 800 and 0 < high <= 200:
            out.append([r, x, y, "rect"])
            if wide <= 6 < high:
                out.append([r, wide, high, "size"])
    return out


class Cached:
    """The widget areas read once (each peek takes a second or two), anything else read through."""

    def __init__(self, pk):
        self.pk = pk
        self.blocks = [(at, pk.read(at, n)) for at, n in BLOCKS]

    def read(self, addr, n):
        for at, b in self.blocks:
            if at <= addr and addr + n <= at + len(b):
                return b[addr - at:addr - at + n]
        return self.pk.read(addr, n)


def settle(p, pk, seen, w, kind):
    """A widget's surface keeps the area it repaints (w, h, x, y), grown over every place the widget has been: after a
    move it would go on wiping the old place and everything between. Set it to the widget's area now (the next four words)."""
    s = word(seen, w + SURFACE[kind])
    if s:
        both = seen.read(s, 32)
        if both[:16] != both[16:] and all(0 <= v <= 800 for v in struct.unpack("<4i", both[16:])):
            pk.screen()
            p.write_bulk(s, both[16:])


def reposition(p, pk, moves):
    """The stock sets most panel positions once: set them again through the stock setters, with the stock positions. The
    hooks, when in place, move them."""
    if moves and not p.bulk:
        p.enable_bulk()
    for w, x, y, kind in moves:
        pk.screen()
        p.write_bulk(RELAY, stub(w, x, y, lp.HOOKS[kind][0]))
        p.call(RELAY)
    if moves:
        seen = Cached(pk)
        for w, kind in sorted({(m[0], "rect" if m[3] == "size" else m[3]) for m in moves}):
            settle(p, pk, seen, w, kind)


def wipe_check(p, pk, read_local):
    picture = read_local(p, pk, PICTURE_AT, 4)
    assert picture in (PICTURE_OLD, PICTURE_NEW), f"not the picture module expected: {picture.hex()}"
    ins, spare = read_local(p, pk, WIPE_AT, 4), read_local(p, pk, WIPE_WORD, 4)
    assert ins in (WIPE_OLD, WIPE_NEW) and spare in (bytes(4), WIPE_SIZE), \
        f"not the exit cleanup expected: {ins.hex()}, spare {spare.hex()}"


def wipe_height(p, pk, read_local, on):
    wipe_check(p, pk, read_local)
    pk.screen()
    p.patch_atomic(PICTURE_AT, PICTURE_NEW if on else PICTURE_OLD)
    writes = [(WIPE_WORD, WIPE_SIZE), (WIPE_AT, WIPE_NEW)] if on else [(WIPE_AT, WIPE_OLD), (WIPE_WORD, bytes(4))]
    for at, data in writes:                             # on: the number before the instruction that reads it
        pk.screen()
        p.patch_atomic(at, data)


def text_check(p, pk):
    """-> the value text's present target; the switch needs a build whose routine already starts with a jump."""
    assert pk.read(TEXT_FN, 4) == LDR_PC, "the value text has no hook to go through: a build with the DSP meter is needed"
    return word(pk, TEXT_LITERAL)


def setting_check(p, pk):
    for sid, text, at in ENTRIES:
        slot = pk.read(at, 2)
        assert slot in (NO_SETTING, struct.pack("<H", sid)), f"Preferences page 2's slot is taken: {slot.hex()}"
        for table in LABEL_TABLES:
            label = pk.read(table + LABEL * sid, LABEL)
            assert label in (bytes(LABEL), text), f"setting {sid} has a label already: {label!r}"


def setting_entry(p, pk, on):
    """The Grid and keyboard switches on Preferences, or gone again (their values stay in the unit's settings, read by
    nothing else)."""
    setting_check(p, pk)
    if not p.bulk:
        p.enable_bulk()
    writes = [(table + LABEL * sid, text if on else bytes(LABEL)) for sid, text, _ in ENTRIES for table in LABEL_TABLES]
    writes += [(at, struct.pack("<H", sid) if on else NO_SETTING) for sid, _, at in ENTRIES]
    for at, data in writes if on else writes[::-1]:     # the slots last on, first off: never shown without a name
        pk.screen()
        p.write_bulk(at, data)


def restore_titles(p, pk):
    """Each title the module made small (height 30, style 1) as the stock has it again."""
    moves = []
    for w in TITLES:
        if pk.read(w + 0x14, 8) == struct.pack("<2I", 30, 1) and is_widget(pk, w, "text"):
            if not p.bulk:
                p.enable_bulk()
            pk.screen()
            p.write_bulk(w + 0x14, struct.pack("<2I", 50, 4))
            moves.append([w, 4, 4, "text"])
    reposition(p, pk, moves)


def restore_models(p, pk):
    """The model list's widgets the module moved (either layout), back where the stock has them."""
    moves = []
    for first, stride, kind, x in MODEL_WIDGETS:
        at = 8 if kind == "text" else 0xC
        for i in range(8):
            w = first + stride * i
            if pk.read(w + at, 8) != struct.pack("<2i", x, 25 + 39 * i) and is_widget(pk, w, kind):
                moves.append([w, x, 25 + 39 * i, kind])
    reposition(p, pk, moves)


def focus_height(p, pk, read_local, on):
    """Focus View's scene to row 325 (on) or 339 again. -> a note when the background's header is not loaded yet (the
    picture module reads it the first time Focus View shows)."""
    old, new = (FILL_OLD, FILL_NEW) if on else (FILL_NEW, FILL_OLD)
    wipe_height(p, pk, read_local, on)
    words = read_local(p, pk, FILL_AT, 8)
    if words[2:6] == old:
        pk.screen()
        p.patch_atomic(FILL_AT, words[:2] + new + words[6:])
    else:
        assert words[2:6] == new, f"not the meter module expected: {words.hex()}"
    magic, y0, rows = struct.unpack("<4s8xHH", pk.read(BG_AT, 16))
    if magic != b"HXBG":
        return "Focus background not loaded yet: show Focus View once, then run `focus`"
    assert y0 == 52 and rows in (ROWS_OLD, ROWS_NEW), f"unexpected background rows {y0}, {rows}"
    pk.screen()
    p.write_bulk(BG_AT + 14, struct.pack("<H", ROWS_NEW if on else ROWS_OLD)) if p.bulk else         p.write(BG_AT + 14, struct.pack("<H", ROWS_NEW if on else ROWS_OLD))
    return None


def handler_slot(pk):
    """-> where the home view's handler pointer is, after checking the node is the home view's."""
    node = word(pk, NODE_AT)
    assert 0x28000000 <= node < 0x2A000000 and node % 4 == 0 and word(pk, node + 12) == HOME_VIEW, \
        f"not the home view's node: {node:#x}"
    return node + 8


def read_code(p, pk, read_local, addr, n):
    """read_local in pieces: it takes at most 0x2000 bytes at once, less than the module."""
    return b"".join(read_local(p, pk, addr + at, min(0x1000, n - at)) for at in range(0, n, 0x1000))


def switch(p, pk, mode, code, read_local, saved=None):
    """The whole of on / off over an open session: every check first, then the writes."""
    ours = (lp.VA + lp.PRESENT_AT) | 1
    heads = {n: pk.read(at, 8) for n, (at, _) in lp.HOOKS.items()}
    present = word(pk, PRESENT_LITERAL)
    probe = struct.unpack("<I", read_local(p, pk, PROBE_AT, 4))[0]
    assert pk.read(PRESENT_LITERAL - 4, 4) == LDR_PC, "the present's entry is not the expected trampoline"
    slot = handler_slot(pk)
    handler, mine = word(pk, slot), (lp.VA + lp.HANDLER_AT) | 1
    paint_slot, painting = slot - 4, (lp.VA + lp.HOME_AT) | 1       # the node's paint, beside its handler
    paint = word(pk, paint_slot)
    post, posting = word(pk, POST_LITERAL), (lp.VA + lp.POST_AT) | 1
    assert pk.read(POST_LITERAL - 4, 4) == LDR_PC, "the event post's entry is not the expected trampoline"
    paints = [word(pk, at) for at, *_ in PAINTS]
    for at, _, view, *_ in PAINTS:
        assert view is None or word(pk, at + 8) == view, f"not the expected view's node at {at:#x}"
    if mode == "on":
        if present == ours or handler == mine or any(heads[n] == hook(n) for n in heads):
            sys.exit("already on (or half on: use off)")
        for n, h in heads.items():
            assert h.hex() == STOCK[n], f"the {n} setter's first bytes are not the stock ones: {h.hex()}"
        assert 0x10000000 <= present < 0x10100000 and present & 1, f"unexpected present target {present:#x}"
        assert probe == PROBE_OLD, f"not the picture module expected: probe {probe:#x}"
        wipe_check(p, pk, read_local)
        setting_check(p, pk)
        text = text_check(p, pk)
        assert 0x10000000 <= text < 0x10100000 and text & 1 and text != (lp.VA + lp.TEXT_AT) | 1, \
            f"unexpected value text target {text:#x}"
        assert handler == HANDLER_STOCK, f"unexpected home view handler {handler:#x}"
        if word(pk, HOME_VIEW) != 1:
            sys.exit("show the main screen first (press Home)")
        assert 0x10000000 <= paint < 0x10100000 and paint & 1 and paint != painting, \
            f"unexpected home view paint {paint:#x}"
        code = bytearray(code)
        assert 0x10000000 <= post < 0x10100000 and post & 1 and post != posting, f"unexpected event target {post:#x}"
        struct.pack_into("<I", code, lp.OLD_POST_AT, post)
        struct.pack_into("<I", code, lp.OLD_HOME_AT, paint)
        struct.pack_into("<I", code, lp.SETTINGS_BYTES_AT, floor_poke.live()["dm_cfg"])
        struct.pack_into("<I", code, 24, present)
        struct.pack_into("<I", code, lp.OLD_TEXT_AT, text)
        struct.pack_into("<I", code, lp.OLD_HANDLER_AT, handler)
        for now, (at, stock, _, _, old_at) in zip(paints, PAINTS):
            assert now == stock, f"unexpected paint at {at:#x}: {now:#x}"
            struct.pack_into("<I", code, old_at, now)
        if not p.bulk:
            p.enable_bulk()
        far = open(lp.FAR_BIN, "rb").read()                 # the SDRAM part first: nothing branches to it yet
        pk.screen()
        p.write_bulk(lp.FAR_VA, far)
        assert pk.read(lp.FAR_VA, len(far)) == far, "the SDRAM code did not read back: not switched on"
        pk.screen()
        p.write_bulk(lp.VA, bytes(code))
        assert read_code(p, pk, read_local, lp.VA, len(code)) == bytes(code), "the code did not read back: not switched on"
        moves = stock_positions(Cached(pk))
        with open(saved or SAVED, "w") as f:
            json.dump(moves, f)
        pk.screen()
        p.patch_atomic(PROBE_AT, struct.pack("<I", PROBE_NEW))
        for n in ORDER:
            p.patch_atomic(lp.HOOKS[n][0], hook(n))
        p.patch_atomic(PRESENT_LITERAL, struct.pack("<I", ours))
        p.patch_atomic(slot, struct.pack("<I", mine))
        p.patch_atomic(paint_slot, struct.pack("<I", painting))
        p.patch_atomic(POST_LITERAL, struct.pack("<I", posting))
        for at, _, _, mine_at, _ in PAINTS:
            p.patch_atomic(at, struct.pack("<I", (lp.VA + mine_at) | 1))
        reposition(p, pk, moves)
        p.patch_atomic(TEXT_LITERAL, struct.pack("<I", (lp.VA + lp.TEXT_AT) | 1))      # before the switch shows
        setting_entry(p, pk, True)
        note = focus_height(p, pk, read_local, True)
        if note:
            print(note)
        return
    for n, h in heads.items():
        assert h in (hook(n), bytes.fromhex(STOCK[n])), f"the {n} setter holds something else: {h.hex()}"
    old = None
    if present == ours:
        old = struct.unpack("<I", read_local(p, pk, lp.VA + 24, 4))[0]
        assert 0x10000000 <= old < 0x10100000 and old & 1, f"the saved present is not sane: {old:#x}"
    elif handler != mine and all(heads[n].hex() == STOCK[n] for n in heads):
        sys.exit("not on")
    assert handler in (mine, HANDLER_STOCK), f"the home view handler holds something else: {handler:#x}"
    assert probe in (PROBE_OLD, PROBE_NEW), f"unexpected probe {probe:#x}"
    wipe_check(p, pk, read_local)
    old_paint = None
    if paint == painting:
        old_paint = struct.unpack("<I", read_local(p, pk, lp.VA + lp.OLD_HOME_AT, 4))[0]
        assert 0x10000000 <= old_paint < 0x10100000 and old_paint & 1, f"the saved paint is not sane: {old_paint:#x}"
    old_post = None
    if post == posting:
        old_post = struct.unpack("<I", read_local(p, pk, lp.VA + lp.OLD_POST_AT, 4))[0]
        assert 0x10000000 <= old_post < 0x10100000 and old_post & 1, f"the saved event target is not sane: {old_post:#x}"
    pk.screen()
    if old_post is not None:                            # first: events stop coming through the module
        p.patch_atomic(POST_LITERAL, struct.pack("<I", old_post))
        pk.screen()
    if old_paint is not None:
        p.patch_atomic(paint_slot, struct.pack("<I", old_paint))
        pk.screen()
    if handler == mine:                                 # first: nothing sets the panel again while it comes down
        p.patch_atomic(slot, struct.pack("<I", HANDLER_STOCK))
    for now, (at, stock, _, mine_at, _) in zip(paints, PAINTS):
        if now == (lp.VA + mine_at) | 1:
            pk.screen()
            p.patch_atomic(at, struct.pack("<I", stock))
    if old is not None:
        p.patch_atomic(PRESENT_LITERAL, struct.pack("<I", old))
    for n in reversed(ORDER):
        if heads[n] == hook(n):
            p.patch_atomic(lp.HOOKS[n][0], bytes.fromhex(STOCK[n]))
    p.patch_atomic(PROBE_AT, struct.pack("<I", PROBE_OLD))
    for at, stock, mine_at in KEY_SLOTS:                # after the present: nothing takes them again
        if word(pk, at) == (lp.VA + mine_at) | 1:
            pk.screen()
            p.patch_atomic(at, struct.pack("<I", stock))
    focus_height(p, pk, read_local, False)
    setting_entry(p, pk, False)                         # gone before its words are
    if text_check(p, pk) == (lp.VA + lp.TEXT_AT) | 1:
        old_text = struct.unpack("<I", read_local(p, pk, lp.VA + lp.OLD_TEXT_AT, 4))[0]
        assert 0x10000000 <= old_text < 0x10100000 and old_text & 1, f"the saved value text is not sane: {old_text:#x}"
        pk.screen()
        p.patch_atomic(TEXT_LITERAL, struct.pack("<I", old_text))
    restore_titles(p, pk)
    restore_models(p, pk)
    if os.path.exists(saved or SAVED):
        with open(saved or SAVED) as f:
            reposition(p, pk, json.load(f))
        os.remove(saved or SAVED)
    else:
        print("no saved positions: the panel stays raised where the stock does not set it again; a restart restores it")


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode not in ("on", "off", "state", "focus"):
        sys.exit(__doc__)
    floor_poke.live()                                   # fail early without the build's addresses
    code = lp.build()                                   # slow: before the USB session opens
    assert len(code) <= lp.CODE_LIMIT and lp.VA + len(code) <= 0x10091000, "too big, or into the 4 KB reserve"
    with floor_poke.Poke() as p:
        pk = floor_peek.Peek(p.ctl)
        try:
            if mode == "focus":
                assert word(pk, PRESENT_LITERAL) == (lp.VA + lp.PRESENT_AT) | 1, "switch it on first"
                print(focus_height(p, pk, header_live.read_local, True) or "Focus View stops above the title")
                return
            if mode == "state":
                for n, (at, _) in lp.HOOKS.items():
                    h = pk.read(at, 8)
                    print(n, "hooked" if h == hook(n) else "stock" if h.hex() == STOCK[n] else h.hex())
                print("present", hex(word(pk, PRESENT_LITERAL)))
                have = read_code(p, pk, header_live.read_local, lp.VA, len(code))
                last, longest = struct.unpack_from("<2I", have, 32)
                print(f"drawing took {last / 100:.2f} ms last, {longest / 100:.2f} ms at most")
                differ = sum(a != b for a, b in zip(have[KEPT + 16:], code[KEPT + 16:]))
                print(f"bytes unlike the build: {differ} (up to {SEEN} are the drawn-dial table)")
                far = open(lp.FAR_BIN, "rb").read()
                print("SDRAM part as built:", pk.read(lp.FAR_VA, len(far)) == far)
                return
            switch(p, pk, mode, code, header_live.read_local)
        finally:
            pk.screen()
    print("dials and rows", mode, "- press Home twice to repaint")


if __name__ == "__main__":
    main()
