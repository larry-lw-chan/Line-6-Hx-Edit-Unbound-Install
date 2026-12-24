"""IR / NAM slot filter on the Floor (env NAM_IR_FILTER=1): knob 1 of an IR block steps only through User IR slots that
hold IRs, and knob 1 of a NAM block only through slots that hold NAM captures (the NAM Pedal block: pedal models).
Empty slots are skipped by both, and a block chosen on the unit starts on the first slot of its kind. HX Edit, presets
and snapshots set slots as before (not filtered).

m4/ir_filter.s (position independent, about 0x1a0 bytes with its tables) goes in the seg0 cave, else after segment 1.
Six patches:
- the DSP send veneer 0x281567b0 (`ldr.w pc,[pc]; .word 0x1000dfa1`): its word names if_send, which keeps a class per
  slot from the messages every User IR load (0xf0, at boot and on import) and clear (0xf1) sends, then goes on to the
  kernel's send unchanged;
- the 8-byte window 0x2814ae30 (`add r1,sp,#0x4c; mov r0,sb; bl 0x28122a48`, the parameter step in 0x2814ad70) becomes
  `ldr.w pc,[pc]; .word if_step`: the step runs as before, then the slot knob's new value moves on to the next slot of
  the block's class in the direction of the turn (or stays when there is none);
- the model assignment stubs 0x28148a84 / 0x28148a8c (the browser; the joystick on a selected block and the editor's
  set-model command) become `ldr.w pc,[pc]; .word if_assign / if_assign1`: after
  the stock assignment, knob 1 is adjusted by a step of 0 through the knob's own path, which if_step turns into "the
  first slot of the block's class" when the block is not on one (so a new block does not start on slot 1);
- the core's assignments 0x28147dc8 / 0x28147e94 (favourites, and the editor's parameter commands, call them directly):
  their first 8 bytes become a jump to if_core / if_core7, which replay them and settle the same way after.
A capture is recognised by the header tools/nam2ir.py writes (0.5, -0.5, 3.0; word 4 = 627/1024 for a NAM Pedal model),
the same words the NAM kernel checks, so a slot the filter offers is one the block plays.

Assembled with zig's clang like the other M4 modules: `python ir_filter.py --assemble` writes m4/ir_filter.bin and
m4/ir_filter.json; `--check` verifies both.
"""
import json
import os
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "m4", "ir_filter.s")
BIN = os.path.join(HERE, "m4", "ir_filter.bin")
SYMS = os.path.join(HERE, "m4", "ir_filter.json")
ENABLED = os.environ.get("NAM_IR_FILTER") == "1"

VENEER, VENEER_WORD = 0x281567B0, 0x281567B4
WINDOW, WINDOW_RET = 0x2814AE30, 0x2814AE38
ASSIGN, ASSIGN1 = 0x28148A84, 0x28148A8C       # the model assignment stubs (8 bytes each; r3 = 0 / 1)
CORE, CORE7 = 0x28147DC8, 0x28147E94           # the core's assignments (their first 8 bytes)
MAX_PIDS = 7                                  # if_pids holds 8 halfwords, the last one ends the list

# The stock bytes the patches replace, and the ones the module relies on (firmware 3.80.0)
STOCK = {
    VENEER: bytes.fromhex("5ff800f0a1df0010"),            # ldr.w pc, [pc, #-0] ; .word 0x1000dfa1
    WINDOW: bytes.fromhex("13a94846d7f708fe"),            # add r1, sp, #0x4c ; mov r0, sb ; bl 0x28122a48
    0x2814AE38: bytes.fromhex("b0f1000b"),                # subs.w fp, r0, #0: where if_step comes back
    0x2814AE80: bytes.fromhex("9df88820"),                # ldrb.w r2, [sp, #0x88]: the category the stock code reads
    0x2814B032: bytes.fromhex("9df88920"),                # ldrb.w r2, [sp, #0x89]: the subcategory (Dual IR)
    0x2814AD78: bytes.fromhex("0793"),                    # str r3, [sp, #0x1c]: the step, read by if_step
    ASSIGN: bytes.fromhex("0023fff73fbf00bf"),            # movs r3, #0 ; b.w 0x28148908 ; nop
    ASSIGN1: bytes.fromhex("0123fff73bbf00bf"),           # movs r3, #1 ; b.w 0x28148908 ; nop
    CORE: bytes.fromhex("f0b585b000230446"),              # push {r4-r7, lr} ; sub sp, #0x14 ; movs r3, #0 ; mov r4, r0
    CORE7: bytes.fromhex("2de9f04188b00027"),             # push.w {r4-r8, lr} ; sub sp, #0x20 ; movs r7, #0
    0x28148908: bytes.fromhex("2de9f043"),                # push.w {r4-r9, lr}: the assignment's body
    0x2814B134: bytes.fromhex("2de9f047"),                # push.w {r4-sl, lr}: the knob's parameter adjust
}


def assemble(*, check=False, update_symbols=False):
    """Assemble in temporary files; validate the symbol layout before publishing (as unbound_info.assemble)."""
    with tempfile.TemporaryDirectory() as d:
        source, obj, binary = (os.path.join(d, n) for n in ("m.s", "m.o", "m.bin"))
        with open(SRC, "rb") as f, open(source, "wb") as g:
            g.write(f.read())
        zig = [sys.executable, "-m", "ziglang"]
        env = dict(os.environ, ZIG_LOCAL_CACHE_DIR=os.path.join(d, "local-cache"),
                   ZIG_GLOBAL_CACHE_DIR=os.path.join(d, "global-cache"))
        subprocess.run(zig + ["cc", "-target", "thumb-freestanding-eabi", "-mcpu=cortex_m4", "-c", source, "-o", obj],
                       check=True, timeout=60, env=env)
        subprocess.run(zig + ["objcopy", "-O", "binary", "-j", ".text", obj, binary], check=True, timeout=60, env=env)
        with open(obj, "rb") as f:
            b = f.read()
        with open(binary, "rb") as f:
            code = f.read()
    shoff, = struct.unpack_from("<I", b, 0x20)
    ent, num, _ = struct.unpack_from("<HHH", b, 0x2e)
    secs = [struct.unpack_from("<10I", b, shoff + i * ent) for i in range(num)]
    syms = {}
    for s in secs:
        if s[1] == 2:                                   # SHT_SYMTAB
            st = secs[s[6]]
            for i in range(s[5] // 16):
                nm, val, *_ = struct.unpack_from("<IIIBBH", b, s[4] + 16 * i)
                name = b[st[4] + nm:].split(b"\0")[0].decode()
                if name in ("if_send", "if_step", "if_assign", "if_assign1", "if_core", "if_core7", "if_pids", "if_pedal",
                            "if_cls"):
                    syms[name] = val
    syms = dict(sorted(syms.items()))
    expected = json.load(open(SYMS)) if os.path.isfile(SYMS) else None
    if syms != expected and (check or (expected is not None and not update_symbols)):
        raise ValueError("Assembled ir_filter symbols differ from the committed map; review before --update-symbols.")
    if check:
        with open(BIN, "rb") as f:
            if f.read() != code:
                raise ValueError("Assembled ir_filter bytes differ from the committed binary.")
    else:
        with open(BIN, "wb") as f:
            f.write(code)
        if syms != expected:
            with open(SYMS, "w") as f:
                json.dump(syms, f, indent=1)
    return code, syms


def load():
    return open(BIN, "rb").read(), json.load(open(SYMS))


def build(nam_pids, pedal_pid=0):
    """The module's bytes with its preset ids written: nam_pids the NAM capture blocks (NAM A2 Lite and the NAM Lite n
    blocks), pedal_pid the NAM Pedal block (0 when the build has none). Returns (code, syms)."""
    code, syms = load()
    assert 1 <= len(nam_pids) <= MAX_PIDS and all(0 < p < 0x10000 for p in nam_pids), nam_pids
    assert 0 <= pedal_pid < 0x10000 and pedal_pid not in nam_pids
    assert syms["if_cls"] + 128 == len(code), "the class table is the module's last 128 bytes"
    c = bytearray(code)
    struct.pack_into("<H", c, syms["if_pedal"], pedal_pid)
    struct.pack_into("<%dH" % (MAX_PIDS + 1), c, syms["if_pids"], *(list(nam_pids) + [0] * (MAX_PIDS + 1 - len(nam_pids))))
    return bytes(c), syms


def site_patches(base, syms):
    """{address: bytes} for the two patches, with the module at `base` (word aligned)."""
    assert base % 4 == 0
    return {
        VENEER: STOCK[VENEER][:4] + struct.pack("<I", (base + syms["if_send"]) | 1),
        WINDOW: bytes.fromhex("dff800f0") + struct.pack("<I", (base + syms["if_step"]) | 1),
        ASSIGN: bytes.fromhex("dff800f0") + struct.pack("<I", (base + syms["if_assign"]) | 1),
        ASSIGN1: bytes.fromhex("dff800f0") + struct.pack("<I", (base + syms["if_assign1"]) | 1),
        CORE: bytes.fromhex("dff800f0") + struct.pack("<I", (base + syms["if_core"]) | 1),
        CORE7: bytes.fromhex("dff800f0") + struct.pack("<I", (base + syms["if_core7"]) | 1),
    }


def apply(im, base, syms):
    """Check the stock bytes and write the two patches into an Image (stage_main.Image); returns a log line."""
    for va, want in STOCK.items():
        assert im.rd(va, len(want)) == want, f"IR filter: {va:#x} is not stock: {im.rd(va, len(want)).hex()}"
    for va, b in site_patches(base, syms).items():
        im.wr(va, b)
    return (f"IR/NAM slot filter: module {base:#x} (class table {base + syms['if_cls']:#x}); veneer {VENEER:#x} -> "
            f"if_send, window {WINDOW:#x} -> if_step, model assignment {ASSIGN:#x} / {ASSIGN1:#x} -> if_assign / if_assign1, "
            f"core assignment {CORE:#x} / {CORE7:#x} -> if_core / if_core7")


if __name__ == "__main__":
    if "--assemble" in sys.argv or "--check" in sys.argv:
        code, syms = assemble(check="--check" in sys.argv, update_symbols="--update-symbols" in sys.argv)
        print(f"{len(code)} bytes; {syms}")
    else:
        sys.exit(__doc__)
