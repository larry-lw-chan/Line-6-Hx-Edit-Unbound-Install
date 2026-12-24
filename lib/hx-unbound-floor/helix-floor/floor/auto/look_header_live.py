"""Dev mode, RAM only: Look A's header (m4/look_header.c) over the stock title bar, no install. A Floor restart undoes it.

  look_header_live.py on       load the font (working memory) and the code (spare local SRAM), then point the home view's
                               paint at it
  look_header_live.py off      put the old paint pointer back (change preset afterwards: the stock redraws only changes)
  look_header_live.py state    the pointer, and whether code and font are still as loaded

The home view's node in the stock view registry (*0x2818dbd8: {state, paint, handler, object}) holds the meter module's
dm_paint. `on` writes the font and the code (nothing runs them yet), reads both back, then replaces that one word in a
single atomic store. Needs the stock-name addresses of the build on the unit (HX_LIVE_JSON) for the bulk write, and
HX Edit closed.
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "hx"))
sys.path.insert(0, os.path.dirname(HERE))
import floor_peek  # noqa: E402
import floor_poke  # noqa: E402
import look_header as lh  # noqa: E402

NODE_PTR = 0x2818DBD8               # the home view's node, as the boot registered it
HOME_PAINT = 0x1001F2DD             # dm_paint (thumb): the paint the installed build registers
HANDLER, OBJECT = 0x280D735D, 0x2818C21C
ENTRY = lh.VA | 1
FE_CFG = 0x1008ba38 + 0x880         # the installed block picture module's literals (main's, since #20): +0 the meter's dm_cfg
DIM = {1: FE_CFG + 0x14, 3: FE_CFG + 0x24}    # dimming (shift, mask) by state; 1 and 3 are the bypassed blocks
HALF = struct.pack("<2I", 1, 0x3def)          # half as bright
STUB, COPY = 0x29F02200, 0x29F40000     # the read-back's copy loop and its buffer, free SDRAM


def copy_stub(src, n):
    """ldr r0, =src; ldr r1, =COPY; ldr r2, =words; loop: ldr r3, [r0], #4; str r3, [r1], #4; subs r2, #1; bne; bx lr"""
    code = struct.pack("<3H", 0x4804, 0x4905, 0x4A05) + bytes.fromhex("50f8043b41f8043b") + struct.pack("<3H", 0x3A01, 0xD1F9, 0x4770)
    return code + bytes(20 - len(code)) + struct.pack("<3I", src, COPY, n // 4)


def read_local(p, pk, addr, n):
    """Local SRAM is outside the peek's reach: a small loop copies it into SDRAM, which is then read."""
    assert (0x10000000 <= addr and addr + n <= 0x10020000 or 0x10080000 <= addr and addr + n <= 0x10092000) and n % 4 == 0 and 0 < n <= 0x2000
    if not p.bulk:
        p.enable_bulk()
    pk.screen()
    p.write_bulk(STUB, copy_stub(addr, n))
    p.call(STUB)
    return pk.read(COPY, n)


def word(pk, addr):
    return struct.unpack("<I", pk.read(addr, 4))[0]


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode not in ("on", "off", "state"):
        sys.exit(__doc__)
    dm_cfg = floor_poke.live()["dm_cfg"]
    if mode != "off":                               # building is slow: before the USB session opens
        code, blob = bytearray(lh.build()), lh.font_blob()
        assert lh.VA + len(code) <= 0x10091000, "into the 4 KB reserve"
    with floor_poke.Poke() as p:
        pk = floor_peek.Peek(p.ctl)
        try:
            node = word(pk, NODE_PTR)
            assert 0x28100000 <= node < 0x28200000 and node % 4 == 0, f"unexpected home view node {node:#x}"
            _, paint, handler, obj = struct.unpack("<4I", pk.read(node, 16))
            assert (handler, obj) == (HANDLER, OBJECT), f"not the home view's node: handler {handler:#x} object {obj:#x}"
            if mode == "state":
                print("home view paint", hex(paint), "(the new header)" if paint == ENTRY else "")
                have = bytearray(read_local(p, pk, lh.VA, len(code)))
                last, longest = struct.unpack_from("<2I", have, 16)
                print(f"drawing the header took {last / 100:.2f} ms last, {longest / 100:.2f} ms at most")
                have[4:8], have[12:84] = code[4:8], code[12:84]          # the old pointer, the drawn bits and the times
                have[-32:] = code[-32:]                                  # the tiles' drawn rows
                print("code as built:", have == code, "| font as built:", pk.read(lh.FONT_VA, len(blob)) == blob)
                return
            if mode == "on":
                if paint == ENTRY:
                    sys.exit("already on")
                assert paint == HOME_PAINT, f"unexpected home view paint {paint:#x}"
                struct.pack_into("<I", code, 4, paint)
                assert struct.unpack("<I", read_local(p, pk, FE_CFG, 4))[0] == dm_cfg, "not the picture module expected"
                struct.pack_into("<I", code, 76, dm_cfg)
                p.enable_bulk()
                p.write_bulk(lh.FONT_VA, blob)
                p.write_bulk(lh.VA, bytes(code))
                assert pk.read(lh.FONT_VA, len(blob)) == blob, "the font did not read back: not switched on"
                assert read_local(p, pk, lh.VA, len(code)) == bytes(code), "the code did not read back: not switched on"
                new = ENTRY
            else:
                if paint != ENTRY:
                    sys.exit("not on")
                new = struct.unpack("<I", read_local(p, pk, lh.VA + 4, 4))[0]
                assert new == HOME_PAINT, f"the saved paint pointer is not the expected one: {new:#x}"
        finally:
            pk.screen()
        p.patch_atomic(node + 4, struct.pack("<I", new))
        for at in DIM.values():                     # bypassed blocks' pictures dimmed while the tiles are on
            p.patch_atomic(at, HALF if mode == "on" else bytes(8))
    print("new header", mode, f"(home view paint {new:#x})")


if __name__ == "__main__":
    main()
