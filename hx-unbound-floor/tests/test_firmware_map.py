"""helix-floor/docs/firmware_map.json, the firmware map's machine-readable half (docs/FIRMWARE_MAP.md is the prose).

Without firmware (CI): the map against itself and against the code.
  - no two regions of one address space share an address, unless one says it is `within` the other or both carry the
    same `alt_group` (alternatives that never exist together). A tool's RAM buffer over Look A's code froze a Floor on
    2026-12-02; both ranges are in the map now, and each is tied to the constant in the code (`code_check`), so moving
    either one into the other fails here.
  - no two patches over the same stock bytes, no Global Setting ID with two owners, no editor command with two owners
    (stock's commands count as taken)
  - the setting clashes that open pull requests would add are exactly the ones the map lists
  - every setting ID our code names is in the map, named in exactly the files the map says
  - every SDRAM address literal in helix-floor/floor above what stock names lies in a region of the map
  - every build flag the code reads is in the map
  - the recorded reference mixes are consistent with the regions, and the module files they were measured with have
    not changed size since (else: re-measure)

With the stock Floor 3.80.0 file (HX_FLOOR_HXF, marker `firmware`): the stock-image facts the map names (segments, the
ranges the reset code zeroes, the stock bytes under every hook, by hash; no stock code naming an address in the RAM
we use), and the reference mixes built again: every module must land where the map says.

When one of these fails, the map and the code disagree. Find out which is wrong first.
`python helix-floor/scripts/firmware_map.py measure STOCK.hxf --update` rewrites the reference mixes after a change
that is meant to move things.
"""
import copy
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "helix-floor" / "scripts"))
import firmware_map as fm  # noqa: E402


@pytest.fixture(scope="module")
def m():
    return fm.load()


def region(m, rid):
    return next(r for r in m["regions"] if r["id"] == rid)


# ---- without firmware ----

def test_shape(m):
    assert fm.shape_problems(m) == []


def test_no_overlap_but_the_listed_hazards(m):
    """No two regions share memory and no two patches share stock bytes, except the pairs the map lists in
    `known_overlaps`: hazards that are known, explained in FIRMWARE_MAP.md, and still in the code. A new overlap
    fails here; so does a listed one that has been fixed, until it is taken off the list."""
    assert fm.overlap_problems(m) == []


def test_every_known_overlap_is_a_real_one(m):
    found = {frozenset((a, b)) for a, b, _ in
             fm.region_overlap_pairs(m["regions"]) + fm.hook_overlap_pairs(m["hooks"]) if b}
    assert {frozenset((k["a"], k["b"])) for k in m["known_overlaps"]} == found


def test_no_setting_id_has_two_owners_on_main(m):
    on_main, _ = fm.setting_clashes(m["settings"])
    assert on_main == []


def test_open_pull_requests_setting_clashes_are_the_listed_ones(m):
    """PR #38's pool and PR #39's switch take IDs Look A already uses. Known, and listed: when a pull request changes
    its IDs (or another one clashes), this fails until the map says so."""
    _, proposed = fm.setting_clashes(m["settings"])
    assert proposed == m["settings"]["known_clashes"]
    assert {c["id"] for c in proposed} >= {118, 119}


def test_no_editor_command_has_two_owners(m):
    assert fm.message_clashes(m["messages"]) == []


def test_map_repeats_the_code_constants(m):
    assert fm.code_check_problems(m) == []


def test_every_build_flag_is_in_the_map(m):
    assert fm.flag_problems(m) == []


def test_recorded_mixes_are_consistent(m):
    assert fm.measured_problems(m) == []


def test_setting_ids_in_code_are_the_maps(m):
    assert fm.setting_code_problems(m) == []


def test_sdram_literals_lie_in_regions(m):
    assert fm.sdram_literal_problems(m) == []


def test_measured_inputs_have_not_changed(m):
    assert m["measured"]["inputs"] and fm.input_problems(m) == []


def test_document_tables_are_current(m):
    """FIRMWARE_MAP.md's tables are made from the JSON (`firmware_map.py doc`): change the JSON, regenerate."""
    assert fm.doc_problems(m) == []


def test_whole_check_passes(m):
    assert fm.check(m) == []


# The checks themselves: each must notice the fault it is there for.

def test_check_catches_the_december_freeze(m):
    """The old eMMC tool buffer, 0x29F40000..0x29FE0000 (1280 sectors), against Look A at 0x29F60000."""
    bad = copy.deepcopy(m)
    buf = region(bad, "emmc-tool-buffer")
    buf["start"], buf["end"] = "0x29f40000", "0x29fe0000"
    got = fm.region_overlaps(bad["regions"])
    assert any("emmc-tool-buffer" in line and "look-a" in line for line in got), got
    assert any("emmc-tool-buffer" in line for line in fm.code_check_problems(bad))   # and the code no longer agrees


def test_check_catches_a_module_past_look_a(m):
    """What PR #38 did as first written: a module after segment 1 that runs past Look A's header module."""
    bad = copy.deepcopy(m)
    mix = next(k for k, r in bad["measured"]["mixes"].items() if r["look_a"] and r["look_a_fits"])
    rec = bad["measured"]["mixes"][mix]
    seg1 = rec["segments"][1]
    seg1[1] = hex(fm.h(region(bad, "look-a-header")["start"]) - fm.h(seg1[0]) + 4)
    assert any(mix in line for line in fm.measured_problems(bad))


def test_check_catches_a_second_owner_of_a_setting(m):
    bad = copy.deepcopy(m)
    bad["settings"]["ids"].append({"id": 118, "name": "x", "owner": "someone-else", "status": "main", "evidence": "CODE"})
    on_main, _ = fm.setting_clashes(bad["settings"])
    assert on_main and on_main[0][0] == 118


def test_check_catches_two_patches_on_one_site(m):
    bad = copy.deepcopy(m)
    first = bad["hooks"][0]
    bad["hooks"].append(dict(first, id="another", owner="someone-else"))
    assert fm.hook_overlaps(bad["hooks"])


def test_check_catches_an_unlisted_flag(m):
    bad = copy.deepcopy(m)
    bad["flags"] = [f for f in bad["flags"] if f["name"] != "NAM_TABLES_SDRAM"]
    assert any("NAM_TABLES_SDRAM" in line for line in fm.flag_problems(bad))


def test_check_catches_a_new_setting_in_code(m):
    """What PR #39 does: a settings framework names 118 in a new file, the map untouched. And an ID nobody owns."""
    found = {k: set(v) for k, v in fm.settings_in_code().items()}
    found[118].add("helix-floor/floor/settings.py")
    found[200] = {"helix-floor/floor/settings.py"}
    bad = fm.setting_code_problems(m, found)
    assert any(line.startswith("setting 118") for line in bad) and any(line.startswith("setting 200") for line in bad)


def test_check_catches_a_new_command_on_a_stock_number(m):
    bad = copy.deepcopy(m)
    bad["messages"].append({"id": "0x57", "transport": "USB, HX Edit editor service 6 (MessagePack)", "owner": "new",
                            "status": "main"})
    assert any("0x57" in line for line in fm.message_clashes(bad["messages"]))


def test_check_catches_a_focus_view_buffer_moved(m):
    """focus_emmc.s's CACHE moved (say, into Look A) without the map: the region's code_check no longer agrees."""
    bad = copy.deepcopy(m)
    region(bad, "focus-cache")["start"] = "0x29f60000"
    assert any("focus-cache" in line for line in fm.code_check_problems(bad))


def test_check_catches_an_sdram_address_in_no_region(m):
    bad = copy.deepcopy(m)
    bad["regions"] = [r for r in bad["regions"] if r["id"] != "focus-stb"]
    assert any(line.startswith("0x29902000") for line in fm.sdram_literal_problems(bad))


def test_check_catches_a_module_that_grew(m):
    """unbound_info.bin grew by 32 bytes in #47; the full builder mix has 4 bytes before Look A."""
    bad = copy.deepcopy(m)
    p = next(iter(bad["measured"]["inputs"]))
    bad["measured"]["inputs"][p] -= 8
    assert any(p in line and "re-measure" in line for line in fm.input_problems(bad))


def test_look_a_parts_are_the_manifests(m):
    """m4/look_a.json (what the build really places) against the map's Look A regions."""
    import json
    man = json.loads((ROOT / "helix-floor/floor/m4/look_a.json").read_text(encoding="utf-8"))
    ids = {"header": "look-a-header", "panel": "look-a-panel", "font": "look-a-font", "far": "look-a-panel-far",
           "meter": "look-a-meters"}
    for part, rid in ids.items():
        r, e = region(m, rid), man["parts"][part]
        size = (ROOT / "helix-floor/floor/m4" / e["file"]).stat().st_size
        assert fm.h(r["start"]) == int(e["at"], 16), part
        assert int(e["at"], 16) + size <= fm.h(r["end"]), f"{part}: {size} bytes do not fit the map's room"
    assert fm.h(region(m, "look-a-boot")["start"]) == int(man["boot_va"], 16)
    assert (fm.h(region(m, "look-a-reset")["start"]), fm.h(region(m, "look-a-reset")["end"])) == \
        (int(man["reset"]["at"], 16), int(man["reset"]["end"], 16))
    assert (fm.h(region(m, "look-a-m0")["start"]), fm.h(region(m, "look-a-m0")["end"])) == \
        (int(man["m0"]["at"], 16), int(man["m0"]["end"], 16))
    for boot in man["boot"].values():
        size = (ROOT / "helix-floor/floor/m4" / boot["file"]).stat().st_size
        assert int(man["boot_va"], 16) + size <= fm.h(region(m, "look-a-boot")["end"])


# ---- with the stock Floor file ----

@pytest.fixture(scope="module")
def stock():
    path = os.environ.get("HX_FLOOR_HXF")
    if not path:
        pytest.skip("HX_FLOOR_HXF is not set")
    return path


@pytest.mark.firmware
def test_stock_image_facts(m, stock):
    pytest.importorskip("capstone")
    assert fm.stock_problems(m, stock) == []


@pytest.mark.firmware
def test_reference_mixes_build_where_the_map_says(m, stock, tmp_path):
    built = fm.measure(m, stock, work=str(tmp_path))
    assert set(built) == set(m["measured"]["mixes"])
    assert fm.measure_problems(m, built) == []
