"""Build m4/io_meter.bin, the input / output level meters (m4/io_meter.c). RAM trial: auto/io_meter_live.py loads it."""
import json
import os
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "m4", "io_meter.c")
BIN = os.path.join(HERE, "m4", "io_meter.bin")
SYMS = os.path.join(HERE, "m4", "io_meter.json")      # the data's addresses, for the loader's status
VA = 0x29F70000                 # SDRAM under the header's font; above the block pictures' cache (0x29a00000..0x29f00000)
LIMIT = 0x2000
PRESENT_AT, OLD_PRESENT_AT, TICK_AT, OLD_TICK_AT = 0, 4, 8, 12

LD = """ENTRY(entry)
SECTIONS {
  . = %#x;
  .text : { KEEP(*(.text.entry)) *(.text*) *(.rodata*) }
  .data : { *(.data*) *(.bss*) *(COMMON) }
  /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment) *(.note*) }
}
"""


NAMES = ("place", "peak", "shown", "red", "last_count", "quiet", "phase")


def elf_symbols(e):
    """The NAMES' addresses from a 32-bit little-endian ELF's symbol table."""
    shoff, = struct.unpack_from("<I", e, 0x20)
    size, count = struct.unpack_from("<2H", e, 0x2E)
    sections = [struct.unpack_from("<10I", e, shoff + size * k) for k in range(count)]
    out = {}
    for s in sections:
        if s[1] != 2:                                   # SHT_SYMTAB
            continue
        strings = sections[s[6]][4]
        for at in range(s[4], s[4] + s[5], 16):
            name, value = struct.unpack_from("<2I", e, at)
            text = e[strings + name:e.index(bytes(1), strings + name)].decode()
            if text in NAMES:
                out[text] = value
    return out


def symbols():
    return json.load(open(SYMS))


def build():
    """Compile and link at VA -> the code bytes (also written to m4/io_meter.bin)."""
    with tempfile.TemporaryDirectory() as d:
        ld, elf, binf = os.path.join(d, "m.ld"), os.path.join(d, "m.elf"), os.path.join(d, "m.bin")
        open(ld, "w").write(LD % VA)
        zig = [sys.executable, "-m", "ziglang"]
        env = dict(os.environ, ZIG_LOCAL_CACHE_DIR=os.path.join(d, "l"), ZIG_GLOBAL_CACHE_DIR=os.path.join(d, "g"))
        subprocess.run(zig + ["cc", "-target", "thumb-freestanding-eabi", "-mcpu=cortex_m4", "-mfloat-abi=soft", "-O2",
                              "-ffreestanding", "-fno-builtin", "-fno-sanitize=undefined", "-fno-unwind-tables",
                              "-fno-asynchronous-unwind-tables", "-fno-vectorize", "-nostdlib", "-g0", f"-DVA={VA:#x}u",
                              "-Wall", "-Werror", "-Wl,-T," + ld, "-Wl,-e,entry", SRC, "-o", elf],
                       check=True, timeout=180, env=env)
        subprocess.run(zig + ["objcopy", "-O", "binary", elf, binf], check=True, timeout=60, env=env)
        code = open(binf, "rb").read()
        found = elf_symbols(open(elf, "rb").read())
        assert sorted(found) == sorted(NAMES), found
        json.dump(found, open(SYMS, "w"), indent=1)
    code += bytes(-len(code) % 4)
    assert len(code) <= LIMIT, f"code {len(code)} bytes, limit {LIMIT}"
    open(BIN, "wb").write(code)
    return code


if __name__ == "__main__":
    print(f"code {len(build())} of {LIMIT} bytes at {VA:#x}")
