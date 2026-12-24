"""The Floor's manifest (helix-floor/floor/auto/floor_manifest.py) and floor_look.py's use of it: send writes it last,
status reads it (the firmware's identify query first, else the eMMC through the poke with one peek window), --backfill
writes one for a Floor sent before manifests existed.

No Floor here: a stand-in holds the Floor's RAM and eMMC and runs the tools' read / write stubs as the firmware's eMMC
functions would (their literals: buffer, sector, count, function, result word). Its identify reply is the real table
(unbound_info.table) with the 8 sectors the firmware appends (m4/unbound_info.s), decoded as hx_ctl decodes."""
import hashlib
import json
import struct
import sys
import zlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
AUTO = ROOT / "helix-floor/floor/auto"
FLOOR = ROOT / "helix-floor/floor"
sys.path[:0] = [str(AUTO), str(AUTO / "hx"), str(FLOOR)]
msgpack = pytest.importorskip("msgpack")

import floor_manifest as fm  # noqa: E402
import floor_look as fl  # noqa: E402
import floor_emmc  # noqa: E402
import floor_peek  # noqa: E402
import unbound_info  # noqa: E402

hx_ctl = fl.fea.floor_poke.hx_ctl
LO = 0x28000000
STATUS_KEYS = {"event", "message", "via", "store", "pictures", "size", "backgrounds", "mode", "icons", "table",
               "focus_read", "matches_record", "partial", "manifest", "manifest_state", "manifest_why", "verified",
               "backfilled", "firmware"}
FIRMWARE_KEYS = {"artPacks", "answers", "identify", "version", "names", "feat"}


# ---- the stand-in Floor ---------------------------------------------------------------------------------------------------

class Floor:
    def __init__(self, identify=True, answers=True, poke=True, developer_file=True, busy=False):
        self.mem = bytearray(0x2000000)
        self.emmc = {}
        self.identify, self.answers, self.poke, self.developer_file, self.busy = identify, answers, poke, developer_file, busy
        self.windows = self.requests = 0
        self.writes = []                    # eMMC writes: (sector, sectors)

    def sectors(self, s, n):
        return b"".join(self.emmc.get(s + k, bytes(512)) for k in range(n))

    def put(self, s, data):
        for k in range(len(data) // 512):
            self.emmc[s + k] = bytes(data[512 * k:512 * (k + 1)])

    def reply(self):
        """Command 0x4f's result as the firmware sends it, unpacked as hx_ctl does (raw): from ver 1 the build's table
        (ending with "mf" and its bin 16 head) and the manifest's 8 sectors as m4/unbound_info.s reads them; an older build
        the map without "ver" and "mf"."""
        if not self.answers:
            raise hx_ctl.HxError("cmd 0x4f refused: status 1, error None")
        env = {"NAM_SCREEN_MIRROR": "1", "NAM_DSP_METER": "1", "NAM_EMMC_ART": "1"}
        if self.identify:
            raw = unbound_info.table([(380, 3250)], env) + self.sectors(fm.SECTOR, fm.SECTORS)
        else:
            raw = unbound_info.pack({"fmt": 1, "blocks": [[380, 3250]], "feat": ["mirror", "meter", "focus", "art"]})
        return msgpack.unpackb(raw, raw=True, strict_map_key=False)


class Ed:
    def __init__(self, floor):
        self.floor = floor

    def request(self, cmd, params=None, timeout=None):
        assert cmd == 0x4f
        self.floor.requests += 1
        return self.floor.reply()


class Ctl:
    def __init__(self, floor):
        self.ed = Ed(floor)


class Poke:
    def __init__(self, floor):
        self.f, self.ctl, self.bulk, self.closed = floor, Ctl(floor), False, False

    def close(self):
        self.closed = True

    def enable_bulk(self):
        if not self.f.developer_file:
            raise FileNotFoundError("live.json")
        self.bulk = True

    def write(self, addr, data):            # the poke: a request a byte (plus the pointer)
        self.f.requests += len(data) + 3
        if self.f.poke:
            self.f.mem[addr - LO:addr - LO + len(data)] = data

    def write_bulk(self, addr, data):
        assert self.bulk, "a bulk write without the fast transfer"
        self.f.requests += -(-len(data) // 496)
        self.f.mem[addr - LO:addr - LO + len(data)] = data

    def call(self, addr, arg=0):
        self.f.requests += 4
        if not self.f.poke:
            return
        buf, sector, count, fn, result = struct.unpack_from("<5I", self.f.mem, addr - LO + 24)
        assert floor_emmc.BUF <= buf and buf + count * 512 <= floor_emmc.LOOK_A, "a transfer over Look A"
        if fn == floor_emmc.READ:
            self.f.mem[buf - LO:buf - LO + count * 512] = self.f.sectors(sector, count)
        else:
            assert fn == floor_emmc.WRITE and sector >= floor_emmc.WRITE_LO
            self.f.put(sector, self.f.mem[buf - LO:buf - LO + count * 512])
            self.f.writes.append((sector, count))
        struct.pack_into("<i", self.f.mem, result - LO, 0)


class Peek:
    def __init__(self, floor):
        self.f = floor

    def window(self, base):
        self.f.windows += 1
        self.f.requests += 1
        return bytes(self.f.mem[base - LO:base - LO + floor_peek.FRAME])

    def screen(self):
        pass

    def close(self):
        pass


@pytest.fixture
def floor(monkeypatch):
    f = Floor()

    def poke():
        if f.busy:
            raise Exception("[Errno 13] Access denied (insufficient permissions)")
        f.last = Poke(f)
        return f.last
    monkeypatch.setattr(fl.fea.floor_poke, "Poke", poke)
    monkeypatch.setattr(floor_peek, "Peek", lambda ctl=None: Peek(f))
    monkeypatch.setattr(fl, "JSON_OUT", False)
    return f


def header(pictures=3, size=240, backgrounds=2, slots=(9, 19)):
    """A picture store header (docs/PICTURE_STORE.md) with a background section and a NAM table."""
    n = 10
    h = bytearray(6144)
    h[:24] = b"HXPC" + struct.pack("<HH", 1, pictures) + bytes(8) + struct.pack("<HHI", size, n, 0x40000C)
    struct.pack_into(f"<{n}H", h, 24, *[k % pictures for k in range(n)])
    struct.pack_into("<H", h, 1784, 381)
    struct.pack_into("<128H", h, 1792, *[(s % pictures) if s + 1 in slots else 0xFFFF for s in range(128)])
    h[2048:2060] = b"HXBG" + struct.pack("<HHI", backgrounds, 900, 0x460000)
    return bytes(h)


def stored_floor(f, hdr=None):
    f.put(fl.fea.STORE, hdr or header())
    f.put(fl.fea.ICON_STORE, b"HXPI" + bytes(508))
    import bg_store
    f.put(bg_store.STORED_SEC, fl.full_table({}, ["desert_dusk", "studio"]))


def record(tmp_path, hdr=None, **extra):
    pic = tmp_path / "slot9.png"
    pic.write_bytes(b"capture nine")
    rec = {"format": 1, "plan": "x", "size": 240, "look_a": True, "pictures": 3, "sectors_a_picture": 225,
           "scenes": ["desert_dusk", "studio"], "icons": True, "cutout": True,
           "pictures_sha": fm.pictures_sha(hdr or header()), "nam": {"9": str(pic)},
           "models_dir": str(tmp_path / "models-named"), **extra}
    path = tmp_path / "floor-sent.json"
    path.write_text(json.dumps(rec), encoding="utf-8")
    return str(path), rec


MANIFEST = {"v": 1, "written": "2026-12-03T14:02:11+01:00", "by": "hx-edit-unbound 0.8.0", "pictures_sha": "ab" * 32,
            "store": {"pictures": 429, "size": 240, "backgrounds": 25, "icons": True, "cutout": True, "look_a": True},
            "packs": {"gear": {"base": "3d", "overlay": {"id": "real-gear", "variant": "named", "version": "2026-12-02",
                                                         "count": 270}},
                      "captures": {"count": 2, "slots": {"9": "a1b2c3d4e5f6", "19": "0123456789ab"}},
                      "scenes": {"count": 2, "ids": ["desert_dusk", "studio"], "ids_sha": fm.ids_sha(["desert_dusk", "studio"])}},
            "names": "real", "backfill": None}


# ---- the format ---------------------------------------------------------------------------------------------------------

def test_round_trip():
    blob = fm.pack(MANIFEST)
    assert len(blob) == fm.SIZE == 8 * 512 and fm.SECTOR == 0x45FFF0
    n = struct.unpack_from("<H", blob, 6)[0]
    assert blob[:8] == b"HXMF" + struct.pack("<HH", 1, n)
    assert struct.unpack_from("<I", blob, 8 + n)[0] == zlib.crc32(blob[:8 + n]) and not any(blob[12 + n:])
    assert json.loads(blob[8:8 + n]) == MANIFEST
    assert fm.parse(blob) == ("ok", MANIFEST, "")
    assert fm.parse(blob[:12 + n]) == ("ok", MANIFEST, ""), "the manifest up to its CRC is enough"


def test_place_is_free():
    """8 sectors past the icon store's furthest firmware read and before the scene table and the backgrounds."""
    import bg_store
    icons_end = fl.fea.ICON_STORE + fl.fea.ICON_HDR + 10230                 # m4/focus_emmc.s MAXSEC
    assert icons_end <= fm.SECTOR and fm.SECTOR + fm.SECTORS <= bg_store.STORED_SEC < bg_store.BG_STORE
    assert floor_emmc.WRITE_LO <= fm.SECTOR
    src = (FLOOR / "m4/focus_emmc.s").read_text(encoding="utf-8")
    assert ".equ MAXSEC, 10230" in src and ".equ STORED_SEC, 0x45fffe" in src
    assert unbound_info.MANIFEST == (fm.SECTOR, fm.SECTORS)


@pytest.mark.parametrize("damage, state", [
    (lambda b: b[:30] + bytes([b[30] ^ 1]) + b[31:], "bad"),               # a JSON byte: the CRC does not match
    (lambda b: b[:-4096 + 9] + b"\0" * (4096 - 9), "bad"),                  # cut after the length
    (lambda b: b[:6] + struct.pack("<H", fm.MAX_JSON + 1) + b[8:], "bad"),  # a length past the 8 sectors
    (lambda b: b"HXMG" + b[4:], "foreign"),                                 # something else
    (lambda b: bytes(len(b)), "none"),                                      # blank
    (lambda b: b"\xff" * len(b), "none"),                                   # blank (erased)
    (lambda b: b"", "none"),                                                # the firmware's nil
])
def test_damage(damage, state):
    got = fm.parse(damage(fm.pack(MANIFEST)))
    assert got[0] == state and got[1] is None, got


def test_crc_over_json_that_is_not_a_manifest():
    raw = b'["not", "an object"]'
    head = b"HXMF" + struct.pack("<HH", 1, len(raw)) + raw
    assert fm.parse(head + struct.pack("<I", zlib.crc32(head)))[0] == "bad"


def test_full_manifest_fits():
    """128 capture slots and 250 long scene names: the names go first, then the slot hashes; it always fits."""
    big = json.loads(json.dumps(MANIFEST))
    big["packs"]["captures"] = {"count": 128, "slots": {str(k): "%012x" % k for k in range(1, 129)}}
    assert fm.parse(fm.pack(big))[1] == big, "128 slots fit with the scenes"
    ids = [f"a_rather_long_scene_name_{k:03}" for k in range(250)]
    big["packs"]["scenes"] = {"count": 250, "ids": ids, "ids_sha": fm.ids_sha(ids)}
    got = fm.parse(fm.pack(big))[1]
    assert "ids" not in got["packs"]["scenes"] and got["packs"]["scenes"]["ids_sha"] == fm.ids_sha(ids)
    assert got["packs"]["captures"]["count"] == 128


def test_check_stale():
    hdr = header()
    man = dict(MANIFEST, pictures_sha=fm.pictures_sha(hdr))
    assert fm.check("ok", man, hdr) == "ok"
    assert fm.check("ok", man, header(pictures=4)) == "stale"
    assert fm.check("ok", man, bytes(6144)) == "stale", "no store"
    assert fm.check("none", None, hdr) == "none"


def test_build_from_a_send(tmp_path):
    _, rec = record(tmp_path)
    gear = MANIFEST["packs"]["gear"]
    man = fm.build(rec, {"gear": gear, "names": "real", "by": "hx-edit-unbound 0.8.0"}, written="2026-12-03T14:02:11+01:00")
    assert man["pictures_sha"] == rec["pictures_sha"] and man["names"] == "real" and man["by"] == "hx-edit-unbound 0.8.0"
    assert man["packs"]["gear"] == gear
    # the capture hash is HX Edit Unbound's floor_send._sha: sha256 of the file, 12 hex digits
    assert man["packs"]["captures"] == {"count": 1, "slots": {"9": hashlib.sha256(b"capture nine").hexdigest()[:12]}}
    assert man["packs"]["scenes"] == {"count": 2, "ids": ["desert_dusk", "studio"],
                                      "ids_sha": hashlib.sha256(b"desert_dusk\nstudio").hexdigest()[:12]}
    assert man["store"] == {"pictures": 3, "size": 240, "backgrounds": 2, "icons": True, "cutout": True, "look_a": True}
    # a CLI send (no packs): the gear from the editor's models folder name, nothing claimed otherwise
    assert fm.build(rec)["packs"]["gear"] == {"base": "3d", "overlay": {"id": "real-gear", "variant": "named", "version": None,
                                                                       "count": None}}
    assert fm.build(dict(rec, models_dir="/x/models-3d"))["packs"]["gear"] == {"base": "3d", "overlay": None}
    assert fm.build(dict(rec, models_dir="/somewhere"))["packs"]["gear"] is None
    assert fm.build(rec, {"gear": None})["packs"]["gear"] is None


def test_from_store():
    hdr = header(pictures=3, size=240, backgrounds=2, slots=(9, 19))
    man = fm.from_store(hdr, b"HXPI" + bytes(508))
    assert man["backfill"] == "store" and man["pictures_sha"] == fm.pictures_sha(hdr)
    assert man["store"]["pictures"] == 3 and man["store"]["size"] == 240 and man["store"]["backgrounds"] == 2
    assert man["store"]["icons"] is True
    assert man["packs"] == {"gear": None, "captures": {"count": 2}, "scenes": {"count": 2}}, "counted, not named"


# ---- status ---------------------------------------------------------------------------------------------------------------

def test_status_reads_the_emmc_without_the_developer_file(floor, tmp_path):
    """A firmware without the identify query (as the Floors out there today): the eMMC through the poke, one window."""
    floor.identify, floor.developer_file = False, False
    stored_floor(floor)
    path, _ = record(tmp_path)
    out = fl.status(path)
    assert out["via"] == "emmc" and out["store"] is True and out["pictures"] == 3 and out["size"] == 240
    assert out["backgrounds"] == 2 and out["icons"] is True and out["table"] is True and out["matches_record"] is True
    assert out["manifest"] is None and out["manifest_state"] == "none" and out["verified"] is True
    assert out["firmware"] == {"artPacks": True, "answers": True, "identify": False, "version": None, "names": None,
                               "feat": ["mirror", "meter", "focus", "art"]}
    assert floor.windows == 1, "one peek window for the header, the icon header, the manifest and the scene table"
    assert not floor.last.bulk and not floor.writes and floor.last.closed
    assert floor.requests < 250, floor.requests


def test_backfill_then_identify(floor, tmp_path):
    """A Floor sent before manifests: --backfill writes one from this PC's record; then the identify query reads it in one
    request (no window, no poke)."""
    stored_floor(floor)
    path, rec = record(tmp_path)
    out = fl.status(path, backfill=True)
    assert out["backfilled"] == "record" and out["manifest_state"] == "ok"
    assert floor.writes == [(fm.SECTOR, fm.SECTORS)], "8 sectors, nothing else"
    state, man, _ = fm.parse(floor.sectors(fm.SECTOR, fm.SECTORS))
    assert state == "ok" and man == out["manifest"] and man["pictures_sha"] == rec["pictures_sha"]
    assert man["packs"]["gear"]["overlay"]["variant"] == "named" and man["packs"]["captures"]["slots"]["9"]
    floor.windows = floor.requests = 0
    out = fl.status(path)
    assert out["via"] == "identify" and out["manifest"] == man and out["matches_record"] is True
    assert out["store"] is True and out["pictures"] == 3 and out["verified"] is False
    assert out["firmware"] == {"artPacks": True, "answers": True, "identify": True, "version": unbound_info.VERSION,
                               "names": "helix", "feat": ["mirror", "meter", "focus", "art"]}
    assert floor.windows == 0 and floor.requests == 1
    floor.windows = 0
    assert fl.status(path, full=True)["verified"] is True and floor.windows == 2, "--full: the eMMC and Focus View's RAM"
    assert fl.status(path, backfill=True)["backfilled"] is None and floor.writes == [(fm.SECTOR, fm.SECTORS)], "only once"


def test_backfill_from_the_store_alone(floor, tmp_path):
    stored_floor(floor)
    out = fl.status(None, backfill=True)
    assert out["backfilled"] == "store" and out["manifest"]["packs"]["gear"] is None
    assert out["matches_record"] is False and out["manifest"]["store"]["pictures"] == 3


def test_backfill_needs_the_developer_file(floor, tmp_path):
    floor.developer_file = False
    stored_floor(floor)
    path, _ = record(tmp_path)
    with pytest.raises(fl.Stop) as e:
        fl.status(path, backfill=True)
    assert e.value.extra["why"] == "no-developer-file" and not floor.writes


def test_backfill_never_over_something_else(floor, tmp_path):
    stored_floor(floor)
    floor.put(fm.SECTOR, b"OTHR" + bytes(508))
    with pytest.raises(fl.Stop):
        fl.status(None, backfill=True)
    assert not floor.writes


def test_no_store_nothing_to_backfill(floor):
    out = fl.status(None, backfill=True)
    assert out["store"] is False and out["manifest_state"] == "none" and not floor.writes


def test_a_damaged_manifest(floor, tmp_path):
    """A CRC that does not match: not believed by either way in; the eMMC still gives the store's facts."""
    hdr = header()
    stored_floor(floor, hdr)
    blob = bytearray(fm.pack(dict(MANIFEST, pictures_sha=fm.pictures_sha(hdr))))
    blob[40] ^= 0x20
    floor.put(fm.SECTOR, bytes(blob))
    out = fl.status(None)
    assert out["via"] == "emmc" and out["manifest"] is None and out["manifest_state"] == "bad"
    assert "CRC" in out["manifest_why"] and out["store"] is True and out["pictures"] == 3
    floor.developer_file = True
    assert fl.status(None, backfill=True)["backfilled"] == "store", "a damaged manifest may be replaced"


def test_a_stale_manifest(floor, tmp_path):
    """Left from an older store (another tool rewrote the pictures): the eMMC way says so."""
    stored_floor(floor)
    floor.put(fm.SECTOR, fm.pack(MANIFEST))                     # pictures_sha "abab...": not this header
    floor.identify = False
    out = fl.status(None)
    assert out["manifest_state"] == "stale" and out["manifest"] is None


def test_identify_without_a_manifest_falls_back_to_the_emmc(floor):
    stored_floor(floor)
    out = fl.status(None)
    assert out["via"] == "emmc" and out["manifest_state"] == "none" and out["store"] is True and out["firmware"]["identify"]


def test_identify_without_a_manifest_and_no_poke(floor):
    """The identify query said there is no manifest and the eMMC cannot be read: Art packs, store unknown."""
    floor.poke = False
    out = fl.status(None)
    assert out["via"] == "identify" and out["firmware"]["artPacks"] is True and out["store"] is None
    assert out["manifest_state"] == "none"


def test_identify_says_names_and_no_pictures(floor, monkeypatch):
    """"real" in feat: built with the real-gear names list. A build without "art" has no Floor pictures: no eMMC read."""
    stored_floor(floor)
    env = {"NAM_EMMC_ART": "1", "NAM_NAMES": "/x/names.json"}
    monkeypatch.setattr(floor, "reply", lambda: msgpack.unpackb(
        unbound_info.table([], env) + floor.sectors(fm.SECTOR, fm.SECTORS), raw=True, strict_map_key=False))
    out = fl.status(None)
    assert out["firmware"]["names"] == "real" and out["firmware"]["artPacks"] is True and out["via"] == "emmc"
    env = {"NAM_DSP_METER": "1"}
    floor.windows = 0
    out = fl.status(None)
    assert out["firmware"]["artPacks"] is False and out["firmware"]["identify"] is True and out["via"] is None
    assert floor.windows == 0 and "no Floor pictures" in out["manifest_why"]


def test_identify_with_something_else_in_the_sectors(floor):
    """Whatever the sectors hold (the firmware sends them as read; the PC checks): not believed, the eMMC way decides."""
    stored_floor(floor)
    floor.put(fm.SECTOR, b"Z" * 512)
    out = fl.status(None)
    assert out["via"] == "emmc" and out["manifest_state"] == "foreign" and out["manifest"] is None and out["store"]


@pytest.mark.parametrize("answers", [True, False])
def test_a_floor_that_cannot_say(floor, answers, capsys):
    """No identify query and no poke (an older build, or stock firmware): HX Edit treats it as without Art packs."""
    floor.identify, floor.answers, floor.poke = False, answers, False
    assert fl.main(["status", "--json"]) == 0
    ev = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert ev["event"] == "status" and ev["firmware"]["artPacks"] is False and ev["via"] is None
    assert ev["firmware"]["answers"] is answers and ev["manifest_state"] == "unread" and ev["store"] is None


def test_busy(floor, capsys):
    floor.busy = True
    assert fl.main(["status", "--json"]) == 1
    ev = json.loads(capsys.readouterr().out.strip())
    assert ev["event"] == "error" and ev["why"] == "busy" and ev["busy"] is True


def test_status_json_shape(floor, tmp_path, capsys):
    """The exact keys `status --json` prints (HX Edit Unbound's floor_send.seen_from_status reads them)."""
    stored_floor(floor)
    path, _ = record(tmp_path)
    fl.status(path, backfill=True)
    capsys.readouterr()
    assert fl.main(["status", "--record", path, "--json"]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 1
    ev = json.loads(lines[0])
    assert set(ev) == STATUS_KEYS and set(ev["firmware"]) == FIRMWARE_KEYS, set(ev) ^ STATUS_KEYS
    assert ev["event"] == "status" and ev["manifest_state"] in fm.STATES
    assert set(ev["manifest"]) == {"v", "written", "by", "pictures_sha", "store", "packs", "names", "backfill"}
    assert set(ev["manifest"]["packs"]) == {"gear", "captures", "scenes"}


# ---- send -----------------------------------------------------------------------------------------------------------------

def test_send_writes_the_manifest_last(floor, tmp_path, monkeypatch, capsys):
    import bg_store
    spb = bg_store.sectors_per_bg()
    hdr = header(pictures=2, size=16, backgrounds=1, slots=(9,))
    pics = [bytes([k + 1]) * 512 for k in range(2)]
    monkeypatch.setattr(fl.fea, "build", lambda size, scenes, assign, theme, cutout, nam=None: (hdr, pics, 1, [bytes(spb * 512)]))
    monkeypatch.setattr(fl, "stock_icons_available", lambda: False)
    scenes = tmp_path / "scenes"
    scenes.mkdir()
    (scenes / "desert_dusk.png").write_bytes(b"")
    pic = tmp_path / "slot9.png"
    pic.write_bytes(b"capture nine")
    gear = {"base": "3d", "overlay": {"id": "real-gear", "variant": "plain", "version": "2026-12-02", "count": 270}}
    inp = {"size": 16, "scenes_dir": str(scenes), "models_dir": None, "theme": None, "mode": 0, "icon_size": None,
           "assign": {"scenes": ["desert_dusk"], "default": "desert_dusk", "category": {}, "preset": {}, "stored": {}},
           "nam": {9: {"picture": str(pic), "icon": None}}, "packs": {"gear": gear, "names": "helix", "by": "test"}}
    jobs, _ = fl.plan(inp, False)
    assert jobs[:2] == [("clear", fl.fea.STORE, bytes(fl.fea.HDR_SECTORS * 512)), ("clear", fm.SECTOR, bytes(fm.SIZE))]
    path = str(tmp_path / "floor-sent.json")
    monkeypatch.setattr(fl, "JSON_OUT", True)
    fl.send(inp, path, False)
    done = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert floor.writes[1] == (fm.SECTOR, fm.SECTORS), "cleared with the headers"
    assert floor.writes[-2][0] == fl.fea.STORE and floor.writes[-1] == (fm.SECTOR, fm.SECTORS), "the manifest last"
    state, man, _ = fm.parse(floor.sectors(fm.SECTOR, fm.SECTORS))
    assert state == "ok" and done["event"] == "done" and done["manifest"] == man
    assert man["pictures_sha"] == fm.pictures_sha(hdr) and man["packs"]["gear"] == gear and man["names"] == "helix"
    assert man["packs"]["captures"]["slots"] == {"9": hashlib.sha256(b"capture nine").hexdigest()[:12]}
    assert man["packs"]["scenes"]["ids"] == ["desert_dusk"] and man["backfill"] is None
    rec = json.loads(Path(path).read_text(encoding="utf-8"))
    assert rec["packs"]["gear"] == gear and rec["packs"]["captures"] == man["packs"]["captures"]
    out = fl.status(path)                                   # and the next start reads it in one request
    assert out["via"] == "identify" and out["manifest"] == man and out["matches_record"]
    # back-filled again from that record (as if the manifest had been lost), it says the same packs
    floor.put(fm.SECTOR, bytes(fm.SIZE))
    again = fl.status(path, backfill=True)["manifest"]
    assert again["backfill"] == "record" and again["packs"] == man["packs"] and again["names"] == "helix"


# ---- the other tools and the read ---------------------------------------------------------------------------------------

def test_tools_that_rewrite_pictures_clear_the_manifest(floor):
    floor.put(fm.SECTOR, fm.pack(MANIFEST))
    p = Poke(floor)
    p.enable_bulk()
    fm.invalidate(p, floor_emmc)
    assert fm.parse(floor.sectors(fm.SECTOR, fm.SECTORS))[0] == "none"
    art = (AUTO / "floor_emmc_art.py").read_text(encoding="utf-8")
    for fn in ("def write(", "def bg_test(", "def bg_off(", "def erase("):
        body = art.split(fn)[1].split("\ndef ")[0]
        assert "floor_manifest.invalidate(p, floor_emmc)" in body, fn
    assert "floor_manifest.invalidate(p, floor_emmc)" in (AUTO / "pedal_picture.py").read_text(encoding="utf-8")


def test_read_many(floor):
    floor.put(0x400000, b"A" * 512 * 12)
    floor.put(0x45FFF0, b"B" * 512 * 16)
    p = Poke(floor)
    a, b = floor_emmc.read_many(p, [(0x400000, 12), (0x45FFF0, 16)])
    assert a == b"A" * 512 * 12 and b == b"B" * 512 * 16 and floor.windows == 1
    floor.poke = False
    floor.mem[:] = bytes(len(floor.mem))
    with pytest.raises(SystemExit, match="did not arrive"):
        floor_emmc.read_many(Poke(floor), [(0x400000, 1)])
    with pytest.raises(AssertionError):
        floor_emmc.read_many(Poke(floor), [(0x400000, 600)])     # past one window / into Look A


def test_backfill_of_a_store_sent_before_the_capture_set_still_matches(floor, tmp_path):
    """A record with the older 2048-byte pictures_sha: the back-filled manifest keeps that hash, so the identify query's
    reading (which compares the two as text) still says the pictures are the ones sent from here."""
    stored_floor(floor)
    path, rec = record(tmp_path, pictures_sha=hashlib.sha256(header()[:2048]).hexdigest())
    assert fl.status(path, backfill=True)["backfilled"] == "record"
    again = fl.status(path)
    assert again["via"] == "identify" and again["matches_record"]
    assert fl.status(path, full=True)["manifest_state"] == "ok", "and the eMMC way still believes it"
