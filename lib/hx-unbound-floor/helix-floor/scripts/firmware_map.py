#!/usr/bin/env python3
"""The firmware map's checks (docs/FIRMWARE_MAP.md, docs/firmware_map.json). No hardware: files only.

  firmware_map.py check                       the map against itself and against the code (no firmware needed)
  firmware_map.py doc                         rewrite the tables in FIRMWARE_MAP.md from the JSON
  firmware_map.py stock  STOCK.hxf [--update] the stock-image facts the map names (segments, hook sites, zero ranges,
                                              no stock code naming our RAM); --update writes the hook sites' hashes
  firmware_map.py measure STOCK.hxf [--update] [MIX ...]
                                              build the main program for the map's reference mixes and compare where
                                              each module lands with what the map records; --update rewrites them

tests/test_firmware_map.py runs all three (the last two only with HX_FLOOR_HXF set). The JSON is the source: when
code and map disagree, find out which is wrong before touching either. A memory overlap froze a Floor on 2026-12-02
(a tool's RAM buffer over Look A's code), so an overlap here is a failure, never a warning.

STOCK.hxf is Line 6's Helix_Floor_v3.80.0_0x7d01f5efb.hxf. Nothing read from it is stored except addresses, sizes
and SHA-256 prefixes.
"""
import hashlib
import itertools
import json
import os
import re
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
FLOOR = os.path.join(ROOT, "helix-floor", "floor")
TOOLS = os.path.join(ROOT, "tools")
MAP = os.path.join(ROOT, "helix-floor", "docs", "firmware_map.json")
STOCK_MD5 = "805caa03e8a30fd6ff7892f32ed5a9f4"
EVIDENCE = ("FLOOR", "EMU", "CODE", "STOCK", "GUESS")
SPACES = ("arm", "sharc", "emmc")
KINDS = ("stock", "zone", "fixed", "floating")
SETTING_STATUS = ("stock", "main", "open-pr", "free")


def h(v):
    return v if isinstance(v, int) else int(v, 16)


def load(path=MAP):
    return json.load(open(path, encoding="utf-8"))


def save(m, path=MAP):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(m, f, indent=1, ensure_ascii=False)
        f.write("\n")


# ---- the map against itself -------------------------------------------------------------------------------------

def shape_problems(m):
    """Missing fields, bad numbers, unknown words."""
    bad = []
    ids = [r.get("id") for r in m["regions"]]
    bad += [f"region id used twice: {i}" for i in sorted({i for i in ids if ids.count(i) > 1})]
    for r in m["regions"]:
        who = f"region {r.get('id')}"
        for k in ("id", "space", "owner", "what", "kind", "evidence"):
            if not r.get(k):
                bad.append(f"{who}: no {k}")
        if r.get("space") not in SPACES:
            bad.append(f"{who}: space {r.get('space')!r}")
        if r.get("kind") not in KINDS:
            bad.append(f"{who}: kind {r.get('kind')!r}")
        if r.get("evidence") not in EVIDENCE:
            bad.append(f"{who}: evidence {r.get('evidence')!r}")
        if r.get("kind") != "floating":
            if "start" not in r or "end" not in r:
                bad.append(f"{who}: no start / end")
            elif not h(r["start"]) < h(r["end"]):
                bad.append(f"{who}: start {r['start']} is not below end {r['end']}")
        if r.get("within") and r["within"] not in ids:
            bad.append(f"{who}: within {r['within']!r} is not a region")
    for k in m["hooks"]:
        who = f"hook {k.get('id')}"
        for f in ("id", "owner", "stock", "becomes", "evidence"):
            if k.get(f) in (None, ""):
                bad.append(f"{who}: no {f}")
        if k.get("evidence") not in EVIDENCE:
            bad.append(f"{who}: evidence {k.get('evidence')!r}")
        if "addr" in k and not re.fullmatch(r"0x[0-9a-fA-F]+", str(k["addr"])):
            bad.append(f"{who}: addr {k['addr']!r} is not a hex address (leave it out and say where in `where`)")
        if "len" in k and not (isinstance(k["len"], int) and k["len"] > 0):
            bad.append(f"{who}: len {k['len']!r}")
        if "addr" not in k and not k.get("where"):
            bad.append(f"{who}: neither addr nor where")
    hid = [k.get("id") for k in m["hooks"]]
    bad += [f"hook id used twice: {i}" for i in sorted({i for i in hid if hid.count(i) > 1})]
    for s in m["settings"]["ids"]:
        if s.get("status") not in SETTING_STATUS:
            bad.append(f"setting {s.get('id')}: status {s.get('status')!r}")
        if s.get("evidence") not in EVIDENCE:
            bad.append(f"setting {s.get('id')}: evidence {s.get('evidence')!r}")
    for s in m["stock_symbols"]:
        if s.get("evidence") not in EVIDENCE:
            bad.append(f"stock symbol {s.get('addr')}: evidence {s.get('evidence')!r}")
    return bad


def parents(r, by_id):
    seen = []
    while r.get("within"):
        r = by_id[r["within"]]
        if r["id"] in seen:
            raise ValueError(f"'within' goes in a circle at {r['id']}")
        seen.append(r["id"])
    return seen


def region_overlap_pairs(regions):
    """-> [(id, id or None, text)]. Two regions of one address space that share an address, where neither is inside
    the other by `within` and they are not alternatives (`alt_group`). Also (id, None, text) for a region that is not
    wholly inside the region it says it is within."""
    by_id = {r["id"]: r for r in regions}
    bad = []
    solid = [r for r in regions if r.get("kind") != "floating"]
    for r in solid:
        if r.get("within"):
            p = by_id[r["within"]]
            if p.get("kind") == "floating":
                bad.append((r["id"], None, f"{r['id']} is within {p['id']}, which has no fixed place"))
            elif p["space"] != r["space"] or not (h(p["start"]) <= h(r["start"]) and h(r["end"]) <= h(p["end"])):
                bad.append((r["id"], None,
                            f"{r['id']} {r['start']}..{r['end']} is not inside {p['id']} {p['start']}..{p['end']}"))
    for space in SPACES:
        rs = sorted((r for r in solid if r["space"] == space), key=lambda r: (h(r["start"]), -h(r["end"])))
        for i, a in enumerate(rs):
            for b in rs[i + 1:]:
                if h(b["start"]) >= h(a["end"]):
                    break
                if a["id"] in parents(b, by_id) or b["id"] in parents(a, by_id):
                    continue
                if a.get("alt_group") and a.get("alt_group") == b.get("alt_group"):
                    continue
                bad.append((a["id"], b["id"], f"{space}: {a['id']} {a['start']}..{a['end']} ({a['owner']}) overlaps "
                            f"{b['id']} {b['start']}..{b['end']} ({b['owner']})"))
    return bad


def region_overlaps(regions):
    return [text for _, _, text in region_overlap_pairs(regions)]


def sited(hooks):
    """The patches with a fixed address. One without `len` counts as its first byte only."""
    return [k for k in hooks if "addr" in k]


def hook_overlap_pairs(hooks):
    """-> [(id, id, text)]. Two patches over the same stock bytes, unless they say they are alternatives
    (`alt_group`) or each names the other in `shares_site_with` (one chains to the other, or checks for it)."""
    bad = []
    hs = sorted(sited(hooks), key=lambda k: h(k["addr"]))
    for i, a in enumerate(hs):
        for b in hs[i + 1:]:
            if h(b["addr"]) >= h(a["addr"]) + a.get("len", 1):
                break
            if a.get("space", "arm") != b.get("space", "arm"):
                continue
            if a.get("alt_group") and a.get("alt_group") == b.get("alt_group"):
                continue
            if b["id"] in a.get("shares_site_with", ()) and a["id"] in b.get("shares_site_with", ()):
                continue
            bad.append((a["id"], b["id"],
                        f"hooks {a['id']} ({a['owner']}) and {b['id']} ({b['owner']}) both patch {b['addr']}"))
    return bad


def hook_overlaps(hooks):
    return [text for _, _, text in hook_overlap_pairs(hooks)]


def overlap_problems(m):
    """Every overlap must be one the map lists in `known_overlaps` (a hazard that is known, explained, and still in
    the code), and every listed one must still be there. Anything else is a failure."""
    found = region_overlap_pairs(m["regions"]) + hook_overlap_pairs(m["hooks"])
    known = {frozenset((k["a"], k["b"])) for k in m.get("known_overlaps", [])}
    bad = [text for a, b, text in found if b is None or frozenset((a, b)) not in known]
    there = {frozenset((a, b)) for a, b, _ in found if b is not None}
    for k in m.get("known_overlaps", []):
        if not (k.get("what") and k.get("fix")):
            bad.append(f"known overlap {k['a']} / {k['b']}: say what it is and what would fix it")
        if frozenset((k["a"], k["b"])) not in there:
            bad.append(f"known overlap {k['a']} / {k['b']} is no longer there: take it off the map's known_overlaps")
    return bad


def setting_clashes(settings):
    """-> (clashes among what is on main, clashes an open pull request would add). A clash: one ID, two owners."""
    def owners(status):
        out = {}
        for s in settings["ids"]:
            if s["status"] in status:
                out.setdefault(s["id"], set()).add(s["owner"])
        return out
    live = owners(("stock", "main"))
    on_main = sorted((i, sorted(o)) for i, o in live.items() if len(o) > 1)
    proposed = []
    for s in settings["ids"]:
        if s["status"] == "open-pr":
            others = (live.get(s["id"], set()) | {x["owner"] for x in settings["ids"]
                                                  if x["status"] == "open-pr" and x["id"] == s["id"]}) - {s["owner"]}
            if others:
                proposed.append({"id": s["id"], "owners": sorted(others | {s["owner"]})})
    uniq = []
    for p in proposed:
        if p not in uniq:
            uniq.append(p)
    return on_main, sorted(uniq, key=lambda p: p["id"])


def message_link(transport):
    """The link a command travels on, whatever words the map uses for it."""
    t = transport.lower()
    if "service 6" in t:
        return "editor service 6"
    if "service 2" in t:
        return "librarian service 2"
    if "vendor request" in t:
        return "usb vendor request"
    if "not usb" in t or "not a usb command" in t:
        return "dsp message"
    if t.startswith("midi"):
        return "midi"
    return " ".join(re.sub(r"\W+", " ", t).split())


HEX = re.compile(r"0x[0-9a-fA-F]+")


def message_keys(msg):
    """-> (keys this row owns, keys it only uses). `0x4f` owns command 0x4f; `0xf0/0xf1` owns both; `0x50/bulk` is a
    mode of command 0x50 and only uses it; an id without a number (`HXMF`) owns itself."""
    link, parts = message_link(msg["transport"]), str(msg["id"]).split("/")
    if all(HEX.fullmatch(p) for p in parts):
        return [(link, int(p, 16)) for p in parts], []
    if HEX.fullmatch(parts[0]) and len(parts) == 2:
        return [], [(link, int(parts[0], 16))]
    return [(link, str(msg["id"]))], []


def message_clashes(messages):
    """One command number on one link with two owners. Stock's commands count as taken: a new command of ours on
    stock's 0x57 is a clash. A mode of a command (`0x50/bulk`) needs that command on the same link. Rows that are not
    on main (open pull requests, run-time tools) are left out."""
    seen, uses, bad = {}, [], []
    for msg in sorted(messages, key=lambda x: x.get("status") != "stock"):
        if msg.get("status", "main") not in ("main", "stock"):
            continue
        owns, used = message_keys(msg)
        uses += [(k, msg) for k in used]
        for key in owns:
            if key in seen and seen[key] != msg["owner"]:
                num = f"{key[1]:#04x}" if isinstance(key[1], int) else key[1]
                bad.append(f"command {num} on the {key[0]} link: {seen[key]} and {msg['owner']}")
            seen.setdefault(key, msg["owner"])
    for key, msg in uses:
        if key not in seen:
            bad.append(f"{msg['id']} is a mode of command {key[1]:#04x} on the {key[0]} link, which the map does not have")
    return bad


# ---- the map against the code -----------------------------------------------------------------------------------

def code_check_problems(m):
    """Each `code_check` names a file and a regular expression whose one group is the constant the map repeats."""
    bad = []
    for kind, items in (("region", m["regions"]), ("hook", m["hooks"]), ("stock symbol", m["stock_symbols"]),
                        ("setting", m["settings"]["ids"])):
        for r in items:
            checks = r.get("code_check")
            for c in ([checks] if isinstance(checks, dict) else checks or []):
                who = f"{kind} {r.get('id') or r.get('addr')}"
                path = os.path.join(ROOT, c["file"])
                if not os.path.exists(path):
                    bad.append(f"{who}: {c['file']} is gone")
                    continue
                text = open(path, encoding="utf-8").read()
                got = re.search(c["regex"], text, re.M)
                if not got:
                    bad.append(f"{who}: {c['regex']!r} no longer matches {c['file']}")
                    continue
                val = int(got.group(1), 0)
                field = c.get("field", {"region": "start", "setting": "id"}.get(kind, "addr"))
                want = (h(r["end"]) - h(r["start"]) if field == "size" else h(r[field])) + c.get("minus", 0)
                if c.get("times"):
                    val *= c["times"]
                if val != want:
                    bad.append(f"{who}: {c['file']} has {val:#x} for its {field}, the map {want:#x}")
    return bad


def floor_sources(exts=(".py", ".s", ".c", ".h")):
    """helix-floor/floor's own sources (no tests, no caches), as (path relative to the root, text)."""
    for base, dirs, names in os.walk(FLOOR):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for n in sorted(names):
            if n.startswith("test_") or not n.endswith(exts):
                continue
            p = os.path.join(base, n)
            yield os.path.relpath(p, ROOT).replace("\\", "/"), open(p, encoding="utf-8", errors="replace").read()


# How our code names a Global Setting ID: a `*_ID = n` / `#define *_ID n` / `#define ID_* n` constant, the DSP meter's
# (id, b"label", address) rows, and a `Setting(n, ...)` row of a settings framework.
SETTING_RES = (re.compile(r"^\s*[A-Z][A-Z0-9_]*_ID\s*=\s*(\d+)\b", re.M),
               re.compile(r"^\s*#define\s+(?:[A-Z0-9_]*_ID|ID_[A-Z0-9_]+)\s+(\d+)\b", re.M),
               re.compile(r"\(\s*(\d+)\s*,\s*b\"[^\"]*\"\s*,\s*0x[0-9a-fA-F]+\s*\)"),
               re.compile(r"\bSetting\(\s*(\d+)\b"))


def settings_in_code():
    """-> {setting ID: {files that name it}}."""
    found = {}
    for path, text in floor_sources():
        for rx in SETTING_RES:
            for got in rx.finditer(text):
                found.setdefault(int(got.group(1)), set()).add(path)
    return found


def setting_code_problems(m, found=None):
    """Every setting ID our code names is a row on main whose `named_in` lists exactly the files that name it; a row
    with `named_in` must still be named there. So a new feature that takes an ID (or a second file that starts using
    one) fails here until the map says who owns it."""
    found = settings_in_code() if found is None else found
    rows = {s["id"]: s for s in m["settings"]["ids"] if s["status"] == "main"}
    bad = []
    for sid, files in sorted(found.items()):
        row = rows.get(sid)
        if not row:
            bad.append(f"setting {sid} is named in {', '.join(sorted(files))} but is not a setting on main in the map")
        elif set(row.get("named_in", ())) != files:
            bad.append(f"setting {sid} ({row['owner']}) is named in {sorted(files)}, the map says "
                       f"{sorted(row.get('named_in', ()))}: check who owns it, then update named_in")
    for sid, row in sorted(rows.items()):
        if row.get("named_in") and sid not in found:
            bad.append(f"setting {sid}: the map says {row['named_in']} name it, no code does")
    return bad


# SDRAM above what stock names: every address literal our build and tools use there must lie in a fixed region of
# the map (a region's end counts). The pictures-in-RAM tool's region spans nearly all of it, so it does not count.
SDRAM_LITERAL_IGNORE = {"ram-art-pics"}
SDRAM_LITERAL_ALLOW = {0x29FE0000: "auto/floor_emmc.py's comment on where the old buffer ended (the 2026-12-02 freeze)"}


def sdram_literal_problems(m):
    by_id = {r["id"]: r for r in m["regions"]}
    low = h(by_id["sdram-top"]["start"])
    spans = [(h(r["start"]), h(r["end"])) for r in m["regions"] if r["space"] == "arm" and
             r.get("kind") in ("fixed", "stock") and "start" in r and r["id"] not in SDRAM_LITERAL_IGNORE]
    seen = {}
    for path, text in floor_sources():
        for got in re.finditer(r"\b0x(29[0-9a-fA-F]{6})\b", text):
            a = int(got.group(1), 16)
            if a >= low and a not in SDRAM_LITERAL_ALLOW and not any(s <= a <= e for s, e in spans):
                seen.setdefault(a, set()).add(path)
    return [f"{a:#x} in {', '.join(sorted(p))} lies in no region of the map: add the region (or say why not)"
            for a, p in sorted(seen.items())]


def input_sizes(m):
    return {p: os.path.getsize(os.path.join(ROOT, p)) for p in m["measured"].get("inputs", {})}


def input_problems(m):
    """The reference mixes were measured with these module files. One that changed size moves what comes after it,
    and only the firmware test would see that: re-measure."""
    bad = []
    for p, want in m["measured"].get("inputs", {}).items():
        if not os.path.exists(os.path.join(ROOT, p)):
            bad.append(f"{p} is gone: re-measure (firmware_map.py measure STOCK.hxf --update)")
        elif os.path.getsize(os.path.join(ROOT, p)) != want:
            bad.append(f"{p} is {os.path.getsize(os.path.join(ROOT, p))} bytes, the reference mixes were measured with "
                       f"{want}: re-measure (firmware_map.py measure STOCK.hxf --update)")
    return bad


FLAG_RE = re.compile(r"""environ(?:\.get|\.pop)?[\[(]\s*["']((?:NAM|LOOK|HX)_[A-Z0-9_]+)["']""")


def flags_in_code():
    """Every NAM_* / LOOK_* / HX_* environment name the build and its tools read."""
    found = {}
    dirs = [os.path.join(ROOT, "helix-floor"), os.path.join(ROOT, "tools")]
    files = [os.path.join(ROOT, "build.py")]
    for d in dirs:
        for base, _, names in os.walk(d):
            files += [os.path.join(base, n) for n in names if n.endswith(".py")]
    me = os.path.abspath(__file__)
    for f in files:
        if os.path.abspath(f) == me:
            continue
        text = open(f, encoding="utf-8", errors="replace").read()
        for name in FLAG_RE.findall(text):
            found.setdefault(name, set()).add(os.path.relpath(f, ROOT).replace("\\", "/"))
        for name in re.findall(r"""os\.environ\[["']((?:NAM|LOOK|HX)_[A-Z0-9_]+)["']\]""", text):
            found.setdefault(name, set()).add(os.path.relpath(f, ROOT).replace("\\", "/"))
    return found


def flag_problems(m):
    code = flags_in_code()
    listed = {f["name"] for f in m["flags"]}
    bad = [f"flag {n} is read in {', '.join(sorted(code[n]))} but is not in the map" for n in sorted(set(code) - listed)]
    bad += [f"flag {n} is in the map but no code reads it" for n in sorted(listed - set(code))
            if not next(f for f in m["flags"] if f["name"] == n).get("set_by")]
    return bad


def measured_problems(m):
    """What the map records about the reference mixes: every module inside its zone, no two sharing a byte, and the
    recorded room equal to what the recorded addresses give."""
    bad = []
    by_id = {r["id"]: r for r in m["regions"]}
    zones = m["measured"]["zones"]
    for mix, rec in m["measured"]["mixes"].items():
        if "segments" not in rec:
            bad.append(f"mix {mix}: not measured yet (firmware_map.py measure STOCK.hxf --update)")
            continue
        spans = sorted((h(p["start"]), h(p["end"]), p["module"]) for p in rec["placements"])
        for (a0, a1, an), (b0, b1, bn) in zip(spans, spans[1:]):
            if b0 < a1:
                bad.append(f"mix {mix}: {an} {a0:#x}..{a1:#x} overlaps {bn} {b0:#x}..{b1:#x}")
        for s, e, name in spans:
            if not any(h(by_id[z]["start"]) <= s and e <= h(by_id[z]["end"]) for z in zones):
                bad.append(f"mix {mix}: {name} {s:#x}..{e:#x} is in none of the zones {zones}")
        cave, tail = by_id[zones[0]], by_id[zones[1]]
        seg0_end, seg1_end = (h(a) + h(n) for a, n in rec["segments"][:2])
        if rec["cave_free"] != h(cave["end"]) - seg0_end:
            bad.append(f"mix {mix}: cave_free {rec['cave_free']}, the segments say {h(cave['end']) - seg0_end}")
        look = h(by_id[m["measured"]["look_a_first"]]["start"])
        if rec["before_look_a"] != look - seg1_end:
            bad.append(f"mix {mix}: before_look_a {rec['before_look_a']}, the segments say {look - seg1_end}")
        if rec["look_a_fits"] != (seg1_end <= look):
            bad.append(f"mix {mix}: look_a_fits {rec['look_a_fits']}, but segment 1 ends at {seg1_end:#x}")
        if seg0_end > h(cave["end"]) or seg1_end > h(tail["end"]):
            bad.append(f"mix {mix}: a segment runs past its memory bank")
    return bad


def check(m=None):
    m = m or load()
    bad = shape_problems(m)
    if bad:
        return bad                     # (the rest assumes the shape)
    bad += overlap_problems(m)
    on_main, proposed = setting_clashes(m["settings"])
    bad += [f"setting {i} has two owners on main: {', '.join(o)}" for i, o in on_main]
    if proposed != m["settings"]["known_clashes"]:
        bad.append(f"open pull requests' setting clashes are {proposed}, the map lists {m['settings']['known_clashes']}")
    bad += message_clashes(m["messages"]) + code_check_problems(m) + flag_problems(m) + measured_problems(m)
    bad += setting_code_problems(m) + sdram_literal_problems(m) + input_problems(m)
    return bad


# ---- the map against the stock image ----------------------------------------------------------------------------

def tool_path():
    for p in (TOOLS, FLOOR):
        if p not in sys.path:
            sys.path.insert(0, p)


def stock_entry0(hxf_path):
    """Entry 0 of the stock file -> (bytes, [(address, length, file offset)])."""
    tool_path()
    import patch_amp as pa
    raw = open(hxf_path, "rb").read()
    assert hashlib.md5(raw).hexdigest() == STOCK_MD5, "not the stock Helix Floor 3.80.0 file"
    data, _ = pa.load_l6ia_from_any(hxf_path)
    e0 = pa.get_entry_swapped(data, 0)
    segs, off = [], 0x34
    for _ in range(struct.unpack_from("<I", e0, 16)[0]):
        n, dst, nxt = struct.unpack_from("<3I", e0, off)
        segs.append((dst, n, off + 12))
        off = nxt
    return e0, segs


class Stock:
    def __init__(self, hxf_path):
        self.e0, self.segs = stock_entry0(hxf_path)

    def rd(self, va, n):
        for d, l, f in self.segs:
            if d <= va and va + n <= d + l:
                return self.e0[f + va - d:f + va - d + n]
        return None

    def sha(self, va, n):
        b = self.rd(va, n)
        return None if b is None else hashlib.sha256(b).hexdigest()[:16]

    def named_addresses(self, not_code=()):
        """Every address the code loads from a literal pool or builds with movw/movt -> {address: first site}. A linear
        sweep: an address worked out at run time is not seen, and a few data words are read as code. Sites inside
        `not_code` ranges (data that would decode as instructions) are left out."""
        skip = [(h(lo), h(hi)) for lo, hi in not_code]
        import capstone
        md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB + capstone.CS_MODE_MCLASS)
        md.skipdata = True
        out = {}
        for d, l, f in self.segs:
            code, movw = self.e0[f:f + l], {}
            for i in md.disasm(code, d):
                mn, ops = i.mnemonic, i.op_str
                if any(lo <= i.address < hi for lo, hi in skip):
                    continue
                if mn.startswith("ldr") and "[pc" in ops and "]" in ops:
                    try:
                        la = ((i.address + 4) & ~3) + int(ops.split("#")[1].split("]")[0], 0)
                    except (IndexError, ValueError):
                        continue
                    if d <= la <= d + l - 4:
                        out.setdefault(struct.unpack_from("<I", code, la - d)[0], i.address)
                elif mn == "movw" and ", #" in ops:
                    r, v = ops.split(", #")
                    movw[r] = (int(v, 0), i.address)
                elif mn == "movt" and ", #" in ops:
                    r, v = ops.split(", #")
                    if r in movw and i.address - movw[r][1] <= 12:
                        out.setdefault((int(v, 0) << 16) | movw[r][0], movw[r][1])
                    movw.pop(r, None)
        return out


def stock_problems(m, hxf_path, update=False, sweep=True):
    st = Stock(hxf_path)
    bad = []
    s = m["stock"]
    if hashlib.md5(st.e0).hexdigest() != s["entry0_md5"]:
        bad.append("Entry 0's MD5 is not the map's")
    want = [(h(x["start"]), h(x["end"]) - h(x["start"])) for x in s["segments"]]
    if [(d, n) for d, n, _ in st.segs] != want:
        bad.append(f"stock segments {[(hex(d), hex(n)) for d, n, _ in st.segs]} are not the map's")
    for w in s["words"]:                                   # words in stock literal pools that fix a range the map names
        got = st.rd(h(w["addr"]), 4)
        if got is None or struct.unpack("<I", got)[0] != h(w["value"]):
            bad.append(f"word at {w['addr']} is not {w['value']} ({w['what']})")
    for r in m["regions"]:                                 # our RAM must not be part of the stock image
        if r["space"] == "arm" and r.get("stock_unmapped"):
            for d, n, _ in st.segs:
                if h(r["start"]) < d + n and d < h(r["end"]):
                    bad.append(f"region {r['id']} overlaps the stock segment at {d:#x}")
    for k in m["hooks"]:
        if k.get("space", "arm") != "arm" or k.get("not_in_stock_image") or "addr" not in k or "len" not in k:
            continue
        got = st.sha(h(k["addr"]), k["len"])
        if got is None:
            bad.append(f"hook {k['id']}: {k['addr']} is not inside the stock main program")
        elif update:
            k["stock_sha"] = got
        elif k.get("stock_sha") != got:
            bad.append(f"hook {k['id']}: the stock bytes at {k['addr']} hash to {got}, the map has {k.get('stock_sha')}")
    for y in m["stock_symbols"]:
        if (y.get("space", "arm") != "arm" or y.get("kind") == "register" or y.get("runtime")
                or not str(y.get("addr", "")).startswith("0x")):          # "+0xa88": a field offset, not an address
            continue
        if st.rd(h(y["addr"]) & ~1, 2) is None:
            bad.append(f"stock symbol {y['name']} {y['addr']} is not inside the stock main program")
    if sweep:
        named = st.named_addresses(s.get("not_code", ()))
        for r in m["regions"]:
            if r["space"] == "arm" and r.get("stock_names_none"):
                hits = sorted(v for v in named if h(r["start"]) <= (v & ~1) < h(r["end"]))
                if hits:
                    bad.append(f"stock code names {', '.join(hex(v) for v in hits[:6])} inside {r['id']} "
                               f"(first at {named[hits[0]]:#x})")
        top = max(v for v in named if h(s["sdram_static_top"]["below"]) > v >= h(s["sdram_static_top"]["above"])
                  and named[v] >= h(s["sdram_static_top"]["code_from"]))
        if top != h(s["sdram_static_top"]["value"]):
            bad.append(f"the highest SDRAM address stock code names is {top:#x}, the map says "
                       f"{s['sdram_static_top']['value']}")
    return bad


# ---- where each module lands, by building -----------------------------------------------------------------------

MODEL_KEYS = ("NAM_KERNEL", "NAM_MAX_BLOCKS", "NAM_DIAG", "NAM_PAIR", "NAM_NOSENT", "NAM_LB_B0", "NAM_PEDAL",
              "NAM_LAYERS", "NAM_DSP_COST")
NAMES = os.path.join(ROOT, "helix-floor", "names", "real_names.csv")


def run(args, env):
    clean = {k: v for k, v in os.environ.items() if not k.startswith("NAM_")}
    r = subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True, cwd=ROOT,
                       env={**clean, "PYTHONUTF8": "1", **env})
    if r.returncode:
        raise RuntimeError((r.stdout + r.stderr)[-3000:])
    return r.stdout


def place(src, look):
    """(runs in its own process, with the mix's environment) stage_main's Entry 0 for the staged image `src`, and where
    each module went. Follows stage_main.main(); `look` adds Look A as stage_look does."""
    tool_path()
    import patch_amp as pa
    import stage_main as sm
    import arm_guards
    import focus_emmc
    data, _ = pa.load_l6ia_from_any(src)
    db = pa.parse_entry3_full(pa.get_entry_swapped(data, sm.E_DB))
    src_ni = pa.find_model(db, "HD2_AmpLine6Clarity")["words"][2]
    nam = pa.find_model(db, sm.NAME)
    extras = [(pa.find_model(db, x[0])["words"][2], x[1], x[2], x[3]) for x in sm.EXTRAS]
    names = None
    if os.environ.get("NAM_NAMES"):
        import csv
        names = {pa.find_model(db, r["internal"])["words"][2]: r["real_name"]
                 for r in csv.DictReader(open(os.environ["NAM_NAMES"], encoding="utf-8"))}
    e0 = pa.get_entry_swapped(data, sm.E_MAIN)
    new0, _, _, addrs = sm.build_e0(e0, src_ni, nam["words"][2], len(nam["params"]), None, names, extras)
    a1, a2, la, ca, cb, tcode, mirror, meter, fe, ck, ui, filt, hole = addrs
    im = sm.Image(new0)
    ends = [im.u32(sm.TAB1_END_PTR), a2 + 44 * pa._decode_thumb_movw(im.rd(sm.TAB2_CNT_INSN, 4))[1]]
    ends += [va + 48 * cnt for _, cnt, va in la]
    out = [("guard-hook", sm.CAVE, len(arm_guards.build().assemble())),
           ("model-tables", min([a1, a2] + [va for _, _, va in la]), None),
           ("ir-title", ca, len(tcode))]
    out[1] = (out[1][0], out[1][1], max(ends) - out[1][1])
    if hole:
        out.append(("tables-hole", hole[0], hole[1] - hole[0]))
    for name, mod in (("screen-mirror", mirror), ("dsp-meter", meter), ("ir-filter", filt)):
        if mod:
            out.append((name, mod[0], len(mod[1])))
    if fe:
        out.append(("focus-view-reader", focus_emmc.VA, len(fe[0])))
    if ck:
        out.append(("clk-stop", ck[0], len(ck[1])))
    if ui:
        out.append(("unbound-info", ui[0], len(ui[1])))
    res = {"segments": [[hex(d), hex(n)] for _, _, n, d, _ in sm.segments(new0)],
           "placements": [{"module": n, "start": hex(s), "end": hex(s + size)} for n, s, size in sorted(out, key=lambda x: x[1])],
           "look": None}
    if look:
        import stage_look
        try:
            _, info = stage_look.add(new0, sm.live_addresses(addrs))
            res["look"] = {"fits": True, "segments": [[hex(d), hex(n)] for d, n in info["segments"]]}
        except SystemExit as e:
            res["look"] = {"fits": False, "refusal": str(e)}
    print(json.dumps(res))


def measure(m, hxf_path, only=None, work=None):
    """-> {mix: what this checkout builds}, in the shape of the map's measured.mixes."""
    assert hashlib.md5(open(hxf_path, "rb").read()).hexdigest() == STOCK_MD5, "not the stock Helix Floor 3.80.0 file"
    by_id = {r["id"]: r for r in m["regions"]}
    cave_end = h(by_id[m["measured"]["zones"][0]]["end"])
    look_at = h(by_id[m["measured"]["look_a_first"]]["start"])
    tmp = work or tempfile.mkdtemp(prefix="fwmap_")
    s0, s1 = os.path.join(tmp, "s0.l6ia"), os.path.join(tmp, "s1.l6ia")
    run([os.path.join(TOOLS, "hxf.py"), "unpack", hxf_path, s0], {})
    run([os.path.join(FLOOR, "stage_slots2.py"), s0, s1], {})
    staged, out = {}, {}
    for mix, rec in m["measured"]["mixes"].items():
        if only and mix not in only:
            continue
        env = {k: (NAMES if k == "NAM_NAMES" else v) for k, v in rec["env"].items()}
        menv = {k: v for k, v in env.items() if k in MODEL_KEYS}
        key = json.dumps(menv, sort_keys=True)
        if key not in staged:
            staged[key] = os.path.join(tmp, f"s2_{len(staged)}.l6ia")
            run([os.path.join(FLOOR, "stage_model.py"), s1, staged[key]], menv)
        got = json.loads(run([os.path.abspath(__file__), "_place", staged[key], "1" if rec["look_a"] else "0"],
                             env).strip().splitlines()[-1])
        seg0_end, seg1_end = (h(a) + h(n) for a, n in got["segments"][:2])
        out[mix] = {"env": rec["env"], "look_a": rec["look_a"], "segments": got["segments"],
                    "placements": got["placements"], "cave_free": cave_end - seg0_end,
                    "before_look_a": look_at - seg1_end, "look_a_fits": seg1_end <= look_at}
        if rec["look_a"]:
            assert got["look"]["fits"] == out[mix]["look_a_fits"], (mix, got["look"])
            if got["look"]["fits"]:
                out[mix]["segments_with_look_a"] = got["look"]["segments"]
        for k in ("note",):
            if k in rec:
                out[mix][k] = rec[k]
    return out


def measure_problems(m, built):
    bad = []
    for mix, got in built.items():
        rec = m["measured"]["mixes"][mix]
        for k in ("segments", "placements", "cave_free", "before_look_a", "look_a_fits", "segments_with_look_a"):
            if rec.get(k) != got.get(k):
                bad.append(f"mix {mix}: {k} is now {got.get(k)}, the map has {rec.get(k)}")
    return bad


# ---- the document's tables ---------------------------------------------------------------------------------------
# FIRMWARE_MAP.md carries tables made from this file between `<!-- TABLE: name -->` and `<!-- END TABLE -->`.
# `firmware_map.py doc` rewrites them; the test fails while they differ from what the JSON gives.

DOC = os.path.join(ROOT, "helix-floor", "docs", "FIRMWARE_MAP.md")
TAG = {"FLOOR": "Floor", "EMU": "emulator", "CODE": "code", "STOCK": "stock", "GUESS": "guess"}


def sure(v):
    return TAG.get(v) or cell(v, 70)


def cell(v, n=170):
    if isinstance(v, bool):
        v = "yes" if v else "no"
    elif isinstance(v, (list, tuple)):
        v = ", ".join(str(x) for x in v)
    elif isinstance(v, dict):
        v = ", ".join(f"{k} {x}" for k, x in v.items())
    t = " ".join(str("" if v is None else v).split()).replace("|", "\\|")
    if len(t) > n:
        cut = t[:n]
        dot = cut.rfind(". ")
        t = cut[:dot + 1] if dot > n // 2 else cut.rsplit(" ", 1)[0] + " …"
    return t


def table(head, rows):
    out = ["| " + " | ".join(head) + " |", "|" + "|".join("---" for _ in head) + "|"]
    out += ["| " + " | ".join(cell(c) for c in r) + " |" for r in rows]
    return out


def size(r):
    n = h(r["end"]) - h(r["start"])
    unit = {"arm": "B", "sharc": "words", "emmc": "sectors"}[r["space"]]
    return f"{n:,} {unit}" if n < 10240 or unit != "B" else f"{n // 1024:,} KB"


def region_rows(m, space):
    by_id = {r["id"]: r for r in m["regions"]}
    rs = [r for r in m["regions"] if r["space"] == space and r.get("kind") != "floating"]
    rs.sort(key=lambda r: (h(r["start"]), -h(r["end"])))
    flo = [r for r in m["regions"] if r["space"] == space and r.get("kind") == "floating"]
    rows = []
    for r in rs + flo:
        depth = len(parents(r, by_id))
        rng = f"`{r['start']}..{r['end']}`" if "start" in r else "(moves)"
        rows.append(["· " * depth + f"`{r['id']}`", rng, size(r) if "start" in r else "", r["owner"],
                     cell(r.get("when", ""), 60), r["what"], sure(r["evidence"])])
    return table(["Region", "Range", "Size", "Owner", "When", "What", "Sure"], rows)


def hook_rows(hooks):
    rows = []
    for k in sorted(hooks, key=lambda k: (k.get("space", "arm"), h(k["addr"]) if "addr" in k else 1 << 40)):
        site = f"`{k['addr']}`" if "addr" in k else k.get("where", "")
        if k.get("space", "arm") != "arm":
            site = f"{k['space']}: {site}"
        chk = "hash" if k.get("stock_sha") else ("—" if k.get("not_in_stock_image") or "addr" not in k else "")
        rows.append([site, k.get("len", k.get("len_note", "")), k["owner"], k["stock"], k["becomes"],
                     k.get("installed", ""), sure(k["evidence"]), chk])
    return table(["Site", "Bytes", "Owner", "Stock has", "Becomes", "Put in at", "Sure", "Stock checked"], rows)


def t_measured2(m):
    rows = []
    for name, r in m["measured"]["mixes"].items():
        if "segments" not in r:
            rows.append([f"`{name}`", r["note"], "", "", "not measured"])
            continue
        fits = "not asked" if not r["look_a"] else ("fits" if r["look_a_fits"] else "**does not fit**")
        rows.append([f"`{name}`", r["note"], f"{r['cave_free']:,}", f"{r['before_look_a']:,}", fits])
    return table(["Mix", "What", "Seg0 cave bytes free", "Bytes left before Look A's header", "Look A"], rows)


def t_placements(m):
    rows = []
    for name, r in m["measured"]["mixes"].items():
        for x in r.get("placements", []):
            rows.append([f"`{name}`", x["module"], f"`{x['start']}..{x['end']}`", f"{h(x['end']) - h(x['start']):,}"])
    return table(["Mix", "Module", "Range", "Bytes"], rows)


def t_settings(m):
    rows = [[s["id"], s.get("name", ""), s["owner"], s["status"], s.get("values", ""), s.get("stored", ""),
             sure(s["evidence"])] for s in m["settings"]["ids"] if s["status"] != "stock"]
    stock = [s for s in m["settings"]["ids"] if s["status"] == "stock"]
    out = table(["ID", "Name", "Owner", "Status", "Values", "Stored", "Sure"], rows)
    out += ["", f"The other {len(stock)} rows (Line 6's own settings, IDs 0..136 and the label tables) are in "
                "`firmware_map.json` under `settings.ids`."]
    out += ["", "Clashes open pull requests would add (the check requires this list to be exact):", ""]
    out += table(["ID", "Claimed by"], [[c["id"], c["owners"]] for c in m["settings"]["known_clashes"]])
    return out


def t_known_overlaps(m):
    return table(["One", "Other", "What happens", "What would fix it"],
                 [[f"`{k['a']}`", f"`{k['b']}`", k["what"], k["fix"]] for k in m["known_overlaps"]])


def t_symbols(m, owners=None):
    rows = []
    for y in sorted(m["stock_symbols"], key=lambda y: (y.get("space", "arm"), str(y["addr"]))):
        if owners and (not set(y.get("used_by", [])) & owners or y.get("kind") != "function"):
            continue
        rows.append([f"`{y['addr']}`", y["name"], y.get("kind", ""), y["what"], y.get("used_by", []),
                     sure(y["evidence"])])
    return table(["Address", "Name", "Kind", "What", "Used by", "Sure"], rows)


TABLES = {
    "regions-arm": lambda m: region_rows(m, "arm"),
    "regions-sharc": lambda m: region_rows(m, "sharc"),
    "regions-emmc": lambda m: region_rows(m, "emmc"),
    "measured": t_measured2,
    "placements": t_placements,
    "known-overlaps": t_known_overlaps,
    "hooks": lambda m: hook_rows([k for k in m["hooks"] if k.get("status") != "open-pr"]),
    "hooks-open-pr": lambda m: hook_rows([k for k in m["hooks"] if k.get("status") == "open-pr"]),
    "hooks-look-a": lambda m: hook_rows([k for k in m["hooks"] if k["owner"] == "look-a"]),
    "stock-symbols-ui": lambda m: t_symbols(m, {"look-a", "screen-mirror", "dsp-meter", "focus-view"}),
    "stock-symbols": t_symbols,
    "screens": lambda m: table(["Screen", "How stock's view is recognised", "Hook", "What is drawn", "Sure"],
                               [[x["screen"], x["stock_identity"], x["hook"], x["what_is_drawn"],
                                 sure(x["evidence"])] for x in m["screens"]]),
    "settings": t_settings,
    "messages": lambda m: table(["Command", "Link", "Name", "Owner", "Status", "Request", "Answer", "Sure"],
                                [[f"`{x['id']}`", x["transport"], x["name"], x["owner"], x.get("status", ""),
                                  x["request"], x["answer"], sure(x["evidence"])] for x in m["messages"]]),
    "archive-entries": lambda m: table(["Entry", "What", "Processor", "Stock size", "Changed by"],
                                       [[x["entry"], x["what"], x["processor"], x["stock_size"], x["changed_by"]]
                                        for x in m["archive_entries"]]),
    "stages": lambda m: table(["Order", "Script", "Entries changed", "What", "Self-checks", "In the builder"],
                              [[x["order"], x["script"], x["entry_changed"], x["what"], x["self_checks"],
                                x["in_builder"]] for x in m["stages"]]),
    "flags": lambda m: table(["Flag", "Group", "Default", "What", "Needs", "Read at", "Offline", "On a Floor"],
                             [[f"`{x['name']}`", x["group"], x["default"], x["what"], x["needs"], x["read_at"],
                               x["offline_evidence"], x["floor_evidence"]] for x in m["flags"]]),
    "builder-mixes": lambda m: table(["Letters", "Reference MD5", "Marked tested"],
                                     [[x["mix"] or "(none)", f"`{x['reference_md5']}`", x["tested_mark"]]
                                      for x in m["builder_mixes"]]),
    "floor-builds": lambda m: table(["Build", "Flags", "MD5", "Date", "Whose Floor", "Outcome", "Source"],
                                    [[x["name"], x["flags"], x["md5"], x["date"], x["whose_floor"], x["outcome"],
                                      x["source"]] for x in m["floor_builds"]]),
}
MARK = re.compile(r"<!-- TABLE: ([a-z0-9-]+) -->\n(?:.*?\n)?<!-- END TABLE -->\n|<!-- TABLE: ([a-z0-9-]+) -->\n", re.S)


def render_doc(m, text):
    bad = []

    def sub(mo):
        name = mo.group(1) or mo.group(2)
        if name not in TABLES:
            bad.append(f"FIRMWARE_MAP.md names a table {name!r} the tool does not make")
            return mo.group(0)
        return f"<!-- TABLE: {name} -->\n" + "\n".join(TABLES[name](m)) + "\n<!-- END TABLE -->\n"
    return MARK.sub(sub, text), bad


def doc_problems(m, path=DOC):
    if not os.path.exists(path):
        return [f"{os.path.relpath(path, ROOT)} is missing"]
    text = open(path, encoding="utf-8").read()
    new, bad = render_doc(m, text)
    if new != text:
        bad.append("FIRMWARE_MAP.md's tables are not what firmware_map.json gives: run firmware_map.py doc")
    return bad


def main():
    a = sys.argv[1:]
    if a[:1] == ["_place"]:
        return place(a[1], a[2] == "1")
    m = load()
    if a[:1] == ["check"]:
        bad = check(m) + doc_problems(m)
    elif a[:1] == ["doc"]:
        text, bad = render_doc(m, open(DOC, encoding="utf-8").read())
        with open(DOC, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    elif a[:1] == ["stock"] and len(a) >= 2:
        bad = stock_problems(m, a[1], update="--update" in a)
        if "--update" in a:
            save(m)
    elif a[:1] == ["measure"] and len(a) >= 2:
        only = [x for x in a[2:] if not x.startswith("--")]
        built = measure(m, a[1], only)
        if "--update" in a:
            m["measured"]["mixes"].update(built)
            m["measured"]["inputs"] = input_sizes(m)
            save(m)
            bad = []
        else:
            bad = measure_problems(m, built)
        for mix, r in built.items():
            print(f"{mix:10s} cave free {r['cave_free']:5d}   before Look A {r['before_look_a']:5d}   "
                  f"Look A {'fits' if r['look_a_fits'] else 'DOES NOT FIT'}" + ("" if r["look_a"] else " (not asked for)"))
    else:
        sys.exit(__doc__)
    for line in bad:
        print("PROBLEM:", line)
    print("firmware map:", "OK" if not bad else f"{len(bad)} problem(s)")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
