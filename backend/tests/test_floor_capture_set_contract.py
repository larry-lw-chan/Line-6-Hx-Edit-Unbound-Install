"""The capture picture set, end to end with the Floor tool's own code (hx-unbound-floor #48, floor_look.py send / look /
status) on its own stand-in Floor (its tests' Floor: no USB, no firmware art): the files this editor writes go in, the
tool's lines and record come back through this editor's adapters (floor_send: floor_set, linkable, compare, missing_slots,
note_look, look_store).

Needs a checkout of hx-unbound-floor with the capture set (HX_UNBOUND_FLOOR, else ../hx-unbound-floor next to this
editor): skipped without one, or with an older one."""
import io
import json
import os
import sys
from contextlib import redirect_stdout
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))

import capture_icons  # noqa: E402
import floor_send  # noqa: E402
import floor_store  # noqa: E402


def _checkout():
    for place in (os.environ.get('HX_UNBOUND_FLOOR'), ROOT.parents[1] / 'hx-unbound-floor'):
        if place and (Path(place) / 'tests' / 'test_capture_set.py').is_file():
            return Path(place)
    return None


CHECKOUT = _checkout()
# The Floor tool reads HX Edit's own res folder for the model pictures (Helix.sym, art_map.RES).
RES = Path(os.environ.get('HX_EDIT_RES', r'C:\Program Files (x86)\Line6\HX Edit\res'))
pytestmark = [pytest.mark.skipif(CHECKOUT is None, reason='needs an hx-unbound-floor checkout with the capture set (#48)'),
              pytest.mark.skipif(not (RES / 'Helix.sym').is_file(),
                                 reason="needs HX Edit 3.82's res folder (Helix.sym): set HX_EDIT_RES")]
if CHECKOUT is not None:
    sys.path.insert(0, str(CHECKOUT / 'tests'))
    pytest.importorskip('msgpack')
    import test_capture_set as floor_tests  # noqa: E402
    from test_floor_manifest import floor, fl, fm  # noqa: E402,F401  (floor: the stand-in Floor, a fixture)
    import store_input  # noqa: E402


@pytest.fixture
def stand_in(floor, tmp_path, monkeypatch):
    """The stand-in Floor with #48's small store builders, and this editor's folders: the whole capture set (every
    capture_icons id, a picture each), a picture of one's own, a scene."""
    monkeypatch.setattr(fl.fea, 'build', floor_tests.fake_build)
    monkeypatch.setattr(fl.fea, 'icons_build', floor_tests.fake_icons)
    monkeypatch.setattr(fl, 'stock_icons_available', lambda: True)
    full = tmp_path / 'full'
    full.mkdir()
    for ident in capture_icons.known_icons():
        (full / f'{ident}.png').write_bytes(ident.encode())
    pictures = tmp_path / 'pictures'
    pictures.mkdir()
    for own in ('u_00000000000000a1', 'u_00000000000000b2'):
        (pictures / f'{own}.png').write_bytes(own.encode())
    scenes = tmp_path / 'scenes'
    scenes.mkdir()
    (scenes / 'studio.png').write_bytes(b'')
    return floor, tmp_path, full, pictures, scenes


def store_of(stand, slots, with_set=True):
    """floor_store.build's file, as Send to Floor / a look writes it (store_packs for "packs"). slots: {slot: a capture
    picture id, or an uploaded picture's id}."""
    _, tmp, full, pictures, scenes = stand
    memory = {slot: {'name': f'capture {slot}', 'contentId': f'c{slot}'} for slot in slots}
    payloads = {f'c{slot}': {'icon': ident} for slot, ident in slots.items()}
    look = {'gearArt': str(full), 'scenesDir': str(scenes), 'assign': {'scenes': ['studio'], 'default': 'studio'},
            'pictureSize': 16}
    if with_set:
        look['captureSet'] = str(full)
    store = floor_store.build(memory, payloads, pictures=str(pictures), look=look)
    store['backgrounds']['cutout'] = True
    store['packs'] = floor_send.store_packs(store, {})
    return store


def run(stand, kind, store, name):
    """floor_look.py's main, as the window runs it (--json): its last line."""
    _, tmp, *_ = stand
    path = tmp / f'{name}.json'
    floor_store.write(path, store)
    out = io.StringIO()
    args = [kind, '--input', str(path), '--record', str(tmp / 'floor-sent.json'), '--json'] + (['--no-look-a'] if kind == 'send' else [])
    with redirect_stdout(out):
        fl.main(args)
    lines = [json.loads(line) for line in out.getvalue().splitlines() if line.startswith('{')]
    return lines[-1]


def record(stand):
    return json.loads((stand[1] / 'floor-sent.json').read_text(encoding='utf-8'))


def manifest(stand):
    return fm.parse(stand[0].sectors(fm.SECTOR, fm.SECTORS))[1]


def test_the_editors_files_through_the_floor_tool(stand_in):
    one = {21: 'small_blackface_combo', 5: 'u_00000000000000a1'}
    sent = run(stand_in, 'send', store_of(stand_in, one), 'send')
    assert sent['event'] == 'done', sent
    rec = record(stand_in)
    whole = sorted(capture_icons.known_icons())
    # the record and the manifest name this editor's set: the Art packs row says "108 on the Floor"
    assert floor_send.floor_set(rec) == {'id': 'nam-gear-art', 'version': 'gear-art-2026-11-22', 'count': 108,
                                         'ids_sha': floor_send._ids_sha(whole)}
    man = manifest(stand_in)
    assert man['packs']['captures']['set'] == floor_send.floor_set(rec)
    assert man['by'] == floor_send.packs_now(store_of(stand_in, one), {})['by']
    assert floor_send._capture_set_floor(man['packs']['captures'], {'count': 108, 'ids_sha': floor_send._ids_sha(whole),
                                                                    'version': floor_send.CAPTURE_VERSION})['state'] == 'on'
    # what the Floor holds is what this editor would send: in step
    now = floor_send.packs_now(store_of(stand_in, one), {})
    diff = floor_send.compare(now, man['packs'], floor_send.linkable(rec))
    assert (diff['slots'], diff['links'], diff['set']) == ([], [], None)
    assert floor_send.record_packs(rec)['captures']['slots'] == man['packs']['captures']['slots']

    # slot 29 plays a capture of the same gear, slot 7 one no slot showed, slot 6 the picture of one's own slot 5 had
    two = {**one, 29: 'small_blackface_combo', 7: 'tweed_combo', 6: 'u_00000000000000a1'}
    store = store_of(stand_in, two)
    diff = floor_send.compare(floor_send.packs_now(store, {}), man['packs'], floor_send.linkable(rec))
    assert (diff['slots'], diff['links']) == ([], ['6', '7', '29'])
    assert floor_send.look_hash(store, rec) != floor_send.look_hash(store_of(stand_in, one), rec)     # (a look change)
    line = run(stand_in, 'look', floor_send.look_store(store, rec), 'look')
    assert line['event'] == 'look', line
    assert line['slots'] == {'5': floor_send._sha(stand_in[3] / 'u_00000000000000a1.png'),
                             '6': floor_send._sha(stand_in[3] / 'u_00000000000000a1.png'),
                             '7': 'tweed_combo', '21': 'small_blackface_combo', '29': 'small_blackface_combo'}
    assert line['manifest'] == manifest(stand_in)
    rec = record(stand_in)
    # the look's line carries the new manifest: kept as the reading, the page is in step without reading the Floor
    floor_send.save_seen({'at': 1, 'ok': True, 'store': True, 'manifest': man, 'firmware': {}}, stand_in[1])
    floor_send.note_look(line, stand_in[1])
    seen = floor_send.load_seen(stand_in[1])
    diff = floor_send.compare(floor_send.packs_now(store, {}), seen['manifest']['packs'], floor_send.linkable(rec))
    assert (diff['slots'], diff['links']) == ([], [])

    # a picture of one's own that was never sent: that slot stays as it is, the rest of the look goes on (here nothing
    # else changed, so nothing is written), and the line names the picture; the editor names the slot
    writes = list(stand_in[0].writes)
    three = {**two, 30: 'u_00000000000000b2'}
    store = store_of(stand_in, three)
    diff = floor_send.compare(floor_send.packs_now(store, {}), manifest(stand_in)['packs'], floor_send.linkable(rec))
    assert (diff['slots'], diff['links']) == (['30'], [])                         # (the page says so before trying)
    line = run(stand_in, 'look', floor_send.look_store(store, rec), 'missing')
    assert (line['event'], line['missing_captures']) == ('look', ['u_00000000000000b2.png']), line
    assert floor_send.missing_slots(line, store) == ['30']
    assert stand_in[0].writes == writes

    # the status line (Check the Floor again): through seen_from_status, the same manifest
    status = run(stand_in, 'status', store, 'unused')
    seen = floor_send.seen_from_status(status, 2)
    assert seen['ok'] and seen['manifest']['packs']['captures'] == manifest(stand_in)['packs']['captures']


def test_a_record_from_before_the_set(stand_in):
    """A Floor sent before the set (no "captures" in the record): the look file leaves the capture slots out, so the
    look still goes; with them in (an editor from before the set), it goes too, and names the slot that changed."""
    one = {21: 'small_blackface_combo'}
    sent = run(stand_in, 'send', store_of(stand_in, one, with_set=False), 'send')
    assert sent['event'] == 'done', sent
    rec = record(stand_in)
    del rec['captures']                                         # (as a record from before #48 has none)
    (stand_in[1] / 'floor-sent.json').write_text(json.dumps(rec), encoding='utf-8')
    assert floor_send.floor_set(rec) is None and floor_send.linkable(rec) == set()
    store = store_of(stand_in, {**one, 29: 'tweed_combo'})
    assert floor_send.look_hash(store, rec) == floor_send.look_hash(store_of(stand_in, one), rec)
    line = run(stand_in, 'look', floor_send.look_store(store, rec), 'look')
    assert line['event'] == 'look' and line['slots'] is None, line
    # (an editor from before the set lists every slot in every look: the tool keeps the slots as sent and lets the rest
    # of the look go on, naming the changed slot's picture; capture-set review X2)
    line = run(stand_in, 'look', store, 'unstripped')
    assert line['event'] == 'look' and line['slots'] is None, line
    assert floor_send.missing_slots(line, store) == ['29']


# ---- the look that goes by itself at start and close (capture-set review E1) -------------------------------------------

def tables(stand):
    """The capture slots linked on the Floor's eMMC: (picture store's slot table, icon store's), as sets of slot numbers."""
    import struct
    f = stand[0]
    pic = struct.unpack_from('<128H', f.sectors(fl.fea.STORE, fl.fea.HDR_SECTORS), 1792)
    icon = struct.unpack_from('<128H', f.sectors(fl.fea.ICON_STORE, fl.fea.ICON_HDR), 1920)
    return ({k + 1 for k, v in enumerate(pic) if v != 0xFFFF}, {k + 1 for k, v in enumerate(icon) if v != 0xFFFF})


def sent_and_applied(stand, slots):
    store = store_of(stand, slots)
    assert run(stand, 'send', store, 'send')['event'] == 'done'
    floor_send.mark_applied(store, stand[1])                  # (the look now on the Floor)
    return store, record(stand)


def test_an_empty_floor_memory_does_not_unlink_the_floors_captures(stand_in):
    """floor-memory.json lost or unreadable: this editor remembers no capture slot. The look that goes by itself at the
    next start must not take every capture's picture off the Floor."""
    store, rec = sent_and_applied(stand_in, {21: 'small_blackface_combo', 5: 'u_00000000000000a1'})
    assert tables(stand_in) == ({5, 21}, {5, 21})
    line = run(stand_in, 'look', floor_send.look_store(store_of(stand_in, {}), rec), 'look')
    assert line['event'] == 'look', line
    assert tables(stand_in) == ({5, 21}, {5, 21}), f'capture slots unlinked: tables now {tables(stand_in)}'
    assert set(record(stand_in)['captures']['slots']) == {'5', '21'}
    assert set(manifest(stand_in)['packs']['captures']['slots']) == {'5', '21'}


def test_a_forgotten_slot_keeps_its_picture(stand_in):
    """A slot whose name changed on the Floor is forgotten until the NAM tab reads it again: its picture stays until this
    editor knows what the slot holds. One it remembers with no capture picture now is listed as null: unlinked."""
    store, rec = sent_and_applied(stand_in, {21: 'small_blackface_combo', 5: 'u_00000000000000a1'})
    run(stand_in, 'look', floor_send.look_store(store_of(stand_in, {5: 'u_00000000000000a1'}), rec), 'look')
    assert 21 in tables(stand_in)[0] and 21 in tables(stand_in)[1], f'slot 21 was unlinked: {tables(stand_in)}'
    # (store_contents lists a remembered slot without a picture as null)
    fewer = store_of(stand_in, {5: 'u_00000000000000a1'})
    fewer['nam']['slots']['21'] = None
    line = run(stand_in, 'look', floor_send.look_store(fewer, record(stand_in)), 'look')
    assert line['event'] == 'look', line
    assert tables(stand_in) == ({5}, {5})


# ---- the pair's versions (capture-set review X1) ---------------------------------------------------------------------

def test_the_send_file_keeps_its_capture_pictures_through_these_tools(stand_in, tmp_path):
    """This editor's send file through the Floor tool's own reader: the slots of the set have a picture to send. Tools
    that cannot read nam.set (from before #48) would send none: this editor does not use them (tools_contract)."""
    assert floor_send.tools_contract(CHECKOUT) >= floor_send.TOOLS_CONTRACT, 'these Floor tools are older than this editor'
    store = store_of(stand_in, {21: 'small_blackface_combo', 29: 'small_blackface_combo'})
    assert store['nam']['slots']['21'] == {'ident': 'small_blackface_combo'}
    inp = store_input.normalize(json.loads(json.dumps(store)))
    assert inp['nam_set'] is not None and len(inp['nam_set']) == len(capture_icons.known_icons())
    assert {s for s, e in inp['nam'].items() if e.get('picture')} == {21, 29}


def test_a_picture_that_needs_a_send_does_not_hold_back_a_background_change(stand_in):
    """Capture-set review E2: before the capture set a look never read the capture slots, so a background change went on
    whatever the captures were. An uploaded picture never sent (slot 30) and a preset's own background in the same look:
    the background reaches the Floor, slot 30 waits for a send, and the page says so once."""
    import bg_store
    store, rec = sent_and_applied(stand_in, {21: 'small_blackface_combo', 5: 'u_00000000000000a1'})
    three = store_of(stand_in, {21: 'small_blackface_combo', 5: 'u_00000000000000a1', 30: 'u_00000000000000b2'})
    three['backgrounds']['assign']['stored'] = {'5': 'studio'}               # (the background change)
    before = stand_in[0].sectors(bg_store.STORED_SEC, 2)
    line = run(stand_in, 'look', floor_send.look_store(three, rec), 'look')
    assert stand_in[0].sectors(bg_store.STORED_SEC, 2) != before, f"the background change did not reach the Floor: {line}"
    assert tables(stand_in) == ({5, 21}, {5, 21})
    assert floor_send.missing_slots(line, three) == ['30']
