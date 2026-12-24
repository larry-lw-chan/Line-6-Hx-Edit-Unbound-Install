"""Read the Helix Floor's eMMC live (read only), through the poke: a small stub calls the firmware's own sector read
(0x1000504c(buffer, sector, count): bounds-checked against the card, under the card's mutex) into free SDRAM, then
the peek reads it back. Nothing is written to the eMMC.

  floor_emmc.py read SECTOR COUNT FILE     COUNT sectors (512 B) from SECTOR into FILE
  floor_emmc.py scan SECTOR [SECTOR ...]   for each, 64 sectors: blank (all 0x00 / all 0xff) or not
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import floor_peek  # noqa: E402
import floor_poke  # noqa: E402

READ = 0x1000504D               # (buffer, sector, count) -> 0 or < 0
STUB = 0x29F02000
BUF = 0x29F20000                # a peek window (128 KB aligned) in free SDRAM
LOOK_A = 0x29F60000             # look_boot.VA: Look A's boot module, then its meters, font and screen parts (to 0x29FA0000)
RESULT = STUB + 0x40
PENDING = 0x7FFFFFFF            # the result word before the call: still this afterwards = the stub did not run
MAX = (LOOK_A - BUF) // 512     # 512 sectors a transfer: the buffer must end below Look A. (It was 0x29F40000 + 1280
assert STUB + 0x100 <= BUF and BUF + MAX * 512 <= LOOK_A    # sectors, to 0x29FE0000: over Look A's running code, which
                                                            # froze a Floor with Look A installed, 2026-12-02.)


def stub(sector, count):
    """push {r4, lr}; ldr r0-r3 (buffer, sector, count, READ); blx r3; ldr r1, =RESULT; str r0, [r1]; pop {r4, pc}"""
    code = struct.pack("<12H", 0xB510, 0x4805, 0x4905, 0x4A06, 0x4B06, 0x4798, 0x4906, 0x6008, 0xBD10, 0xBF00, 0xBF00, 0)
    return code + struct.pack("<5I", BUF, sector, count, READ, RESULT)


WRITE = 0x10005195              # (buffer, sector, count) -> 0 or < 0
WRITE_LO = 0x400000             # writes only here and above: past every partition (the last ends at 0x3b7607)


def write(p, sector, data):
    """Write data (a whole number of sectors) at sector: only at WRITE_LO or above, below the card's end. More than MAX
    sectors go in pieces, each sent, checked and written on its own."""
    assert len(data) % 512 == 0 and len(data) > 0
    assert WRITE_LO <= sector and sector + len(data) // 512 <= 0x760000, hex(sector)
    for off in range(0, len(data), MAX * 512):
        _write(p, sector + off // 512, data[off:off + MAX * 512])


def _write(p, sector, data):
    assert len(data) % 512 == 0 and 0 < len(data) // 512 <= MAX and BUF + len(data) <= LOOK_A
    count = len(data) // 512
    assert WRITE_LO <= sector and sector + count <= 0x760000, hex(sector)
    p.write_bulk(BUF, data)
    code = bytearray(stub(sector, count))
    struct.pack_into("<I", code, 24 + 12, WRITE)
    p.write_bulk(STUB, bytes(code))
    p.write(RESULT, struct.pack("<I", PENDING))
    pk = floor_peek.Peek(p.ctl)                  # the stub as it stands in RAM, and the data, before anything is written to the card
    try:
        w = pk.window(0x29F00000)
        assert w[STUB - 0x29F00000:][:len(code)] == bytes(code), "the write stub did not arrive intact: nothing written"
        assert pk.window(BUF)[:len(data)] == data, "the data did not arrive intact: nothing written"
    finally:
        pk.close()
    p.call(STUB)
    pk = floor_peek.Peek(p.ctl)
    try:
        res = struct.unpack_from("<i", pk.window(0x29F00000), RESULT - 0x29F00000)[0]
    finally:
        pk.close()
    if res == PENDING:
        raise SystemExit(f"write {sector:#x} x {count}: the stub did not run (no result)")
    if res < 0:
        raise SystemExit(f"write {sector:#x} x {count}: error {res}")


def read(p, sector, count):
    """p: a floor_poke.Poke with the bulk write enabled. More than MAX sectors are read in pieces."""
    assert count > 0
    return b"".join(_read(p, sector + k, min(MAX, count - k)) for k in range(0, count, MAX))


def _read(p, sector, count):
    assert 0 < count <= MAX and BUF + count * 512 <= LOOK_A
    p.write_bulk(STUB, stub(sector, count))
    p.write(RESULT, struct.pack("<I", PENDING))
    p.call(STUB)
    pk = floor_peek.Peek(p.ctl)         # one USB session for both (many in a row once left the unit deaf to the PC)
    try:
        res = struct.unpack_from("<i", pk.window(0x29F00000), RESULT - 0x29F00000)[0]
        data = pk.window(BUF)[:count * 512]
    finally:
        pk.close()
    if res == PENDING:
        raise SystemExit(f"read {sector:#x} x {count}: the stub did not run (no result)")
    if res < 0:
        raise SystemExit(f"read {sector:#x} x {count}: error {res}")
    return data


def read_many(p, spans):
    """[bytes] for each (sector, count) in spans, with one peek window for all of them (a window is ~2 s; read() takes two
    a call). Works without the fast transfer, so without the developer file: the stub goes in by the poke's single-byte
    writes (the whole stub once, then 20 bytes of literals a span), each span to its own place in BUF and its own result
    word. The window then shows the stub (checked: a build without the poke writes nothing), every result and the data."""
    assert 0 < len(spans) <= 16
    offs, at = [], 0
    for sector, count in spans:
        assert 0 < count and sector >= 0
        offs.append(at)
        at += count * 512
    assert BUF + at <= LOOK_A and BUF - 0x29F00000 + at <= floor_peek.FRAME, "the spans do not fit one window"
    put = p.write_bulk if getattr(p, "bulk", False) else p.write
    code = None
    for k, ((sector, count), off) in enumerate(zip(spans, offs)):
        new = bytearray(stub(sector, count))
        struct.pack_into("<I", new, 24, BUF + off)
        struct.pack_into("<I", new, 40, RESULT + 4 * k)
        if code is None:
            put(STUB, bytes(new))
        else:
            put(STUB + 24, bytes(new[24:]))
        code = bytes(new)
        put(RESULT + 4 * k, struct.pack("<I", PENDING))
        p.call(STUB)
    pk = floor_peek.Peek(p.ctl)
    try:
        w = pk.window(0x29F00000)
    finally:
        pk.close()
    if w[STUB - 0x29F00000:][:len(code)] != code:
        raise SystemExit("the read stub did not arrive (a build without the poke?): nothing read")
    out = []
    for k, ((sector, count), off) in enumerate(zip(spans, offs)):
        res = struct.unpack_from("<i", w, RESULT + 4 * k - 0x29F00000)[0]
        if res == PENDING:
            raise SystemExit(f"read {sector:#x} x {count}: the stub did not run (no result)")
        if res < 0:
            raise SystemExit(f"read {sector:#x} x {count}: error {res}")
        out.append(bytes(w[BUF - 0x29F00000 + off:BUF - 0x29F00000 + off + count * 512]))
    return out


def main():
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    if a[0] not in ("read", "scan"):
        sys.exit(__doc__)
    with floor_poke.Poke() as p:
        p.enable_bulk()
        if a[0] == "read":
            data = read(p, int(a[1], 0), int(a[2], 0))
            open(a[3], "wb").write(data)
            print(f"{len(data)} bytes")
        else:
            for s in a[1:]:
                d = read(p, int(s, 0), 64)
                kind = "blank 00" if not any(d) else "blank ff" if d == b"\xff" * len(d) else "DATA"
                print(f"{int(s, 0):#9x}: {kind}  first bytes {d[:16].hex()}", flush=True)


if __name__ == "__main__":
    main()
