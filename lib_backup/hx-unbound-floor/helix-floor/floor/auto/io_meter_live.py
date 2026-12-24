"""Load m4/io_meter.bin on a Floor running Look A (RAM only: a power cycle undoes it).
  io_meter_live.py status     what is loaded and what the meters hold (reads only)
  io_meter_live.py on         load, then chain the frame present and the delay
  io_meter_live.py off        both words back
The meters need audio from the second core: the keep-alive trial (m0_trial.py) or a PC stream."""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import floor_peek  # noqa: E402
import floor_poke  # noqa: E402
import io_meter as im  # noqa: E402

PANEL_OLD_PRESENT = 0x1008E540 + 24     # look_panel's: the present it goes on to
DELAY_SLOT = 0x28156AF4                 # the target word of the delay's branch in SDRAM
DELAY_STOCK = 0x1008971D
STUB, DST = 0x29E00000, 0x29E10000      # a word copy for memory the peek cannot show (it reads SDRAM only)
CODE = struct.pack("<10H", 0x4804, 0x4905, 0x4A05, 0x6803, 0x600B, 0x3004, 0x3104, 0x3A01, 0xD1F9, 0x4770)


def free(words):
    """the boot's memory test pattern, a few bits decayed"""
    return all(min(bin(w ^ p).count("1") for p in (0xAAAAAAAA, 0x55555555)) <= 4 for w in words)


class Unit:
    def __init__(self):
        self.p = floor_poke.Poke()
        self.pk = floor_peek.Peek(self.p.ctl)

    def close(self):
        try:
            self.pk.close()
        finally:
            self.p.close()

    def copy(self, src, n):
        """n bytes (words) of RAM outside SDRAM, by way of the stub"""
        assert src % 4 == 0 and n % 4 == 0 and 0 < n <= 0x10000
        have = self.pk.read(STUB, 32)
        if have[:20] != CODE:
            assert free(struct.unpack("<8I", have)), "stub area in use"
        self.p.write(STUB, CODE + struct.pack("<3I", src, DST, n // 4))
        assert self.pk.read(STUB, 32) == CODE + struct.pack("<3I", src, DST, n // 4)
        self.p.call(STUB)
        return self.pk.read(DST, n)

    def word(self, a):
        return struct.unpack("<I", self.copy(a, 4))[0] if a < 0x28000000 else struct.unpack("<I", self.pk.read(a, 4))[0]


def main(cmd):
    code = bytearray(open(im.BIN, "rb").read())
    present_to, delay_to = (im.VA + im.PRESENT_AT) | 1, (im.VA + im.TICK_AT) | 1
    u = Unit()
    try:
        panel, delay = u.word(PANEL_OLD_PRESENT), u.word(DELAY_SLOT)
        print(f"look_panel goes on to {panel:#010x}; delay goes to {delay:#010x}")
        if cmd == "on":
            assert delay == DELAY_STOCK, "delay not stock (already on?)"
            assert panel != present_to and (0x10000000 <= panel < 0x10092000 or 0x28000000 <= panel < 0x2A000000) and panel & 1, "Look A not loaded?"
            have = u.pk.read(im.VA, im.LIMIT)
            words = struct.unpack(f"<{im.LIMIT // 4}I", have)
            assert free(words) or have[:4] == bytes(code[:4]), "module area in use"
            struct.pack_into("<I", code, im.OLD_PRESENT_AT, panel)
            struct.pack_into("<I", code, im.OLD_TICK_AT, delay)
            u.p.write(im.VA, bytes(code))
            assert u.pk.read(im.VA, len(code)) == bytes(code), "module write mismatch"
            u.p.patch_atomic(PANEL_OLD_PRESENT, struct.pack("<I", present_to))
            u.p.patch_atomic(DELAY_SLOT, struct.pack("<I", delay_to))
            assert u.word(PANEL_OLD_PRESENT) == present_to and u.word(DELAY_SLOT) == delay_to
            print("on")
        elif cmd == "off":
            old_present, old_delay = u.word(im.VA + im.OLD_PRESENT_AT), u.word(im.VA + im.OLD_TICK_AT)
            if delay == delay_to:
                assert old_delay == DELAY_STOCK
                u.p.patch_atomic(DELAY_SLOT, struct.pack("<I", old_delay))
            if panel == present_to:
                assert old_present & 1
                u.p.patch_atomic(PANEL_OLD_PRESENT, struct.pack("<I", old_present))
            print(f"off: {u.word(PANEL_OLD_PRESENT):#010x} {u.word(DELAY_SLOT):#010x}")
        else:
            assert cmd == "status", cmd
        if u.pk.read(im.VA, 4) == bytes(code[:4]):
            d = u.pk.read(im.VA, len(code))
            # .data after the code: places (9 x 12 bytes), then peak, shown, red, last count, quiet, phase
            syms = im.symbols()
            at = lambda name: syms[name] - im.VA
            places = [struct.unpack_from("<4H4B", d, at("place") + 12 * k) for k in range(9)]
            print("valid meters:", [(k, p[0], p[1], "guitar" if p[6] else "main") for k, p in enumerate(places) if p[7]])
            for name, fmt in (("peak", "<2I"), ("shown", "<2i"), ("red", "<2i"), ("last_count", "<I"), ("quiet", "<I"), ("phase", "<I")):
                print(" ", name, struct.unpack_from(fmt, d, at(name)))
    finally:
        u.close()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "status")
