#!/usr/bin/env python3
"""Light captures (NAM_LAYERS=1, nam_floor5.LAYER_PATCHES) in the kernel simulator, beside the NAM Pedal block.

A light capture (nam_refine --layers P) is an A2 Lite whose layers P..22 are all zero; nam2ir writes P / 32 into
IR word 7. The kernel computes only its first P layers, and a block whose model limits it (instance word
P_LIM = LIM_TAG | n, set by the NAM Lite n model's graph) refuses a capture with more layers than n.
Run directly, or through pytest (it starts itself in a child process with the builder's flags):

  A   a NAM A2 Lite block (P_LIM = LIM_TAG | 0: no limit) on a full capture (slot 1): bit for bit the reference
  L   a NAM Lite 16 block (P_LIM = LIM_TAG | 16) on a 16-layer capture (slot 13): bit for bit the reference
      (which runs all 23 layers, the last 7 zero), and fewer instructions a block than A
  L -> a 14-layer capture (slot 14): plays, bit for bit
  L -> the full capture (slot 1): refused, silence; then back to slot 13: plays from the silence state
  A -> the 16-layer capture: plays (no limit), bit for bit, as cheap as L
  L as NAM Lite 14 -> the 16-layer capture: refused; -> the 14-layer one: plays
  P1  a NAM Pedal block (P_LIM = PED_TAG) on a pedal model (slot 11): plays (its word 7 is 0), between A and L
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FLAGS = dict(NAM_LAYERS="1", NAM_PEDAL="1", NAM_PAIR="1", NAM_NOSENT="1", NAM_LB_B0="2", NAM_KERNEL="nam_floor5",
             NAM_MAX_BLOCKS="16")


def test_layers_in_simulator():
    import pytest
    pytest.importorskip("numpy")
    env = {**os.environ, **FLAGS}
    r = subprocess.run([sys.executable, os.path.join(HERE, "test_nam_layers.py")], env=env, cwd=HERE,
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]


def light(w, p, nam_lite, nam_pack):
    """w with layers p..22 zero: a p-layer capture (as nam_refine --layers p stores one)."""
    w = list(w)
    o = nam_lite.C
    for i, ks in enumerate(nam_pack.KERNEL):
        n = 3 * nam_lite.C + nam_lite.C * nam_lite.C * (ks + 1)   # conv, bias, mix-in, 1x1, 1x1 bias
        if i >= p:
            w[o:o + n] = [0.0] * n
        o += n
    assert nam_lite.layer_count(w) == p
    return w


def main():
    import nam_floor5 as n5
    import nam_pedal as npd
    import test_nam_pedal as tp
    nm, nam_lite, nam_pack = n5.nm, n5.nam_lite, n5.nam_pack
    ssim = nam_lite.ssim
    assert n5.LAYERS and n5.PEDAL and n5.PAIR, "run with the flags in FLAGS"
    nm.MAX_STEADY = 60000

    asm, lay = n5.build(inst_bounds=n5.RIG_BOUNDS)
    nm.Rig, rig0 = n5.Rig, nm.Rig
    nm.REP = lay.rep
    try:
        k = nm.KernelCheck(asm, lay, nam_lite.placeholder())
    finally:
        nm.Rig = rig0
    r, sim = k.rig, k.rig.sim
    w16 = light(nm.variant(k.w, 5), 16, nam_lite, nam_pack)
    w14 = light(nm.variant(k.w, 6), 14, nam_lite, nam_pack)
    for slot, w in ((13, w16), (14, w14)):
        ir = nam_lite.ir_samples(w, None)
        assert ir[7] == nam_pack.f2b(nam_lite.layer_count(w) / 32.0)
        nm.set_ir(sim, slot, ir)
    assert nam_lite.ir_samples(k.w, None)[7] == 0, "a full capture's word 7 is 0, as in every older IR"

    def tag(inst, n):
        sim.wr(inst.i0 + n5.P_LIM, n5.LIM_TAG | n)

    def cycles(label):
        return [c for lb, c in r.cycles if lb.startswith(label) and "(load)" not in lb]

    def silent(inst, sig, label, n=20):
        inst.pipe.cut()
        for j in range(n):
            k.expect(inst, sig[j % len(sig)], f"{label}, {j}", None)

    k.silence_fixed_point()
    A, L = r.inst("A", 0), r.inst("L", 1)
    tag(A, 0)
    tag(L, 16)
    A.knobs(model=1)
    L.knobs(drive=0.62, vol=0.7, model=13, eq=(0.3, 0.7, 0.45, 0.9))
    k.start(A, k.w, k.sig("A", 200), "A")
    k.start(L, w16, k.sig("L", 40), "L16")
    for b in range(24):
        k.play(A, "A")
        k.play(L, "L16")
    full, l16 = cycles("A block"), cycles("L16 block")
    print(f"steady instructions: full capture {sum(full) / len(full):.0f}, 16 layers {sum(l16) / len(l16):.0f}")
    assert sum(l16) / len(l16) < 0.95 * sum(full) / len(full), "a 16-layer capture is not cheaper than a full one"

    L.knobs(model=14)
    k.start(L, w14, k.sig("L14", 30), "L on 14")
    for b in range(16):
        k.play(A, "A")
        k.play(L, "L on 14")
    l14 = cycles("L on 14 block")
    print(f"steady instructions: 14 layers {sum(l14) / len(l14):.0f}")
    assert sum(l14) / len(l14) < sum(l16) / len(l16), "a 14-layer capture is not cheaper than a 16-layer one"

    L.knobs(model=1)                         # a full capture on a Lite 16 block: refused
    silent(L, k.sig("Lx", 24), "L16 on a full capture")
    k.play(A, "A")
    L.knobs(model=13)
    k.start(L, w16, k.sig("L back", 20), "L16 back")
    for b in range(8):
        k.play(L, "L16 back")
        k.play(A, "A")

    A.knobs(model=13)                        # a light capture on an A2 Lite block: plays
    k.start(A, w16, k.sig("A16", 40), "A on 16")
    for b in range(8):
        k.play(A, "A on 16")
        k.play(L, "L16 back")
    a16 = cycles("A on 16 block")
    print(f"steady instructions: A2 Lite block on 16 layers {sum(a16) / len(a16):.0f}")

    tag(L, 14)                               # (as a NAM Lite 14 block's graph sets it)
    L.knobs(model=13)
    silent(L, k.sig("Ly", 24), "L14 on a 16-layer capture", 4)   # (the next model check refuses it)
    L.knobs(model=14)
    k.start(L, w14, k.sig("L14b", 30), "L14 on 14")
    for b in range(8):
        k.play(L, "L14 on 14")
        k.play(A, "A on 16")

    # the NAM Pedal block beside them: its model's word 7 is 0 (all), its limit PED_TAG's 0xFE (none)
    coefs = tp.pedal_model()
    e = 0
    while max(abs(x) for x in coefs) / 2.0 ** e > 15.5:
        e += 1
    head = [0.5, -0.5, float(nm.C), 2.0 ** e, npd.PED_N / 1024.0, 0.0, 0.0, 0.0]
    ir = [nam_pack.f2b(x) for x in head + [x / 2.0 ** e for x in coefs]]
    nm.set_ir(sim, 11, ir + [0] * (2048 - len(ir)))
    loaded = [ssim.b2f(nam_pack.f2b(ssim.b2f(v) * 2.0 ** e)) for v in ir[8:8 + npd.PED_N]]
    P1 = r.inst("P1", 4)
    sim.wr(P1.i0 + npd.P_LIM, npd.PED_TAG)
    P1.knobs(drive=0.62, vol=0.7, model=11, eq=(0.3, 0.7, 0.45, 0.9))
    sig = k.sig("P1", 20)
    P1.pipe.cut()
    k.expect(P1, sig[0], "P1 (load)", None, kind="load")
    P1.pipe.knobs(P1.eq)
    g, lv, state = nm.f32(nm.drive_gain(P1.drive)), nm.level(P1.vol), None
    for b in range(12):
        ref, state = npd.ped_ref(loaded, [ssim.b2f(v) for v in sig[1 + b]], g, lv, state)
        k.expect(P1, sig[1 + b], f"P1 block {b}", [ssim.f2b(v) for v in ref])
        k.play(A, "A on 16")
        k.play(L, "L14 on 14")
    print("PASS: light captures bit for bit, cheaper, limits refuse, the pedal plays")


if __name__ == "__main__":
    sys.path.insert(0, HERE)
    try:
        main()
    except Exception as e:  # noqa: BLE001
        print("FAIL:", type(e).__name__, e)
        raise
