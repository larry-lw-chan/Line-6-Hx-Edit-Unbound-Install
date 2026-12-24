"""Floor look's Art packs in every layout and in Focus Mode: one component (floor_packs.js) on the Workbench's Floor look
(its three layouts), Focus Mode's Change look and the classic Floor look page: a fourth tab after a divider (one
sentence on what HX Edit and the Floor show with the one button that fixes a difference, Show gear as, every pack on
this PC and on the Floor) and one line at the right of the other tabs. One state behind it (floor_send.packs_state),
read from the Floor at start and close (floor-seen.json) or, without a reading, from this PC's last send. No device, no
network and no send window here."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
import zipfile

ROOT = Path(__file__).resolve().parents[1] / 'src'
UI = ROOT.parent.parent / 'frontend' / 'ui'          # the pages, their scripts and pictures
sys.path.insert(0, str(ROOT))

import floor_send  # noqa: E402
import focus_view  # noqa: E402
import workbench  # noqa: E402
from test_floor_send import FakeLibrary, FakeMemory  # noqa: E402
from test_focus_view import NODE, FakePane, resources  # noqa: E402


def run_js_source(source, expression):
    """The value of a JavaScript expression after the given source (UTF-8 both ways: the words have "…" and "’")."""
    import subprocess
    with tempfile.TemporaryDirectory() as folder:
        script = Path(folder) / 'piece.cjs'
        script.write_text(source + f'\nprocess.stdout.write(JSON.stringify({expression}));', encoding='utf-8')
        done = subprocess.run([NODE, str(script)], capture_output=True, encoding='utf-8', timeout=30)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


class FloorActionsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.library = FakeLibrary(self.root)
        self.said = []

    def actions(self, **options):
        options.setdefault('say', lambda words, busy=False: self.said.append((words, busy)))
        return floor_send.FloorActions(self.library, memory_of=FakeMemory, relaunch=['launcher'], settings={},
                                       close_after=None, **options)

    def test_the_state_is_packs_state_with_the_download(self):
        actions = self.actions()
        rows = [{'id': 'real-named', 'pc': {'state': 'not-downloaded'}}, {'id': 'captures', 'pc': {'state': 'count', 'count': 2}}]
        with mock.patch.object(floor_send, 'packs_state', side_effect=lambda *a: {'rows': rows, 'art': a[3]}) as state:
            self.assertEqual(actions.state(), {'rows': rows, 'art': None})
            actions.art = {'variant': 'named', 'done': 5, 'total': 10, 'running': True, 'stop': threading.Event()}
            found = actions.state(fresh=False)
        self.assertEqual(state.call_count, 1)                    # (progress reuses the last state: no rebuild per MB)
        self.assertEqual(found['art'], {'variant': 'named', 'done': 5, 'total': 10, 'running': True})
        self.assertEqual(found['rows'][0]['pc'], {'state': 'downloading', 'done': 5, 'total': 10})   # only its row moves
        self.assertEqual(found['rows'][1], rows[1])

    def test_a_failing_state_is_said_not_raised(self):
        with mock.patch.object(floor_send, 'packs_state', side_effect=OSError('no folder')):
            found = self.actions().state()
        self.assertEqual((found['ready'], found['headline'], found['chip']), (False, {'key': 'error', 'message': 'no folder'}, None))

    def test_send_apply_and_check_start_the_window_with_the_launchers_command_line(self):
        actions = self.actions()
        with mock.patch.object(floor_send, 'start_window') as start:
            self.assertTrue(actions.hand_over('send'))
            self.assertTrue(actions.hand_over('apply'))
            self.assertTrue(actions.hand_over('check'))
            self.assertFalse(actions.hand_over('erase'))
        self.assertEqual([c.args[0] for c in start.call_args_list], ['send', 'apply', 'check'])
        self.assertEqual(start.call_args.args[3], ['launcher'])
        self.assertIn('HX Edit closes now', self.said[0][0])
        self.assertIn('Reading your Floor', self.said[2][0])

    def test_show_gear_as_keeps_one_of_the_four_choices(self):
        actions = self.actions()
        self.assertTrue(actions.use('real-plain'))
        self.assertEqual(actions.settings, {'showGearAs': 'real-plain', 'realNames': True})
        self.assertTrue(actions.use('helix-3d'))
        self.assertEqual(actions.settings, {'showGearAs': 'helix-3d', 'realNames': False})
        self.assertFalse(actions.use('real-sepia'))

    def test_hx_edit_closes_only_after_the_window_started(self):
        actions = floor_send.FloorActions(self.library, memory_of=FakeMemory, relaunch=[], settings={}, close_after=0,
                                          say=lambda *a: self.said.append(a))
        with mock.patch.object(floor_send, 'start_window', side_effect=floor_send.SendError('Missing: the Floor tools.')), \
                mock.patch.object(floor_send, 'close_hx_edit') as close, mock.patch.object(threading, 'Timer') as timer:
            self.assertFalse(actions.hand_over('send'))
        timer.assert_not_called()
        close.assert_not_called()
        self.assertEqual(self.said, [('Floor: Missing: the Floor tools.',)])
        with mock.patch.object(floor_send, 'start_window'), mock.patch.object(floor_send.threading, 'Timer') as timer:
            self.assertTrue(actions.hand_over('apply'))
        self.assertIs(timer.call_args.args[1], floor_send.close_hx_edit)

    def test_the_download_reports_through_post_and_stops(self):
        posted, finished = [], threading.Event()

        def post(art):
            posted.append(art)
            if not art.get('running'):
                finished.set()
        actions = self.actions(post=post)

        def download(variant, progress, stop):
            progress(10, 20)
            self.assertTrue(actions.art_stop())                 # Stop while it runs
            self.assertTrue(stop.is_set())
            raise floor_send.SendError('Download stopped.')
        self.assertTrue(actions.art_get('plain', download))
        self.assertFalse(actions.art_get('plain', download))     # one at a time
        self.assertTrue(finished.wait(5))
        self.assertFalse(actions.art_get('nonsense', download))
        self.assertEqual(posted[0], {'done': 10, 'total': 20, 'phase': 'download', 'running': True})
        self.assertEqual(posted[-1], {'running': False, 'error': 'Download stopped.'})
        for art in posted:
            actions.art_event(art)
        self.assertEqual(self.said[-1], ('Download stopped.', False))
        with mock.patch.object(floor_send, 'packs_state', side_effect=lambda *a: {'rows': [], 'art': a[3]}):
            self.assertFalse(actions.state()['art']['running'])

    def test_the_download_words(self):
        actions = self.actions()
        actions.art = {'variant': 'named', 'running': True}
        self.assertEqual(actions.art_event({'done': 12e6, 'total': 246e6, 'running': True}),
                         'Downloading the real-gear pictures: 12 of 246 MB')
        self.assertEqual(actions.art_event({'phase': 'unzipping', 'running': True}), 'Unzipping the real-gear pictures …')
        self.assertIn('270 pictures', actions.art_event({'running': False, 'count': 270}))


class PacksStateTests(unittest.TestCase):
    """packs_state: what HX Edit shows and what the Floor has, pack by pack, with the one sentence's key and the chip's."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.library = FakeLibrary(self.folder)
        self.art = self.folder / 'art'
        (self.art / 'named').mkdir(parents=True)
        for name in ('amp_one', 'amp_two', 'drive'):
            (self.art / 'named' / f'{name}.png').write_bytes(name.encode())
        pics = self.folder / 'pics'
        pics.mkdir()
        (pics / 'three.png').write_bytes(b'three')
        (pics / 'seven.png').write_bytes(b'seven')
        self.store = {'nam': {'slots': {'3': {'picture': str(pics / 'three.png')}, '7': {'picture': str(pics / 'seven.png')}}}}
        self.named = {'realNames': True, 'showGearAs': 'real-named', 'realGearArt': {'folder': str(self.art), 'variant': 'named'}}
        # (this PC has the full-size capture pictures: CaptureArtTests has the PC without them)
        for name, value in (('store_contents', self.store), ('readiness', (True, [])), ('tools_root', self.folder),
                            ('tools_contract', floor_send.TOOLS_CONTRACT),
                            ('live_json', self.folder / 'x.live.json'), ('ART_DIR', self.art), ('capture_art', pics)):
            patch = mock.patch.object(floor_send, name, **({'new': value} if name == 'ART_DIR' else {'return_value': value}))
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.object(floor_send, 'hx_edit_res', return_value=self.folder)
        patch.start()
        self.addCleanup(patch.stop)

    def state(self, settings, launched_at=1000):
        return floor_send.packs_state(self.library, FakeMemory(), settings, None, launched_at)

    def read(self, at=2000, **reading):
        floor_send.save_seen(dict({'at': at, 'ok': True, 'store': True, 'firmware': {'names': None}}, **reading), self.folder)

    def floor_has(self, settings, at=2000, names=None, **change):
        packs = json.loads(json.dumps(floor_send.packs_now(self.store, settings)))
        packs.update(change)
        self.read(at, manifest={'packs': packs}, firmware={'names': names})

    def sent(self, settings, **record):
        _, sent_path, _ = floor_send.paths(self.folder)
        sent_path.write_text(json.dumps(dict({'written': '2026-12-02T20:15:00', 'pictures': 429,
                                              'packs': floor_send.packs_now(self.store, settings)}, **record)))
        return sent_path

    def row(self, state, id):
        return next(r for r in state['rows'] if r['id'] == id)

    def mine(self, state):
        """This PC's NAM captures against the Floor: no row of their own, carried by the capture set's row."""
        self.assertNotIn('captures', [r['id'] for r in state['rows']])
        return {k: v for k, v in self.row(state, 'capture-set')['mine'].items() if k != 'count'}

    def test_in_step_from_a_reading_at_this_start(self):
        self.floor_has(self.named, names='real')
        state = self.state(self.named)
        self.assertEqual(state['headline']['key'], 'in-step')
        self.assertEqual(state['chip'], {'key': 'in-step', 'tone': 'ok', 'source': 'read'})
        self.assertEqual((state['floor']['source'], state['floor']['fresh']), ('read', True))
        self.assertEqual(self.row(state, 'real-named')['floor']['state'], 'on')
        self.assertEqual(self.row(state, 'real-plain')['floor']['state'], 'not-on')
        self.assertEqual([r['id'] for r in state['rows'] if r['in_use'] and r['kind'] == 'gear'], ['real-named'])

    def capture_store(self, text):
        """25 capture slots (as on Nick's Floor's manifest in the #47 fixture: slots 1..25) whose pictures hold text % slot."""
        pics = self.folder / ('pics-' + text.split()[0])
        pics.mkdir()
        slots = {}
        for slot in range(1, 26):
            (pics / f'slot{slot}.png').write_bytes((text % slot).encode())
            slots[str(slot)] = {'picture': str(pics / f'slot{slot}.png')}
        return {'nam': {'slots': slots}}

    def test_the_floor_has_older_capture_pictures(self):
        """Nick's Floor: its manifest keeps a hash per capture slot of the pictures sent on Dec 2; this PC's full-size
        pictures differ in every slot, so all 25 are changed (not "can't tell") and Update your Floor fixes it."""
        floor_send.save_seen(floor_send.seen_from_status(RebuildTests.LINES['full-verified-no-record'], 2000), self.folder)
        with mock.patch.object(floor_send, 'store_contents', return_value=self.capture_store('re-keyed capture %d')):
            state = self.state(self.named)
        self.assertEqual(state['headline']['key'], 'pictures-behind')
        self.assertEqual(state['headline']['slots'], [str(slot) for slot in range(1, 26)])
        self.assertEqual(state['headline']['scenes'], 0)
        mine = self.row(state, 'capture-set')['mine']
        self.assertEqual((mine['count'], mine['state'], len(mine['slots'])), (25, 'not-on', 25))
        self.assertEqual((state['chip']['key'], state['chip']['why'], len(state['chip']['slots'])), ('behind', 'pictures-behind', 25))
        self.assertTrue(state['captures_ready'])
        # the same pictures here as on the Floor: in step, so the compare is real, not "changed" for anything
        with mock.patch.object(floor_send, 'store_contents', return_value=self.capture_store('capture %d')):
            state = self.state(self.named)
        # (its headline is the names: the stand-in firmware was built with Helix names)
        self.assertEqual((state['headline']['key'], self.mine(state)),
                         ('names', {'state': 'on', 'stale': False, 'slots': [], 'links': [], 'linked': False}))

    def test_a_manifest_without_capture_hashes_is_not_read_as_changed(self):
        """A manifest back-filled from the store header keeps the captures' count, not their hashes: "can't tell"."""
        floor_send.save_seen(floor_send.seen_from_status(RebuildTests.LINES['full-store-backfill'], 2000), self.folder)
        with mock.patch.object(floor_send, 'store_contents', return_value=self.capture_store('re-keyed capture %d')):
            state = self.state(self.named)
        self.assertEqual(self.mine(state)['state'], 'unknown')
        self.assertNotIn('slots', state['headline'])

    def test_without_the_full_size_capture_pictures_the_tab_offers_them(self):
        """No full-size capture pictures on this PC (setup.ps1 -Art no): the captures row offers the download, the one
        sentence too, and no comparison is made against the small icons."""
        floor_send.save_seen(floor_send.seen_from_status(RebuildTests.LINES['full-verified-no-record'], 2000), self.folder)
        with mock.patch.object(floor_send, 'store_contents', return_value=self.capture_store('icon %d')), \
                mock.patch.object(floor_send, 'capture_art', return_value=None):
            state = self.state(self.named)
            downloading = floor_send.packs_state(self.library, FakeMemory(), self.named,
                                                 {'variant': 'captures', 'running': True, 'done': 5, 'total': 36}, 1000)
        self.assertEqual(state['headline']['key'], 'need-captures')
        self.assertEqual(self.row(state, 'capture-set')['pc'], {'state': 'not-downloaded', 'size': floor_send.CAPTURE_FILE[2]})
        self.assertEqual(self.row(state, 'capture-set')['mine']['count'], 25)
        self.assertEqual(self.mine(state), {'state': 'unknown', 'slots': [], 'links': [], 'linked': False, 'why': 'no-art'})
        self.assertEqual((state['chip']['key'], state['chip']['why']), ('behind', 'need-captures'))
        self.assertFalse(state['captures_ready'])
        self.assertEqual(self.row(downloading, 'capture-set')['pc'], {'state': 'downloading', 'done': 5, 'total': 36})

    # -- the whole capture picture set on the Floor: which slot shows which picture is a look

    def set_store(self, slots):
        """A send's store with the whole capture picture set (nam.set): slots {slot: a set id, or a path of one's own};
        a slot of the set by its id alone, one's own by its files (hx-unbound-floor #48's store input)."""
        import capture_icons
        full = self.folder / 'full'
        full.mkdir(exist_ok=True)
        whole = {}
        for ident in capture_icons.known_icons():
            (full / f'{ident}.png').write_bytes(ident.encode())
            whole[ident] = str(full / f'{ident}.png')
        nam = {str(slot): {'ident': pic} if pic in whole else {'picture': pic, 'icon': pic} for slot, pic in slots.items()}
        return {'nam': {'slots': nam, 'set': whole}}

    def test_a_floor_sent_before_the_set_gets_it_once(self):
        """Nick's Floor: sent before the set, it holds the pictures of the 25 slots then in use (17 different ones, all
        older). The sentence leads with Update your Floor once; after it every capture picture is there."""
        import capture_icons
        ids = capture_icons.known_icons()
        store = self.set_store({slot: ids[slot % 17] for slot in range(9, 34)})
        packs = json.loads(json.dumps(floor_send.packs_now(store, self.named)))
        packs['captures'] = {'count': 25, 'slots': {str(slot): f'{slot % 17:012x}' for slot in range(9, 34)}}
        self.read(manifest={'packs': packs})
        with mock.patch.object(floor_send, 'store_contents', return_value=store):
            state = self.state(self.named)
        headline = state['headline']
        self.assertEqual((headline['key'], headline['floor'], headline['of'], headline['older'], len(headline['slots'])),
                         ('set-missing', 17, 108, False, 25))
        self.assertEqual(self.row(state, 'capture-set')['floor'], {'state': 'not-on', 'stale': False, 'have': 17, 'of': 108, 'older': False})
        self.assertEqual(self.row(state, 'capture-set')['pc']['state'], 'installed')
        self.assertEqual((state['chip']['key'], state['chip']['why'], state['chip']['set']), ('behind', 'set-missing', {'floor': 17, 'of': 108, 'older': False}))
        self.assertEqual(state['sends']['captures'], 108)
        self.assertEqual(state['sends']['minutes'], floor_send.send_minutes(floor_send.send_bytes(store)))   # (the page's time)
        self.assertFalse(state['restart'])

    @staticmethod
    def sha(path):
        return floor_send._sha(path)

    def record_of(self, store, shown, own=()):
        """floor_look.py's record after a send with the set (hx-unbound-floor #48): captures {set {id, version, ids, sha},
        pictures {sha: index}, icons, icon_pictures, slots {slot: {picture, icon, ident}}}; shown: {slot: a set id or a
        path}, own: pictures of one's own sent with it."""
        whole = store['nam']['set']
        sha = {ident: self.sha(path) for ident, path in whole.items()}
        pictures = {}
        for value in [sha[i] for i in sorted(whole)] + [self.sha(p) for p in own]:
            pictures.setdefault(value, 400 + len(pictures))
        slots = {str(k): {'picture': sha.get(v) or self.sha(v), 'icon': sha.get(v) or self.sha(v), 'ident': v if v in whole else None}
                 for k, v in shown.items()}
        return {'format': 1, 'written': '2026-12-04T20:00:00', 'pictures': 520, 'scenes': ['rain'], 'pictures_sha': 'a' * 64,
                'captures': {'set': {'id': 'nam-gear-art', 'version': floor_send.CAPTURE_VERSION, 'ids': sorted(whole), 'sha': sha},
                             'pictures': pictures, 'icons': dict(pictures), 'icon_pictures': 600, 'slots': slots}}

    @staticmethod
    def manifest_of(record, packs):
        """The Floor's manifest for that record (hx-unbound-floor #48 floor_manifest.build / captures_of)."""
        cap = record['captures']
        slots = {k: v['picture'] for k, v in cap['slots'].items()}
        found = dict(packs, captures={'count': len(slots), 'slots': slots, 'set': {
            'id': cap['set']['id'], 'version': cap['set']['version'], 'count': len(cap['set']['ids']),
            'ids_sha': floor_send._ids_sha(cap['set']['ids'])}})
        return {'v': 1, 'pictures_sha': record['pictures_sha'], 'packs': found}

    def linked_floor(self, store, shown, own=()):
        """A Floor that holds the whole set (this PC's record and the Floor's manifest say so), its slots showing `shown`."""
        record = self.record_of(store, shown, own)
        manifest = self.manifest_of(record, {k: v for k, v in floor_send.packs_now(store, self.named).items() if k != 'captures'})
        record['packs'] = manifest['packs']
        self.read(manifest=manifest)
        _, sent_path, _ = floor_send.paths(self.folder)
        sent_path.write_text(json.dumps(record))
        return record, manifest

    def test_with_the_set_on_the_floor_a_new_capture_is_a_look(self):
        """Slot 29 now plays a capture whose picture slot 21 already shows: a look links it, by itself at close (or now,
        if asked). Nothing to do, so the page is in step and says so calmly: no warning, no "not linked"."""
        store = self.set_store({21: 'small_blackface_combo', 29: 'small_blackface_combo'})
        self.linked_floor(store, {21: 'small_blackface_combo'})
        floor_send.mark_applied(self.set_store({21: 'small_blackface_combo'}), self.folder)   # (the look sent before slot 29)
        with mock.patch.object(floor_send, 'store_contents', return_value=store):
            state = self.state(self.named)
            self.assertEqual((state['headline']['key'], state['headline']['links']), ('in-step', ['29']))
            self.assertEqual(state['chip'], {'key': 'linking', 'tone': 'ok', 'links': ['29']})
            self.assertTrue(state['pending'])
            self.assertEqual(self.mine(state),
                             {'state': 'not-on', 'stale': False, 'slots': [], 'links': ['29'], 'linked': True})
            self.assertEqual(self.row(state, 'capture-set')['floor'], {'state': 'on', 'stale': False, 'count': 108})
            # Apply now: the tool rewrites the record and the manifest (its success line carries the new manifest)
            record, manifest = self.linked_floor(store, {21: 'small_blackface_combo', 29: 'small_blackface_combo'})
            self.read(manifest=self.manifest_of(record, {}))           # (the reading still has the older manifest ...)
            self.state(self.named)
            floor_send.mark_applied(store, self.folder)
            floor_send.note_look({'event': 'look', 'ram': 'live', 'manifest': manifest,
                                  'slots': {'21': 'small_blackface_combo', '29': 'small_blackface_combo'}}, self.folder)
            state = self.state(self.named)                               # (... which the look's line replaces)
        self.assertEqual(floor_send.load_seen(self.folder)['manifest'], manifest)
        self.assertFalse(state['pending'])
        self.assertNotIn(state['headline']['key'], ('links', 'set-missing', 'pictures-behind'))
        self.assertEqual(self.mine(state), {'state': 'on', 'stale': False, 'slots': [], 'links': [], 'linked': True})

    def test_a_picture_of_ones_own_still_needs_a_send(self):
        own = self.folder / 'pics' / 'mine.png'
        own.write_bytes(b'my own picture')
        store = self.set_store({21: 'small_blackface_combo', 7: str(own)})
        self.linked_floor(store, {21: 'small_blackface_combo'})
        with mock.patch.object(floor_send, 'store_contents', return_value=store):
            state = self.state(self.named)
        self.assertEqual((state['headline']['key'], state['headline']['slots']), ('pictures-behind', ['7']))
        self.assertEqual(self.mine(state)['links'], [])
        # one already sent (with the set, for another slot): a look links it too
        self.linked_floor(store, {21: 'small_blackface_combo'}, own=[str(own)])
        with mock.patch.object(floor_send, 'store_contents', return_value=store):
            state = self.state(self.named)
        self.assertEqual((state['headline']['key'], state['headline']['links']), ('in-step', ['7']))

    def test_a_floor_read_but_not_sent_from_here_cannot_link(self):
        """A record rebuilt from the Floor's manifest has no picture indexes (floor_look.py look would stop): a slot whose
        picture is on the Floor still needs one send from here."""
        store = self.set_store({21: 'small_blackface_combo', 29: 'tweed_combo'})
        record, manifest = self.linked_floor(store, {21: 'small_blackface_combo'})
        _, sent_path, _ = floor_send.paths(self.folder)
        sent_path.write_text(json.dumps({'format': 1, 'from_floor': True, 'pictures_sha': 'a' * 64, 'scenes': ['rain'],
                                         'cutout': True, 'packs': manifest['packs']}))
        with mock.patch.object(floor_send, 'store_contents', return_value=store):
            state = self.state(self.named)
            self.assertEqual((state['headline']['key'], state['headline']['slots']), ('pictures-behind', ['29']))
            # (and the look file leaves the capture slots out, so the look itself still goes)
            path, written = floor_send.write_store(self.library, FakeMemory(), self.named, with_models=False)
        self.assertEqual(set(written['nam']), set())
        self.assertNotIn('captures', written['packs'])

    def test_the_floors_missing_answer_is_said_calmly_and_not_tried_again(self):
        # floor_look.py look's answer (hx-unbound-floor #48): a set id or one's own file name, never a slot
        three = self.set_store({21: 'small_blackface_combo', 29: 'tweed_combo', 30: str(self.folder / 'pics' / 'seven.png')})
        answer = {'event': 'error', 'code': 3, 'message': 'not on the Floor', 'missing': ['seven.png', 'tweed_combo'],
                  'missing_captures': ['seven.png', 'tweed_combo'], 'missing_scenes': []}
        self.assertEqual(floor_send.missing_slots(answer, three), ['29', '30'])
        self.assertEqual(floor_send.missing_slots(dict(answer, missing_captures=['slot 4']), three), ['4'])
        self.assertEqual(floor_send.missing_slots(dict(answer, missing_captures=[], missing_scenes=['rain']), three), [])
        self.assertIsNone(floor_send.missing_slots({'event': 'error', 'code': 4, 'message': 'Send to Floor again.'}, three))
        self.assertIsNone(floor_send.missing_slots({'event': 'look', 'message': 'ok'}, three))
        # this PC's record says the set is there, the Floor says tweed_combo is not (another Floor, say): one send
        store = self.set_store({21: 'small_blackface_combo', 29: 'tweed_combo'})
        self.linked_floor(store, {21: 'small_blackface_combo'})
        floor_send.mark_applied(self.set_store({21: 'small_blackface_combo'}), self.folder)
        answer = dict(answer, missing=['tweed_combo'], missing_captures=['tweed_combo'])
        with mock.patch.object(floor_send, 'store_contents', return_value=store),                 mock.patch.object(floor_send, 'run_tool', return_value=answer) as tool:
            event = floor_send.apply_look(self.library, FakeMemory(), self.named)         # (start or close: the Floor says no)
            self.assertEqual(floor_send.missing_slots(event, store), ['29'])
            state = self.state(self.named)
            self.assertIsNone(floor_send.apply_look(self.library, FakeMemory(), self.named))   # (not tried again)
        self.assertEqual(tool.call_count, 1)
        self.assertEqual((state['headline']['key'], state['headline']['slots']), ('needs-send', ['29']))
        self.assertEqual(state['chip'], {'key': 'needs-send', 'tone': 'wait', 'slots': ['29']})
        self.assertEqual(self.mine(state)['needs_send'], ['29'])
        self.assertTrue(self.mine(state)['set_short'])
        # (the Floor said so: it does not hold the whole set, whatever its manifest says, and how much it holds isn't known)
        self.assertEqual(self.row(state, 'capture-set')['floor'], {'state': 'not-on', 'stale': False, 'count': 108, 'have': None, 'of': 108, 'older': False})

    def test_a_look_that_went_on_without_one_picture_is_said_like_the_floors_no(self):
        """Capture-set review E2: with Floor tools of CONTRACT 2 a capture picture not on the Floor holds back only its
        own slot; the rest of the look goes on, and the success line says which picture is missing. The page says the
        same as for the Floor's no (one send, calmly), the look is not tried again, and the line's manifest is kept."""
        three = self.set_store({21: 'small_blackface_combo', 30: str(self.folder / 'pics' / 'seven.png')})
        line = {'event': 'look', 'ram': 'live', 'message': 'On the Floor now', 'missing_captures': ['seven.png'],
                'missing': ['seven.png'], 'manifest': None, 'slots': None}
        self.assertEqual(floor_send.missing_slots(line, three), ['30'])
        self.assertIsNone(floor_send.missing_slots(dict(line, missing_captures=[]), three))
        record, manifest = self.linked_floor(three, {21: 'small_blackface_combo'})
        floor_send.mark_applied(self.set_store({21: 'small_blackface_combo'}), self.folder)
        changed = dict(manifest, written='2026-12-04T21:00:00')
        with mock.patch.object(floor_send, 'store_contents', return_value=three),                 mock.patch.object(floor_send, 'run_tool', return_value=dict(line, manifest=changed)) as tool:
            floor_send.apply_look(self.library, FakeMemory(), self.named)
            self.assertIsNone(floor_send.apply_look(self.library, FakeMemory(), self.named))   # (not tried again)
            state = self.state(self.named)
        self.assertEqual(tool.call_count, 1)
        self.assertEqual(floor_send.load_seen(self.folder)['manifest'], changed)
        self.assertEqual((state['headline']['key'], state['headline']['slots']), ('pictures-behind', ['30']))
        self.assertEqual(self.mine(state)['needs_send'], ['30'])

    def test_an_unsent_picture_of_ones_own_does_not_make_the_set_read_as_incomplete(self):
        """Capture-set review E3: the usual missing picture is one's own upload. The Floor's manifest names the whole set
        (108), the look at close answers "missing" for the upload, and the set's Floor cell still says the set is there;
        the upload's slot says it needs a send."""
        own = self.folder / 'pics' / 'mine.png'
        own.write_bytes(b'my own picture')
        store = self.set_store({21: 'small_blackface_combo', 7: str(own)})
        self.linked_floor(store, {21: 'small_blackface_combo'})
        floor_send.mark_applied(self.set_store({21: 'small_blackface_combo'}), self.folder)
        answer = {'event': 'error', 'code': 3, 'message': 'Not on the Floor yet: mine.png. Send to Floor first.',
                  'missing': ['mine.png'], 'missing_captures': ['mine.png'], 'missing_scenes': []}
        with mock.patch.object(floor_send, 'store_contents', return_value=store), \
                mock.patch.object(floor_send, 'run_tool', return_value=answer):
            floor_send.apply_look(self.library, FakeMemory(), self.named)          # (the look at close: the Floor says no)
            state = self.state(self.named)
        cell = self.row(state, 'capture-set')['floor']
        self.assertEqual(cell, {'state': 'on', 'stale': False, 'count': 108})
        self.assertEqual(self.mine(state)['needs_send'], ['7'])
        self.assertNotIn('set_short', self.mine(state))

    def test_a_record_from_before_the_set_keeps_slots_out_of_the_look(self):
        one, two = self.set_store({21: 'small_blackface_combo'}), self.set_store({21: 'small_blackface_combo', 29: 'tweed_combo'})
        old = {'packs': {'captures': {'count': 25, 'slots': {}}}, 'nam': {'21': 'x.png'}}
        self.assertEqual(floor_send.look_hash(one, old), floor_send.look_hash(two, old))      # (a send's work, as before)
        self.assertEqual(floor_send.look_store(two, old)['nam'], {})                         # (the look file says nothing of them)
        new = self.record_of(one, {21: 'small_blackface_combo'})
        self.assertNotEqual(floor_send.look_hash(one, new), floor_send.look_hash(two, new))  # (a look)
        self.assertIs(floor_send.look_store(two, new), two)

    def test_readings_from_pr47(self):
        """The Floor tool's own lines (hx-unbound-floor #47 on its stand-in Floor) through the one adapter."""
        line = lambda case: SeenTests.PR47[case]['line']
        keep = lambda case: floor_send.save_seen(floor_send.seen_from_status(line(case), 2000), self.folder)
        keep('stock-firmware')
        state = self.state(self.named)
        self.assertEqual((state['headline']['key'], state['chip']), ('unsupported', {'key': 'unsupported', 'tone': 'off'}))
        self.assertIs(state['connection']['firmware']['artPacks'], False)
        keep('not-connected')
        state = self.state(self.named)
        self.assertEqual((state['headline']['key'], state['chip']['tone']), ('not-connected', 'off'))
        self.assertIs(state['connection']['firmware']['artPacks'], False)        # (the last reading's, kept)
        keep('identify-none-no-poke')                       # (the Floor answered; its store could not be read)
        state = self.state(self.named)
        self.assertEqual((state['floor']['source'], state['floor']['store'], state['headline']['key']), ('unknown', None, 'unknown'))
        self.sent(self.named)
        state = self.state(self.named)
        # (this PC's last send stands in; the firmware said Helix names, Show gear as real: said, no fix offered)
        self.assertEqual((state['floor']['source'], state['headline']['key']), ('record', 'names'))
        self.assertEqual(state['connection']['last']['via'], 'identify')

    def test_the_send_says_which_gear_and_names(self):
        """floor-send.json's "packs" carries gear, names and by, which floor_look.py send (#47) keeps in the manifest."""
        packs = floor_send.packs_now(self.store, self.named)
        self.assertEqual((packs['names'], packs['by'].split()[0]), ('real', 'hx-edit-unbound'))
        self.assertEqual(packs['gear']['overlay']['variant'], 'named')
        self.assertEqual(floor_send.packs_now(self.store, {})['names'], 'helix')
        self.assertEqual(floor_send.packs_now(self.store, {'realNames': True, 'showGearAs': 'real-3d'})['names'], 'real')
        self.assertIsNone(floor_send.packs_now(self.store, {'realNames': True, 'showGearAs': 'real-3d'})['gear']['overlay'])

    def test_the_last_reading_is_said_to_be_from_before_this_start(self):
        self.floor_has(self.named, at=500)
        self.assertFalse(self.state(self.named, launched_at=1000)['floor']['fresh'])

    def test_real_gear_chosen_but_the_floor_has_3d(self):
        self.floor_has({})
        state = self.state(self.named)
        self.assertEqual({k: state['headline'][k] for k in ('key', 'now', 'floor')}, {'key': 'gear-behind', 'now': 'named', 'floor': '3d'})
        self.assertEqual((state['chip']['key'], state['chip']['why']), ('behind', 'gear-behind'))

    def test_the_floor_shows_real_gear_but_hx_edit_does_not(self):
        self.floor_has(self.named)
        state = self.state({})
        self.assertEqual((state['headline']['key'], state['headline']['floor']), ('floor-ahead', 'named'))
        self.assertTrue(self.row(state, '3d')['in_use'])

    def test_a_changed_capture_picture_and_a_new_scene(self):
        packs = floor_send.packs_now(self.store, self.named)
        self.floor_has(self.named, captures={'count': 2, 'slots': dict(packs['captures']['slots'], **{'7': 'old'})},
                       scenes={'count': 1, 'ids': packs['scenes']['ids'][1:]})
        state = self.state(self.named)
        self.assertEqual({k: state['headline'][k] for k in ('key', 'slots', 'scenes')}, {'key': 'pictures-behind', 'slots': ['7'], 'scenes': 1})
        self.assertEqual(self.mine(state)['slots'], ['7'])
        self.assertEqual(self.row(state, 'scenes')['floor']['new'], 1)

    def test_names_differ_honestly_with_no_fix(self):
        real3d = {'realNames': True, 'showGearAs': 'real-3d'}
        self.floor_has(real3d, names='helix')
        state = self.state(real3d)
        self.assertEqual((state['headline']['key'], state['headline']['floor']), ('names', 'helix'))
        self.assertEqual(state['chip']['key'], 'in-step')                 # (the pictures are the same)
        self.floor_has({}, names='helix')
        self.assertEqual(self.state(self.named)['notes'], ['names'])     # (said under another sentence)

    def test_a_chosen_pack_that_is_not_here_is_downloaded_first(self):
        plain = {'realNames': True, 'showGearAs': 'real-plain'}
        self.floor_has(plain)
        state = self.state(plain)
        self.assertEqual((state['headline']['key'], state['headline']['variant']), ('need-download', 'plain'))
        self.assertEqual(self.row(state, 'real-plain')['pc']['state'], 'not-downloaded')
        self.assertTrue(self.row(state, 'real-plain')['in_use'])

    def test_not_connected_shows_the_last_send_marked_as_such(self):
        self.sent(self.named)
        floor_send.save_seen({'at': 2000, 'ok': False, 'why': 'not-connected', 'message': 'No Floor found'}, self.folder)
        state = self.state(self.named)
        self.assertEqual(state['headline']['key'], 'not-connected')
        self.assertTrue(state['headline']['record'])
        self.assertEqual((state['floor']['source'], state['floor']['sent_at']), ('record', '2026-12-02T20:15:00'))
        self.assertEqual(self.row(state, 'real-named')['floor'], {'state': 'on', 'stale': True, 'showing': True, 'count': 3})
        self.assertEqual(state['chip'], {'key': 'not-connected', 'tone': 'off'})

    def test_a_floor_whose_firmware_cannot_say_is_unsupported_not_unchecked(self):
        floor_send.save_seen({'at': 2000, 'ok': False, 'why': 'unsupported', 'message': ''}, self.folder)
        state = self.state(self.named)
        self.assertEqual((state['headline']['key'], state['chip']['key']), ('unsupported', 'unsupported'))

    def test_never_read_and_nothing_sent(self):
        state = self.state(self.named)
        self.assertEqual((state['headline']['key'], state['chip']['key'], state['floor']['source']), ('never-read', 'never-read', 'none'))
        self.assertEqual({self.row(state, i)['floor']['state'] for i in ('real-named', 'capture-set', 'scenes')} | {self.mine(state)['state']}, {'unknown'})

    def test_pictures_from_elsewhere_and_no_pictures_at_all(self):
        self.read(matches_record=False)
        state = self.state(self.named)
        self.assertEqual((state['headline']['key'], state['floor']['source']), ('unknown', 'unknown'))
        self.read(store=False)
        state = self.state(self.named)
        self.assertEqual(state['headline']['key'], 'no-store')
        self.assertEqual({r['floor']['state'] for r in state['rows']}, {'not-on'})

    def test_without_the_floor_tools_there_is_no_chip(self):
        with mock.patch.object(floor_send, 'tools_root', return_value=None):
            state = self.state(self.named)
        self.assertEqual((state['headline']['key'], state['chip']), ('no-tools', None))
        self.assertFalse(state['connection']['tools'])
        # (capture-set review X1: Floor tools older than this editor are as none: the words say to run setup.ps1 again)
        with mock.patch.object(floor_send, 'tools_contract', return_value=floor_send.TOOLS_CONTRACT - 1):
            state = self.state(self.named)
        self.assertEqual((state['headline']['key'], state['chip']), ('no-tools', None))
        self.assertFalse(state['connection']['tools'])

    def test_a_stopped_send_and_a_waiting_look(self):
        sent_path = self.sent(self.named)
        self.floor_has(self.named)
        state = self.state(self.named)
        self.assertTrue(state['pending'])                                 # (no floor-look.json yet: the look waits)
        self.assertEqual(state['chip']['key'], 'look')
        floor_send.mark_applied(self.store, self.folder)
        self.assertEqual(self.state(self.named)['chip']['key'], 'in-step')
        Path(str(sent_path) + '.partial').write_text('{}')
        state = self.state(self.named)
        self.assertEqual((state['headline']['key'], state['chip']['key']), ('partial', 'stopped'))
        self.assertEqual(self.row(state, 'real-named')['floor']['state'], 'partial')

    def test_a_record_rebuilt_from_the_floor_is_said_so(self):
        """floor-sent.json rebuilt from the Floor's manifest: the first look is asked for (chip "first"), and when it
        stands in for a reading it is "last read from the Floor", never "sent from this PC"."""
        self.sent(self.named, from_floor=True, read_at=1500)
        self.floor_has(self.named, names='real')
        state = self.state(self.named)
        self.assertEqual(state['chip'], {'key': 'look', 'tone': 'wait', 'first': True})
        self.assertEqual((state['floor']['from_floor'], state['floor']['sent_read_at']), (True, 1500))
        floor_send.mark_applied(self.store, self.folder)
        self.assertEqual(self.state(self.named)['chip'], {'key': 'in-step', 'tone': 'ok', 'source': 'read'})
        floor_send.save_seen(floor_send.seen_from_status(SeenTests.PR47['identify-none-no-poke']['line'], 2000), self.folder)
        state = self.state(self.named)
        self.assertEqual((state['floor']['source'], state['chip']), ('record', {'key': 'in-step', 'tone': 'ok', 'source': 'record',
                                                                                'from_floor': True}))

    def test_the_send_file_carries_the_packs(self):
        packs = floor_send.packs_now(self.store, self.named)
        self.assertEqual(packs['gear'], {'base': '3d', 'overlay': {'id': 'real-gear', 'variant': 'named', 'version': floor_send.ART_VERSION, 'count': 3}})
        self.assertEqual(sorted(packs['captures']['slots']), ['3', '7'])
        self.assertEqual(len(packs['captures']['slots']['3']), 12)
        self.assertEqual(packs['scenes']['count'], len(floor_send.floor_store.scenes()))
        # (floor-send.json: hx-unbound-floor #48's store input keeps gear, names, by, and the set's name only)
        kept = floor_send.store_packs(self.store, self.named)
        self.assertEqual(set(kept) - {'captures'}, {'gear', 'names', 'by'})
        self.assertEqual(kept.get('captures', {'id': floor_send.CAPTURE_SET_ID, 'version': floor_send.CAPTURE_VERSION}),
                         {'id': 'nam-gear-art', 'version': 'gear-art-2026-11-22'})
        source = (ROOT / 'floor_send.py').read_text(encoding='utf-8')
        self.assertIn("store['packs'] = store_packs(store, settings)", source)


class SeenTests(unittest.TestCase):
    """seen_from_status: the one place that knows the Floor tool's answer; read_floor: kept, capped, never in the way."""

    # floor_look.py status --json lines from hx-unbound-floor #47 (36fce8c), run on its own stand-in Floor (no USB)
    PR47 = {json.loads(line)['case']: json.loads(line) for line in
            (Path(__file__).parent / 'fixtures' / 'floor_status_pr47.jsonl').read_text(encoding='utf-8').splitlines() if line}

    def line(self, case):
        return self.PR47[case]['line']

    def test_the_shapes_of_pr47(self):
        seen = floor_send.seen_from_status(self.line('identify-ok'), 50)
        self.assertEqual({k: seen[k] for k in ('ok', 'via', 'store', 'pictures', 'backgrounds', 'matches_record', 'manifest_state')},
                         {'ok': True, 'via': 'identify', 'store': True, 'pictures': 3, 'backgrounds': 2, 'matches_record': True,
                          'manifest_state': 'ok'})
        self.assertEqual(seen['manifest']['packs']['gear']['overlay']['variant'], 'named')
        self.assertEqual(seen['firmware'], {'artPacks': True, 'names': 'helix', 'version': 1})
        self.assertEqual(floor_send.seen_from_status(self.line('identify-ok-real-names'), 1)['firmware']['names'], 'real')
        # no manifest: the eMMC's facts, nothing of the packs (this PC's record decides when the pictures are its own)
        emmc = floor_send.seen_from_status(self.line('emmc-no-manifest'), 1)
        self.assertEqual((emmc['ok'], emmc['via'], emmc['store'], emmc['manifest'], emmc['matches_record']), (True, 'emmc', True, None, True))
        stale = floor_send.seen_from_status(self.line('emmc-stale'), 1)
        self.assertEqual((stale['manifest'], stale['manifest_state'], stale['matches_record']), (None, 'stale', False))
        # a store not read at all stays unknown, never "no pictures"
        self.assertIsNone(floor_send.seen_from_status(self.line('identify-none-no-poke'), 1)['store'])
        self.assertFalse(floor_send.seen_from_status(self.line('no-store'), 1)['store'])

    def test_why_a_reading_failed(self):
        why = lambda event: floor_send.seen_from_status(event, 1)['why']
        # #47: firmware without Art packs (artPacks false), kept apart from a Floor not connected
        self.assertEqual(why(self.line('no-art-firmware')), 'unsupported')
        self.assertEqual(why(self.line('stock-firmware')), 'unsupported')
        self.assertEqual(floor_send.seen_from_status(self.line('stock-firmware'), 1)['firmware']['artPacks'], False)
        self.assertEqual(why(self.line('busy')), 'busy')
        self.assertEqual(why(self.line('not-connected')), 'not-connected')
        self.assertEqual(why({'event': 'error', 'code': 1, 'why': 'error', 'message': 'lost the link'}), 'error')
        self.assertEqual(why({'event': 'error', 'code': 1, 'why': 'no-developer-file'}), 'error')    # (a back-fill's only)
        # Floor tools from before #47: no "why", the words say it
        self.assertEqual(why({'event': 'error', 'code': 'unsupported'}), 'unsupported')
        self.assertEqual(why({'event': 'error', 'message': 'No Floor found on USB'}), 'not-connected')
        self.assertEqual(why({'event': 'error', 'message': 'Cannot claim the interface'}), 'busy')
        self.assertEqual(why({'event': 'error', 'message': 'checksum'}), 'error')
        self.assertEqual(why(None), 'error')

    def test_older_floor_tools_say_nothing_of_the_firmware(self):
        """The status line before #47 had no "firmware", "via" or "manifest_state": a reading whose firmware is "Can't
        tell" (artPacks None), never "without Art packs"."""
        old = floor_send.seen_from_status({'event': 'status', 'store': True, 'pictures': 429, 'backgrounds': 25,
                                           'matches_record': False, 'partial': False}, 1)
        self.assertEqual((old['ok'], old['store'], old['manifest'], old['via']), (True, True, None, None))
        self.assertEqual(old['firmware'], {'artPacks': None, 'names': None, 'version': None})
        self.assertTrue(floor_send.seen_from_status({'event': 'done'}, 1)['matches_record'])                   # (a send's end)

    def test_a_reading_that_says_nothing_of_the_firmware_keeps_the_last(self):
        with tempfile.TemporaryDirectory() as folder:
            floor_send.save_seen(floor_send.seen_from_status(self.line('identify-ok-real-names'), 1), folder)
            floor_send.save_seen(floor_send.seen_from_status(self.line('not-connected'), 2), folder)
            self.assertEqual(floor_send.load_seen(folder)['firmware']['names'], 'real')
            floor_send.note_send({'event': 'done', 'manifest': self.line('identify-ok')['manifest']}, folder)
            seen = floor_send.load_seen(folder)
            self.assertEqual((seen['firmware']['names'], seen['manifest']['packs']['scenes']['count']), ('real', 2))
            floor_send.save_seen(floor_send.seen_from_status(self.line('no-art-firmware'), 3), folder)
            self.assertIs(floor_send.load_seen(folder)['firmware']['artPacks'], False)

    def test_reading_needs_no_developer_file(self):
        missing = [floor_send.LIVE_MISSING, 'Line 6 HX Edit 3.82']
        with mock.patch.object(floor_send, 'readiness', return_value=(False, missing)):
            self.assertTrue(floor_send.can_read({}))
        with mock.patch.object(floor_send, 'readiness', return_value=(False, ['the USB packages (pyusb, libusb-package: run setup.ps1 again)'])):
            self.assertFalse(floor_send.can_read({}))
        window = (ROOT / 'floor_send_window.pyw').read_text(encoding='utf-8')
        self.assertIn('if not self.check and not floor_send.live_json(settings):', window)

    def test_read_floor_keeps_the_last_reading_when_it_cannot_read_or_is_slow(self):
        with tempfile.TemporaryDirectory() as folder:
            floor_send.save_seen({'at': 5, 'ok': True, 'store': True}, folder)
            with mock.patch.object(floor_send, 'can_read', return_value=False), mock.patch.object(floor_send, 'run_tool') as run:
                self.assertIsNone(floor_send.read_floor(folder, {}))
            run.assert_not_called()                                       # (no tools here: nothing is asked)
            with mock.patch.object(floor_send, 'can_read', return_value=True), \
                    mock.patch.object(floor_send, 'status_command', return_value=['x']), \
                    mock.patch.object(floor_send, 'run_tool', return_value={'event': 'error', 'timeout': True}) as run:
                self.assertIsNone(floor_send.read_floor(folder, {}, timeout=6))
            self.assertEqual(run.call_args.kwargs['timeout'], 6)
            self.assertEqual(floor_send.load_seen(folder)['at'], 5)
            with mock.patch.object(floor_send, 'can_read', return_value=True), \
                    mock.patch.object(floor_send, 'status_command', return_value=['x']), \
                    mock.patch.object(floor_send, 'run_tool', return_value={'event': 'error', 'message': 'No Floor found'}):
                self.assertEqual(floor_send.read_floor(folder, {})['why'], 'not-connected')
            self.assertEqual(floor_send.load_seen(folder)['why'], 'not-connected')

    def test_a_finished_send_is_kept_as_a_reading(self):
        with tempfile.TemporaryDirectory() as folder:
            floor_send.note_send({'event': 'progress'}, folder)
            self.assertIsNone(floor_send.load_seen(folder))
            floor_send.note_send({'event': 'done', 'pictures': 429}, folder)
            self.assertTrue(floor_send.load_seen(folder)['ok'])

    def test_a_send_says_how_long_from_what_it_writes(self):
        """Nick's full send of 2026-12-04: 520 pictures (the models' 412 and the 108 of the capture set) at 240 px, 25
        scenes, the chain icons: 73.0 MB in 2361 s. The same file says "About 40 min"."""
        full = {f'id{k}': f'/full/id{k}.png' for k in range(108)}
        store = {'pictures': {'size': 256}, 'nam': {'set': full, 'slots': {'5': {'ident': 'id1'}, '6': {'ident': 'id1'}}},
                 'backgrounds': {'assign': {'scenes': [f's{k}' for k in range(25)]}}}
        nbytes = floor_send.send_bytes(store)
        self.assertAlmostEqual(nbytes / 1e6, 73.0, delta=0.05)
        self.assertEqual(floor_send.send_minutes(nbytes), 40)
        # a picture of one's own is one picture more (and its icon); the same file twice is one
        own = dict(store, nam=dict(store['nam'], slots={'7': {'picture': '/p/u_1.png', 'icon': '/p/u_1.png'},
                                                        '8': {'picture': '/p/u_1.png', 'icon': '/p/u_1.png'}}))
        self.assertEqual(floor_send.send_bytes(own) - nbytes, 240 * 240 * 2 + 6 * 512)
        # rounded up to 5 minutes, never less than 5
        rate = floor_send.SEND_RATE
        self.assertEqual([floor_send.send_minutes(rate * s) for s in (1, 300, 301, 2361)], [5, 5, 10, 40])
        # the send window says the same before its first progress line
        import importlib.util
        from importlib.machinery import SourceFileLoader
        loader = SourceFileLoader('floor_send_window', str(ROOT / 'floor_send_window.pyw'))
        window = importlib.util.module_from_spec(importlib.util.spec_from_loader('floor_send_window', loader))
        loader.exec_module(window)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'floor-send.json'
            path.write_text(json.dumps(store), encoding='utf-8')
            self.assertEqual(window.estimate(path), 'About 40 min')
            self.assertEqual(window.estimate(Path(folder) / 'none.json'), '')
        # the done screen says it as a person would: minutes, scenes, no bare "icons"
        line = {'event': 'done', 'seconds': 2361, 'pictures': 520, 'backgrounds': 25, 'icons': True,
                'message': 'Sent and checked in 2361 s: 520 pictures, 25 backgrounds, icons. Restart the Floor to see them.'}
        self.assertEqual(window.sent_words(line), 'Sent and checked in 39 min: 520 pictures and 25 scenes.')
        self.assertEqual(window.sent_words(dict(line, seconds=3900, backgrounds=1)), 'Sent and checked in 1 h 5 min: 520 pictures and 1 scene.')
        self.assertEqual(window.sent_words(dict(line, seconds=20)), 'Sent and checked in under a minute: 520 pictures and 25 scenes.')
        self.assertEqual(window.sent_words({'event': 'done', 'message': 'Sent. Restart the Floor to see them.'}), 'Sent.')
        source = (ROOT / 'floor_send_window.pyw').read_text(encoding='utf-8')
        self.assertIn('self.detail.config(text=sent_words(last))', source)
        self.assertIn("{event.get('backgrounds')} scenes, ", source)
        self.assertIn("about = '' if self.apply else estimate(self.args.store)", source)
        self.assertIn('floor_send.send_minutes(max(0, total - done))', source)        # (then the tool's own total)

    def test_after_a_send_art_packs_says_restart_until_the_floor_restarts(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertFalse(floor_send.restart_due(folder))
            floor_send.note_send({'event': 'progress'}, folder)
            self.assertFalse(floor_send.restart_due(folder))
            floor_send.note_send({'event': 'done', 'pictures': 520}, folder)
            self.assertTrue(floor_send.restart_due(folder))
            self.assertTrue(floor_send.floor_restarted(folder))
            self.assertFalse(floor_send.restart_due(folder))
            self.assertFalse(floor_send.floor_restarted(folder))
            # a look the Floor shows at once: nothing to say; one it shows after a restart: the same note
            floor_send.note_look({'event': 'look', 'ram': 'live', 'icons_ram': 'live'}, folder)
            self.assertFalse(floor_send.restart_due(folder))
            floor_send.note_look({'event': 'look', 'ram': 'live', 'icons_ram': 'restart'}, folder)
            self.assertTrue(floor_send.restart_due(folder))
            actions = floor_send.FloorActions(type('L', (), {'folder': folder})(), memory_of=lambda: None, settings={})
            self.assertTrue(actions.restarted())                                  # (Art packs' "Done")
            self.assertFalse(floor_send.restart_due(folder))
        window = (ROOT / 'floor_send_window.pyw').read_text(encoding='utf-8')
        self.assertIn("self.title.config(text='Restart your Floor to see the new pictures')", window)
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn('floor_send.floor_restarted(library.folder)', launcher)
        self.assertIn("elif do == 'restarted':\n                    actions.restarted()", launcher)

    def test_the_launcher_reads_at_start_beside_the_copy_and_again_at_close(self):
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn('FLOOR_READ_CAP = 6 ', launcher)
        main = launcher[launcher.index('            FLOOR_SEEN = floor = floor_firmware.detect('):]
        # after the firmware question (the same link), on its own thread while the copy is prepared; joined before HX
        # Edit takes the link; read again at close (unless the send window has the link)
        self.assertLess(main.index('floor_work = floor_start_work()'), main.index('exe = prepare_copy('))
        self.assertLess(main.index('exe = prepare_copy('), main.index('floor_work.join()'))
        self.assertLess(main.index('floor_work.join()'), main.index('run_editor(exe,'))
        apply = launcher[launcher.index('def apply_floor_look('):launcher.index('def read_floor(')]
        self.assertIn('read_floor(floor_send, library, FLOOR_READ_CAP)', apply)
        self.assertIn('read_floor(floor_send, library, 20)', apply)
        self.assertIn('if closing and floor_send.HANDED_OVER:\n            return', apply)
        window = (ROOT / 'floor_send_window.pyw').read_text(encoding='utf-8')
        for piece in ("'--check'", 'floor_send.status_command(', 'floor_send.keep_reading(', 'floor_send.note_send(',
                      'floor_send.missing_slots(last)', 'floor_send.note_missing(store', "kind == 'missing'", 'Needs Update your Floor'):
            self.assertIn(piece, window)


class RebuildTests(unittest.TestCase):
    """A Floor this PC did not send (loaded from another install or a Claude session): floor-sent.json rebuilt from the
    Floor's own manifest, so Apply now and live looks work without sending everything again."""

    # floor_look.py status --json lines with no record here, from hx-unbound-floor #47 (36fce8c) on its stand-in Floor (no
    # USB): a manifest like Nick's Floor's (429 pictures of 240 px, the 25 scenes in send order, 25 capture slots whose
    # pictures were "capture <slot>", real gear named, real names), read with --full and without; one back-filled from
    # the store header alone; one that kept no scene names; and a status with the rebuilt record
    LINES = {json.loads(line)['case']: json.loads(line)['line'] for line in
             (Path(__file__).parent / 'fixtures' / 'floor_status_pr47_no_record.jsonl').read_text(encoding='utf-8').splitlines() if line}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        _, self.sent_path, self.look_path = floor_send.paths(self.folder)

    def seen(self, case, at=1764711600):
        return floor_send.seen_from_status(self.LINES[case], at)

    def pictures(self, changed=()):
        """The capture pictures as this PC has them (the same bytes as were sent, but for `changed`)."""
        store = {'nam': {'slots': {}}}
        for slot in range(1, 26):
            picture = self.folder / f'slot{slot}.png'
            picture.write_bytes((f'capture {slot}' + (' (new)' if slot in changed else '')).encode())
            store['nam']['slots'][str(slot)] = {'picture': str(picture)}
        return store

    def test_a_checked_manifest_becomes_the_record(self):
        seen = self.seen('full-verified-no-record')
        self.assertEqual((seen['via'], seen['verified']), ('emmc', True))
        record = floor_send.adopt_floor_record(seen, self.folder)
        self.assertEqual(json.loads(self.sent_path.read_text(encoding='utf-8')), record)
        manifest = self.LINES['full-verified-no-record']['manifest']
        # what floor_look.py look reads: format 1, cutout, pictures_sha, the scenes in send order
        self.assertEqual({k: record[k] for k in ('format', 'cutout', 'pictures_sha', 'scenes')},
                         {'format': 1, 'cutout': True, 'pictures_sha': manifest['pictures_sha'],
                          'scenes': manifest['packs']['scenes']['ids']})
        self.assertEqual(record['scenes'][:3], ['table', 'stage', 'studio'])
        self.assertEqual({k: record[k] for k in ('pictures', 'size', 'look_a', 'icons', 'from_floor', 'written', 'read_at')},
                         {'pictures': 429, 'size': 240, 'look_a': True, 'icons': True, 'from_floor': True,
                          'written': '2026-12-02T21:40:00+01:00', 'read_at': 1764711600})
        # nothing only a send from here can know: no paths of this PC, no plan to resume
        for key in ('nam', 'models_dir', 'plan', 'sectors_a_picture'):
            self.assertNotIn(key, record)
        # the packs, as #47's send keeps them in its record: the manifest's, with names and by
        self.assertEqual(floor_send.record_packs(record), dict(manifest['packs'], names='real', by='hx-edit-unbound dev'))
        # with it, a status says the pictures are the ones it describes (live looks work)
        self.assertTrue(floor_send.seen_from_status(self.LINES['with-rebuilt-record'], 1)['matches_record'])

    def test_only_a_manifest_checked_against_the_store_header(self):
        why = lambda case: floor_send.record_from_floor(self.seen(case))[1]
        self.assertIsNone(why('full-verified-no-record'))
        self.assertIn('not checked against the store header', why('identify-ok-no-record'))     # (identify: not verified)
        self.assertIn('store.cutout', why('full-store-backfill'))                               # (back-filled from the header alone)
        self.assertIn('packs.scenes.ids', why('full-no-scene-ids'))                             # (shrunk past 4 KB)
        self.assertEqual(why('full-verified-no-record'), None)
        for case in ('emmc-no-manifest', 'emmc-stale', 'no-store', 'stock-firmware', 'not-connected', 'busy'):
            self.assertIsNone(floor_send.record_from_floor(floor_send.seen_from_status(SeenTests.PR47[case]['line'], 1))[0], case)
        seen = self.seen('full-verified-no-record')
        self.assertIn('as many as', floor_send.record_from_floor(dict(seen, backgrounds=24))[1])
        bad = json.loads(json.dumps(seen))
        bad['manifest']['packs']['scenes']['ids'][0] = 'black'
        self.assertIn('hash', floor_send.record_from_floor(bad)[1])
        for case in ('identify-ok-no-record', 'full-store-backfill', 'full-no-scene-ids'):
            self.assertIsNone(floor_send.adopt_floor_record(self.seen(case), self.folder))
        self.assertFalse(self.sent_path.exists())

    def test_never_over_a_record_already_here(self):
        self.sent_path.write_text('{"format": 1, "written": "from a send here"}', encoding='utf-8')
        self.assertIsNone(floor_send.adopt_floor_record(self.seen('full-verified-no-record'), self.folder))
        self.assertEqual(json.loads(self.sent_path.read_text(encoding='utf-8'))['written'], 'from a send here')
        self.sent_path.unlink()
        self.assertIsNotNone(floor_send.adopt_floor_record(self.seen('full-verified-no-record'), self.folder))
        first = self.sent_path.read_text(encoding='utf-8')
        self.assertIsNone(floor_send.adopt_floor_record(self.seen('full-verified-no-record', at=9), self.folder))
        self.assertEqual(self.sent_path.read_text(encoding='utf-8'), first)
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ['floor-sent.json'])     # (no file left behind)

    def test_without_a_record_the_floor_is_read_with_full(self):
        with mock.patch.object(floor_send, 'tools_root', return_value=self.folder):
            self.assertIn('--full', floor_send.status_command(self.sent_path, {}))
            self.sent_path.write_text('{}', encoding='utf-8')
            self.assertNotIn('--full', floor_send.status_command(self.sent_path, {}))

    def test_a_reading_rebuilds_the_record_at_start_close_and_check(self):
        with mock.patch.object(floor_send, 'can_read', return_value=True), \
                mock.patch.object(floor_send, 'status_command', return_value=['x']), \
                mock.patch.object(floor_send, 'run_tool', return_value=self.LINES['identify-ok-no-record']):
            floor_send.read_floor(self.folder, {})
        self.assertFalse(self.sent_path.exists())                          # (not checked: no record)
        with mock.patch.object(floor_send, 'can_read', return_value=True), \
                mock.patch.object(floor_send, 'status_command', return_value=['x']), \
                mock.patch.object(floor_send, 'run_tool', return_value=self.LINES['full-verified-no-record']):
            seen = floor_send.read_floor(self.folder, {})
        self.assertTrue(seen['verified'])
        self.assertTrue(json.loads(self.sent_path.read_text(encoding='utf-8'))['from_floor'])
        window = (ROOT / 'floor_send_window.pyw').read_text(encoding='utf-8')
        self.assertIn('floor_send.keep_reading(last, Path(self.args.record).parent)', window)

    def test_the_capture_pictures_compare_by_the_floors_hashes(self):
        """The record claims what the Floor's manifest says of each capture slot, no more: a picture that is the one sent
        is not unsent; a changed one is; a slot the Floor kept without a hash is not claimed either way."""
        record = floor_send.adopt_floor_record(self.seen('full-verified-no-record'), self.folder)
        with mock.patch.object(floor_send, 'gear_folder', return_value=None):
            same = floor_send.unsent(record, self.pictures(), {'showGearAs': 'helix-3d'})
            self.assertEqual((same['slots'], same['scenes'], same['unknown']), ([], [], []))
            changed = floor_send.unsent(record, self.pictures(changed=(4, 19)), {'showGearAs': 'helix-3d'})
            self.assertEqual(changed['slots'], ['4', '19'])
            blind = json.loads(json.dumps(record))
            blind['packs']['captures']['slots']['4'] = None
            found = floor_send.unsent(blind, self.pictures(changed=(4, 19)), {'showGearAs': 'helix-3d'})
            self.assertEqual((found['slots'], found['unknown']), (['19'], ['captures']))
            # a manifest that kept only the captures' count and hash (fm.fit): no slot claimed
            shrunk = dict(record, packs=dict(record['packs'], captures={'count': 25, 'sha': 'abc'}))
            self.assertEqual(floor_send.unsent(shrunk, self.pictures(changed=(4,)), {})['unknown'], ['captures'])

    def test_the_first_look_after_a_rebuild_is_asked_not_sent_by_itself(self):
        floor_send.adopt_floor_record(self.seen('full-verified-no-record'), self.folder)
        self.assertTrue(floor_send.first_look(self.sent_path, self.look_path))
        library = FakeLibrary(self.folder)
        with mock.patch.object(floor_send, 'readiness', return_value=(True, [])), \
                mock.patch.object(floor_send, 'store_contents', return_value={}), \
                mock.patch.object(floor_send, 'run_tool') as run:
            self.assertIsNone(floor_send.apply_look(library, FakeMemory(), {}))
        run.assert_not_called()                                            # (no write to the Floor at start or close)
        store = {'backgrounds': {'assign': {'default': 'studio'}}}
        floor_send.mark_applied(store, self.folder)                        # (Apply now went through: the look is known)
        self.assertFalse(floor_send.first_look(self.sent_path, self.look_path))
        self.sent_path.write_text(json.dumps({'format': 1}), encoding='utf-8')
        self.look_path.unlink()
        self.assertFalse(floor_send.first_look(self.sent_path, self.look_path))     # (a send from here: as before)

    def test_the_floor_tools_take_the_rebuilt_record(self):
        """With hx-unbound-floor #47 checked out (HX_UNBOUND_FLOOR): its look reads the rebuilt record as it reads a
        send's (load_record), and finds every scene a look names in it, in send order (look_bytes)."""
        root = floor_send.tools_root({})
        auto = Path(root or '.') / 'helix-floor' / 'floor' / 'auto'
        if not root or not (auto / 'floor_manifest.py').is_file():
            self.skipTest('no hx-unbound-floor checkout with Art packs (#47)')
        kept = list(sys.path)
        self.addCleanup(lambda: sys.path.__setitem__(slice(None), kept))      # (look_bytes imports bg_store as it runs)
        sys.path[:0] = [str(auto), str(auto.parent), str(auto / 'hx')]
        import floor_look
        import art_map
        if not Path(art_map.RES).is_dir():
            self.skipTest('HX Edit res is not at art_map.RES (set HX_EDIT_RES)')
        record = floor_send.adopt_floor_record(self.seen('full-verified-no-record'), self.folder)
        self.assertEqual(floor_look.load_record(str(self.sent_path)), record)
        look = {'assign': {'default': 'studio', 'category': {'amp': 'stage'}, 'preset': {}, 'stored': {'5': 'black'}},
                'theme': None, 'mode': 0}
        slots_a, slots_b, mode, table = floor_look.look_bytes(look, record)
        self.assertEqual((slots_b, mode, len(table)), (None, 0, 1024))
        self.assertIn(record['scenes'].index('studio'), set(slots_a))
        with self.assertRaises(floor_look.Stop) as stop:
            floor_look.look_bytes(dict(look, assign=dict(look['assign'], default='not_sent')), record)
        self.assertEqual(stop.exception.code, 3)


class CompareTests(unittest.TestCase):
    """unsent / compare: what the Floor lacks of what HX Edit would put there, from the last send's record."""

    def setUp(self):
        self.scenes = [s['id'] for s in floor_send.floor_store.scenes()]

    def test_what_the_last_send_did_not_put_there(self):
        with tempfile.TemporaryDirectory() as folder:
            pics = Path(folder)
            for name in ('a', 'new', 'c', 'old'):
                (pics / f'{name}.png').write_bytes(name.encode())
            store = {'nam': {'slots': {'3': {'picture': str(pics / 'a.png')}, '7': {'picture': str(pics / 'new.png')},
                                       '12': {'picture': str(pics / 'c.png')}}}}
            sent = {'nam': {'3': str(pics / 'a.png'), '7': str(pics / 'old.png')}, 'models_dir': 'C:/x/floor-art/models-3d',
                    'scenes': self.scenes[1:]}
            with mock.patch.object(floor_send, 'gear_folder', return_value=None):
                found = floor_send.unsent(sent, store, {})
            self.assertEqual(found, {'gear': None, 'slots': ['7', '12'], 'links': [], 'set': None, 'scenes': [self.scenes[0]], 'unknown': []})
            same = {'nam': {k: v['picture'] for k, v in store['nam']['slots'].items()}, 'models_dir': 'models-3d', 'scenes': self.scenes}
            with mock.patch.object(floor_send, 'gear_folder', return_value=None):
                self.assertEqual(floor_send.unsent(same, store, {}), {'gear': None, 'slots': [], 'links': [], 'set': None, 'scenes': [], 'unknown': []})
                self.assertEqual(floor_send.unsent(dict(same, models_dir='models-plain'), store, {})['gear'], {'now': '3d', 'floor': 'plain'})
            self.assertEqual(floor_send.unsent({}, store, {})['unknown'], ['gear', 'captures', 'scenes'])   # (an older record: no claim)


    def test_the_floor_manifest_compares_straight(self):
        """#47's manifest "packs" (from its stand-in Floor) against what the editor would send: the same shapes, the same
        hashes (captures: sha256(file)[:12]; scenes: sha256("\\n".join(sorted(ids)))[:12])."""
        manifest = SeenTests.PR47['identify-ok']['line']['manifest']
        scenes = manifest['packs']['scenes']
        self.assertEqual(floor_send._ids_sha(scenes['ids']), scenes['ids_sha'])
        with tempfile.TemporaryDirectory() as folder:
            picture = Path(folder) / 'slot9.png'
            picture.write_bytes(b'capture nine')                 # (the stand-in record's capture picture)
            self.assertEqual(floor_send._sha(picture), manifest['packs']['captures']['slots']['9'])
            now = {'gear': {'base': '3d', 'overlay': dict(manifest['packs']['gear']['overlay'])},
                   'captures': {'count': 1, 'slots': {'9': floor_send._sha(picture)}},
                   'scenes': {'count': 2, 'ids': scenes['ids'], 'ids_sha': floor_send._ids_sha(scenes['ids'])}}
            self.assertEqual(floor_send.compare(now, manifest['packs']), {'gear': None, 'slots': [], 'links': [], 'set': None, 'scenes': [], 'unknown': []})
            now['gear']['overlay']['variant'] = 'plain'
            self.assertEqual(floor_send.compare(now, manifest['packs'])['gear'], {'now': 'plain', 'floor': 'named'})

    def test_against_a_floor_tools_checkout(self):
        """With hx-unbound-floor #47 checked out (HX_UNBOUND_FLOOR): its store input takes the editor's packs, and the
        manifest its send would write from them compares in step."""
        root = floor_send.tools_root({})
        auto = Path(root or '.') / 'helix-floor' / 'floor' / 'auto'
        if not root or not (auto / 'floor_manifest.py').is_file():
            self.skipTest('no hx-unbound-floor checkout with Art packs (#47)')
        sys.path[:0] = [str(auto), str(auto.parent)]
        try:
            import floor_manifest
            import store_input
        finally:
            del sys.path[:2]
        with tempfile.TemporaryDirectory() as folder:
            picture = Path(folder) / 'three.png'
            picture.write_bytes(b'three')
            store = {'nam': {'slots': {'3': {'picture': str(picture)}}}}
            art = Path(folder) / 'art' / 'plain'
            art.mkdir(parents=True)
            (art / 'amp.png').write_bytes(b'amp')
            settings = {'realNames': True, 'showGearAs': 'real-plain', 'realGearArt': {'folder': str(art.parent), 'variant': 'plain'}}
            with mock.patch.object(floor_send, 'ART_DIR', art.parent):
                now = floor_send.packs_now(store, settings)
            kept = store_input._packs(json.loads(json.dumps(now)))
            self.assertEqual((kept['names'], kept['gear']['overlay']['variant']), ('real', 'plain'))
            record = {'pictures_sha': '0' * 64, 'nam': {'3': str(picture)}, 'scenes': now['scenes']['ids'], 'pictures': 9}
            built = floor_manifest.build(record, kept)
            self.assertEqual(floor_send.compare(now, built['packs']), {'gear': None, 'slots': [], 'links': [], 'set': None, 'scenes': [], 'unknown': []})
            self.assertEqual(built['names'], 'real')


def png(width):
    """A PNG's first bytes (its header says the width): all capture_art reads of a picture."""
    import struct
    return b'\x89PNG\r\n\x1a\n' + struct.pack('>I', 13) + b'IHDR' + struct.pack('>II', width, width) + bytes(8)


class CaptureArtTests(unittest.TestCase):
    """The send's capture pictures: the full-size re-keyed set (nam-gear-art.zip's full/, release gear-art-2026-11-22),
    never the small icons in their place; downloaded on demand, like the real-gear pack."""

    def setUp(self):
        import capture_icons
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ids = capture_icons.known_icons()
        self.full, self.small = self.root / 'full', self.root / 'small'
        for folder, width in ((self.full, 512), (self.small, 256)):
            folder.mkdir()
            for ident in self.ids:
                (folder / f'{ident}.png').write_bytes(png(width) + ident.encode())
        for name, value in (('CAPTURE_SETUP', self.root / 'no-setup-art'), ('CAPTURE_DIR', self.root / 'download' / 'full')):
            patch = mock.patch.object(floor_send, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_only_a_full_size_set_is_taken(self):
        self.assertIsNone(floor_send.capture_art({}))
        self.assertIsNone(floor_send.capture_art({'floorLook': {'gearArt': str(self.small)}}))      # (256 px: the old flash-day set's size)
        self.assertIsNone(floor_send.capture_art({'floorLook': {'gearArt': str(capture_icons_folder())}}))
        self.assertEqual(floor_send.capture_art({'floorLook': {'gearArt': str(self.full)}}), self.full)
        self.assertEqual(floor_send.capture_art({'focusArt': {'captures': str(self.full)}}), self.full)
        (self.full / f'{self.ids[5]}.png').unlink()                    # (one missing would fall back to its icon: refused)
        self.assertIsNone(floor_send.capture_art({'floorLook': {'gearArt': str(self.full)}}))

    def test_setup_s_art_pack_or_the_download_is_found_without_a_setting(self):
        with mock.patch.object(floor_send, 'CAPTURE_SETUP', self.full):
            self.assertEqual(floor_send.capture_art({}), self.full)
        with mock.patch.object(floor_send, 'CAPTURE_DIR', self.full):
            self.assertEqual(floor_send.capture_art({'floorLook': {'gearArt': str(self.small)}}), self.full)

    def test_the_send_takes_the_full_size_pictures(self):
        import capture_icons

        class Memory:
            def slots(self):
                return [(16, 'Striped head', 'c16'), (125, 'Diamond head', 'c125')]
        library = FakeLibrary(self.root)
        library.payload_metadata = lambda: {'c16': {'icon': 'striped_metal_head'}, 'c125': {'icon': 'diamond_plate_head'}}
        settings = {'floorLook': {'gearArt': str(self.small)}}
        with mock.patch.object(floor_send, 'CAPTURE_DIR', self.full):
            store = floor_send.store_contents(library, Memory(), settings)
        full = lambda ident: str((self.full / f'{ident}.png').resolve())
        self.assertEqual(store['nam']['slots'], {'16': {'ident': 'striped_metal_head'}, '125': {'ident': 'diamond_plate_head'}})
        self.assertEqual(store['nam']['set'], {ident: full(ident) for ident in self.ids})      # (the whole set goes)
        # without them (setup.ps1 -Art no and no download): the send waits, and says why
        with mock.patch.object(floor_send, 'readiness', return_value=(True, [])), \
                mock.patch.object(floor_send, 'write_store') as write, mock.patch('subprocess.Popen') as popen:
            with self.assertRaises(floor_send.SendError) as raised:
                floor_send.start_window('send', library, Memory(), [], settings)
            write.assert_not_called()
            popen.assert_not_called()
            self.assertIn('128 px icons', str(raised.exception))
            # (no NAM capture on the Floor: nothing to picture, nothing to wait for)
            write.return_value = (self.root / 'floor-send.json', {})
            floor_send.start_window('send', library, FakeMemory(), [], settings)
            popen.assert_called_once()
        store = floor_send.store_contents(library, Memory(), settings)     # (a look or the page: the icons, never a send)
        self.assertEqual(Path(store['nam']['slots']['16']['picture']).parent, capture_icons.FOLDER.resolve())

    def zipped(self, extra=()):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as z:
            for ident in self.ids:
                z.writestr(f'nam-gear-art/full/{ident}.png', png(512) + ident.encode())
                z.writestr(f'nam-gear-art/256/{ident}.png', png(256))
            z.writestr('nam-gear-art/README.md', 'readme')
            for name in extra:
                z.writestr(name, png(512))
        return buffer.getvalue()

    def download(self, data, digest):
        class Reply(io.BytesIO):
            headers = {'Content-Length': str(len(data))}

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        seen = []
        with mock.patch.object(floor_send, 'CAPTURE_FILE', ('nam-gear-art.zip', digest, len(data))), \
                mock.patch.object(floor_send, '_open_asset', return_value=Reply(data)) as opened:
            result = floor_send.download_captures(lambda *a: seen.append(a))
        self.assertEqual(opened.call_args.args, ('nam-gear-art.zip', 'Suddl3/hx-edit-unbound', 'gear-art-2026-11-22'))
        return result, seen

    def test_the_download_takes_full_only(self):
        data = self.zipped(extra=('nam-gear-art/full/../../evil.png', 'other/x.png'))
        (folder, count), seen = self.download(data, hashlib.sha256(data).hexdigest())
        self.assertEqual(folder, floor_send.CAPTURE_DIR)
        self.assertEqual(count, len(self.ids))
        self.assertEqual(sorted(p.name for p in folder.iterdir()), sorted(f'{i}.png' for i in self.ids))
        self.assertEqual(floor_send.capture_art({}), folder)
        self.assertEqual(seen[-1][2:], ('unzipping',))
        self.assertFalse(any(folder.parent.glob('*.part')) or (self.root / 'evil.png').exists())

    def test_a_download_that_comes_out_wrong_keeps_nothing(self):
        data = self.zipped()
        with self.assertRaises(floor_send.SendError):
            self.download(data, '0' * 64)
        self.assertFalse(floor_send.CAPTURE_DIR.exists())
        self.assertFalse(any(floor_send.CAPTURE_DIR.parent.glob('*.part')))

    def test_art_packs_downloads_them(self):
        said, posted, done = [], [], threading.Event()
        actions = floor_send.FloorActions(FakeLibrary(self.root), memory_of=FakeMemory, relaunch=[], settings={}, close_after=None,
                                          say=lambda words, busy=False: said.append(words),
                                          post=lambda art: (posted.append(art), not art.get('running') and done.set()))
        with mock.patch.object(floor_send, 'download_captures', return_value=(self.full, 108)) as download:
            self.assertTrue(actions.art_get('captures'))
            self.assertTrue(done.wait(5))
        self.assertEqual(download.call_count, 1)
        self.assertEqual(said[0], 'Downloading Gear art for captures (36 MB) …')
        self.assertEqual(actions.art_event(posted[-1]), 'Gear art for captures ready (108 pictures). Update your Floor puts them on the Floor.')
        self.assertEqual(focus_view.checked_floor_ask({'do': 'artGet', 'variant': 'captures'}), ('artGet', 'captures'))


def capture_icons_folder():
    import capture_icons
    return capture_icons.FOLDER


class PaneTests(unittest.TestCase):
    def test_only_art_packs_own_asks_are_taken(self):
        check = focus_view.checked_floor_ask
        self.assertIs(workbench.checked_floor_ask, check)
        for do in ('send', 'apply', 'check', 'refresh', 'artStop', 'restarted'):
            self.assertEqual(check({'do': do}), (do, None))
        self.assertEqual(check({'do': 'artGet', 'variant': 'plain'}), ('artGet', 'plain'))
        self.assertEqual(check({'do': 'use', 'choice': 'real-named'}), ('use', 'real-named'))
        for bad in (None, 'send', {'do': 'artGet'}, {'do': 'artGet', 'variant': '../x'}, {'do': 'flash'},
                    {'do': 'use'}, {'do': 'use', 'choice': 'real-sepia'}):
            self.assertIsNone(check(bad))

    def test_both_panes_pass_the_state_to_the_page_and_again_when_it_loads(self):
        for kind in (workbench.WorkbenchView, focus_view.FocusView):
            folder = tempfile.TemporaryDirectory()
            self.addCleanup(folder.cleanup)
            view = kind(resources(folder.name), process_factory=lambda *a, **k: FakePane(a), exe='FocusView.exe',
                        **({'costs_file': None} if kind is workbench.WorkbenchView else {}))
            self.addCleanup(view.close)
            shown = []
            view._write = lambda prefix, value: shown.append(value)
            state = {'headline': {'key': 'in-step'}, 'chip': {'key': 'in-step'}, 'when': object()}
            view._handle('floor', focus_view.floor_view(state))
            self.assertEqual(shown, [])                               # (no page yet: kept for when it is ready)
            self.assertIsInstance(view.floor['when'], str)            # (only what JSON carries)
            view._handle('pane', {'type': 'ready'})
            self.assertIn({'type': 'floor', 'floor': view.floor}, shown)
            view._handle('floor', focus_view.floor_view({'pending': True}))
            self.assertEqual(shown[-1], {'type': 'floor', 'floor': {'pending': True}})


class WiringTests(unittest.TestCase):
    def test_every_floor_look_has_the_tab_and_the_line(self):
        script = '<script src="floor_packs.js"></script>'
        workbench_page = (UI / 'workbench.html').read_text(encoding='utf-8')
        focus_page = (UI / 'focus_view.html').read_text(encoding='utf-8')
        # The Workbench, Classic+ and Rig on stage: one drawLook; Art packs after a divider, the line in the other tabs
        self.assertIn(script, workbench_page)
        self.assertIn("['defaults', 'Defaults'], ['packs', 'Art packs']]", workbench_page)
        self.assertIn("if (scope === 'packs') { seg.append(el('span', 'div')); b.append(packsDot); }", workbench_page)
        self.assertIn("if (lookScope === 'packs') { const box = el('div', 'flpacks'); box.append(packsBox.el); return [top, box]; }", workbench_page)
        self.assertIn('  top.append(floorChip.el);\n  return [top, say, what, grid, foot];', workbench_page.replace('\r\n', '\n'))
        self.assertIn("else if (message.type === 'floor') { floorState(message.floor); return; }", workbench_page)
        self.assertEqual(workbench_page.count('function drawLook('), 1)
        # Focus Mode's Change look: the fourth tab, the line in the header, no footer in Art packs
        self.assertIn(script, focus_page)
        self.assertIn('<span class="div"></span><button role="tab" data-tab="packs">Art packs</button>', focus_page)
        self.assertIn('<header><h2>Look</h2><span id="lookChip"></span><button id="lookClose">Done</button></header>', focus_page)
        self.assertIn("else if (lookTab === 'packs') pane.append(packsBox.el);", focus_page)
        self.assertIn('.look.packs > footer { display: none; }', focus_page)
        self.assertIn("else if (message.type === 'floor') { floorState(message.floor); return; }", focus_page)
        self.assertIn('grid-template-rows: auto auto minmax(0, 1fr) auto;', focus_page)              # (no squeeze workaround)
        # Classic (HX Edit's own screen): the HX Unbound menu's Floor look page, the same script inline
        import nam_library
        page = nam_library.render_library({}, {}, None)
        self.assertIn('function ArtPacks(send, options)', page)
        card = (UI / 'library_card.html').read_text(encoding='utf-8')
        self.assertIn('data-tab="look" aria-selected="true">Look</button><span class="div"></span><button role="tab" data-tab="packs">Art packs</button>', card)
        for asked in ("host?.postMessage('floorCheck')", "host?.postMessage('floorUse:' + more.choice)", "host?.postMessage('floorSend')",
                      "host?.postMessage('floorApply')", "host?.postMessage('artGet:' + more.variant)"):
            self.assertIn(asked, card)
        # the old strip is gone everywhere
        self.assertFalse((ROOT / 'floor_strip.js').exists())
        for text in (workbench_page, focus_page, card, page):
            for gone in ('FloorStrip', 'floor_strip.js', 'fstrip', 'lookFloor', 'floorStripBox'):
                self.assertNotIn(gone, text)

    def test_each_layout_reaches_floor_look(self):
        page = (UI / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn("button('look', 'Floor look', 'floor', '', 'Floor look: in place of the Edit area')", page)   # Classic+'s tools
        self.assertIn("button('look', 'Floor look', 'floor', 'un', 'Floor look: under the chain')", page)          # the rail
        self.assertIn("button.onclick = () => setView('open', 'look');", page)                                       # the stage's Scene
        self.assertIn("'look'", (ROOT / 'dsp_meter.py').read_text(encoding='utf-8'))                                # HX Unbound menu

    def test_the_launcher_runs_one_set_of_actions_for_every_pane(self):
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn('floor_send.FloorActions(library, say=say, post=post)', launcher)
        self.assertIn("floor_ask(value, workbench_on[0] and not focus_on[0])", launcher)
        self.assertIn("floor_ask(value, focus is not None and focus_on[0])", launcher)
        ask = launcher[launcher.index('            def floor_ask(value, shown):'):launcher.index('            def focus_look_save(')]
        for piece in ('checked_floor_ask(value)', "if do in ('send', 'apply', 'check'):", 'actions.hand_over(do)',
                      'if actions.use(argument):', 'meter.set_real_names(nam_catalog.real_names_on())',
                      'workbench.show_options(menu_options())', 'actions.art_get(argument)', 'actions.art_stop()', 'floor_refresh()'):
            self.assertIn(piece, ask)
        self.assertIn('return [view for view in (workbench, focus) if view is not None]', launcher)
        classic = (ROOT / 'tone_preview.py').read_text(encoding='utf-8')
        self.assertIn('floor_send.FloorActions(self.library, say=status,', classic)
        self.assertIn("elif command == 'floorUse' and self.library:", classic)
        self.assertIn("'floorCheck': 'check'", classic)

    def test_a_waiting_look_goes_on_when_the_editor_closes_unless_the_send_window_has_the_link(self):
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn('    if args.floor_reference:\n        apply_floor_look(closing=True)\n', launcher.replace('\r\n', '\n'))
        actions = floor_send.FloorActions(FakeLibrary('.'), memory_of=FakeMemory, relaunch=[], settings={}, close_after=None)
        with mock.patch.object(floor_send, 'start_window'), mock.patch.object(floor_send, 'HANDED_OVER', False):
            actions.hand_over('apply')
            self.assertTrue(floor_send.HANDED_OVER)


@unittest.skipUnless(NODE, 'node is not installed')
class PacksTests(unittest.TestCase):
    """floor_packs.js itself, drawn into a stand-in document."""
    DOC = """
const node = tag => ({tag, className: '', textContent: '', children: [], style: {setProperty() {}}, attrs: {}, disabled: false, hidden: false, title: '', value: '',
  append(...k) { this.children.push(...k); }, appendChild(k) { this.children.push(k); }, replaceChildren(...k) { this.children = k; },
  setAttribute(k, v) { this.attrs[k] = v; }});
globalThis.window = {document: {head: node('head'), getElementById: () => null, createElement: node}};
"""
    HELP = """
const text = n => n.hidden ? '' : [n.textContent, ...n.children.map(text)].join(' ').replace(/\\s+/g, ' ').trim();
const buttons = n => n.hidden ? [] : [...(n.tag === 'button' && !n.disabled ? [n.textContent] : []), ...n.children.flatMap(buttons)];
const find = (n, words) => n.textContent === words && n.tag === 'button' ? n : n.children.map(c => find(c, words)).find(Boolean);
const asked = [], opened = [];
const P = window.FloorPacks;
const packs = P.ArtPacks((d, more) => asked.push(more ? [d, more] : [d]));
const chip = P.FloorChip((d, more) => asked.push(more ? [d, more] : [d]), {openPacks: () => opened.push(1)});
"""

    def source(self):
        return self.DOC + (UI / 'floor_packs.js').read_text(encoding='utf-8') + self.HELP

    def draw(self, state, then=''):
        # (Art packs asked for its state once as it was made: what a test clicks is what follows)
        return run_js_source(self.source() + f'\npacks.set({json.dumps(state)}); chip.set({json.dumps(state)}); asked.length = 0;\n' + then,
                             '{text: text(packs.el), buttons: buttons(packs.el), chip: text(chip.el), chipButtons: buttons(chip.el),'
                             ' chipHidden: chip.el.hidden, asked, opened, dot: P.tabDot(' + json.dumps(state) + ')}')

    ROWS = [{'id': 'real-named', 'kind': 'gear', 'group': 'helix', 'in_use': True, 'pc': {'state': 'installed', 'date': '2026-12-01', 'size': 246505714},
             'floor': {'state': 'not-on', 'stale': False}},
            {'id': 'real-plain', 'kind': 'gear', 'group': 'helix', 'in_use': False, 'pc': {'state': 'not-downloaded', 'size': 246317851},
             'floor': {'state': 'not-on', 'stale': False}},
            {'id': '3d', 'kind': 'gear', 'group': 'helix', 'in_use': False, 'pc': {'state': 'built-in'}, 'floor': {'state': 'on', 'stale': False, 'showing': True}},
            {'id': 'capture-set', 'kind': 'set', 'group': 'captures', 'in_use': True, 'count': 108,
             'pc': {'state': 'installed', 'date': '2026-12-04', 'size': 35797418, 'count': 108},
             'floor': {'state': 'on', 'stale': False, 'count': 108}, 'mine': {'state': 'on', 'stale': False, 'count': 9, 'slots': []}},
            {'id': 'scenes', 'kind': 'scenes', 'group': 'backgrounds', 'in_use': True, 'pc': {'state': 'built-in', 'count': 25}, 'floor': {'state': 'on', 'stale': False, 'new': 0, 'count': 25}}]

    def state(self, key, chip, **more):
        headline = dict({'key': key}, **more.pop('headline', {}))
        return dict({'choice': 'real-named', 'rows': self.ROWS, 'floor': {'source': 'read', 'read_at': time.time(), 'fresh': True, 'names': 'real'},
                     'headline': headline, 'chip': chip, 'notes': [], 'can_send': True, 'ready': True,
                     'sends': {'overlay': {'variant': 'named', 'count': 270}, 'captures': 9, 'scenes': 25},
                     'connection': {'tools': True, 'live': True, 'hx_edit': True, 'usb': True, 'can_read': True,
                                    'last': {'at': 1.7e9, 'why': None}}}, **more)

    BEHIND = {'key': 'behind', 'tone': 'wait', 'why': 'gear-behind', 'slots': [], 'scenes': 0}

    def test_each_sentence_has_at_most_one_primary_button(self):
        cases = {
            'in-step': ({'key': 'in-step', 'tone': 'ok', 'source': 'read'}, 'HX Edit and your Floor show the same pictures.', []),
            'gear-behind': (self.BEHIND, 'HX Edit shows real gear. Your Floor still shows 3D renders.', ['Update your Floor']),
            'pictures-behind': (dict(self.BEHIND, why='pictures-behind'), 'Your Floor has older capture pictures.', ['Update your Floor']),
            'need-captures': (dict(self.BEHIND, why='need-captures'), 'Gear art for captures isn’t on this PC.', ['Download Gear art for captures']),
            'need-download': (dict(self.BEHIND, why='need-download'), 'You chose Real gear · plain, but its pictures aren’t on this PC.', ['Download Real gear · plain']),
            'floor-ahead': (dict(self.BEHIND, why='floor-ahead'), 'Your Floor shows real gear. HX Edit shows 3D renders.', ['Use real gear in HX Edit']),
            'unknown': (dict(self.BEHIND, why='unknown'), 'Your Floor has pictures HX Edit didn’t send.', ['Send to your Floor']),
            'no-store': (dict(self.BEHIND, why='no-store'), 'Your Floor has no pictures yet.', ['Send to your Floor']),
            'partial': ({'key': 'stopped', 'tone': 'wait'}, 'A send to your Floor stopped part way.', ['Resume']),
            'names': ({'key': 'in-step', 'tone': 'ok'}, 'Your Floor was built with Helix names.', []),
            'unsupported': ({'key': 'unsupported', 'tone': 'off'}, 'Your Floor’s firmware doesn’t support Art packs.', []),
            'not-connected': ({'key': 'not-connected', 'tone': 'off'}, 'Your Floor wasn’t connected when HX Edit Unbound started.', []),
            'never-read': ({'key': 'never-read', 'tone': 'off'}, 'HX Edit hasn’t read your Floor yet.', []),
            'no-tools': (None, 'HX Edit Unbound can’t reach your Floor from this PC.', []),
        }
        more = {'pictures-behind': {'slots': ['7']}, 'need-download': {'variant': 'plain'}, 'floor-ahead': {'floor': 'named'},
                'gear-behind': {'now': 'named', 'floor': '3d'}, 'names': {'floor': 'helix'}}
        for key, (chip, title, primary) in cases.items():
            with self.subTest(key):
                state = self.state(key, chip, headline=more.get(key, {}), **({'choice': 'helix-3d'} if key == 'floor-ahead' else {}))
                view = run_js_source(self.source(), f'P.packsView({json.dumps(state)}, {{}})')
                self.assertEqual(view['card']['title'], title)
                self.assertEqual([view['card']['primary']['label']] if view['card'].get('primary') else [], primary)
                if key in ('unsupported', 'not-connected'):
                    self.assertNotIn('Not checked', json.dumps(view))
                if key == 'unsupported':
                    self.assertIn('firmware builder', view['card']['line'])         # (and how to update)
                if key == 'names':
                    self.assertNotIn('quiet', view['card'])                          # (said honestly, no fix offered)

    def test_the_gear_art_for_captures_row(self):
        """Without Gear art for captures: the row and the one sentence offer the download (36 MB), the capture set's Floor
        cell makes no claim about the captures, and Update your Floor waits. With it, a Floor with older pictures says so."""
        set_row = lambda **change: [dict(r, **change) if r['id'] == 'capture-set' else r for r in self.ROWS]
        rows = set_row(pc={'state': 'not-downloaded', 'size': 35797418}, floor={'state': 'on', 'stale': False, 'count': 108},
                       mine={'state': 'unknown', 'count': 9, 'slots': [], 'why': 'no-art'})
        state = self.state('need-captures', dict(self.BEHIND, why='need-captures'), rows=rows, captures_ready=False)
        found = self.draw(state, "find(packs.el, 'Download Gear art for captures').onclick();")
        self.assertEqual(found['asked'], [['artGet', {'variant': 'captures'}]])
        self.assertIn('Gear art for captures isn’t on this PC.', found['text'])
        self.assertIn('the small icons, blown up', found['text'])
        self.assertIn('Gear art for captures 108 amps, cabs and pedals to give your NAM captures On this PC Not downloaded · 36 MB Download', found['text'])
        self.assertIn('108 on the Floor · can’t compare your captures here', found['text'])
        self.assertEqual(found['buttons'].count('Download'), 2)          # (the plain pack's row and the Gear art for captures row)
        self.assertIn('Gear art for captures not downloaded', found['chip'])
        found = self.draw(self.state('gear-behind', self.BEHIND, headline={'now': 'named', 'floor': '3d'}, rows=rows, captures_ready=False))
        self.assertNotIn('Update your Floor', found['buttons'])          # (a send waits for it)
        self.assertIn('Download Gear art for captures first', found['text'])
        # with it: every slot's picture differs from this PC's
        slots = [str(n) for n in range(1, 10)]
        rows = set_row(mine={'state': 'not-on', 'stale': False, 'count': 9, 'slots': slots, 'links': []})
        found = self.draw(self.state('pictures-behind', dict(self.BEHIND, why='pictures-behind', slots=slots), rows=rows,
                                     headline={'slots': slots, 'scenes': 0}))
        self.assertIn('Your Floor has older capture pictures. All 9 capture slots show a different picture than this PC’s.', found['text'])
        self.assertIn('On your Floor 108 on the Floor 9 captures changed', found['text'])
        self.assertEqual(found['buttons'].count('Update your Floor'), 2)    # (the sentence's, and the row's)
        found = self.draw(self.state('pictures-behind', dict(self.BEHIND, why='pictures-behind', slots=slots[:8]), rows=rows,
                                     headline={'slots': slots[:8], 'scenes': 2}))
        self.assertIn('Your Floor has older capture pictures and is missing 2 new scenes. Slots 1, 2, 3, 4, 5, 6 and 2 more show '
                      'a different picture than this PC’s. New scenes came with this version of HX Edit Unbound.', found['text'])

    def test_the_table_is_grouped_by_what_the_pictures_are_for(self):
        """Three sections in the Pack column; no row of one's own captures (the capture set's Floor cell says it)."""
        found = self.draw(self.state('in-step', {'key': 'in-step', 'tone': 'ok', 'source': 'read'}))
        text = found['text'][found['text'].index('Pack On this PC On your Floor'):]
        order = ['For Helix models', 'Real gear · with logos', 'Real gear · plain', '3D renders', 'For your NAM captures',
                 'Gear art for captures', 'Backgrounds', 'Scenes The backgrounds']
        self.assertEqual([text.index(words) for words in order], sorted(text.index(words) for words in order))
        self.assertNotIn('My captures', text)
        self.assertNotIn('Capture pictures', text)
        # (a second pack for captures later is one more row of its group: one heading for both)
        more = self.ROWS[:4] + [dict(self.ROWS[3], id='fender', count=8, mine=None)] + self.ROWS[4:]
        found = self.draw(self.state('in-step', {'key': 'in-step', 'tone': 'ok', 'source': 'read'}, rows=more))
        self.assertEqual(found['text'].count('For your NAM captures'), 1)

    def test_the_capture_picture_set_states(self):
        """Art packs with the whole capture picture set: a Floor sent before it (Update your Floor once), a capture to
        link (Apply now, asked first), all linked, and the Floor's own answer that a picture needs a send (calm)."""
        rows = lambda cs, mine: [dict(r, floor=cs, mine=dict(mine, count=9)) if r['id'] == 'capture-set' else r for r in self.ROWS]
        slots = [str(n) for n in range(9, 18)]
        found = self.draw(self.state('set-missing', dict(self.BEHIND, why='set-missing', set={'floor': 17, 'of': 108, 'older': False}),
                                     rows=rows({'state': 'not-on', 'stale': False, 'have': 17, 'of': 108, 'older': False},
                                               {'state': 'not-on', 'stale': False, 'slots': slots}),
                                     headline={'floor': 17, 'of': 108, 'older': False, 'slots': slots, 'scenes': 0}))
        self.assertIn('Your Floor has 17 of the 108 capture pictures. Update your Floor once to put all 108 there. After that, a '
                      'new capture only ever needs Apply now, in seconds. All 9 capture slots get the new pictures with it.', found['text'])
        self.assertIn('Update your Floor once', found['buttons'])
        self.assertIn('Gear art for captures 108 amps, cabs and pedals to give your NAM captures On this PC Installed', found['text'])
        self.assertIn('17 of 108 on the Floor · Update your Floor once to add the rest', found['text'])
        self.assertEqual(found['buttons'].count('Update your Floor'), 1)     # (the row's: the sentence's says "once")
        self.assertIn('Floor is behind · the other 91 capture pictures', found['chip'])
        # a capture whose picture the Floor holds: it goes there by itself when HX Edit closes. Calm: no amber, no warning
        # card, no "not linked"; "or now" for whoever wants it at once
        state = self.state('in-step', {'key': 'linking', 'tone': 'ok', 'links': ['29']}, headline={'links': ['29']},
                           rows=rows({'state': 'on', 'stale': False, 'count': 108},
                                     {'state': 'not-on', 'stale': False, 'slots': [], 'links': ['29'], 'linked': True}))
        found = self.draw(state)
        self.assertIn('Your Floor has every picture HX Edit shows.', found['text'])
        self.assertIn('with logos, 108 capture pictures and 25 scenes.', found['text'])     # (the set's count, not 9)
        self.assertIn('108 on the Floor · 9 captures slot 29’s picture goes to the Floor when you close HX Edit or now', found['text'])
        self.assertNotIn('linked', found['text'] + found['chip'])
        self.assertNotIn('Apply now', found['buttons'] + found['chipButtons'])
        self.assertEqual(found['chip'], 'Slot 29’s picture goes to the Floor when you close or now')
        self.assertFalse(found['dot'])
        view = run_js_source(self.source(), 'P.packsView(' + json.dumps(state) + ', {})')
        self.assertNotIn('primary', view['card'])
        self.assertTrue(view['card']['calm'])
        cell = next(r for r in view['rows'] if r['id'] == 'capture-set')['floor']
        self.assertEqual((cell['tone'], cell.get('warn'), cell.get('action')), ('ok', None, None))
        found = self.draw(state, "find(packs.el, 'or now').onclick();")
        self.assertEqual(found['asked'], [])                            # (asked first: HX Edit closes)
        self.assertIn('Apply now? HX Edit closes for a few seconds while your Floor takes the look', found['text'])
        found = self.draw(state, "find(packs.el, 'or now').onclick(); find(packs.el, 'Close HX Edit and apply').onclick();")
        self.assertEqual(found['asked'], [['apply']])
        found = self.draw(state, "find(chip.el, 'or now').onclick(); find(chip.el, 'Apply now').onclick();")
        self.assertEqual(found['asked'], [['apply']])                   # (the chip's "or now": asked there too)
        # several: one line for all of them
        many = self.state('in-step', {'key': 'linking', 'tone': 'ok', 'links': ['29', '30']}, headline={'links': ['29', '30']},
                          rows=rows({'state': 'on', 'stale': False, 'count': 108},
                                    {'state': 'not-on', 'stale': False, 'slots': [], 'links': ['29', '30'], 'linked': True}))
        found = self.draw(many)
        self.assertIn('2 captures’ pictures go to the Floor when you close HX Edit or now', found['text'])
        self.assertEqual(found['chip'], '2 captures’ pictures go to the Floor when you close or now')
        # all linked
        found = self.draw(self.state('in-step', {'key': 'in-step', 'tone': 'ok', 'source': 'read'},
                                     rows=rows({'state': 'on', 'stale': False, 'count': 108},
                                               {'state': 'on', 'stale': False, 'slots': [], 'links': [], 'linked': True})))
        self.assertIn('On your Floor 108 on the Floor · all 9 of your captures linked', found['text'])
        self.assertIn('HX Edit and your Floor show the same pictures. Real gear · with logos, 108 capture pictures and 25 scenes.', found['text'])
        # a Floor from before the set holds just this PC's captures' pictures: those are counted
        found = self.draw(self.state('in-step', {'key': 'in-step', 'tone': 'ok', 'source': 'read'},
                                     rows=rows({'state': 'not-on', 'stale': False, 'have': 17, 'of': 108, 'older': False},
                                               {'state': 'on', 'stale': False, 'slots': []})))
        self.assertIn('with logos, 9 capture pictures and 25 scenes.', found['text'])
        # the Floor said a picture is not there: once, calmly. One of the set's (set_short): not all of the set is there
        found = self.draw(self.state('needs-send', {'key': 'needs-send', 'tone': 'wait', 'slots': ['7']}, headline={'slots': ['7']},
                                     rows=rows({'state': 'on', 'stale': False, 'count': 108},
                                               {'state': 'not-on', 'stale': False, 'slots': [], 'links': [], 'needs_send': ['7'],
                                                'set_short': True})))
        self.assertIn('Slot 7’s picture isn’t on your Floor. Apply now can only link pictures your Floor holds.', found['text'])
        self.assertIn('On your Floor Not all 108 on the Floor · 8 of your 9 captures linked slot 7’s picture not on the Floor yet Update your Floor', found['text'])
        self.assertNotIn('Send to Floor', found['text'] + found['chip'])      # (one name for it: Update your Floor)
        self.assertEqual(found['chip'], 'Slot 7’s picture not on the Floor yet Art packs')
        self.assertFalse(found['dot'])
        # (capture-set review E3: a picture of one's own that needs a send says nothing of the set: still 108 there)
        own = self.draw(self.state('needs-send', {'key': 'needs-send', 'tone': 'wait', 'slots': ['7']}, headline={'slots': ['7']},
                                   rows=rows({'state': 'on', 'stale': False, 'count': 108},
                                             {'state': 'not-on', 'stale': False, 'slots': [], 'links': [], 'needs_send': ['7']})))
        self.assertIn('On your Floor 108 on the Floor · 8 of your 9 captures linked slot 7’s picture not on the Floor yet Update your Floor', own['text'])
        self.assertNotIn('Not all', own['text'])
        view = run_js_source(self.source(), "P.packsView(" + json.dumps(self.state('needs-send', None, headline={'slots': ['7']})) + ", {}).card")
        self.assertTrue(view['calm'])
        self.assertNotIn('primary', view)                               # (never a warning: the send is the quiet button)

    def test_the_send_says_its_time_and_the_restart_before_it_starts(self):
        state = self.state('gear-behind', self.BEHIND, headline={'now': 'named', 'floor': '3d'})
        state['sends']['minutes'] = 40
        found = self.draw(state)
        self.assertIn('Update your Floor About 40 min · HX Edit closes meanwhile', found['text'])
        found = self.draw(state, "find(packs.el, 'Update your Floor').onclick();")
        self.assertIn('It takes about 40 minutes, because the Floor’s USB link is slow. Until it finishes, the Floor shows no '
                      'gear pictures. When it’s done, turn your Floor off and on to see them.', found['text'])
        self.assertNotIn('30 min', found['text'])
        del state['sends']['minutes']                                   # (no estimate: no number made up)
        self.assertIn('Update your Floor HX Edit closes meanwhile', self.draw(state)['text'])

    def test_after_a_send_a_calm_restart_note_until_the_floor_restarts(self):
        state = self.state('in-step', {'key': 'in-step', 'tone': 'ok', 'source': 'read'}, restart=True)
        found = self.draw(state)
        self.assertIn('HX Edit and your Floor show the same pictures.', found['text'])
        self.assertIn('Restart your Floor to see the new pictures: turn it off and on once. Done', found['text'])
        self.assertEqual(found['chip'], 'Restart your Floor to see the new pictures')
        self.assertFalse(found['dot'])
        view = run_js_source(self.source(), 'P.packsView(' + json.dumps(state) + ', {}).card')
        self.assertTrue(view['calm'])
        self.assertNotIn('primary', view)
        self.assertEqual(self.draw(state, "find(packs.el, 'Done').onclick();")['asked'], [['restarted']])
        found = self.draw(dict(state, restart=False))
        self.assertNotIn('Restart your Floor', found['text'] + found['chip'])

    def test_the_live_json_in_plain_words(self):
        state = self.state('in-step', {'key': 'in-step', 'tone': 'ok'},
                           connection={'tools': True, 'live': False, 'hx_edit': True, 'usb': True, 'can_read': True, 'last': None})
        text = self.draw(state, "find(packs.el, 'Floor connection…').onclick();")['text']
        self.assertIn('Firmware’s .live.json Not found. It’s the small “.live.json” file the firmware builder gave you with '
                      'your firmware (its “Developer file (.live.json)”).', text)
        self.assertEqual(text.count('Developer file'), 1)
        self.assertNotIn('developer file', text)
        self.assertIn('the small ".live.json" file the firmware builder gave you with your firmware', floor_send.LIVE_MISSING)
        window = (ROOT / 'floor_send_window.pyw').read_text(encoding='utf-8')
        self.assertIn("text='Choose the .live.json file that came with your firmware'", window)
        self.assertNotIn("developer file')", window)

    def test_update_your_floor_is_asked_first_on_the_page(self):
        state = self.state('gear-behind', self.BEHIND, headline={'now': 'named', 'floor': '3d'})
        found = self.draw(state, "find(packs.el, 'Update your Floor').onclick();")
        self.assertEqual(found['asked'], [])                     # (only the question, nothing sent)
        self.assertIn('Update your Floor?', found['text'])
        self.assertIn('Real gear · with logos (270 pictures), 9 capture pictures and 25 scenes go to the Floor.', found['text'])
        self.assertIn('HX Edit has to close while it runs, and opens again by itself. Save your preset first.', found['text'])
        found = self.draw(state, "find(packs.el, 'Update your Floor').onclick(); find(packs.el, 'Close HX Edit and send').onclick();")
        self.assertEqual(found['asked'], [['send']])
        found = self.draw(state, "find(packs.el, 'Update your Floor').onclick(); find(packs.el, 'Not now').onclick();")
        self.assertEqual(found['asked'], [])
        self.assertIn('HX Edit shows real gear.', found['text'])

    def test_show_gear_as_has_four_choices_and_asks_for_one(self):
        state = self.state('in-step', {'key': 'in-step', 'tone': 'ok'})
        found = self.draw(state, "find(packs.el, 'Real gear · plain').onclick(); find(packs.el, 'Real gear · with logos').onclick();")
        for label in ('Helix names · 3D', 'Real names · 3D', 'Real gear · with logos', 'Real gear · plain'):
            self.assertIn(label, found['buttons'])
        # (the one already on asks nothing; Real gear · plain is already shown on after its click)
        self.assertEqual(found['asked'], [['use', {'choice': 'real-plain'}], ['use', {'choice': 'real-named'}]])
        self.assertIn('HX Edit shows the new names and pictures the next time it starts.', found['text'])

    def test_the_table_says_each_pack_on_this_pc_and_on_the_floor(self):
        found = self.draw(self.state('gear-behind', self.BEHIND, headline={'now': 'named', 'floor': '3d'}), "find(packs.el, 'Download').onclick();")
        for words in ('Pack On this PC On your Floor', 'Real gear · with logos In use', 'Installed', 'Not downloaded · 246 MB',
                      'Built in', '108 on the Floor · all 9 of your captures linked', '25 built in', '25 on the Floor', 'On the Floor · showing now'):
            self.assertIn(words, found['text'])
        self.assertIn('read from the Floor today at', found['text'])
        self.assertEqual(found['asked'], [['artGet', {'variant': 'plain'}]])

    def test_a_reading_from_before_this_start_and_a_record_are_said_so(self):
        state = self.state('in-step', {'key': 'in-step', 'tone': 'ok'}, floor={'source': 'read', 'read_at': time.time() - 86400 * 3, 'fresh': False})
        self.assertIn(', before this start', self.draw(state)['text'])
        state = self.state('not-connected', {'key': 'not-connected', 'tone': 'off'}, headline={'record': True},
                           floor={'source': 'record', 'sent_at': '2026-12-02T20:15:00'})
        found = self.draw(state)
        self.assertIn('as last sent from this PC on 2 Dec', found['text'])
        self.assertIn('Below is what this PC last sent.', found['text'])

    def test_set_up_words_are_only_in_the_floor_connection_sheet(self):
        state = self.state('no-tools', None, connection={'tools': False, 'live': False, 'hx_edit': True, 'usb': False, 'last': None})
        found = self.draw(state)
        for setup in ('setup.ps1', '.live.json', 'USB packages'):
            self.assertNotIn(setup, found['text'])
        found = self.draw(state, "find(packs.el, 'Floor connection…').onclick();")
        self.assertIn('Floor tools Not found. Run setup.ps1 again', found['text'])
        self.assertIn('Last reading None yet.', found['text'])
        self.assertTrue(found['chipHidden'])                                       # (no tools: no line in the other tabs)

    def test_the_sheet_says_what_the_firmware_said(self):
        sheet = "find(packs.el, 'Floor connection…').onclick();"
        def words(firmware, via='identify', live=True):
            state = self.state('in-step', {'key': 'in-step', 'tone': 'ok'},
                               connection={'tools': True, 'live': live, 'hx_edit': True, 'usb': True, 'can_read': True,
                                           'last': {'at': 1.7e9, 'why': None, 'via': via}, 'firmware': firmware})
            return self.draw(state, sheet)['text']
        text = words({'artPacks': True, 'names': 'real', 'version': 1})
        self.assertIn('Floor firmware HX Unbound release 1, with Art packs · built with real names.', text)
        self.assertIn('the Floor answered its identify query.', text)
        self.assertIn('Floor firmware Without Art packs.', words({'artPacks': False, 'names': None, 'version': None}, via=None))
        # (Floor tools from before Art packs: no word on the firmware) never "Not checked"
        text = words({'artPacks': None, 'names': None, 'version': None}, via=None)
        self.assertIn('Floor firmware Can’t tell: the Floor tools here are older than Art packs.', text)
        self.assertNotIn('Not checked', text)
        self.assertIn('Only sending needs it, not reading;', words(None, live=False))

    def test_a_floor_whose_store_could_not_be_read(self):
        state = self.state('unknown', dict(self.BEHIND, why='unknown'), floor={'source': 'unknown', 'store': None, 'read_at': time.time(), 'fresh': True})
        self.assertIn('HX Edit can’t tell what’s on your Floor.', self.draw(state)['text'])

    def test_check_the_floor_again(self):
        found = self.draw(self.state('in-step', {'key': 'in-step', 'tone': 'ok'}), "find(packs.el, 'Check the Floor again').onclick();")
        self.assertEqual(found['asked'], [['check']])

    def test_the_line_in_the_other_tabs(self):
        found = self.draw(self.state('in-step', {'key': 'in-step', 'tone': 'ok', 'source': 'read'}))
        self.assertEqual((found['chip'], found['chipButtons'], found['dot']), ('Floor up to date', [], False))
        found = self.draw(self.state('gear-behind', self.BEHIND), "find(chip.el, 'Art packs').onclick();")
        self.assertEqual((found['chip'], found['opened'], found['dot']), ('Floor is behind · gear pictures Art packs', [1], True))
        for key, words in (('not-connected', 'Floor not connected'), ('unsupported', 'Floor firmware without Art packs'),
                           ('never-read', 'Floor not read yet')):
            self.assertEqual(self.draw(self.state(key, {'key': key, 'tone': 'off'}))['chip'], words)

    def test_apply_now_is_asked_in_the_line(self):
        state = self.state('in-step', {'key': 'look', 'tone': 'wait'}, pending=True)
        found = self.draw(state)
        self.assertEqual(found['chip'], 'Look changed · goes to the Floor when you close Apply now')
        found = self.draw(state, "find(chip.el, 'Apply now').onclick();")
        self.assertEqual((found['chip'], found['asked']), ('HX Edit closes for a few seconds Apply now Not now', []))
        found = self.draw(state, "find(chip.el, 'Apply now').onclick(); find(chip.el, 'Apply now').onclick();")
        self.assertEqual(found['asked'], [['apply']])
        # a record rebuilt from the Floor's manifest: the look goes only when asked, and the line says so
        first = self.state('in-step', {'key': 'look', 'tone': 'wait', 'first': True}, pending=True)
        self.assertEqual(self.draw(first)['chip'], 'Floor’s look not known here · Apply now sends this one Apply now')
        found = self.draw(first, "find(chip.el, 'Apply now').onclick(); find(chip.el, 'Apply now').onclick();")
        self.assertEqual(found['asked'], [['apply']])

    def test_a_record_rebuilt_from_the_floor_is_said_to_be_read_not_sent(self):
        state = self.state('not-connected', {'key': 'not-connected', 'tone': 'off'}, headline={'record': True},
                           floor={'source': 'record', 'from_floor': True, 'sent_read_at': time.time(), 'sent_at': '2026-12-02T21:40:00+01:00'})
        text = self.draw(state)['text']
        self.assertIn('as last read from the Floor today at', text)
        self.assertNotIn('from this PC on', text)
        state = self.state('in-step', {'key': 'in-step', 'tone': 'ok', 'source': 'record', 'from_floor': True},
                           floor={'source': 'record', 'from_floor': True, 'sent_read_at': time.time()})
        self.assertEqual(self.draw(state)['chip'], 'Floor up to date · as last read')

    def test_the_state_is_asked_for_before_it_comes(self):
        found = run_js_source(self.source() + '\npacks.refresh();', '{text: text(packs.el), asked}')
        self.assertIn('Reading what is on your Floor…', found['text'])
        self.assertEqual(found['asked'], [['refresh'], ['refresh']])

    def test_packs_state_and_the_words_agree(self):
        # the Python state, as it is sent, drawn by the page: every headline key it makes has its sentence
        source = (ROOT / 'floor_send.py').read_text(encoding='utf-8')
        packs = (UI / 'floor_packs.js').read_text(encoding='utf-8')
        import re
        keys = set(re.findall(r"headline = (?:dict\([^)]*key=|\{)'key': '([a-z-]+)'", source)) | set(re.findall(r"key='([a-z-]+)'", source))
        self.assertGreaterEqual(len(keys), 12)
        for key in keys - {'in-step'}:
            self.assertIn(f"case '{key}':", packs)


if __name__ == '__main__':
    unittest.main()
