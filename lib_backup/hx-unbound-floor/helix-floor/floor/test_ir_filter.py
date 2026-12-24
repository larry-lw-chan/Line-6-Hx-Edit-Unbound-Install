"""ir_filter: m4/ir_filter.bin run in unicorn (Thumb) with the firmware's side stubbed.

if_send: classes from the IR load (0xf0) and clear (0xf1) messages, every message passed on to the kernel's send with
r0-r3, lr and sp unchanged. if_step: the stock step is called with the caller's arguments, then the slot knob of IR /
NAM / NAM Pedal blocks moves on to the next slot of its class in the turn's direction (or stays); other parameters and
blocks are left alone; a step of 0 settles the slot on the block's class, and if_assign makes one after every
assignment. Also the assembled bytes against the committed binary when zig is installed."""
import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ir_filter as f  # noqa: E402
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE  # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4,  # noqa: E402
                               UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R9, UC_ARM_REG_SP,
                               UC_ARM_REG_LR, UC_ARM_REG_PC)

BASE = 0x1001F000
NAM_PID, LITE_PID, PEDAL_PID, OTHER_AMP = 380, 516, 768, 100
KERNEL, STEP, RET = 0x1000DFA0, 0x28122A48, f.WINDOW_RET
BODY, ADJUST = 0x28148908, 0x2814B134
CORE_REST, CORE7_REST = f.CORE + 8, f.CORE7 + 8
CTX, BLOCK, DESC = 0x20005000, 0x0A, 0x20006000
STACK, MSG, BUF, QUERY, META = 0x20008000, 0x20001000, 0x20002000, 0x20003000, 0x20004000
CALLER_LR = 0x28050001
NAM_HEAD = [0x3F000000, 0xBF000000, 0x40400000, 0x3E800000, 0x3FE9E000]          # 0.5, -0.5, 3.0, 2^-2, 1871/1024
PEDAL_HEAD = NAM_HEAD[:4] + [0x3F1CC000]                                          # word 4 = 627/1024
IR_HEAD = [0x3C23D70A, 0x3B800000, 0xBB000000, 0, 0]


class Machine:
    def __init__(self):
        code, self.syms = f.build([NAM_PID, LITE_PID], PEDAL_PID)
        self.code = code
        u = self.u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        for base, size in ((BASE & ~0xFFF, 0x2000), (KERNEL & ~0xFFF, 0x1000), (0x28120000, 0x40000),
                           (0x20000000, 0x10000)):
            u.mem_map(base, size)
        u.mem_write(BASE, code)
        self.step_new = None
        self.step_ret = 0
        self.step_args = None
        u.hook_add(UC_HOOK_CODE, self._stub, begin=STEP, end=STEP + 1)
        self.calls = []
        self.body_ret = 0
        u.hook_add(UC_HOOK_CODE, self._body, begin=BODY, end=BODY + 1)
        u.hook_add(UC_HOOK_CODE, self._adjust, begin=ADJUST, end=ADJUST + 1)
        u.hook_add(UC_HOOK_CODE, self._core_rest, begin=CORE_REST, end=CORE_REST + 1)
        u.hook_add(UC_HOOK_CODE, self._core_rest, begin=CORE7_REST, end=CORE7_REST + 1)

    def _stub(self, u, addr, size, _):
        """The stock step: record its arguments, write the new value to [out + 4], return step_ret."""
        sp = u.reg_read(UC_ARM_REG_SP)
        out, = struct.unpack("<I", u.mem_read(sp, 4))
        self.step_args = (u.reg_read(UC_ARM_REG_R0), u.reg_read(UC_ARM_REG_R1), u.reg_read(UC_ARM_REG_R2),
                          u.reg_read(UC_ARM_REG_R3), out, sp)
        if self.step_new is not None:
            u.mem_write(out + 4, struct.pack("<i", self.step_new))
        u.reg_write(UC_ARM_REG_R0, self.step_ret & 0xFFFFFFFF)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

    def _body(self, u, addr, size, _):
        self.calls.append(("body", u.reg_read(UC_ARM_REG_R0), u.reg_read(UC_ARM_REG_R1), u.reg_read(UC_ARM_REG_R2),
                           u.reg_read(UC_ARM_REG_R3)))
        u.reg_write(UC_ARM_REG_R4, 0xDEAD)                       # a callee may use r4 (it saves it): the wrapper must not rely on it
        u.reg_write(UC_ARM_REG_R0, self.body_ret & 0xFFFFFFFF)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

    def _core_rest(self, u, addr, size, _):
        """The rest of a core assignment: check what the replayed first 8 bytes left, then its own epilogue
        (add sp; pop {r4-r7, pc} / {r4-r8, pc}) with r0 = body_ret."""
        sp = u.reg_read(UC_ARM_REG_SP)
        core7 = addr == CORE7_REST
        frame, n = (0x20, 6) if core7 else (0x14, 5)
        saved = struct.unpack("<%dI" % n, u.mem_read(sp + frame, 4 * n))
        self.calls.append(("core7" if core7 else "core", u.reg_read(UC_ARM_REG_R0), u.reg_read(UC_ARM_REG_R1),
                           u.reg_read(UC_ARM_REG_R2), u.reg_read(UC_ARM_REG_R7) if core7 else u.reg_read(UC_ARM_REG_R3),
                           u.reg_read(UC_ARM_REG_R4) if not core7 else None, saved[0]))
        u.reg_write(UC_ARM_REG_R4, saved[0])
        u.reg_write(UC_ARM_REG_SP, sp + frame + 4 * n)
        u.reg_write(UC_ARM_REG_R0, self.body_ret & 0xFFFFFFFF)
        u.reg_write(UC_ARM_REG_PC, saved[-1])

    def _adjust(self, u, addr, size, _):
        sp = u.reg_read(UC_ARM_REG_SP)
        q = struct.unpack("<iiB", u.mem_read(u.reg_read(UC_ARM_REG_R2), 9))
        self.calls.append(("adjust", u.reg_read(UC_ARM_REG_R0), u.reg_read(UC_ARM_REG_R1), q, u.reg_read(UC_ARM_REG_R3),
                           u.mem_read(sp, 1)[0], sp % 8))
        u.reg_write(UC_ARM_REG_R0, 0)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

    def assign(self, ret=0, entry="if_assign"):
        """Run if_assign as the browser calls the stub; returns (r0, the calls made)."""
        u = self.u
        self.calls, self.body_ret = [], ret
        regs = {UC_ARM_REG_R0: CTX, UC_ARM_REG_R1: BLOCK, UC_ARM_REG_R2: DESC, UC_ARM_REG_R4: 0x44,
                UC_ARM_REG_R5: 0x55, UC_ARM_REG_LR: CALLER_LR, UC_ARM_REG_SP: STACK}
        for r, v in regs.items():
            u.reg_write(r, v)
        u.emu_start((BASE + self.syms[entry]) | 1, CALLER_LR & ~1, count=500)
        assert u.reg_read(UC_ARM_REG_PC) == CALLER_LR & ~1
        for r in (UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_SP):
            assert u.reg_read(r) == regs[r], (r, hex(u.reg_read(r)))
        return u.reg_read(UC_ARM_REG_R0), self.calls

    def classes(self):
        return list(self.u.mem_read(BASE + self.syms["if_cls"], 128))

    def set_classes(self, cls):
        self.u.mem_write(BASE + self.syms["if_cls"], bytes(cls) + bytes(128 - len(cls)))

    def send(self, msg_id, value):
        u = self.u
        u.mem_write(MSG, value)
        regs = {UC_ARM_REG_R0: 1, UC_ARM_REG_R1: msg_id, UC_ARM_REG_R2: MSG, UC_ARM_REG_R3: 0x33333333,
                UC_ARM_REG_LR: CALLER_LR, UC_ARM_REG_SP: STACK}
        for r, v in regs.items():
            u.reg_write(r, v)
        u.emu_start((BASE + self.syms["if_send"]) | 1, KERNEL, count=200)
        assert u.reg_read(UC_ARM_REG_PC) == KERNEL, hex(u.reg_read(UC_ARM_REG_PC))
        return {r: u.reg_read(r) for r in regs} == regs

    def load(self, slot, head, n=0x800):
        self.u.mem_write(BUF, struct.pack("<4I", n + 3, slot, n, 1) + struct.pack("<%dI" % len(head), *head))
        return self.send(0xF0, struct.pack("<B3xI", 6, BUF))

    def step(self, cat, idx, old, new, delta=1, pid=0, sub=0, ret=0, idx_hi=0):
        """Run if_step from the window with a caller frame; returns the frame's new value afterwards."""
        u = self.u
        frame = STACK - 0x200
        u.mem_write(frame, bytes(0x150))
        u.mem_write(frame, struct.pack("<3I", frame + 0x38, 1, 0))         # the step's stack arguments
        u.mem_write(frame + 0x1c, struct.pack("<i", delta))          # the caller keeps its r3 (the step) there
        u.mem_write(frame + 0x34, struct.pack("<i", old))
        u.mem_write(frame + 0x80, struct.pack("<H", pid))
        u.mem_write(frame + 0x88, bytes([cat, sub]))
        u.mem_write(QUERY, struct.pack("<iIB", -2, idx | idx_hi << 24, 0))
        self.step_new, self.step_ret = new, ret
        # r2 and r3 are set by the caller before the window (add r2,sp,#0x30; ldr r3,[sp,#0x1c])
        regs = {UC_ARM_REG_R2: frame + 0x30, UC_ARM_REG_R3: delta & 0xFFFFFFFF, UC_ARM_REG_R4: QUERY, UC_ARM_REG_R5: 0x55, UC_ARM_REG_R6: 0x66,
                UC_ARM_REG_R7: 0x77, UC_ARM_REG_R9: META, UC_ARM_REG_SP: frame}
        for r, v in regs.items():
            u.reg_write(r, v)
        u.emu_start((BASE + self.syms["if_step"]) | 1, RET, count=20000)   # (a full double scan is ~2.6k)
        assert u.reg_read(UC_ARM_REG_PC) == RET, hex(u.reg_read(UC_ARM_REG_PC))
        assert self.step_args == (META, frame + 0x4C, frame + 0x30, delta & 0xFFFFFFFF, frame + 0x38, frame)
        for r in (UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R9, UC_ARM_REG_SP):
            assert u.reg_read(r) == regs[r], (r, hex(u.reg_read(r)))
        assert u.reg_read(UC_ARM_REG_R0) == ret & 0xFFFFFFFF, "the step's result is passed back"
        return struct.unpack("<i", u.mem_read(frame + 0x3C, 4))[0]


class TestSend(unittest.TestCase):
    def test_classes_from_loads_and_clears(self):
        m = Machine()
        self.assertTrue(m.load(0, IR_HEAD))
        self.assertTrue(m.load(1, NAM_HEAD))
        self.assertTrue(m.load(2, PEDAL_HEAD))
        self.assertTrue(m.load(127, NAM_HEAD))
        self.assertEqual(m.classes()[:3] + m.classes()[127:], [1, 2, 3, 2])
        self.assertTrue(m.send(0xF1, struct.pack("<B3xI", 2, 1)))
        self.assertEqual(m.classes()[:3], [1, 0, 3])
        self.assertTrue(m.load(1, IR_HEAD))                       # a slot re-imported as an IR
        self.assertEqual(m.classes()[1], 1)

    def test_other_messages_and_bad_values_change_nothing(self):
        m = Machine()
        m.set_classes([2] * 128)
        self.assertTrue(m.send(0x84, struct.pack("<B3xI", 3, 0)))           # tempo: passed on
        self.assertTrue(m.send(0xF1, struct.pack("<B3xI", 6, 5)))           # a clear that is not an int
        self.assertTrue(m.send(0xF1, struct.pack("<B3xI", 2, 128)))         # slot out of range
        self.assertTrue(m.load(200, IR_HEAD))                                # slot out of range
        self.assertTrue(m.send(0xF0, struct.pack("<B3xI", 2, BUF)))         # a load that is not a blob
        self.assertEqual(m.classes(), [2] * 128)


class TestStep(unittest.TestCase):
    def setUp(self):
        self.m = Machine()
        # slots 1..8 (1-based): IR, NAM, empty, NAM, IR, pedal, empty, NAM; the rest empty
        self.m.set_classes([1, 2, 0, 2, 1, 3, 0, 2])

    def test_ir_block_steps_over_nam_and_empty(self):
        s = self.m.step
        self.assertEqual(s(15, 0, old=1, new=2), 5)
        self.assertEqual(s(15, 0, old=5, new=4, delta=-1), 1)
        self.assertEqual(s(15, 0, old=5, new=6), 5)               # nothing above: stays
        self.assertEqual(s(15, 0, old=1, new=0, delta=-1), 1)     # below 1: stays
        self.assertEqual(s(15, 0, old=0, new=1), 1)               # from unset onto an IR
        self.assertEqual(s(15, 0, old=1, new=3, delta=3), 5)      # an accelerated step lands on an empty slot

    def test_nam_blocks(self):
        s = self.m.step
        self.assertEqual(s(12, 0, old=2, new=3, pid=NAM_PID), 4)
        self.assertEqual(s(12, 0, old=4, new=5, pid=NAM_PID), 8)
        self.assertEqual(s(12, 0, old=8, new=9, pid=LITE_PID), 8)
        self.assertEqual(s(12, 0, old=4, new=3, delta=-1, pid=LITE_PID), 2)
        self.assertEqual(s(12, 0, old=1, new=2, pid=PEDAL_PID), 6)
        self.assertEqual(s(12, 0, old=6, new=5, delta=-1, pid=PEDAL_PID), 6)

    def test_left_alone(self):
        s = self.m.step
        self.assertEqual(s(12, 0, old=1, new=2, pid=OTHER_AMP), 2)       # an ordinary amp's knob 1
        self.assertEqual(s(12, 1, old=2, new=3, pid=NAM_PID), 3)         # a NAM block's other knob
        self.assertEqual(s(15, 1, old=1, new=2), 2)                      # an IR block's other knob
        self.assertEqual(s(15, 6, old=1, new=2, sub=0), 2)               # index 6 of a Single IR
        self.assertEqual(s(15, 0, old=1, new=2, idx_hi=1), 2)            # an index above 255
        self.assertEqual(s(4, 0, old=1, new=2), 2)                       # another category
        self.assertEqual(s(15, 0, old=1, new=2, ret=-5), 2)              # the stock step failed: untouched

    def test_dual_ir_second(self):
        self.assertEqual(self.m.step(15, 6, old=1, new=2, sub=1), 5)
        self.assertEqual(self.m.step(15, 0, old=1, new=2, sub=1), 5)


class TestSettle(unittest.TestCase):
    """A step of 0 (if_assign's settle): onto the first slot of the block's class unless it is already on one."""
    def setUp(self):
        self.m = Machine()
        self.m.set_classes([0, 2, 1, 2, 1, 3, 0, 2])            # slot 1 empty, 2 NAM, 3 IR, 4 NAM, 5 IR, 6 pedal

    def test_settle(self):
        s = self.m.step
        self.assertEqual(s(15, 0, old=1, new=1, delta=0), 3)      # a new IR block on empty slot 1 -> the first IR
        self.assertEqual(s(15, 0, old=5, new=5, delta=0), 5)      # already on an IR: stays
        self.assertEqual(s(15, 0, old=2, new=2, delta=0), 3)      # on a NAM capture -> the first IR
        self.assertEqual(s(12, 0, old=1, new=1, delta=0, pid=NAM_PID), 2)
        self.assertEqual(s(12, 0, old=4, new=4, delta=0, pid=NAM_PID), 4)
        self.assertEqual(s(12, 0, old=1, new=1, delta=0, pid=PEDAL_PID), 6)
        self.assertEqual(s(12, 0, old=0, new=0, delta=0, pid=NAM_PID), 2)     # unset
        self.assertEqual(s(12, 0, old=1, new=1, delta=0, pid=OTHER_AMP), 1)   # an ordinary amp: untouched
        self.assertEqual(s(15, 0, old=8, new=8, delta=1), 8)      # a turn that changed nothing (at the end): stays

    def test_settle_with_none_of_the_class(self):
        s, m = self.m.step, self.m
        m.set_classes([0, 1, 1])                                  # no NAM capture: a new NAM block on empty slot 1
        self.assertEqual(s(12, 0, old=1, new=1, delta=0, pid=NAM_PID), 1)
        m.set_classes([1, 1, 0, 1])                               # no NAM capture, slot 1 an IR: the first empty slot
        self.assertEqual(s(12, 0, old=1, new=1, delta=0, pid=NAM_PID), 3)
        m.set_classes([2, 2, 0, 2])                               # no IR, slot 1 a NAM capture: an IR block never plays it
        self.assertEqual(s(15, 0, old=1, new=1, delta=0), 3)
        self.assertEqual(s(15, 0, old=3, new=3, delta=0), 3)      # (already on the empty one: stays)
        m.set_classes([1] * 128)                                  # all IRs, no empty slot: a NAM block stays put
        self.assertEqual(s(12, 0, old=5, new=5, delta=0, pid=NAM_PID), 5)
        m.set_classes([0] * 128)                                  # nothing on the unit at all
        self.assertEqual(s(15, 0, old=1, new=1, delta=0), 1)
        self.assertEqual(s(12, 0, old=1, new=1, delta=0, pid=NAM_PID), 1)

    def test_turns_with_none_of_the_class(self):
        s, m = self.m.step, self.m
        m.set_classes([1] * 10)                                   # no NAM capture: the NAM block's knob stays
        self.assertEqual(s(12, 0, old=3, new=4, pid=NAM_PID), 3)
        self.assertEqual(s(12, 0, old=3, new=2, delta=-1, pid=NAM_PID), 3)
        m.set_classes([2] * 10)                                   # no IR: the IR block's knob stays
        self.assertEqual(s(15, 0, old=1, new=2), 1)
        m.set_classes([0] * 128)                                  # nothing at all
        self.assertEqual(s(15, 0, old=1, new=2), 1)
        self.assertEqual(s(12, 0, old=128, new=127, delta=-1, pid=NAM_PID), 128)

    def test_assign_settles_knob_1(self):
        r0, calls = self.m.assign(ret=7)
        self.assertEqual(r0, 7)
        self.assertEqual(calls, [("body", CTX, BLOCK, DESC, 0), ("adjust", CTX, BLOCK, (-2, 0, 0), 0, 1, 0)])

    def test_assign1_passes_r3_1(self):
        r0, calls = self.m.assign(ret=0, entry="if_assign1")
        self.assertEqual(calls, [("body", CTX, BLOCK, DESC, 1), ("adjust", CTX, BLOCK, (-2, 0, 0), 0, 1, 0)])

    def test_core_assignments_settle(self):
        r0, calls = self.m.assign(ret=3, entry="if_core")
        self.assertEqual(r0, 3)
        # replayed: r3 = 0, r4 = ctx, the caller's r4 (0x44) saved first
        self.assertEqual(calls, [("core", CTX, BLOCK, DESC, 0, CTX, 0x44), ("adjust", CTX, BLOCK, (-2, 0, 0), 0, 1, 0)])
        r0, calls = self.m.assign(ret=0, entry="if_core7")
        self.assertEqual(calls, [("core7", CTX, BLOCK, DESC, 0, None, 0x44), ("adjust", CTX, BLOCK, (-2, 0, 0), 0, 1, 0)])
        r0, calls = self.m.assign(ret=-9, entry="if_core")
        self.assertEqual((r0, [c[0] for c in calls]), ((-9) & 0xFFFFFFFF, ["core"]))

    def test_failed_assign_is_left_alone(self):
        r0, calls = self.m.assign(ret=-5)
        self.assertEqual(r0, (-5) & 0xFFFFFFFF)
        self.assertEqual([c[0] for c in calls], ["body"])


class TestBuild(unittest.TestCase):
    def test_tables_and_patches(self):
        code, syms = f.build([NAM_PID], 0)
        self.assertEqual(struct.unpack_from("<HH", code, syms["if_pids"]), (NAM_PID, 0))
        self.assertEqual(struct.unpack_from("<H", code, syms["if_pedal"])[0], 0)
        self.assertEqual(code[syms["if_cls"]:], bytes(128))
        p = f.site_patches(BASE, syms)
        self.assertEqual(p[f.VENEER], bytes.fromhex("5ff800f0") + struct.pack("<I", (BASE + syms["if_send"]) | 1))
        self.assertEqual(p[f.WINDOW], bytes.fromhex("dff800f0") + struct.pack("<I", (BASE + syms["if_step"]) | 1))
        self.assertEqual(p[f.ASSIGN], bytes.fromhex("dff800f0") + struct.pack("<I", (BASE + syms["if_assign"]) | 1))
        self.assertEqual(p[f.ASSIGN1], bytes.fromhex("dff800f0") + struct.pack("<I", (BASE + syms["if_assign1"]) | 1))
        self.assertEqual(p[f.CORE], bytes.fromhex("dff800f0") + struct.pack("<I", (BASE + syms["if_core"]) | 1))
        self.assertEqual(p[f.CORE7], bytes.fromhex("dff800f0") + struct.pack("<I", (BASE + syms["if_core7"]) | 1))
        with self.assertRaises(AssertionError):
            f.build([NAM_PID], NAM_PID)

    def test_assembled_matches_committed(self):
        try:
            import ziglang  # noqa: F401
        except ImportError:
            self.skipTest("ziglang not installed")
        f.assemble(check=True)


if __name__ == "__main__":
    unittest.main()
