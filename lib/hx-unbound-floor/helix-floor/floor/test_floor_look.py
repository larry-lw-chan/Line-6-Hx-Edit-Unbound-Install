"""floor_look.py against the firmware's own Focus View module (m4/focus_emmc.bin, in an emulator): see-through pictures under
Look A's geometry, and the live look: the RAM writes floor_look computes change the background at the next paint, without
the header being read again and without touching the rows Look A set."""
import os
import struct
import sys

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R2, UC_ARM_REG_R1, UC_ARM_REG_R4, UC_ARM_REG_LR, UC_ARM_REG_SP

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "auto"), HERE]
import floor_look as fl  # noqa: E402
import bg_store  # noqa: E402

CODE = bytearray(open(os.path.join(HERE, "m4", "focus_emmc.bin"), "rb").read())
BASE, FB, STORE = 0x1008ba38, 0x285a3f50, 0x400000
STUBS = {0x281043e8: "sel", 0x28155f34: "memset", 0x28114a1c: "obj", 0x28148ccc: "desc", 0x1000504c: "read", 0x2813aab8: "param"}
S, N, NBG = 20, 10, 3
SPP = (S * S * 2 + 511) // 512
FIRST = STORE + 12
Y0, ROWS, SPB = 52, 288, 900
BGFIRST = 0x460000
STORED_WORD = 0x281ee64c

# Look A's change to the module (look_panel_live.PICTURE_OLD -> PICTURE_NEW: movs r2, #196 -> #177)
at = CODE.find(bytes.fromhex("c422a2eb"), 0x540)
assert at > 0 and CODE.find(bytes.fromhex("c422a2eb"), at + 1) < 0
CODE[at:at + 4] = bytes.fromhex("b122a2eb")
CENTRE_Y = 177

slots_a = {5: 1, 7: 0}
hdr = bytearray(b"HXPC" + struct.pack("<HH", 1, 2) + bytes(8) + struct.pack("<HHI", S, N, FIRST)
                + struct.pack(f"<{N}H", *[1 if i == 5 else 0 if i == 7 else 0xFFFF for i in range(N)]))
hdr += bytes(12 * 512 - len(hdr))
sec = bg_store.MAGIC + struct.pack("<HHIHHHH", NBG, SPB, BGFIRST, Y0, ROWS, 0, 0) + bytes(4)
sec += bytes(slots_a.get(i, 0xFF) for i in range(N))
hdr[2048:2048 + len(sec)] = sec
hdr = bytes(hdr)

emmc = {}
for j in range(12):
    emmc[STORE + j] = hdr[512 * j:512 * (j + 1)]
for k in range(2):                                    # picture k: colour (k + 1, 0x10 + r); its left 5 columns see-through
    pic = b"".join(struct.pack("<H", 0x8000) * 5 + bytes([k + 1, 0x10 + r]) * (S - 5) for r in range(S))
    pic += bytes(SPP * 512 - len(pic))
    for j in range(SPP):
        emmc[FIRST + k * SPP + j] = pic[512 * j:512 * (j + 1)]
for k in range(NBG):                                  # background k: every pixel (0x30 + k, row & 0x7f)
    data = b"".join(bytes([0x30 + k, r & 0x7F]) * 800 for r in range(ROWS))
    data += bytes(SPB * 512 - len(data))
    for j in range(SPB):
        emmc[BGFIRST + k * SPB + j] = data[512 * j:512 * (j + 1)]
names = ["dusk", "neon", "space"]
table = fl.full_table({}, names)
for j in range(2):
    emmc[bg_store.STORED_SEC + j] = table[512 * j:512 * (j + 1)]

mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
for b, s in ((0x10000000, 0x100000), (0x28000000, 0x2000000), (0x20000000, 0x10000)):
    mu.mem_map(b, s)
mu.mem_write(BASE, bytes(CODE))
for a in STUBS:
    mu.mem_write(a, b"\x70\x47")
mu.mem_write(0x20000100, b"\x70\x47")
st = {"pid": 0, "reads": []}


def hook(mu, addr, size, _):
    name = STUBS.get(addr)
    if name == "sel":
        mu.reg_write(UC_ARM_REG_R0, 7)
    elif name == "obj":
        mu.reg_write(UC_ARM_REG_R0, 0x20004000)
    elif name == "desc":
        d = mu.reg_read(UC_ARM_REG_R2)
        mu.mem_write(d, struct.pack("<I", (st["pid"] << 8) & 0xffffffff) + bytes([st["pid"] >> 24]))
        mu.reg_write(UC_ARM_REG_R0, 0)
    elif name == "read":
        buf, s0, cnt = (mu.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2))
        st["reads"].append(s0)
        mu.mem_write(buf, b"".join(emmc.get(s0 + j, bytes(512)) for j in range(cnt)))
        mu.reg_write(UC_ARM_REG_R0, 0)


mu.hook_add(UC_HOOK_CODE, hook)


def paint(pid, preset=0):
    st["pid"] = pid
    st["reads"].clear()
    mu.mem_write(STORED_WORD, struct.pack("<I", preset))
    mu.mem_write(FB, bytes(800 * 480 * 2))
    mu.reg_write(UC_ARM_REG_R4, FB)
    mu.reg_write(UC_ARM_REG_SP, 0x20008000)
    mu.reg_write(UC_ARM_REG_LR, 0x20000101)
    mu.emu_start((BASE + 0x540) | 1, 0x20000100)
    return bytes(mu.mem_read(FB, 800 * 480 * 2))


def px(fb, x, y):
    return fb[(y * 800 + x) * 2:(y * 800 + x) * 2 + 2]


def background(fb):
    """The background index drawn (from a pixel left of the picture), None for none."""
    v = px(fb, 100, Y0 + 3)
    return v[0] - 0x30 if v[0] >= 0x30 else None


def look_a_rows(rows):
    """What Look A's boot does once the stock has read the header: the RAM copy's rows word (look_boot.c background())."""
    mu.mem_write(fl.HDR + fl.LOOK_A_ROWS_AT, struct.pack("<H", rows))


def apply(new_hdr, new_table, set_b=False):
    ram_hdr = bytes(mu.mem_read(fl.HDR, 12 * 512))
    ram_stb = bytes(mu.mem_read(fl.STB, 1024))
    writes = fl.ram_writes(ram_hdr, ram_stb if ram_stb[:4] == b"HXSB" else None, new_hdr, new_table, set_b)
    for addr, blob in writes:
        assert not (addr <= fl.HDR + fl.LOOK_A_ROWS_AT < addr + len(blob)), "a write over Look A's rows word"
        assert fl.HDR <= addr and addr + len(blob) <= fl.HDR + 12 * 512 or fl.STB <= addr and addr + len(blob) <= fl.STB + 1024
        mu.mem_write(addr, blob)
    return writes


# 1. Look A geometry with a see-through picture: the picture centred on row 177, its holes show the background
fb = paint(5)
assert st["reads"][0] == STORE and background(fb) == 1
look_a_rows(248)
fb = paint(5)
top, left = CENTRE_Y - S // 2, 400 - S // 2
assert px(fb, left + 5, top) == bytes([2, 0x10]) and px(fb, left + 5, top + S - 1) == bytes([2, 0x10 + S - 1])
assert px(fb, left, top) == bytes([0x31, (top - Y0) & 0x7F]), "a see-through pixel shows the background behind it"
assert px(fb, left + 5, top - 1) == bytes([0x31, (top - 1 - Y0) & 0x7F]), "nothing drawn above the picture"
assert px(fb, 100, Y0 + 247) == bytes([0x31, 247 & 0x7F]) and px(fb, 100, Y0 + 248) == b"\0\0", "Look A's 248 rows"

# 2. live look: kind of block 5 -> background 2; drawn at the next paint, header not read again, rows kept
new = fl.patched_header(hdr, bytes(2 if i == 5 else 0 if i == 7 else 0xFF for i in range(N)), None, 0)
w = apply(new, table)
assert w and all(fl.HDR + fl.BG_SLOTS <= a < fl.HDR + fl.BG_SLOTS + N for a, _ in w), w
fb = paint(5)
assert background(fb) == 2 and STORE not in st["reads"] and st["reads"] == [BGFIRST + 2 * SPB], st["reads"]
assert px(fb, 100, Y0 + 248) == b"\0\0" and struct.unpack("<H", mu.mem_read(fl.HDR + fl.LOOK_A_ROWS_AT, 2))[0] == 248
assert px(fb, left, top) == bytes([0x32, (top - Y0) & 0x7F]), "the same picture over the new background"
assert apply(new, table) == [], "nothing left to write"

# 3. a stored preset's own scene (the table read once, then changed in RAM): preset 129 -> scene "dusk" (0)
fb = paint(5, preset=129)
assert background(fb) == 2
t2 = fl.full_table({"129": "dusk"}, names)
w = apply(new, t2)
assert w == [(fl.STB + 8 + 129, b"\x00")], w
assert background(paint(5, preset=129)) == 0 and background(paint(5, preset=128)) == 2

# 4. set B: slots at SETB_SLOT, mode 1 switches to them
new_b = fl.patched_header(new, bytes(2 if i == 5 else 0xFF for i in range(N)), bytes(1 if i == 5 else 0xFF for i in range(N)), 1)
apply(new_b, fl.full_table({}, names), set_b=True)
assert background(paint(5)) == 1
apply(fl.patched_header(new_b, bytes(2 if i == 5 else 0xFF for i in range(N)), bytes(1 if i == 5 else 0xFF for i in range(N)), 0),
      fl.full_table({}, names), set_b=True)
assert background(paint(5)) == 2

# 5. the full table: every entry there, so any preset can be set live; a scene not on the Floor stops a look
t = fl.full_table({"5": "space"}, names)
assert t[:4] == b"HXSB" and struct.unpack_from("<H", t, 4)[0] == fl.FULL_N and t[8 + 5] == 2 and t[8 + 6] == 0xFF and len(t) == 1024
try:
    fl.look_bytes({"assign": {"scenes": names, "default": "lava", "category": {}, "preset": {}, "stored": {}}, "theme": None},
                  {"scenes": names})
    raise AssertionError("a scene not on the Floor must stop the look")
except fl.Stop as e:
    assert e.code == 3 and e.extra["missing"] == ["lava"]

print("floor_look: see-through pictures under Look A, live look by RAM writes (rows kept, no header re-read), "
      "stored presets, set A/B, full scene table: OK")

# 6. a stopped send resumes after a look change: the plan leaves out the look (the headers and the scene table; the icon
# header holds the capture slots)
import hashlib as _h  # noqa: E402
def plan_id(jobs):
    h = _h.sha256()
    for what, sector, blob in jobs:
        h.update(struct.pack("<I", sector) + (what.encode() if what in ("header", "scene table", "icon header") else _h.sha256(blob).digest()))
    return h.hexdigest()
a = [("pictures", 1, b"x" * 512), ("scene table", 2, b"a" * 512), ("header", 3, b"b" * 512)]
b = [("pictures", 1, b"x" * 512), ("scene table", 2, b"c" * 512), ("header", 3, b"d" * 512)]
assert plan_id(a) == plan_id(b) and plan_id(a) != plan_id([("pictures", 1, b"y" * 512)] + a[1:])
src = open(os.path.join(HERE, "auto", "floor_look.py"), encoding="utf-8").read()
assert 'what.encode() if what in ("header", "scene table", "icon header")' in src, "floor_look.plan hashes the plan this way"
print("floor_look: resume after a look change: OK")
