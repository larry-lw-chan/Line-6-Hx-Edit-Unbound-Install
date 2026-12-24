"""helix-floor/floor/auto/floor_emmc.py, the picture tools' eMMC access: its RAM transfer buffer must end below Look A.

Before this, the buffer ran from 0x29F40000 up to 0x29FE0000 (1280 sectors) and a picture upload froze a Floor with
Look A installed: it wrote over Look A's running code at 0x29F60000. No Floor here: the transfers are recorded."""
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AUTO = ROOT / "helix-floor/floor/auto"
FLOOR = ROOT / "helix-floor/floor"


def load():
    sys.path[:0] = [str(AUTO), str(AUTO / "hx"), str(FLOOR)]
    try:
        import hx_ctl  # noqa: F401
    except ImportError:                     # (msgpack / pyusb not installed: only the constants are needed here)
        sys.modules["hx_ctl"] = types.ModuleType("hx_ctl")
    import floor_emmc
    return floor_emmc


def test_buffer_ends_below_look_a():
    fe = load()
    import json
    man = json.loads((FLOOR / "m4/look_a.json").read_text(encoding="utf-8"))
    look_sdram = [int(man["boot_va"], 16)] + [int(e["at"], 16) for e in man["parts"].values() if e["at"].startswith("0x29")]
    assert fe.LOOK_A == min(look_sdram)                      # Look A's first SDRAM part (its boot module)
    assert fe.BUF + fe.MAX * 512 <= fe.LOOK_A
    assert fe.STUB + 0x100 <= fe.BUF


def test_long_transfers_go_in_pieces(monkeypatch):
    fe = load()
    sent = []
    monkeypatch.setattr(fe, "_write", lambda p, s, d: sent.append(("w", s, len(d) // 512)))
    monkeypatch.setattr(fe, "_read", lambda p, s, n: sent.append(("r", s, n)) or bytes(n * 512))
    fe.write(None, 0x460000, bytes(1500 * 512))             # one Focus View background: 1500 sectors
    data = fe.read(None, 0x460000, 1500)
    assert len(data) == 1500 * 512
    m = fe.MAX
    assert sent == [("w", 0x460000, m), ("w", 0x460000 + m, m), ("w", 0x460000 + 2 * m, 1500 - 2 * m),
                    ("r", 0x460000, m), ("r", 0x460000 + m, m), ("r", 0x460000 + 2 * m, 1500 - 2 * m)]
    assert all(fe.BUF + n * 512 <= fe.LOOK_A for _, _, n in sent)


def test_one_transfer_never_reaches_look_a():
    fe = load()
    import pytest
    with pytest.raises(AssertionError):
        fe._write(None, 0x460000, bytes((fe.MAX + 1) * 512))
    with pytest.raises(AssertionError):
        fe._read(None, 0x460000, fe.MAX + 1)


def test_live_focus_module_below_the_buffer():
    load()
    text = (AUTO / "floor_emmc_art.py").read_text(encoding="utf-8")
    import re
    live = int(re.search(r"^LIVE_VA = (0x[0-9A-Fa-f]+)", text, re.M).group(1), 16)
    fe = load()
    assert live + 0x4000 <= fe.BUF                          # the module is about 2.6 KB
