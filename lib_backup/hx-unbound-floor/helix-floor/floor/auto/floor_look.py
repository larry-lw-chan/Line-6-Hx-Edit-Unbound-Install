"""Send every picture to the Floor once, then change its look in seconds: the tool behind HX Edit Unbound's "Send to Floor".

  floor_look.py send --input store.json --record FILE [--look-a | --no-look-a] [--json]
        the whole store in one go: every gear picture once, see-through (bit 15, docs/PICTURE_STORE.md "See-through gear"),
        so one picture sits on any background; every background in the scenes folder; every NAM capture picture of the
        capture set (nam.set) and each slot's own picture, as Focus View pictures and chain icons; the chain icons; the
        per-preset scene table (all 1016 entries, so any preset can get its own scene later). The old store's headers are cleared
        first and the new ones written last, so a half-written store is never read. Every piece is checked in the Floor's
        RAM before it goes to the eMMC; at the end the headers and a sample of pictures and backgrounds are read back.
        Stopped (Cancel: the file RECORD.cancel, checked between pieces; or a lost USB link), the same command goes on where
        it stopped, as long as the plan is the same (RECORD.partial holds it). Done: RECORD says what is on the Floor.
        A restart of the Floor shows the new store (the firmware reads the headers once).
  floor_look.py look --input store.json --record FILE [--json]
        the look only: which background each kind of block (set A), the theme pack (set B), set A or B (backgrounds.mode)
        and each stored preset ("stored") shows, and which capture picture each NAM capture slot shows (nam.slots: the
        slot tables of the picture and icon stores; only the slots listed change, null takes a slot's picture off). Written to the eMMC headers (a few sectors) and, when Focus View and
        the chain icons have read the stores already, into their RAM copies, so the Floor changes at the next paint: no
        restart, no firmware change. A changed slot table also rewrites the manifest's slots and RECORD.
        A scene that is not on the Floor yet: nothing is written, exit 3 (send again), with `missing`. A capture picture
        that is not: that slot keeps what it shows, the rest of the look goes on, and the look event says
        `missing_captures` (send again for those).
  floor_look.py plan --input store.json [--look-a | --no-look-a] [--json]
        what a send would write (pieces, MB, pictures, backgrounds), without a Floor.
  floor_look.py status [--record FILE] [--backfill] [--full] [--json]
        what the Floor holds: its manifest (what the last finished send put there: auto/floor_manifest.py), the picture
        store, icons, scene table, whether they are the ones RECORD says were sent, and what the firmware says of itself.
        Fast, for HX Edit Unbound's every start: a firmware with the identify query (unbound_info.py, editor command 0x4f
        with the "mf" key) answers in one request; otherwise the eMMC is read through the poke with one peek window (a few
        seconds; no developer file needed). --full: always the eMMC, and Focus View's RAM copy too.
        --backfill: a Floor with pictures but no manifest (sent before manifests) gets one, from RECORD when its
        pictures_sha is the store's, else from the store's header alone (an eMMC write of 8 sectors; needs the developer file).

The RAM it writes: the store header's look bytes at 0x29900000 (m4/focus_emmc.s HDR: the background slots and mode, the
capture slot table at +1792), the scene table at 0x29902000 (STB), the icon store's capture slot table at 0x29A00000 + 1920
(m4/focus_emmc.s TBL), plus floor_emmc.py's buffer (0x29F20000..0x29F60000, below Look A at 0x29F60000). Look A's own change to the RAM
header (its 248 background rows, look_boot.c background()) is never written over. HX Edit must be closed (one USB link).
A send's last step writes the manifest (8 sectors at 0x45fff0, cleared first with the headers).
Exit codes: 0 done, 1 error, 2 cancelled, 3 a scene is not on the Floor, 4 the Floor's store is not the recorded one.
--json: one JSON object a line on stdout ({"event": "progress" | "done" | "look" | "status" | "cancelled" | "error", ...}).
"""
import hashlib
import json
import os
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
FLOOR = os.environ.get("NAM_FLOOR_DIR", os.path.dirname(HERE))
sys.path.insert(0, FLOOR)
import floor_emmc_art as fea  # noqa: E402
import floor_info  # noqa: E402
import floor_manifest as fm  # noqa: E402
import store_input  # noqa: E402

FORMAT = 1
HDR = 0x29900000                # m4/focus_emmc.s HDR: the RAM copy of the store header (read once, at the first paint)
STB = 0x29902000                # m4/focus_emmc.s STB: the RAM copy of the scene table
BG_SLOTS = 2072                 # header: set A's u8 slot[preset id] (bg_store.section: BG_HDR + 24)
BG_MODE = 2064                  # header: u16 mode, 0 set A, 1 set B
LOOK_A_ROWS_AT = 2062           # header: u16 rows (Look A changes the RAM copy to 248): never written by this tool
FULL_N = 1016                   # the scene table's entries (bg_store.STORED_MAX)
PICTURES_END = 2048             # header bytes before the background section: pictures, maps and NAM table (a send changes them)
SLOTS = 1792                    # header: u16 picture[128] by capture slot (floor_manifest.SLOTS_AT); +1784 the NAM block's id + 1
ICON_RAM = 0x29A00000           # m4/focus_emmc.s TBL: the RAM copy of the icon store header (read at the first chain paint)
ICON_SLOTS = 1920               # icon store header: u16 picture[128] by capture slot; +1912 the NAM block's preset id

JSON_OUT = False


class Stop(Exception):
    def __init__(self, code, message, **extra):
        super().__init__(message)
        self.code, self.extra = code, extra


def say(event, text="", **data):
    if JSON_OUT:
        print(json.dumps(dict(event=event, message=text, **data)), flush=True)
    elif text:
        print(text, flush=True)


# ---- the plan: everything a send writes, in order --------------------------------------------------------------------

def scene_names(inp):
    """The scenes in store order: the assignment's, a theme pack's extra ones, then every other <name>.png in the folder
    (sorted), so any background can be chosen later without a send."""
    names = list(inp["assign"]["scenes"]) + [x for x in (inp["theme"] or {}).get("scenes", []) if x not in inp["assign"]["scenes"]]
    folder = inp["scenes_dir"]
    rest = sorted(os.path.splitext(f)[0] for f in os.listdir(folder) if f.lower().endswith(".png"))
    return names + [x for x in rest if x not in names]


def full_table(stored, names):
    """The scene table with all FULL_N entries (the firmware ignores an index past N, so a short table could never get a
    new preset's scene live)."""
    import bg_store
    t = bytearray(bg_store.stored_table(stored, names))
    n = struct.unpack_from("<H", t, 4)[0]
    struct.pack_into("<H", t, 4, FULL_N)
    t[8 + n:8 + FULL_N] = b"\xff" * (FULL_N - n)
    return bytes(t)


def captures_plan(inp):
    """The NAM capture pictures a send stores: every png of the capture set (nam.set, in ident order) and each slot's own
    picture / icon, each once (the same file twice is one picture). -> (pictures (pngs, {slot: index}), icons (pngs,
    {slot: index}), the record's "captures" with picture and icon indexes still relative to the first capture picture)."""
    shas, pics, icons = {}, [], []

    def add(lst, png):
        sha = shas.get(png) or fm.file_sha(png)
        if sha is None:
            raise Stop(1, f"Can't read the capture picture {png}.")
        shas[png] = sha
        if sha not in [x for x, _ in lst]:
            lst.append((sha, png))
        return sha
    set_ = inp.get("nam_set") or {}
    ident_sha = {}
    for ident in sorted(set_):
        ident_sha[ident] = add(pics, set_[ident])
        add(icons, set_[ident])
    slots = {}
    for slot, e in sorted(inp["nam"].items()):
        if e.get("ident") is not None and e.get("picture") is None:
            raise Stop(1, f"Capture slot {slot} names {e['ident']}, which is not in nam.set.")
        pic = add(pics, e["picture"]) if e.get("picture") else None
        icon = add(icons, e["icon"]) if e.get("icon") else None
        if pic or icon:
            slots[str(slot)] = {"picture": pic, "icon": icon, "ident": e.get("ident")}
    meta = (inp.get("packs") or {}).get("captures") or {}
    record = {"set": {"id": meta.get("id"), "version": meta.get("version"), "ids": sorted(set_), "sha": ident_sha}
              if set_ else None,
              "pictures": {sha: k for k, (sha, _) in enumerate(pics)}, "icons": {sha: k for k, (sha, _) in enumerate(icons)},
              "slots": slots}
    order = [x for x, _ in pics]
    iorder = [x for x, _ in icons]
    return (([png for _, png in pics], {int(k): order.index(v["picture"]) for k, v in slots.items() if v["picture"]}),
            ([png for _, png in icons], {int(k): iorder.index(v["icon"]) for k, v in slots.items() if v["icon"]}), record)


def stock_icons_available():
    return os.path.isfile(fea.STOCK_L6IA) or os.path.isfile(os.path.join(FLOOR, "m4", "stock_blocks.json"))


def plan(inp, look_a):
    """[(what, sector, bytes)] in write order, and the record a finished send leaves."""
    import bg_store
    if not inp["scenes_dir"] or not inp["assign"]:
        raise Stop(1, "the file names no backgrounds (backgrounds.scenes_dir and assign): a send needs them")
    size = inp["size"] or 256
    if look_a:
        bg_store.use_look_a()
        size = min(size, fea.LOOK_A_SIZE)
    names = scene_names(inp)
    assign = dict(inp["assign"], scenes=names)
    theme = dict(inp["theme"], scenes=names) if inp["theme"] else None
    nam_pics, nam_icons, captures = captures_plan(inp)
    hdr, pics, spp, bgs = fea.build(size, inp["scenes_dir"], assign, theme, cutout=True, nam=nam_pics)
    first = len(pics) - len(nam_pics[0])
    captures["pictures"] = {sha: first + k for sha, k in captures["pictures"].items()}
    hdr = bytearray(hdr)
    struct.pack_into("<H", hdr, BG_MODE, 1 if inp.get("mode") == 1 and theme else 0)
    hdr = bytes(hdr)
    total = len(pics) * spp
    if fea.STORE + fea.HDR_SECTORS + total > fea.ICON_STORE:
        raise Stop(1, f"{len(pics)} pictures of {size} px do not fit before the icon store: choose a smaller size")
    end = bg_store.BG_STORE + len(bgs) * bg_store.sectors_per_bg()
    if end > 0x760000:
        raise Stop(1, f"{len(bgs)} backgrounds do not fit on the card")
    step = fea.floor_emmc.MAX // spp * spp
    jobs = [("clear", fea.STORE, bytes(fea.HDR_SECTORS * 512)), ("clear", fm.SECTOR, bytes(fm.SIZE))]
    icons = None
    if stock_icons_available():
        icons = fea.icons_build(inp["icon_size"] or fea.ICON_SIZE, nam=nam_icons)
        jobs.append(("clear", fea.ICON_STORE, bytes(fea.ICON_HDR * 512)))
        ifirst = struct.unpack_from("<H", icons[0], 12)[0] - len(nam_icons[0])
        captures["icons"] = {sha: ifirst + k for sha, k in captures["icons"].items()}
        captures["icon_pictures"] = struct.unpack_from("<H", icons[0], 12)[0]
    else:
        captures["icons"], captures["icon_pictures"] = {}, None
    data = b"".join(pics)
    for off in range(0, len(data), step * 512):
        jobs.append(("pictures", fea.STORE + fea.HDR_SECTORS + off // 512, data[off:off + step * 512]))
    bstep = max(1, fea.floor_emmc.MAX // bg_store.sectors_per_bg()) * bg_store.sectors_per_bg()
    bdata = b"".join(bgs)
    for off in range(0, len(bdata), bstep * 512):
        jobs.append(("backgrounds", bg_store.BG_STORE + off // 512, bdata[off:off + bstep * 512]))
    if icons:
        ihdr, idata, ispp = icons
        istep = fea.floor_emmc.MAX // ispp * ispp
        for off in range(0, len(idata), istep * 512):
            jobs.append(("icons", fea.ICON_STORE + fea.ICON_HDR + off // 512, idata[off:off + istep * 512]))
    jobs.append(("scene table", bg_store.STORED_SEC, full_table(inp["assign"].get("stored"), names)))
    if icons:
        jobs.append(("icon header", fea.ICON_STORE, icons[0]))
    jobs.append(("header", fea.STORE, hdr))
    h = hashlib.sha256()                        # the plan: everything but the look (a look changed meanwhile still resumes)
    for what, sector, blob in jobs:
        h.update(struct.pack("<I", sector) + (what.encode() if what in ("header", "scene table", "icon header") else hashlib.sha256(blob).digest()))
    record = {"format": FORMAT, "plan": h.hexdigest(), "size": size, "look_a": bool(look_a), "pictures": len(pics),
              "sectors_a_picture": spp, "scenes": names, "icons": bool(icons), "cutout": True,
              "pictures_sha": fm.pictures_sha(hdr),
              "nam": {str(k): v.get("picture") for k, v in sorted(inp["nam"].items()) if v.get("picture")},
              "captures": captures, "models_dir": inp["models_dir"]}
    return jobs, record


# ---- the Floor ---------------------------------------------------------------------------------------------------------

def connect(bulk=True):
    try:
        p = fea.floor_poke.Poke()
    except (Exception, SystemExit) as e:        # noqa: BLE001  (pyusb's errors have no common class; hx_ctl exits)
        text = str(e.code if isinstance(e, SystemExit) else e)
        if any(x in text for x in ("Access denied", "insufficient permissions", "Errno 13", "cannot claim")):
            raise Stop(1, "The Floor's USB link is in use: close HX Edit, then try again.", busy=True, why="busy") from None
        raise Stop(1, f"No Floor on USB ({text}). Turn it on, wait for the home screen, and check the cable.",
                   why="not-connected") from None
    if bulk:
        enable_bulk(p)
    return p


def enable_bulk(p):
    try:
        p.enable_bulk()
    except (Exception, SystemExit) as e:        # noqa: BLE001
        p.close()
        raise Stop(1, f"The Floor did not take the fast transfer ({e}). Is HX Unbound firmware with the screen mirror on it, "
                      f"and is the developer file (HX_LIVE_JSON) the one for that build?", why="no-developer-file") from None


def have_developer_file():
    return os.path.isfile(fea.floor_poke.LIVE)


def probe(p, record_known):
    """Refuse to write over anything that is not one of our stores (or blank)."""
    import bg_store
    checks = ((fea.STORE, fea.MAGIC, "picture store"), (fea.ICON_STORE, b"HXPI", "icon store"),
              (bg_store.STORED_SEC, bg_store.STORED_MAGIC, "scene table"))
    head = None
    for sector, magic, what in checks:
        d = fea.floor_emmc.read(p, sector, 1)
        if sector == fea.STORE:
            head = d
        if any(d) and d[:4] != magic:
            raise Stop(1, f"The Floor's {what} sectors hold something else: refusing to write over them.")
    d = fea.floor_emmc.read(p, bg_store.BG_STORE, 1)
    if any(d) and not record_known and head[:4] != fea.MAGIC:
        raise Stop(1, "The Floor's background sectors hold something else: refusing to write over them.")
    if fm.parse(fea.floor_emmc.read(p, fm.SECTOR, 1))[0] == "foreign":
        raise Stop(1, "The Floor's manifest sectors hold something else: refusing to write over them.")


def partial_path(record):
    return record + ".partial"


def cancel_path(record):
    return record + ".cancel"


def send(inp, record_path, look_a):
    t0 = time.time()
    say("progress", "Getting the pictures ready ...", phase="prepare", done=0, total=0)
    jobs, record = plan(inp, look_a)
    total = sum(len(b) for _, _, b in jobs)
    start = 0
    try:
        part = json.load(open(partial_path(record_path), encoding="utf-8"))
        if part.get("plan") == record["plan"] and 0 <= part.get("done", 0) <= len(jobs):
            start = part["done"]
    except (OSError, ValueError):
        pass
    try:
        os.remove(cancel_path(record_path))
    except OSError:
        pass
    done_bytes = sum(len(b) for _, _, b in jobs[:start])
    say("progress", f"{len(jobs)} pieces, {total / 1e6:.1f} MB" + (f", going on from piece {start + 1}" if start else ""),
        phase="start", done=done_bytes, total=total, resumed=start > 0, pictures=record["pictures"],
        backgrounds=len(record["scenes"]), size=record["size"], look_a=record["look_a"])
    p = connect()
    try:
        if start == 0:
            probe(p, False)
        sent, t_send = 0, time.time()
        for k in range(start, len(jobs)):
            if os.path.exists(cancel_path(record_path)):
                os.remove(cancel_path(record_path))
                raise Stop(2, "Stopped. Sending again goes on where it stopped.", done=done_bytes, total=total)
            what, sector, blob = jobs[k]
            fea.floor_emmc.write(p, sector, blob)
            done_bytes += len(blob)
            sent += len(blob)
            with open(partial_path(record_path), "w", encoding="utf-8") as f:
                json.dump({"plan": record["plan"], "done": k + 1, "jobs": len(jobs)}, f)
            rate = sent / max(0.001, time.time() - t_send)
            say("progress", f"  {what}: {done_bytes / 1e6:6.1f} / {total / 1e6:.1f} MB", phase=what, done=done_bytes,
                total=total, rate=round(rate), eta=round((total - done_bytes) / rate) if rate else None)
        say("progress", "Checking what was written ...", phase="check", done=total, total=total)
        check(p, jobs, record)
        manifest = fm.write(p, fea.floor_emmc, fm.build(record, inp.get("packs")))     # last: a manifest = a finished send
    finally:
        p.close()
    record["packs"] = dict(manifest["packs"], names=manifest["names"], by=manifest["by"])
    record["written"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    record["seconds"] = round(time.time() - t0)
    save_record(record_path, record)
    try:
        os.remove(partial_path(record_path))
    except OSError:
        pass
    say("done", f"Sent and checked in {record['seconds']} s: {record['pictures']} pictures, {len(record['scenes'])} "
        f"backgrounds{', icons' if record['icons'] else ''}. Restart the Floor to see them.", **{k: record[k] for k in (
            "pictures", "size", "look_a", "icons", "seconds")}, backgrounds=len(record["scenes"]), manifest=manifest)


def check(p, jobs, record):
    """Read back the headers, the scene table, the first and last piece of each kind and a few in between."""
    picks = {0, len(jobs) - 1}
    by_kind = {}
    for k, (what, _, _) in enumerate(jobs):
        by_kind.setdefault(what, []).append(k)
    for ks in by_kind.values():
        picks.update({ks[0], ks[-1], ks[len(ks) // 2]})
    for k in sorted(picks):
        what, sector, blob = jobs[k]
        if what == "clear":
            continue
        n = len(blob) // 512
        if n <= 16:
            got, want = fea.floor_emmc.read(p, sector, n), blob
        else:
            got = fea.floor_emmc.read(p, sector, 8) + fea.floor_emmc.read(p, sector + n - 8, 8)
            want = blob[:8 * 512] + blob[-8 * 512:]
        if got != want:
            raise Stop(1, f"Read back of the {what} at sector {sector:#x} differs: send again.")


# ---- the look: a few header bytes and the scene table -------------------------------------------------------------------

def capture_slots(inp, record):
    """(picture slot table, icon slot table or None, the record's new slots, missing) for the file's nam.slots against the
    capture pictures on the Floor (RECORD's captures). None for the tables: nothing to change (a store sent before the
    capture set whose slots are the file's). missing: the slots' pictures that are not on the Floor (an ident, or a file
    name); those slots keep what they show, the others change."""
    cap = record.get("captures")
    if not inp.get("nam_given"):                        # the file says nothing of the capture slots: they stay as they are
        return None, None, None, []
    if not isinstance(cap, dict):                       # a send from before the capture set: its slots can't change by a look
        # (they stay as sent, and the rest of the look goes on, as before the capture set: editors from before it list
        # every capture slot in every look file. A changed slot is named in missing_captures: it needs a send)
        want = {str(k): v["picture"] for k, v in inp["nam"].items() if v.get("picture")}
        if want == (record.get("nam") or {}) and not any(v.get("ident") and not v.get("picture") for v in inp["nam"].values()):
            return None, None, None, []
        old = record.get("nam") or {}
        return None, None, None, sorted({v.get("ident") or os.path.basename(v.get("picture") or "") or str(k)
                                         for k, v in inp["nam"].items() if old.get(str(k)) != v.get("picture")} |
                                        {f"slot {k}" for k in old if int(k) not in inp["nam"]})
    st = cap.get("set") or {}
    shas = {}
    missing = set()

    def key(e, kind, have, lost):
        if e.get("ident") is not None:
            sha = (st.get("sha") or {}).get(e["ident"])
            if sha is None or sha not in have:
                lost.append(e["ident"])
            return sha
        png = e.get(kind)
        if not png:
            return None
        sha = shas.get(png) or fm.file_sha(png)
        shas[png] = sha
        if sha is None or sha not in have:
            lost.append(os.path.basename(png))
        return sha
    # A look changes only the slots the file lists: one left out keeps what the record says it shows. (HX Edit Unbound
    # lists the slots it remembers; one renamed on the Floor and not read back yet, or all of them when its memory file is
    # lost, must not lose its picture.) A slot listed as null, or without a picture, goes back to the model's picture.
    slots = {str(k): dict(v) for k, v in (cap.get("slots") or {}).items() if isinstance(v, dict)}
    for slot, e in sorted(inp["nam"].items()):
        lost = []
        pic = key(e, "picture", cap["pictures"], lost)
        icon = key(e, "icon", cap["icons"], lost) if cap.get("icons") else None
        if lost:                                        # (its picture is not on the Floor: the slot keeps what it shows,
            missing.update(lost)                        # and only a send brings it; the rest of the look goes on)
            continue
        if pic or icon:
            slots[str(slot)] = {"picture": pic, "icon": icon, "ident": e.get("ident")}
        else:
            slots.pop(str(slot), None)
    tab = [0xFFFF] * 128
    itab = [0xFFFF] * 128
    for slot, v in slots.items():
        if v.get("picture") in cap["pictures"]:
            tab[int(slot) - 1] = cap["pictures"][v["picture"]]
        if v.get("icon") in (cap.get("icons") or {}):
            itab[int(slot) - 1] = cap["icons"][v["icon"]]
    return (struct.pack("<128H", *tab), struct.pack("<128H", *itab) if cap.get("icons") else None, slots, sorted(missing))


def look_bytes(inp, record):
    """(set A slots, set B slots or None, mode, scene table) for the file's look against the scenes on the Floor."""
    import bg_store
    names = record["scenes"]
    asg = inp["assign"]
    used = [asg.get("default"), *asg.get("category", {}).values(), *asg.get("preset", {}).values(), *asg.get("stored", {}).values()]
    if inp["theme"]:
        th = inp["theme"]
        used += [th.get("default"), *th.get("category", {}).values(), *th.get("preset", {}).values()]
    missing = sorted({x for x in used if x is not None and x not in names})
    caps = capture_slots(inp, record)[3]
    # (a capture picture not on the Floor holds back only its own slot: look() says so with the rest. A scene not there
    # stops the whole look, as before the capture set)
    if missing:
        raise Stop(3, f"Not on the Floor yet: {', '.join(missing + caps)}. Send to Floor first.", missing=missing + caps,
                   missing_scenes=missing, missing_captures=caps)
    cats, syms = bg_store.categories()
    import art_map
    n = len(art_map.build()["symbols"])
    _, slots_a = bg_store.resolve(dict(asg, scenes=names), n, cats, syms)
    slots_b = bg_store.resolve(dict(inp["theme"], scenes=names), n, cats, syms)[1] if inp["theme"] else None
    mode = 1 if inp.get("mode") == 1 and slots_b else 0
    return (bytes(0xFF if s is None else s for s in slots_a),
            None if slots_b is None else bytes(0xFF if s is None else s for s in slots_b),
            mode, full_table(asg.get("stored"), names))


def patched_header(hdr, slots_a, slots_b, mode, nam_tab=None):
    import bg_store
    new = bytearray(hdr)
    if nam_tab is not None:
        new[SLOTS:SLOTS + 256] = nam_tab
    new[BG_SLOTS:BG_SLOTS + len(slots_a)] = slots_a
    struct.pack_into("<H", new, BG_MODE, mode)
    if slots_b is not None:
        new[bg_store.SETB_SLOT:bg_store.SETB_SLOT + len(slots_b)] = slots_b
    return bytes(new)


def ram_writes(ram_hdr, ram_stb, new_hdr, table, set_b, nam_slots=False):
    """[(address, bytes)]: the look bytes that differ between the RAM copies and what they must become. The rows word Look A
    set (LOOK_A_ROWS_AT) and everything outside the slot bytes, the mode, the capture slot table and the scene table are
    never included."""
    import bg_store
    out = []
    spans = [(BG_MODE, BG_MODE + 2), (BG_SLOTS, BG_SLOTS + struct.unpack_from("<H", new_hdr, 18)[0])]
    if nam_slots:
        spans.insert(0, (SLOTS, SLOTS + 256))
    if new_hdr[bg_store.SETB_SLOT:bg_store.SETB_SLOT + 4] != b"\0\0\0\0" or ram_hdr[bg_store.SETB_SLOT:bg_store.SETB_SLOT + 4] != b"\0\0\0\0":
        spans.append((bg_store.SETB_SLOT, bg_store.SETB_SLOT + struct.unpack_from("<H", new_hdr, 18)[0]))
    for lo, hi in spans:
        assert not (lo <= LOOK_A_ROWS_AT < hi)
        out += _diff(HDR, lo, ram_hdr[lo:hi], new_hdr[lo:hi])
    if ram_stb is not None:
        out += _diff(STB, 4, ram_stb[4:8 + FULL_N], table[4:8 + FULL_N])
    return out


def _diff(base, lo, old, new):
    """Runs of differing bytes as (address, bytes), runs closer than 16 bytes merged."""
    out, k = [], 0
    while k < len(new):
        if old[k] == new[k]:
            k += 1
            continue
        j = k
        last = k
        while j < len(new) and j - last < 16:
            if old[j] != new[j]:
                last = j
            j += 1
        out.append((base + lo + k, bytes(new[k:last + 1])))
        k = last + 1
    return out


def ram_state(p):
    """(RAM header, RAM scene table or None) as Focus View holds them now; None for the header when it has not read the
    store (Focus View not opened since the restart, or no store when it did)."""
    import floor_peek
    pk = floor_peek.Peek(p.ctl)
    try:
        w = pk.window(HDR)
    finally:
        pk.close()
    hdr = w[:fea.HDR_SECTORS * 512]
    stb = w[STB - HDR:STB - HDR + 1024]
    return (hdr if hdr[:4] == fea.MAGIC else None), (stb if stb[:4] == b"HXSB" else None)


def save_record(path, rec):
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(rec, f, indent=1)
    os.replace(path + ".tmp", path)


def load_record(path):
    try:
        rec = json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        raise Stop(4, "Nothing has been sent to this Floor from here yet: Send to Floor first.", never=True) from None
    if rec.get("format") != FORMAT or not rec.get("cutout"):
        raise Stop(4, "The Floor's pictures were not sent for live looks: Send to Floor first.")
    return rec


def look(inp, record_path):
    import bg_store
    rec = load_record(record_path)
    slots_a, slots_b, mode, table = look_bytes(inp, rec)
    nam_tab, icon_tab, nam_slots, caps = capture_slots(inp, rec)
    p = connect()
    icons_ram = None
    try:
        hdr = fea.floor_emmc.read(p, fea.STORE, fea.HDR_SECTORS)
        if hdr[:4] != fea.MAGIC or not fm.matches(hdr, rec["pictures_sha"]) \
                or hdr[bg_store.BG_HDR:bg_store.BG_HDR + 4] != bg_store.MAGIC \
                or struct.unpack_from("<H", hdr, bg_store.BG_HDR + 4)[0] != len(rec["scenes"]):
            raise Stop(4, "The pictures on the Floor are not the ones last sent from here: Send to Floor again.")
        if nam_tab is not None and any(v != 0xFFFF and v >= struct.unpack_from("<H", hdr, 6)[0]
                                       for v in struct.unpack("<128H", nam_tab)):
            # (Focus View does not check a slot's picture index: a record that names one past the store is not this store's)
            raise Stop(4, "This PC's record names a capture picture the Floor's store does not have: Send to Floor again.")
        if nam_tab is not None and nam_tab == hdr[SLOTS:SLOTS + 256]:
            nam_tab = None                              # the slots stay as they are
        if nam_tab is not None and not struct.unpack_from("<H", hdr, SLOTS - 8)[0]:     # no NAM table in this store
            if nam_tab != bytes([0xFF]) * 256:
                raise Stop(4, "The pictures on the Floor have no capture pictures: Send to Floor again.")
            nam_tab = None
        new = patched_header(hdr, slots_a, slots_b, mode, nam_tab)
        changed = [s for s in range(fea.HDR_SECTORS) if new[s * 512:(s + 1) * 512] != hdr[s * 512:(s + 1) * 512]]
        emmc = []
        # Order: every eMMC write first (icon header, picture header, scene table), then the manifest and RECORD, and the
        # RAM copies last. A look cut off in its RAM writes (a lost USB link) leaves a manifest that names the slots the
        # headers have, and the next look finishes the RAM copies. (Between the header and the manifest writes a cut
        # still leaves the manifest one look behind until the next look: two eMMC writes apart.)
        icons = _look_icons_emmc(p, icon_tab, rec, emmc) if icon_tab is not None else None
        if changed:                                     # only the sectors that changed (header sectors 3, 4-5, 9-10)
            lo, hi = changed[0], changed[-1] + 1
            fea.floor_emmc.write(p, fea.STORE + lo, new[lo * 512:hi * 512])
            emmc.append(f"header sectors {lo}..{hi - 1}")
        cur = fea.floor_emmc.read(p, bg_store.STORED_SEC, 2)
        if cur != table:
            fea.floor_emmc.write(p, bg_store.STORED_SEC, table)
            emmc.append("scene table")
        manifest = None
        if nam_slots is not None and nam_slots != rec["captures"]["slots"]:
            rec["captures"]["slots"] = nam_slots
            rec["nam"] = {k: v["picture"] for k, v in nam_slots.items() if v["picture"]}   # (the record's file names: as sent)
            if fm.parse(fm.read(p, fea.floor_emmc))[0] != "foreign":
                manifest = fm.write(p, fea.floor_emmc, fm.build(rec, rec.get("packs") or {}))
                emmc.append("manifest")
                rec["packs"] = dict(manifest["packs"], names=manifest["names"], by=manifest["by"])
            save_record(record_path, rec)
        if icons is not None:
            icons_ram = _look_icons_ram(p, icon_tab, *icons)
        ram_hdr, ram_stb = ram_state(p)
        if ram_hdr is None:
            ram = "next-open"                           # Focus View reads the new header when it first opens
        elif ram_hdr[:SLOTS] != hdr[:SLOTS] or ram_hdr[bg_store.BG_HDR:bg_store.BG_HDR + 12] != hdr[bg_store.BG_HDR:bg_store.BG_HDR + 12]:
            ram = "restart"                             # the Floor still shows an older store: a restart reads this one
        else:
            # (the capture slot table whenever the file lists the slots, not only when the eMMC's changed: a look cut
            # off after its eMMC write left the RAM copy behind, and the next look must finish it)
            writes = ram_writes(ram_hdr, ram_stb, new, table, slots_b is not None,
                                nam_slots is not None and bool(struct.unpack_from("<H", hdr, SLOTS - 8)[0]))
            for addr, blob in writes:
                if len(blob) >= 32:
                    p.write_bulk(addr, blob)
                else:
                    p.write(addr, blob)
            ram = "live" if ram_stb is not None else "live-no-table"
    finally:
        p.close()
    text = {"live": "On the Floor now: Focus View shows it when it next draws (another block, or Home twice).",
            "live-no-table": "On the Floor now (per-preset backgrounds after a restart): Focus View shows it when it next draws.",
            "next-open": "Saved on the Floor: it shows when Focus View opens.",
            "restart": "Saved on the Floor: restart it to see the new look."}[ram]
    if caps:
        text += f" Not on the Floor yet, so those slots show what they did: {', '.join(caps)}. Send to Floor first for them."
    say("look", text, ram=ram, emmc=emmc, mode=mode, icons_ram=icons_ram, manifest=manifest, missing_captures=caps,
        slots={k: v["ident"] or v["picture"] for k, v in (nam_slots or {}).items()} if nam_slots is not None else None)


def _look_icons_emmc(p, icon_tab, rec, emmc):
    """The icon store's capture slot table on the eMMC (its header sectors 3..4). -> (the icon header as it was, whether
    the eMMC had the table already), for _look_icons_ram."""
    ihdr = fea.floor_emmc.read(p, fea.ICON_STORE, 5)
    cap = rec["captures"]
    if ihdr[:4] != b"HXPI" or struct.unpack_from("<H", ihdr, 12)[0] != cap.get("icon_pictures"):
        raise Stop(4, "The chain icons on the Floor are not the ones last sent from here: Send to Floor again.")
    if any(v != 0xFFFF and v >= cap["icon_pictures"] for v in struct.unpack("<128H", icon_tab)):
        raise Stop(4, "This PC's record names a chain icon the Floor's store does not have: Send to Floor again.")
    same = ihdr[ICON_SLOTS:ICON_SLOTS + 256] == icon_tab
    if not same:
        new = bytearray(ihdr)
        new[ICON_SLOTS:ICON_SLOTS + 256] = icon_tab
        lo, hi = ICON_SLOTS // 512, (ICON_SLOTS + 256 + 511) // 512
        fea.floor_emmc.write(p, fea.ICON_STORE + lo, bytes(new[lo * 512:hi * 512]))
        emmc.append(f"icon header sectors {lo}..{hi - 1}")
    return ihdr, same


def _look_icons_ram(p, icon_tab, ihdr, same):
    """The RAM copy of the icon store's capture slot table, when the chain icons have loaded this store (else they read
    the new one at their first paint). -> "live", "next-open", "restart" or "same"."""
    import floor_peek
    pk = floor_peek.Peek(p.ctl)                 # (also when the eMMC had the table already: a look cut off after its eMMC
    try:                                        # write left the RAM copy behind, and this look finishes it)
        ram = pk.window(ICON_RAM)[:ICON_SLOTS + 256]
    finally:
        pk.close()
    if ram[:4] != b"HXPI":
        return "same" if same else "next-open"
    if ram[:ICON_SLOTS] != ihdr[:ICON_SLOTS]:
        return "same" if same else "restart"
    writes = _diff(ICON_RAM, ICON_SLOTS, ram[ICON_SLOTS:], icon_tab)
    for addr, blob in writes:
        if len(blob) >= 32:
            p.write_bulk(addr, blob)
        else:
            p.write(addr, blob)
    return "live" if writes or not same else "same"


def status(record_path, backfill=False, full=False):
    """One "status" event (the shape is in docs/PICTURE_STORE.md "status --json"). The ways in, fastest first: the
    firmware's identify query (its manifest, one request); the eMMC through the poke (one peek window; also says whether
    there is a store when there is no manifest). A Floor that answers neither: firmware.artPacks false."""
    rec = None
    if record_path:
        try:
            rec = load_record(record_path)
        except Stop:
            rec = None
    out = {"via": None, "store": None, "pictures": None, "size": None, "backgrounds": None, "mode": None, "icons": None,
           "table": None, "focus_read": None, "matches_record": False,
           "partial": os.path.exists(partial_path(record_path)) if record_path else False,
           "manifest": None, "manifest_state": "unread", "manifest_why": "", "verified": False, "backfilled": None}
    p = connect(bulk=False)
    try:
        try:
            reply = floor_info.identify(p.ctl)
        except Exception:                       # noqa: BLE001  (no answer in time: as a firmware without 0x4f)
            reply = None
        out["firmware"] = dict(floor_info.firmware(reply), artPacks=False)
        if out["firmware"]["feat"] is not None and "art" not in out["firmware"]["feat"]:
            out["manifest_why"] = "this firmware has no Floor pictures (built without the DSP meter and Focus View)"
            return _report(out)
        if out["firmware"]["identify"]:
            out["firmware"]["artPacks"] = True
            state, man, why = fm.parse(reply.get("mf"))
            out.update(via="identify", manifest_state=state, manifest_why=why)
            if state == "ok":
                _from_manifest(out, man, rec)
                if not (full or backfill):
                    return _report(out)
        try:
            hdr, ihdr, tail = fea.floor_emmc.read_many(p, [(fea.STORE, fea.HDR_SECTORS), (fea.ICON_STORE, 1),
                                                           (fm.SECTOR, 16)])
        except (SystemExit, fea.floor_poke.hx_ctl.HxError) as e:
            text = str(e.code if isinstance(e, SystemExit) else e)
            if isinstance(e, fea.floor_poke.hx_ctl.HxError) and not any(w in text for w in ("refused", "unexpected reply")):
                raise                           # a lost link: an error, not a firmware that cannot be read
            if backfill:
                raise Stop(1, f"Can't read the Floor's eMMC for a back-fill ({text}).", why="unsupported") from None
            if not out["firmware"]["identify"]:
                out["manifest_why"] = f"this firmware cannot be read: no identify query, and the eMMC read failed ({text})"
            return _report(out)
        _from_emmc(out, rec, hdr, ihdr, tail)
        if full:
            ram_hdr, _ = ram_state(p)
            out["focus_read"] = ram_hdr is not None
        if backfill:
            _backfill(p, out, rec, hdr, ihdr)
    finally:
        p.close()
    return _report(out)


def _from_manifest(out, man, rec):
    st = man.get("store") if isinstance(man.get("store"), dict) else {}
    out.update(store=True, pictures=st.get("pictures"), size=st.get("size"), backgrounds=st.get("backgrounds"),
               icons=st.get("icons"), manifest=man, manifest_state="ok",
               matches_record=bool(rec and rec.get("pictures_sha") == man["pictures_sha"]))     # (one send wrote both)


def _from_emmc(out, rec, hdr, ihdr, tail):
    """The store's facts from its headers, and the manifest (checked against the header) from the 16 sectors at fm.SECTOR,
    the last two of which are the scene table."""
    import bg_store
    out.update(via="emmc", store=hdr[:4] == fea.MAGIC, icons=ihdr[:4] == b"HXPI", verified=True,
               table=tail[(bg_store.STORED_SEC - fm.SECTOR) * 512:][:4] == bg_store.STORED_MAGIC)
    out["firmware"]["artPacks"] = True
    out.update(pictures=None, size=None, backgrounds=None, mode=None)
    if out["store"]:
        out["pictures"], out["size"] = struct.unpack_from("<H", hdr, 6)[0], struct.unpack_from("<H", hdr, 16)[0]
        bg = hdr[bg_store.BG_HDR:bg_store.BG_HDR + 4] == bg_store.MAGIC
        out["backgrounds"] = struct.unpack_from("<H", hdr, bg_store.BG_HDR + 4)[0] if bg else 0
        out["mode"] = struct.unpack_from("<H", hdr, BG_MODE)[0] if bg else 0
    out["matches_record"] = bool(rec and out["store"] and fm.matches(hdr, rec["pictures_sha"]))
    state, man, why = fm.parse(tail[:fm.SIZE])
    state = fm.check(state, man, hdr)
    if state == "stale":
        why = "left from an older store: the pictures on the Floor are not the ones it describes"
    out.update(manifest=man if state == "ok" else None, manifest_state=state, manifest_why=why)


def _backfill(p, out, rec, hdr, ihdr):
    """A manifest for a store that has none (or a stale or damaged one). Never over something that is not a manifest."""
    if not out["store"] or out["manifest_state"] == "ok":
        return
    if out["manifest_state"] == "foreign":
        raise Stop(1, "The Floor's manifest sectors hold something else: no back-fill.", why="error")
    try:
        p.enable_bulk()
    except (Exception, SystemExit) as e:        # noqa: BLE001
        raise Stop(1, f"A back-fill writes to the Floor and needs the developer file (HX_LIVE_JSON) for this build ({e}).",
                   why="no-developer-file") from None
    man = fm.write(p, fea.floor_emmc, fm.from_store(hdr, ihdr, rec))
    out.update(manifest=man, manifest_state="ok", manifest_why="", backfilled=man["backfill"])


def _report(out):
    if out["via"] is None:
        words = "Can't read what is on this Floor: its firmware has no Art packs (" + (out["manifest_why"] or "no answer") + ")"
    elif out["store"] is False:
        words = "no picture store"
    else:
        what = (f"{out['pictures']} pictures of {out['size']} px, {out['backgrounds']} backgrounds"
                if out["pictures"] is not None else "pictures not counted (no manifest, eMMC not read)")
        man = out["manifest"]
        words = what + (f"; manifest written {man.get('written')}" + (f" (back-filled from the {out['backfilled']})"
                                                                     if out["backfilled"] else "")
                        if man else f"; no manifest ({out['manifest_state']}: {out['manifest_why']})")
        words += ", sent from here (live looks work)" if out["matches_record"] else ", not the ones sent from here"
    say("status", words, **out)
    return out


def main(argv=None):
    global JSON_OUT
    a = list(sys.argv[1:] if argv is None else argv)
    JSON_OUT = "--json" in a
    a = [x for x in a if x != "--json"]
    flag = lambda f: a[a.index(f) + 1] if f in a and a.index(f) + 1 < len(a) else None
    try:
        if not a or a[0] not in ("send", "look", "status", "plan"):
            raise Stop(1, __doc__)
        record = flag("--record")
        if a[0] == "status":
            status(record, backfill="--backfill" in a, full="--full" in a)
            return 0
        if a[0] != "plan" and (not record or not flag("--input")):
            raise Stop(1, f"{a[0]} needs --input store.json and --record FILE")
        try:
            inp = store_input.load(flag("--input"))
        except store_input.StoreInputError as e:
            raise Stop(1, f"--input: {e}") from None
        fea.STORE_INPUT = inp
        if inp["models_dir"]:
            os.environ["HX_ART_DIR"] = inp["models_dir"]
        if a[0] == "plan":
            jobs, rec = plan(inp, "--no-look-a" not in a)
            say("plan", f"{len(jobs)} pieces, {sum(len(b) for _, _, b in jobs) / 1e6:.1f} MB: {rec['pictures']} pictures of "
                f"{rec['size']} px, {len(rec['scenes'])} backgrounds{', icons' if rec['icons'] else ''}",
                pieces=len(jobs), bytes=sum(len(b) for _, _, b in jobs), pictures=rec["pictures"], size=rec["size"],
                backgrounds=len(rec["scenes"]), icons=rec["icons"])
        elif a[0] == "send":
            look_a = True if "--look-a" in a else False if "--no-look-a" in a else fea.look_a_running()
            send(inp, record, look_a)
        else:
            look(inp, record)
        return 0
    except Stop as e:
        say("cancelled" if e.code == 2 else "error", str(e), code=e.code, **e.extra)
        return e.code
    except SystemExit as e:                     # the shared tools stop with SystemExit(text) on a refused or failed step
        if isinstance(e.code, str):
            say("error", e.code, code=1)
            return 1
        raise
    except Exception as e:                      # noqa: BLE001  (a lost USB link, a read that came back wrong)
        say("error", f"{type(e).__name__}: {e}", code=1)
        return 1


if __name__ == "__main__":
    sys.exit(main())
