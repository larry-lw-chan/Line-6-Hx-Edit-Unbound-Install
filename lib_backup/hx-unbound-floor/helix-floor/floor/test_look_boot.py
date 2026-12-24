"""Emulator test of a build with Look A (stage_look.py). Needs the owner's base build and the one made from it:

  python test_look_boot.py BASE.hxf BUILT.hxf          (BASE.hxf.live.json beside BASE)

1. Only the expected bytes of Entry 0 differ.
2. The image's own reset code puts the SDRAM parts in place and zeroes as before; run again it copies nothing.
3. The boot code, started as on the unit, leaves memory as the three RAM loaders leave it; it stays off without a home
   screen, and writes nothing on a unit that is not as expected.
4. The audio core's start-up ends with the receive running, and its interrupt then writes only where it should."""
import json
import os
import struct
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "auto"))
sys.path.insert(1, os.path.join(HERE, "auto", "hx"))

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_CODE, UC_HOOK_MEM_WRITE, UC_HOOK_MEM_READ  # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4,  # noqa: E402
                               UC_ARM_REG_R5, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_CPU_ARM_CORTEX_M0)

base_path, built_path = sys.argv[1], sys.argv[2]
os.environ.setdefault("HX_LIVE_JSON", base_path + ".live.json")
import io_meter as im  # noqa: E402
import look_boot as lb  # noqa: E402
import look_header as lh  # noqa: E402
import look_header_live as hl  # noqa: E402
import look_panel as lp  # noqa: E402
import look_panel_live as pl  # noqa: E402
import io_meter_live as ml  # noqa: E402
import stage_look  # noqa: E402
import test_look_panel as t  # noqa: E402
import test_look_panel_live as tl  # noqa: E402

import look_layout  # noqa: E402
look_layout.apply_from(base_path)          # the build's own modules' places
DM_CFG = int(json.load(open(base_path + ".live.json"))["dm_cfg"], 16)
BASE, BUILT = list(t.segments(base_path)), list(t.segments(built_path))
PARTS = lb.parts()
BOOT, SYMS = lb.boot(DM_CFG, PARTS)
M0, M0_SYMS = lb.audio()
STOCK_DELAY = ml.DELAY_STOCK & ~1


def image():
    assert [d for d, _ in BUILT] == [d for d, _ in BASE]
    changed = {}
    for k, ((d, old), (_, new)) in enumerate(zip(BASE, BUILT)):
        assert len(new) >= len(old)
        changed[k] = sorted({d + i & ~3 for i in range(len(old)) if old[i] != new[i]})
    assert changed[0] == [stage_look.RESET_CALL[0]], [hex(a) for a in changed[0]]
    assert changed[1] == [], "segment 1's old bytes changed"
    assert changed[2] == [stage_look.DELAY_SLOT], [hex(a) for a in changed[2]]
    assert set(changed[3]) <= {0x200034B4, 0x200009B8, 0x200009A4, 0x200009A8}, [hex(a) for a in changed[3]]
    at = lambda k, a, n: bytes(BUILT[k][1][a - BUILT[k][0]:a - BUILT[k][0] + n])
    for name in ("header", "panel"):
        a, code = PARTS[name]
        assert at(1, a, len(code)) == code, name + " not as built"
    assert at(1, lb.RESET_VA, len(lb.reset())) == lb.reset()
    assert at(3, lb.M0_AT, len(M0)) == M0
    assert BUILT[1][0] + len(BUILT[1][1]) <= 0x10091000 and BUILT[3][0] + len(BUILT[3][1]) <= lb.M0_END
    print("image: only the reset call, the delay word and the audio core's three places changed; parts in place")


def sdram_parts():
    return [PARTS["font"], PARTS["far"], PARTS["meter"], (lb.VA, BOOT)]


def run_reset(mu):
    """The image's reset code up to its jump into segment 1."""
    mu.reg_write(UC_ARM_REG_SP, 0x100011E0)
    mu.emu_start(0x100000E4 | 1, 0x10000128, count=60_000_000)
    assert mu.reg_read(UC_ARM_REG_PC) == 0x10000128, hex(mu.reg_read(UC_ARM_REG_PC))


def reset():
    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    for base, size in ((0x10000000, 0x100000), (0x20000000, 0x10000), (0x28000000, 0x2000000), (0xE000E000, 0x1000)):
        mu.mem_map(base, size)
    for d, s in BUILT:
        mu.mem_write(d, bytes(s))
    for a, code in sdram_parts():
        mu.mem_write(a, b"\x55" * len(code))
    mu.mem_write(0x28200000, b"\xaa" * 64)
    mu.mem_write(0x10080280, b"\xaa" * 64)
    run_reset(mu)
    for a, code in sdram_parts():
        assert bytes(mu.mem_read(a, len(code))) == code, f"part at {a:#x} not copied"
    assert not any(mu.mem_read(0x28156D20, 0x285A3210 - 0x28156D20)), "not zeroed"
    assert not any(mu.mem_read(0x10080280, 64))
    d, s = BUILT[2]
    assert bytes(mu.mem_read(d, len(BASE[2][1]))) == bytes(s[:len(BASE[2][1])]), "the program changed"
    mu.mem_write(lb.VA, b"\x33" * 16)
    run_reset(mu)                                            # the second entry: nothing to copy
    assert bytes(mu.mem_read(lb.VA, 16)) == b"\x33" * 16, "copied again from zeroed data"
    print("reset: SDRAM parts copied, then zeroed as before; a second run copies nothing")


NODE = 0x28175310


def state(f):
    """The stock's data as test_look_panel_live sets it up: the home screen shown, a panel standing."""
    w = f.mu.mem_write
    w(pl.NODE_AT, struct.pack("<I", NODE))
    w(NODE, struct.pack("<4I", 1, hl.HOME_PAINT, pl.HANDLER_STOCK, pl.HOME_VIEW))
    w(pl.HOME_VIEW, struct.pack("<I", 1))
    w(pl.PRESETS_SLOT - 4, struct.pack("<4I", 0, pl.PRESETS_PAINT, 0x280D1391, pl.PRESETS_VIEW))
    w(pl.SETTINGS_SLOT - 4, struct.pack("<4I", 0, pl.SETTINGS_PAINT, 0x280C4131, pl.SETTINGS_VIEW))
    w(pl.GS_SLOT, struct.pack("<I", pl.GS_STOCK))
    w(pl.MODELS_SLOT - 4, struct.pack("<4I", 0, pl.MODELS_PAINT, 0x280CBA0D, pl.MODELS_VIEW))
    w(0x281737D8, struct.pack("<I", 1))
    w(0x281852B4, b"\0")
    f.call(t.LAYOUT)
    line, arrow = pl.LINES[0], pl.ARROW
    f.call(lp.HOOKS["rect"][0], line, 61, 126)
    f.call(lp.HOOKS["size"][0], line, 2, 36)
    w(arrow + 0xC, struct.pack("<2i", 25, 186))
    w(line + 0x18, struct.pack("<I", line + 0x1C))
    w(pl.LINES[1], struct.pack("<7I", 0, 61, 126, 2, 36, 0, 0x00123456))        # a wild surface pointer
    w(pl.CATEGORY[0][0] + 0x30 * 3 + 8, struct.pack("<2i", 199, 283))
    row, upright = 0x2818BDB8 + 0x30, 0x2818C0E0
    w(row + 8, struct.pack("<2i", 414, 64))
    w(upright + 4, struct.pack("<4i", 333, 0, 1, 350))
    w(pl.BG_AT, struct.pack("<4s8xHH", b"HXBG", 52, 288))


def by_loaders():
    f = t.Floor(BASE, False)
    f.mu.mem_write(lp.VA, bytes(len(t.CODE)))
    f.mu.mem_write(lp.FAR_VA, bytes(len(t.FAR)))
    state(f)
    p, pk = tl.Stand(f), tl.Look(f)
    w = f.mu.mem_write
    header = bytearray(PARTS["header"][1])                   # look_header_live.py on
    struct.pack_into("<I", header, 4, hl.HOME_PAINT)
    struct.pack_into("<I", header, 76, DM_CFG)
    w(lh.FONT_VA, PARTS["font"][1])
    w(lh.VA, bytes(header))
    p.patch_atomic(NODE + 4, struct.pack("<I", hl.ENTRY))
    for at in hl.DIM.values():
        p.patch_atomic(at, hl.HALF)
    read_local = lambda _, __, addr, n: pk.read(addr, n)     # look_panel_live.py on
    pl.switch(p, pk, "on", PARTS["panel"][1], read_local, os.path.join(tempfile.mkdtemp(), "positions.json"))
    meter = bytearray(PARTS["meter"][1])                     # io_meter_live.py on
    struct.pack_into("<I", meter, im.OLD_PRESENT_AT, f.word(ml.PANEL_OLD_PRESENT))
    struct.pack_into("<I", meter, im.OLD_TICK_AT, f.word(ml.DELAY_SLOT))
    w(im.VA, bytes(meter))
    p.patch_atomic(ml.PANEL_OLD_PRESENT, struct.pack("<I", (im.VA + im.PRESENT_AT) | 1))
    p.patch_atomic(ml.DELAY_SLOT, struct.pack("<I", (im.VA + im.TICK_AT) | 1))
    return f


class Boot:
    """A Floor holding the built image, just out of reset, with the home screen's data as above."""

    def __init__(self):
        f = self.f = t.Floor(BUILT, False)
        mu = f.mu
        mu.mem_map(0xE000E000, 0x1000)
        for d, s in BUILT:
            if d != 0x20000000:
                mu.mem_write(d, bytes(s))
        mu.mem_write(0x28156D20, BUILT[2][1][0x156D20:])
        run_reset(mu)
        for a in t.STUBS:
            mu.mem_write(a, bytes.fromhex("00207047"))
        mu.mem_write(t.OLD, bytes.fromhex("77207047"))
        mu.mem_write(0x284E80AC + 40 * lp.GRID_ID + 0xC, bytes(4))
        state(f)
        self.created = []
        mu.hook_add(UC_HOOK_CODE, self.create, begin=0x28156770, end=0x28156771)
        mu.mem_write(0x28156770, bytes.fromhex("25207047"))      # the new task's number: 37
        self.started = []
        mu.hook_add(UC_HOOK_CODE, lambda m, *_: self.started.append(m.reg_read(UC_ARM_REG_R0)), begin=0x28156AC8,
                    end=0x28156AC9)
        mu.mem_write(0x28156AC8, bytes.fromhex("00207047"))

    def create(self, mu, *_):
        self.created.append([mu.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)]
                            + [struct.unpack("<I", mu.mem_read(mu.reg_read(UC_ARM_REG_SP), 4))[0]])

    def delay(self, lr=lb.LOOPS[0]):
        """A call of the system delay's branch, as from the foot switch task's loop."""
        mu = self.f.mu
        mu.reg_write(UC_ARM_REG_R0, 1000)
        mu.reg_write(UC_ARM_REG_SP, 0x2000BF00)
        mu.reg_write(UC_ARM_REG_LR, lr)
        mu.emu_start(0x28156AF1, STOCK_DELAY, count=100_000)
        assert mu.reg_read(UC_ARM_REG_PC) == STOCK_DELAY and mu.reg_read(UC_ARM_REG_R0) == 1000
        assert mu.reg_read(UC_ARM_REG_LR) == lr and mu.reg_read(UC_ARM_REG_SP) == 0x2000BF00

    def status(self):
        return self.f.word(SYMS["lb_status"])

    def run_task(self):
        mu = self.f.mu
        entry, priority, stack, size, arg = self.created[0]
        assert priority == 0x10 and size == 0x1800 and arg == 0 and stack % 8 == 0 and lb.VA <= stack < lb.VA + len(BOOT)
        mu.mem_write(stack, b"\xff" * size)
        mu.reg_write(UC_ARM_REG_SP, stack + size)
        self.posted, self.slept = [], []

        def post(m, *_):                                     # the UI's event post: noted, not run
            self.posted.append(bytes(m.mem_read(m.reg_read(UC_ARM_REG_R0), 8)))
            m.reg_write(UC_ARM_REG_PC, m.reg_read(UC_ARM_REG_LR))

        def sleep(m, *_):                                    # the stock delay: returns until the task's endless loop
            self.slept.append(m.reg_read(UC_ARM_REG_R0))
            if self.status() < 3 and len(self.slept) < 5:      # (the redraw sleeps before the status says on)
                m.reg_write(UC_ARM_REG_PC, m.reg_read(UC_ARM_REG_LR))
            else:
                m.emu_stop()

        mu.hook_add(UC_HOOK_CODE, post, begin=0x2808B668, end=0x2808B669)
        mu.hook_add(UC_HOOK_CODE, sleep, begin=STOCK_DELAY, end=STOCK_DELAY + 1)
        mu.ctl_flush_tb()
        mu.emu_start(entry | 1, 0xFFFFFFF0, count=20_000_000)
        assert mu.reg_read(UC_ARM_REG_PC) & ~1 in (STOCK_DELAY, STOCK_DELAY + 2) or self.slept, hex(mu.reg_read(UC_ARM_REG_PC))
        used = size - next((i for i, v in enumerate(mu.mem_read(stack, size)) if v != 0xFF), size)
        assert used < size // 2, used
        return used


SAME = ((0x10000000, 0x10020000), (0x10080000, 0x10092000), (0x28000000, 0x2A000000))
NOT_COMPARED = ((0x10000118, 0x1000011C), (0x10000200, 0x100011E0),     # the reset call; the reset's stack
                (lb.RESET_VA, lb.RESET_END),
                (0x29F00000, 0x29F10000),                               # the live tools' stubs
                (lb.VA, lb.VA + 0x8000),                                # the boot code and its data
                (0x28156770, 0x28156774),
                (0x28156AC8, 0x28156ACC))      # this test's stand-ins


def boot():
    a, b = by_loaders(), Boot()
    mu = b.f.mu
    for _ in range(2999):
        b.delay()
    assert b.status() == 0 and not b.created
    mu.mem_write(pl.HOME_VIEW, bytes(4))                     # the home screen goes: the count starts again
    b.delay()
    mu.mem_write(pl.HOME_VIEW, struct.pack("<I", 1))
    for _ in range(2999):
        b.delay()
        b.delay(0x20000201)                                  # another caller does not count
    assert not b.created
    b.delay()
    assert b.status() == 1 and len(b.created) == 1 and b.started == [37], b.started
    b.delay()
    assert len(b.created) == 1
    used = b.run_task()
    assert b.status() == 2, hex(b.status())
    home = [bytes([1, 2, 0, 0]) + struct.pack("<I", v) for v in (1, 2)]
    assert b.posted == home * 2 and b.slept == [100000, 700000, 100000, 700000, 100000], (b.posted, b.slept)
    assert b.f.word(SYMS["lb_background"]) == 1
    differ = []
    for lo, hi in SAME:
        x, y = bytes(a.mu.mem_read(lo, hi - lo)), bytes(mu.mem_read(lo, hi - lo))
        for page in range(0, hi - lo, 4096):
            if x[page:page + 4096] != y[page:page + 4096]:
                differ += [lo + i for i in range(page, min(page + 4096, hi - lo))
                           if x[i] != y[i] and not any(s <= lo + i < e for s, e in NOT_COMPARED)]
    runs = []
    for at in differ:
        if runs and at - runs[-1][1] <= 8:
            runs[-1][1] = at
        else:
            runs.append([at, at])
    for s, e in runs[:20]:
        print(f"  differs {s:#x}..{e:#x}: loaders {bytes(a.mu.mem_read(s, min(16, e - s + 1))).hex()} "
              f"boot {bytes(mu.mem_read(s, min(16, e - s + 1))).hex()}")
    assert not runs, f"{len(differ)} bytes differ from the loaders' result"
    assert b.f.word(ml.DELAY_SLOT) == (im.VA + im.TICK_AT) | 1
    b.delay()                                                # the meters' tick now, on to the stock delay
    print(f"boot: starts after 3000 home calls, leaves memory as the three loaders do; task stack used {used} bytes")

    for what, change, code in (("a setter changed", (lp.HOOKS["rect"][0], bytes(4)), 7),
                               ("another home paint", (NODE + 4, struct.pack("<I", 0x1001F2DF)), 3),
                               ("the slot taken", (pl.SLOT_AT, struct.pack("<H", 5)), 11)):
        b = Boot()
        b.f.mu.mem_write(*change)
        for _ in range(3000):
            b.delay()
        before = [bytes(b.f.mu.mem_read(lo, hi - lo)) for lo, hi in SAME]
        b.run_task()
        assert b.status() == 0x100 + code, (what, hex(b.status()))
        for (lo, hi), old in zip(SAME, before):
            new = bytes(b.f.mu.mem_read(lo, hi - lo))
            for page in range(0, hi - lo, 4096):
                if new[page:page + 4096] != old[page:page + 4096]:
                    bad = [lo + i for i in range(page, min(page + 4096, hi - lo)) if new[i] != old[i]
                           and not lb.VA <= lo + i < lb.VA + 0x8000]
                    assert not bad, (what, [hex(x) for x in bad[:5]])
    print("refusals: nothing written on a unit that is not as expected")
    b = Boot()
    b.f.mu.mem_write(pl.HOME_VIEW, bytes(4))                 # update mode: no home screen
    for _ in range(7000):
        b.delay()
    assert b.status() == 0 and not b.created
    b = Boot()
    for i in range(38):
        b.f.mu.mem_write(0x10086280 + 48 * i + 0x14, struct.pack("<I", 1))
    b.f.mu.mem_write(0x10086280 + 48 * 38 + 0x14, struct.pack("<I", 1))
    for _ in range(3000):
        b.delay()
    assert b.status() == 3 and not b.created
    print("no home screen or one free task: nothing started")


def audio(segments, patched):
    """The audio core from the image: its start-up, then the interrupt, a stream's start and stop."""
    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    mu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M0)
    for base, size in ((0x20000000, 0x10000), (0x40000000, 0x200000), (0xE000E000, 0x1000), (0x1000, 0x1000), (0, 0x1000)):
        mu.mem_map(base, size)
    code = bytes(dict(segments)[0x20000000])
    mu.mem_write(0x20000000, code)
    for a in (0x2000079C, 0x200007A8, 0x200007C8, 0x200007EC, 0x200025A0, 0x2000120C, 0x200012B4, 0x20001264):
        mu.mem_write(a, bytes.fromhex("00207047"))
    log = {"w": [], "n": 0}

    def wr(u, a, addr, n, v, _):
        log["w"].append((addr, n, v & ((1 << 8 * n) - 1)))

    def rd(u, a, addr, n, v, _):
        k = log["n"]
        log["n"] += 1
        u.mem_write(addr, struct.pack("<I", (k % 8 + 1) << 24 | (k // 8 & 0xFFFF) << 8 | (k % 8 == 0)))

    mu.hook_add(UC_HOOK_MEM_WRITE, wr)
    mu.hook_add(UC_HOOK_MEM_READ, rd, begin=0x400A200C, end=0x400A200F)

    def call(at, r0=0, r1=0):
        mu.reg_write(UC_ARM_REG_R0, r0)
        mu.reg_write(UC_ARM_REG_R1, r1)
        mu.reg_write(UC_ARM_REG_SP, 0x2000BF00)
        mu.reg_write(UC_ARM_REG_LR, 0x1001)
        mu.reg_write(UC_ARM_REG_R4, 0x4444)
        mu.reg_write(UC_ARM_REG_R5, 0x5555)
        log["w"].clear()
        mu.emu_start(at | 1, 0x1000, count=400_000)
        assert mu.reg_read(UC_ARM_REG_PC) == 0x1000, "no return from %x (pc %x)" % (at, mu.reg_read(UC_ARM_REG_PC))
        assert mu.reg_read(UC_ARM_REG_SP) == 0x2000BF00
        assert (mu.reg_read(UC_ARM_REG_R4), mu.reg_read(UC_ARM_REG_R5)) == (0x4444, 0x5555), "r4/r5 at %x" % at
        return mu.reg_read(UC_ARM_REG_R0), list(log["w"])

    r0, writes = call(0x2000096C, 0x2000A000)
    return mu, call, r0, writes


def sound():
    ctx_at, ring = 0x20006AF8, 0x20007BA0
    on, off = (0xE000E100, 4, 1 << 28), (0xE000E180, 4, 1 << 28)
    ref, _, ref_r0, ref_writes = audio(BASE, False)
    mu, call, r0, writes = audio(BUILT, True)
    ctx = lambda m, o, n=4: int.from_bytes(m.mem_read(ctx_at + o, n), "little")
    assert r0 == ref_r0 == 1
    assert ctx(mu, 0x64) == M0_SYMS["idle"] | 1 and ctx(ref, 0x64) == 0x200045C9
    last_off = max((k for k, x in enumerate(writes) if x == off), default=-1)
    assert on in writes and writes.index(on) >= 0 and max(k for k, x in enumerate(writes) if x == on) > last_off, \
        "the receive is not left running"
    assert (ctx(mu, 0x40, 1), ctx(mu, 0x46, 2), ctx(mu, 0x80, 1), ctx(mu, 0x81, 1)) == (0, 0, 1, 0)
    entries = [struct.unpack("<8I", mu.mem_read(ring + 32 * k, 32)) for k in range(8)]
    assert all(e[4] == 0x200058C4 + 0xE0 * k and e[6] == 0xC0 for k, e in enumerate(entries))
    for a, n, what, allow in ((ctx_at, 0x90, "context", {0x40, 0x46, 0x47, 0x64, 0x65, 0x66, 0x67, 0x74, 0x80}),
                              (0x20009510, 0x40, "interrupt table", set())):
        x, y = bytes(mu.mem_read(a, n)), bytes(ref.mem_read(a, n))
        assert {i for i in range(n) if x[i] != y[i]} <= allow, (what, [hex(i) for i in range(n) if x[i] != y[i]])
    mu.mem_write(0x400A2010, struct.pack("<I", 4 << 8))      # the receive queue holds 4
    allowed = [(0x200058C4, 0x20005FC4), (ring, ring + 256), (ctx_at, ctx_at + 0x90), (0x20009510, 0x20009540),
               (0x400A2000, 0x400A2040), (0x2000BE00, 0x2000BF00)]
    for _ in range(1500):
        for addr, n, v in call(0x200046D4)[1]:
            assert any(a <= addr and addr + n <= b for a, b in allowed), "stray write %x" % addr
    assert ctx(mu, 0x50, 8) > 4000
    for k in range(8):
        s = struct.unpack("<48I", mu.mem_read(0x200058C4 + 0xE0 * k, 192))
        assert all(v >> 24 == j % 8 + 1 for j, v in enumerate(s)), "slots misaligned in entry %d" % k
    w = call(0x200034A4, ctx_at)[1]                           # the PC opens a stream: stopped first, as stock leaves it
    assert off in w and on not in w
    call(0x20004568)
    w = call(0x2000371C, ctx_at)[1]                           # and its close goes back to the idle receive
    assert on in w and ctx(mu, 0x81, 1) == 0 and ctx(mu, 0x80, 1) == 1
    call(0x2000096C, 0x2000A000)                              # the start-up again
    assert ctx(mu, 0x80, 1) == 1
    print("audio core: the start-up leaves the receive running, the interrupt stays inside it, a stream stops and restarts it")


if __name__ == "__main__":
    image()
    reset()
    boot()
    sound()
    print("PASS")
