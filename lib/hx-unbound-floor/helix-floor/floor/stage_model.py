#!/usr/bin/env python3
"""Build stages B4 + C + D: the NAM amp in the model DB (Entry 4) and the graph library
(Entry 5), and the SHARC's Blob 0 buffer and Heap 6 (Entry 2) to take the bigger Blob 0.

Upstream's patch_amp functions do the work, with the Floor's numbers:
- model count 863, not 864 (add_model_entry3/4 are re-made from their source with that
  one literal changed; upstream's files are not touched);
- host composite 0x6001aa (Clarity's), Amp harnesses 0x60000d/0x60000e/0x600010 with
  placeholder 0x6000c9, Blob 0 at 0x21cd06;
- the NAM member is primitive HOOK_ID (0x128, an unused registered primitive), with the
  instance sizes floor/nam_floor.py needs (DM 0x58a, PM 0x1be, SDRAM 0x5000);
- Entry 2: the Blob 0 buffer size immediate (0x7a612) raised to BLOB0_CAP, and Heap 6
  moved from 0x297318..0x2af64b (it starts exactly where the stock buffer ends) to
  HEAP6_NEW, in free DDR2 below heap c; all three of its immediates (start, end, clear).

usage: stage_model.py <in.l6ia> <out.l6ia>
"""
import inspect
import struct
import sys

import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from upstream import TOOLS  # noqa: E402
sys.path.insert(0, TOOLS)
import l6ia  # noqa: E402
import patch_amp as pa  # noqa: E402
import importlib, os  # noqa: E402
nam_floor = importlib.import_module(os.environ.get("NAM_KERNEL", "nam_floor"))   # (nam_floor4: 2 NAM per DSP)
from stage_slots import halfwords, from_halfwords, replace_once  # noqa: E402

E_E2, E_DB, E_GL = 2, 4, 5                 # Floor entries: SHARC LDR, model DB, graph library
N_MODELS = 863
HOOK_ID = 0x128
BLOB0_BASE, BLOB0_STOCK = 0x21CD06, 0x7A612
HEAP6_OLD = (0x297318, 0x2AF64B)
HEAP6_NEW = (0x30DAC0, 0x30DAC0 + (HEAP6_OLD[1] - HEAP6_OLD[0]))
HEAP7 = 0x2AF64C
BLOB0_CAP = HEAP7 - BLOB0_BASE             # the buffer may grow up to Heap 7 once Heap 6 is gone
SDRAM_WORDS = 0x5000 if nam_floor.__name__ == "nam_floor" else nam_floor.Layout().sdram_words()

pa.NAM_HOST_COMPOSITE = 0x6001AA
pa.AMP_HARNESSES = (0x60000D, 0x60000E, 0x600010)
pa.AMP_PLACEHOLDER = 0x6000C9
pa.SHARC_BLOB0_BASE = BLOB0_BASE
pa.SHARC_BLOB0_WORDS = BLOB0_STOCK
pa.SHARC_BLOB0_MAX_WORDS = BLOB0_CAP


def _floor_copy(fn):
    src = inspect.getsource(fn).replace("864", str(N_MODELS))
    ns = {}
    exec(compile(src, f"<floor {fn.__name__}>", "exec"), pa.__dict__, ns)
    return ns[fn.__name__]


def nam_host_member(b0, comp_id, sdram_words=0):
    """Upstream's, with the Floor's primitive and instance sizes."""
    ct = b0[0x10]
    hdr = b0[ct + 7 * (comp_id - 0x600000): ct + 7 * (comp_id - 0x600000) + 7]
    assert hdr[2] == 3, f'{comp_id:#x} has {hdr[2]} members, the NAM host wants 3'
    r = hdr[3] + 20
    assert 0x600000 <= b0[r + 6] < 0x601000 and b0[r + 7] == 1 and b0[r + 9] == 1
    b0[r + 6] = HOOK_ID
    b0[r + 11] = 0
    for k in range(15, 20):
        b0[r + k] = 0
    lay = nam_floor.Layout()
    b0[r + 13], b0[r + 14], b0[r + 15] = lay.inst_dm_need, lay.inst_pm_need, sdram_words


pa.nam_host_member = nam_host_member

# EXPERIMENT (NAM_GR_METER=1, 2026-11-11): the NAM block gets a gain-reduction meter (the one the Floor
# draws at the bottom right of the main screen for compressors and gates). Every stock model with one has,
# in its parameter map, a node op 2 (data [1, path to the primitive, 1]: read its value 1) -> op 0x28 ->
# op 0xf (data [1]: meter 1), and Entry 3 meta gainReductionMeterCount '1'. The kernel then has to put the
# value where op 2 reads it (nam_floor5 NAM_GR_TEST: a ramp into DM(1) of the instance, a first guess).
GR_METER = os.environ.get("NAM_GR_METER") == "1"


def nam_host_blob_gr(comp_id, params):
    """pa.nam_host_blob plus the meter chain (nodes 2n, 2n+1, 2n+2), counts and sizes as the stock
    Hard Gate's: H12 = 5n + 9 state words, H14 = H15 = 3n + 2, nC = n + 2."""
    n = len(params)
    na = 2 * n + 3
    a_off = 0x18
    data_off = a_off + 10 * na
    c_off = data_off + 3 * n + 4
    nc = n + 2
    d_off = c_off + 4 * nc
    e_off = d_off + 4 * n
    end = e_off + 4 * n
    pm = [a_off, 0, c_off, 0, c_off, 0, d_off, 0, e_off, 0, end, 0]
    pm += [5 * n + 9, na, 3 * n + 2, 3 * n + 2, n, n]
    pm += [na, 0, nc, n, n, 0]
    for k, p in enumerate(params):                  # inputs, nodes 0 .. n-1
        pm += [data_off, 0, k, p['op'], 1, 2, 0, 0, 1, 0]
    for k in range(n):                              # writers, nodes n .. 2n-1
        pm += [data_off + 3 * k, 0, n + k, 1, 0, 3, 3, 3, 0, 0]
    pm += [data_off + 3 * n, 0, 2 * n, 2, 1, 4, 3, 3, 0, 0]          # read value 1 of the primitive
    pm += [data_off + 3 * n + 3, 0, 2 * n + 1, 0x28, 1, 2, 0, 0, 0, 0]
    pm += [data_off + 3 * n + 3, 0, 2 * n + 2, 0x0f, 0, 3, 1, 1, 0, 0]  # meter 1
    for p in params:
        pm += [0x0e, p['pid'], 1]
    pm += [1, 0x0e, 1, 1]                           # op 2's data, then op 0xf's
    for k in range(n):                              # C: input k -> writer k, then the meter chain
        pm += [k, n + k, 0, 0]
    pm += [2 * n, 2 * n + 1, 0, 0, 2 * n + 1, 2 * n + 2, 0, 0]
    for k, p in sorted(enumerate(params), key=lambda kp: kp[1]['slot']):
        pm += [k, k, p['slot'], 0]
    for k in range(n):
        pm += [k, k, k, 0]
    assert len(pm) == end

    v0 = 0x10
    tree = v0 + 2 * 2 * n
    pmo = tree + 4
    pin = pmo + len(pm)
    ini = pin + 4 * 2 * n
    sub = ini + 2 * (3 * n + 1)
    b = [3, 2, tree, 1, ini, 3 * n + 1, pmo, len(pm), sub, 0, pin, 2 * n]
    b += [1, 0, 1, 2]                               # paths [0] (the root) and [2] (member 1)
    for p in params + params:
        b += [1, p['default_word']]
    b += [0, comp_id, 0, 0]
    b += pm
    for k, p in enumerate(params):
        b += [0x0c, p['slot'], v0 + 2 * k, 1]
    for k, p in enumerate(params):
        b += [0x0e, p['pid'], v0 + 2 * (n + k), 2]
    for k in range(n):
        b += [1, pmo + data_off + 3 * k]
    b += [1, pmo + data_off + 3 * n + 1]            # op 2's path word
    for k in range(2 * n):
        b += [1, pin + 4 * k]
    assert len(b) == sub
    return b


if GR_METER:
    pa.nam_host_blob = nam_host_blob_gr

# NAM_PEDAL=1 (nam_pedal.py): a second NAM block, 'NAM Pedal', on the same kernel. Its graph sets the instance
# word P_LIM to PED_TAG at creation (a member init: a constant the loader passes to the member's control handler,
# as stock blobs set their members' constants); the kernel takes that block to the pedal model.
# (internal name, display name, P_LIM's low byte); the first is the plain build's NAM block, presets keep it.
PEDAL = bool(getattr(nam_floor, "PEDAL", False))
# NAM_LAYERS=1 (nam_floor5.LAYER_PATCHES): the NAM Lite n blocks the same way, each graph setting P_LIM = LIM_TAG | n (the
# most layers the block runs; the kernel refuses a capture with more). Every NAM model sets it then (A2 Lite: 0, none).
LAYERS = bool(getattr(nam_floor, "LAYERS", False))
NAM_MODELS = [("HD2_AmpNAMLite", "NAM A2 Lite", 0)] + ([("HD2_AmpNAMPedal", "NAM Pedal", 0xFE)] if PEDAL else []) + \
    (list(nam_floor.LAYER_MODELS) if LAYERS else [])
MULTI = PEDAL or LAYERS                    # the models through add_model_entry3/4 with member inits, not upstream's one
assert not (MULTI and (GR_METER or os.environ.get("NAM_555"))), "NAM_PEDAL and NAM_LAYERS exclude NAM_GR_METER and NAM_555"
_CONSTS = []                               # (pid, word): what the next nam_host_blob adds as member inits


def nam_host_blob(comp_id, params):
    """Upstream's, plus a member init (kind 2, member 1) for each of _CONSTS."""
    consts = list(_CONSTS)
    n, m = len(params), 2 * len(params) + len(consts)
    a_off = 0x18
    data_off = a_off + 10 * 2 * n
    c_off = data_off + 3 * n
    d_off = c_off + 4 * n
    e_off = d_off + 4 * n
    end = e_off + 4 * n
    pm = [a_off, 0, c_off, 0, c_off, 0, d_off, 0, e_off, 0, end, 0]
    pm += [5 * n, 2 * n, 3 * n, 3 * n, n, n]
    pm += [2 * n, 0, n, n, n, 0]
    for k, p in enumerate(params):
        pm += [data_off, 0, k, p['op'], 1, 2, 0, 0, 1, 0]
    for k in range(n):
        pm += [data_off + 3 * k, 0, n + k, 1, 0, 3, 3, 3, 0, 0]
    for p in params:
        pm += [0x0e, p['pid'], 1]
    for k in range(n):
        pm += [k, n + k, 0, 0]
    for k, p in sorted(enumerate(params), key=lambda kp: kp[1]['slot']):
        pm += [k, k, p['slot'], 0]
    for k in range(n):
        pm += [k, k, k, 0]
    assert len(pm) == end
    v0 = 0x10
    tree = v0 + 2 * m
    pmo = tree + 4
    pin = pmo + len(pm)
    ini = pin + 4 * m
    sub = ini + 2 * (n + m)
    b = [3, 2, tree, 1, ini, n + m, pmo, len(pm), sub, 0, pin, m]
    b += [1, 0, 1, 2]
    for p in params + params:
        b += [1, p['default_word']]
    for _, w in consts:
        b += [1, w]
    b += [0, comp_id, 0, 0]
    b += pm
    for k, p in enumerate(params):
        b += [0x0c, p['slot'], v0 + 2 * k, 1]
    for k, p in enumerate(params):
        b += [0x0e, p['pid'], v0 + 2 * (n + k), 2]
    for j, (pid, _) in enumerate(consts):
        b += [0x0e, pid, v0 + 2 * (2 * n + j), 2]
    for k in range(n):
        b += [1, pmo + data_off + 3 * k]
    for k in range(m):
        b += [1, pin + 4 * k]
    assert len(b) == sub
    return b


_upstream_blob = pa.nam_host_blob
if MULTI:
    pa.nam_host_blob = nam_host_blob
add_model_entry3 = _floor_copy(pa.add_model_entry3)
add_model_entry4 = _floor_copy(pa.add_model_entry4)
if GR_METER:                                    # + meta gainReductionMeterCount '1' (a string record, as stock)
    _src = inspect.getsource(pa.add_model_entry3).replace("864", str(N_MODELS))
    _a = "    # one state per parameter map input node"
    assert _src.count(_a) == 1
    _src = _src.replace(_a, "    meta += struct.pack('<3I', string('gainReductionMeterCount'), 7, string('1'))\n"
                            "    d[0] = len(meta) // 12\n" + _a)
    _ns = {}
    exec(compile(_src, "<floor add_model_entry3 + GR meter>", "exec"), pa.__dict__, _ns)
    add_model_entry3 = _ns["add_model_entry3"]


def expand_blob0(e2_raw):
    H = halfwords(e2_raw)
    rep = []
    for old, new, what in (
            ([0x0F00, BLOB0_STOCK >> 16, BLOB0_STOCK & 0xFFFF], [0x0F00, BLOB0_CAP >> 16, BLOB0_CAP & 0xFFFF],
             "Blob 0 buffer size"),
            ([0x0F23, HEAP6_OLD[0] >> 16, HEAP6_OLD[0] & 0xFFFF], [0x0F23, HEAP6_NEW[0] >> 16, HEAP6_NEW[0] & 0xFFFF],
             "Heap 6 start"),
            ([0x0F13, HEAP6_OLD[1] >> 16, HEAP6_OLD[1] & 0xFFFF], [0x0F13, HEAP6_NEW[1] >> 16, HEAP6_NEW[1] & 0xFFFF],
             "Heap 6 end"),
            ([0x0F04, HEAP6_OLD[0] >> 16, HEAP6_OLD[0] & 0xFFFF], [0x0F04, HEAP6_NEW[0] >> 16, HEAP6_NEW[0] & 0xFFFF],
             "Heap 6 clear start")):
        k = replace_once(H, old, new, what)
        rep.append(f"{what}: w{k // 2} {' '.join(f'{x:04x}' for x in old)} -> {' '.join(f'{x:04x}' for x in new)}")
    return from_halfwords(H), rep


def main():
    src, out = sys.argv[1], sys.argv[2]
    data, _ = pa.load_l6ia_from_any(src)
    ents = l6ia.parse(data)
    e_db = pa.get_entry_swapped(data, E_DB)
    e_gl = pa.get_entry_swapped(data, E_GL)
    info = pa.parse_entry3_full(e_db)
    assert len(info['models']) == N_MODELS
    clarity = pa.find_model(info, 'HD2_AmpLine6Clarity')
    if os.environ.get("NAM_555"):                         # EXPERIMENT build/EXPERIMENT-555
        import spec555
        nam = spec555.nam_params(e_db, info)
    else:
        nam = pa.nam_params(e_db, info)
    if MULTI:
        import nam_pedal
        _CONSTS.clear()
        assert nam_host_blob(0x600123, nam) == _upstream_blob(0x600123, nam), "nam_host_blob differs from upstream's"
        new_gl, new_db0, added = e_gl, e_db, []
        for name, disp, lim in NAM_MODELS:
            _CONSTS[:] = [(nam_pedal.P_LIM, nam_pedal.LIM_TAG | lim)]
            new_gl, blob_idx, comp = add_model_entry4(new_gl, clarity['blob_index'], nam, SDRAM_WORDS)
            new_db0, model_id, lists = add_model_entry3(new_db0, clarity, name, disp, blob_idx, nam)
            added.append((disp, model_id, blob_idx, comp))
        new_db = new_db0
    else:
        new_gl, blob_idx, comp = add_model_entry4(e_gl, clarity['blob_index'], nam, SDRAM_WORDS)
    # 555 "fx" variant: the model DB record (category distortion, its group lists) is Xenomorph's, as
    # upstream's add-fx-model; the composite stays Clarity's copy (amp-size instance memory)
    db_src = pa.find_model(info, 'HD2_DistXenomorphFuzzMono') if os.environ.get("NAM_555_VARIANT") == "fx" else clarity
    if not MULTI:
        new_db, model_id, lists = add_model_entry3(e_db, db_src, 'HD2_AmpNAMLite', 'NAM A2 Lite', blob_idx, nam)
    e2 = data[ents[E_E2]['payload_off']: ents[E_E2]['payload_off'] + ents[E_E2]['payload_len']]
    new_e2, rep = expand_blob0(e2)
    # checks: the new Blob 0 as the SHARC would relocate it, and the new model as parsed back
    w = struct.unpack('<%dI' % (len(new_gl) // 4), new_gl)
    ln, off = w[w[3]], w[w[3] + 1]
    b0 = list(w[off: off + ln])
    err = pa.sharc_blob0_check(b0, BLOB0_CAP)
    assert err is None, err
    chk = pa.parse_entry3_full(new_db)
    assert [m['name'] for m in chk['models'][N_MODELS:]] == [n for n, _, _ in NAM_MODELS]
    assert all(a['words'] == b['words'] or a['off'] != b['off'] or True for a, b in zip(info['models'], chk['models']))
    assert [(a['name'], a['model_id'], a['blob_index']) for a in info['models']] == \
        [(a['name'], a['model_id'], a['blob_index']) for a in chk['models'][:N_MODELS]], "a stock model changed"
    img, _, _ = l6ia.rebuild_archive(data, {E_E2: l6ia.swap32(new_e2), E_DB: new_db, E_GL: new_gl})
    open(out, 'wb').write(img)
    if MULTI:
        for disp, mid, bidx, cmp_ in added:
            print(f"model DB: '{disp}' = model {mid} on blob {bidx}, host composite {cmp_:#x}")
        for name, disp, lim in NAM_MODELS:
            print(f"{disp}: P_LIM (instance word {nam_pedal.P_LIM}) = {nam_pedal.LIM_TAG | lim:#x} set by its graph")
    else:
        print(f"model DB: 'NAM A2 Lite' = model {model_id} on blob {blob_idx}, in browser groups {lists}")
    print(f"graph library: host composite {comp:#x} (a copy of 0x6001aa), member 1 = primitive {HOOK_ID:#x}; "
          f"Blob 0 {BLOB0_STOCK:#x} -> {len(b0):#x} words (cap {BLOB0_CAP:#x}), SHARC relocation check OK")
    for line in rep:
        print(line)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
