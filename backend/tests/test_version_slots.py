"""Version slots (Nick, 2026-11-29 and 30): a capture's versions live on this PC, and the Floor holds the ones the player
keeps there. Put on block never overwrites the slot a block plays (a discarded preset still finds what it saved); at
save, the slot the preset used before that now holds another version of a capture it plays, and the slots filled since
that it no longer uses, are cleared when nothing else uses them; at discard, the filled slots nothing uses. The library
card says where each version lives, with Remove from Floor; the Floor slots view marks the lighter versions no preset
uses, with one Clear unused versions. No HX Edit, device or browser."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from nam_library import Library
from test_floor_lite16 import payload_wav
from tests_support_browser import Browser, make_preview
import tone_preview
import workbench

SRC = Path(__file__).resolve().parents[1] / 'src'
UI = SRC.parent.parent / 'frontend' / 'ui'
NODE = shutil.which('node')


def text(name):
    path = UI / name
    if not path.is_file():
        path = SRC / name
    return path.read_text(encoding='utf-8')


def top_function(source, name):
    return re.search(rf'^function {name}\(.*?^}}$', source, re.S | re.M).group(0)


def node(code):
    run = subprocess.run(['node', '-e', code], capture_output=True, text=True, encoding='utf-8', timeout=15)
    if run.returncode:
        raise AssertionError(run.stdout + run.stderr)
    return json.loads(run.stdout)


ME, OTHER = 'a' * 64, 'b' * 64
KNOWN = {'state': 'known', 'presets': [], 'favorites': 0, 'beside': 0}


ORIGINAL, LIGHT, LIGHTER = {'id': ME, 'version': None}, {'id': ME, 'version': 'light16'}, {'id': ME, 'version': 'light14'}


def held(put, checked=True):
    return dict(put, checked=checked)


@unittest.skipUnless(NODE, 'Node.js is not installed')
class RoundPlanTests(unittest.TestCase):
    """nam_view versionRoundPlan / versionRoundWords: what a save or a discard clears, and what it keeps and why.
    Preset 032 plays the original in slot 127 when loaded; Put on block of Light filled slot 29."""

    def plan(self, kind, now, filled=((29, LIGHT),), saved=(127, 4), holders=None, users=None):
        holders = holders or {127: held(ORIGINAL), 29: held(LIGHT), 30: held(LIGHTER), 4: None}
        state = {'kind': kind, 'saved': list(saved), 'now': list(now), 'filled': [[slot, put] for slot, put in filled],
                 'holders': holders, 'users': users if users is not None else {slot: KNOWN for slot in (127, 29, 30)}}
        source = text('nam_view.js')
        return node(top_function(source, 'versionRoundPlan') + '\n' + top_function(source, 'versionRoundWords') +
                    f'\nconst plan = versionRoundPlan({json.dumps(state)});'
                    f'\nconsole.log(JSON.stringify({{...plan, words: versionRoundWords({json.dumps(kind)}, plan)}}));')

    def test_save_clears_the_old_slot(self):
        # Original -> Light, saved: the original's slot goes, the Light one stays (the saved preset plays it)
        found = self.plan('save', now=[29, 4])
        self.assertEqual((found['clear'], found['keep']), ([{'slot': 127, 'version': 'original'}], []))
        self.assertEqual(found['words'], 'Saved. Slot 127 (the original) was cleared: nothing else uses it.')

    def test_save_clears_a_filled_slot_no_longer_used(self):
        # Original -> Light -> Lighter, saved on Lighter: the Light slot and the original's go
        found = self.plan('save', now=[30, 4], filled=((29, LIGHT), (30, LIGHTER)))
        self.assertEqual(found['clear'], [{'slot': 29, 'version': 'light16'}, {'slot': 127, 'version': 'original'}])
        self.assertEqual(found['words'], 'Saved. Slots 29 (Light) and 127 (the original) were cleared: nothing else uses them.')

    def test_save_back_on_the_original_clears_only_the_filled_slot(self):
        self.assertEqual(self.plan('save', now=[127, 4])['clear'], [{'slot': 29, 'version': 'light16'}])

    def test_save_leaves_another_capture_alone(self):
        # slot 4 held something else, no longer used by the saved preset: not a version of what it plays now
        holders = {127: held(ORIGINAL), 29: held(LIGHT), 4: held({'id': OTHER, 'version': None})}
        self.assertEqual(self.plan('save', now=[29], holders=holders)['clear'], [{'slot': 127, 'version': 'original'}])

    def test_discard_clears_the_filled_slots(self):
        # Original -> Light -> Original, not saved, 031 loaded: the Light slot goes; the saved one stays
        found = self.plan('discard', now=[27, 8])
        self.assertEqual((found['clear'], found['keep']), ([{'slot': 29, 'version': 'light16'}], []))
        self.assertEqual(found['words'], 'Slot 29 (Light, not saved) was cleared.')
        self.assertEqual(self.plan('discard', now=[27], filled=())['words'], '')          # nothing filled: nothing said
        self.assertEqual(self.plan('discard', now=[29])['clear'], [])                       # the next preset plays it

    def test_a_slot_another_preset_uses_is_kept(self):
        users = {127: dict(KNOWN, presets=['012 Clean']), 29: KNOWN}
        found = self.plan('save', now=[29, 4], users=users)
        self.assertEqual(found['keep'], [{'slot': 127, 'version': 'original', 'why': 'used', 'users': ['012 Clean']}])
        self.assertEqual(found['words'], 'Saved. Slot 127 (the original) was kept: 012 Clean uses it.')
        self.assertEqual(self.plan('discard', now=[27], users={29: dict(KNOWN, favorites=1)})['words'],
                         'Slot 29 (Light, not saved) was kept: an HX Edit favorite plays it.')

    def test_unknown_usage_is_kept(self):
        found = self.plan('discard', now=[27], users={29: {'state': 'unknown', 'reason': 'unread-preset', 'preset': '007 Old'}})
        self.assertEqual(found['keep'], [{'slot': 29, 'version': 'light16', 'why': 'unknown', 'users': ['007 Old']}])
        self.assertEqual(found['words'], 'Slot 29 (Light, not saved) was kept: could not tell whether 007 Old uses it.')
        self.assertEqual(self.plan('save', now=[29, 4], users={})['keep'], [{'slot': 127, 'version': 'original', 'why': 'unknown', 'users': []}])
        # still being checked (remembered, not read back), or no longer holding what was put there
        holders = {127: held(ORIGINAL, checked=False), 29: held(LIGHT)}
        self.assertEqual(self.plan('save', now=[29], holders=holders)['keep'], [{'slot': 127, 'version': 'original', 'why': 'checking'}])
        holders = {127: held(ORIGINAL), 29: held({'id': OTHER, 'version': None})}
        self.assertEqual(self.plan('discard', now=[27], holders=holders), {'clear': [], 'keep': [], 'words': ''})

    def test_never_128(self):
        holders = {128: held(LIGHT), 127: held(ORIGINAL)}
        self.assertEqual(self.plan('discard', now=[127], filled=((128, LIGHT),), holders=holders, users={128: KNOWN})['clear'], [])


@unittest.skipUnless(NODE, 'Node.js is not installed')
class SlotRefsBesideTests(unittest.TestCase):
    """nam_view slotRefsBeside: the loaded preset's other uses of the slot (another block, a snapshot value)."""
    CATALOG = {'HD2_AmpNAMLite': ['Index'], 'HD2_AmpNAMLite16': ['Index'], 'HD2_ImpulseResponse1024': ['Index'], 'HD2_Comp': []}

    def refs(self, tree, slot, dsp='dsp0', block='block1'):
        return node(top_function(text('nam_view.js'), 'slotRefsBeside') +
                    f'\nconsole.log(JSON.stringify(slotRefsBeside({json.dumps(tree)}, {json.dumps(self.CATALOG)}, {slot}, '
                    f'{json.dumps(dsp)}, {json.dumps(block)})));')

    def test_the_selected_block_alone_is_none(self):
        tree = {'dsp0': {'block1': {'@model': 'HD2_AmpNAMLite16', 'Index': 11}, 'block2': {'@model': 'HD2_Comp'}}, 'dsp1': {}, 'globalNodes': {}}
        self.assertEqual(self.refs(tree, 11), 0)
        self.assertEqual(self.refs(tree, 11, block=None), 1)            # (Remove from Floor: every use counts)

    def test_another_block_or_snapshot_counts(self):
        tree = {'dsp0': {'block1': {'@model': 'HD2_AmpNAMLite16', 'Index': 11}},
                'dsp1': {'block0': {'@model': 'HD2_AmpNAMLite', 'Index': 11}, 'block3': {'@model': 'HD2_ImpulseResponse1024Mono', 'Index': 4}},
                'globalNodes': {'snapshot2': {'controllers': {'dsp1': {'block3': {'Index': {'@value': 11}}}}}}}
        self.assertEqual(self.refs(tree, 11), 2)
        self.assertEqual(self.refs(tree, 4), 1)


class StatusWordsTests(unittest.TestCase):
    """What the status line says after Put on block (tone_preview.version_status)."""

    def test_a_version_says_its_slot_and_block(self):
        self.assertEqual(tone_preview.version_status('the Pedal version', 'NAM Pedal', 21),
                         'The Pedal version plays in User IR 21 on a NAM Pedal block. Preset remains unsaved.')

    def test_removed(self):
        self.assertEqual(tone_preview.floor_removed_words('the Light version', [34]),
                         'The Light version is off the Floor: slot 34 is empty now. It stays on this PC.')
        self.assertIn('slots 11, 34 are empty now', tone_preview.floor_removed_words('the original', [34, 11]))


class PutOnBlockTests(unittest.TestCase):
    """Put on block from the Versions list is marked for the preset's round; Remove from Floor."""
    identity = 'c' * 64

    def run_preview(self, actions, reply, entry=None):
        b, library = Browser(actions + ['cancel']), Mock()
        library.entries.return_value = {self.identity: entry or {'name': 'Plexi', 'irSlots': [11], 'slotState': 'verified',
                                                                 'versions': {'light16': {}}, 'versionSlots': {}}}
        library.payload_metadata.return_value = {}
        library.default_version.return_value = 'original'
        p = make_preview(b, library=library, lite16_block=True, lite16_load=27.5)
        p.navigation_state.update(bound=True, preview=False)
        p.payload_callback = Mock()
        p.command = Mock(return_value=reply)
        with tempfile.TemporaryDirectory() as folder:
            made = Path(folder, 'x.light16.nam')
            made.write_text('{}', encoding='utf-8')
            converted = Path(folder, 'Plexi L16.wav')
            converted.write_bytes(payload_wav(0.0))
            library.version_path.return_value = made
            library.export_version.return_value = Path(folder, 'Plexi L16.nam')
            library.export.return_value = 'source.nam'
            p.workspace = folder
            with patch('tone_preview.Thread'), patch('tone_preview.convert_batch', return_value=[str(converted)]):
                p.browse(b, 5, 't3k_pub_test')
        return b, library, p

    def texts(self, b):
        return [x.get('text', '') for x in b.sent]

    def test_put_on_block_is_marked_as_a_version_pick(self):
        b, library, p = self.run_preview([f'useVersion:{self.identity}:light16'], {'loadedSlot': 34})
        self.assertIs(p.command.call_args.kwargs['versionPick'], True)
        self.assertIn('The Light version plays in User IR 34 on a NAM Lite 16 block. Preset remains unsaved.', self.texts(b))
        library.register_version_payload.assert_called_once()
        b, library, p = self.run_preview([f'useVersion:{self.identity}:original'], {'loadedSlot': 35})
        self.assertIs(p.command.call_args.kwargs['versionPick'], True)
        library.mark_pending.assert_called_once_with(self.identity, 35)
        b, library, p = self.run_preview([f'load:{self.identity}'], {'loadedSlot': 36})   # (Load on Floor: not a pick)
        self.assertNotIn('versionPick', p.command.call_args.kwargs)

    def test_remove_from_floor(self):
        entry = {'name': 'Plexi', 'irSlots': [11], 'slotState': 'verified', 'versions': {'light16': {}}, 'versionSlots': {'light16': [34]}}
        b, _, p = self.run_preview([f'floorRemove:{self.identity}:light16'], {'cleared': [34]}, entry)
        p.command.assert_called_once_with(5, 'floorRemove', identity=self.identity, version='light16', slots=[34])
        self.assertIn('The Light version is off the Floor: slot 34 is empty now. It stays on this PC.', self.texts(b))

    def test_remove_from_floor_says_why_not(self):
        entry = {'name': 'Plexi', 'irSlots': [11], 'slotState': 'verified', 'versions': {}, 'versionSlots': {}}
        b, _, p = self.run_preview([f'floorRemove:{self.identity}:original'], {'error': 'Slot 11 is used by 012 Clean. Nothing was cleared.'}, entry)
        p.command.assert_called_once_with(5, 'floorRemove', identity=self.identity, version='original', slots=[11])
        self.assertIn('Slot 11 is used by 012 Clean. Nothing was cleared.', self.texts(b))
        b, _, p = self.run_preview([f'floorRemove:{self.identity}:light16'], {}, entry)     # not on the Floor: nothing sent
        p.command.assert_not_called()
        self.assertIn('The Light version is not on the Floor.', self.texts(b))
        b, _, p = self.run_preview([f'floorRemove:{self.identity}:light20'], {}, entry)
        p.command.assert_not_called()
        self.assertIn('Unknown version.', self.texts(b))

    def test_the_status_carries_the_preset_usage(self):
        b, _, p = self.run_preview([f'floorRemove:{self.identity}:light20'], {})
        self.assertEqual(next(x for x in b.sent if x.get('text') == 'Unknown version.')['usage'], [])
        usage = [{'setlist': 0, 'preset': 11, 'name': 'Clean', 'slots': [11]}]
        b, library = Browser([f'floorRemove:{self.identity}:light20', 'cancel']), Mock()
        library.entries.return_value = {self.identity: {'name': 'Plexi', 'irSlots': [11]}}
        library.payload_metadata.return_value = {}
        p = make_preview(b, library=library, slot_usage=lambda: usage)
        with patch('tone_preview.Thread'):
            p.browse(b, 5, 't3k_pub_test')
        self.assertEqual(next(x for x in b.sent if x.get('text') == 'Unknown version.')['usage'], usage)

    def test_the_workbench_page_asks_for_it(self):
        entries = {self.identity: {}}
        self.assertEqual(workbench.checked_floor({'do': 'floorRemove', 'arg': self.identity, 'key': 'light16'}, entries),
                         f'floorRemove:{self.identity}:light16')
        self.assertEqual(workbench.checked_floor({'do': 'floorRemove', 'arg': self.identity, 'key': 'original'}, entries),
                         f'floorRemove:{self.identity}:original')
        for bad in ({'do': 'floorRemove', 'arg': self.identity, 'key': 'x'}, {'do': 'floorRemove', 'arg': 'd' * 64, 'key': 'pedal'}):
            self.assertIsNone(workbench.checked_floor(bad, entries))


class LibraryRecognitionTests(unittest.TestCase):
    """After a swap in place the slot is read back as the new version, not the old one (by its content)."""

    def test_the_slot_follows_its_content(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            capture = folder / 'Plexi.nam'
            capture.write_text('{"version": "0.5.4"}', encoding='utf-8')
            library = Library(folder / 'library')
            identity = library.add(capture, name='Plexi', gear='amp')
            made = folder / 'made.nam'
            made.write_text('{"version": "0.5.4", "light": 16}', encoding='utf-8')
            library.add_version(identity, 'light16', made, error=0.004)
            original, light = folder / 'Plexi.wav', folder / 'Plexi L16.wav'
            original.write_bytes(payload_wav(0.0))
            light.write_bytes(payload_wav(16 / 32))
            first = library.register_payload(identity, original)
            second = library.register_version_payload(identity, 'light16', light)
            library.set_slot_inventory({'epoch': 1, 'state': 'verified', 'entries': [[11, first]]})
            entry = library.entries()[identity]
            self.assertEqual((entry['irSlots'], entry['versionSlots']), ([11], {'light16': []}))
            library.set_slot_inventory({'epoch': 2, 'state': 'verified', 'entries': [[11, second]]})   # the Light version in place
            entry = library.entries()[identity]
            self.assertEqual((entry['irSlots'], entry['versionSlots']), ([], {'light16': [11]}))
            self.assertEqual(library.payload_metadata()[second]['version'], 'light16')
            library.set_slot_inventory({'epoch': 3, 'state': 'verified', 'entries': [[11, first]]})    # and back
            entry = library.entries()[identity]
            self.assertEqual((entry['irSlots'], entry['versionSlots']), ([11], {'light16': []}))


@unittest.skipUnless(NODE, 'Node.js is not installed')
class VersionPlaceTests(unittest.TestCase):
    """The Versions list's "On the Floor: slot 11 · 3 presets" / "Only on this PC" and when Remove from Floor shows."""
    USAGE = [{'setlist': 2, 'preset': 12, 'name': 'Clean', 'slots': [11, 4]}, {'setlist': 2, 'preset': 14, 'name': 'Lead', 'slots': [11]},
             {'setlist': 3, 'preset': 1, 'name': 'Other', 'slots': [11, 34]}, {'setlist': 2, 'preset': 31, 'name': 'Loaded', 'slots': [11]}]

    def place(self, slots, here=()):
        layout = (UI / 'workbench_layout.js').as_posix()
        return node(f'const L = require({json.dumps(layout)});'
                    f'console.log(JSON.stringify(L.workbenchVersionPlace({json.dumps(slots)}, {json.dumps(self.USAGE)}, '
                    f'{{setlist: 2, number: 31}}, {json.dumps(list(here))})));')

    def test_the_workbench_lines(self):
        # (the loaded preset, 031, counts by its blocks and by its own record: what it saved, while it is unsaved)
        self.assertEqual(self.place([11]), {'slots': [11], 'presets': 4, 'removable': False, 'text': 'On the Floor: slot 11 · 4 presets'})
        self.assertEqual(self.place([11], here=[11])['text'], 'On the Floor: slot 11 · 4 presets')   # the loaded preset's blocks
        self.assertEqual(self.place([4], here=[4])['text'], 'On the Floor: slot 4 · 2 presets')
        self.assertEqual(self.place([34])['text'], 'On the Floor: slot 34 · 1 preset')
        self.assertEqual(self.place([60]), {'slots': [60], 'presets': 0, 'removable': True, 'text': 'On the Floor: slot 60 · no presets'})
        self.assertEqual(self.place([60], here=[60])['removable'], False)
        self.assertEqual(self.place([34, 11])['text'], 'On the Floor: slots 11, 34 · 4 presets')
        for nothing in ([], None, [128]):
            self.assertEqual(self.place(nothing), {'slots': [], 'presets': 0, 'removable': False, 'text': 'Only on this PC'})

    def test_the_loaded_preset_as_saved(self):
        # live 2026-11-30 18:11: 032 saved with the original in 127, Light put on its block unsaved (slot 29): its record
        # (nam_view) holds both, so 127 is not "no presets" and offers no Remove from Floor
        layout = (UI / 'workbench_layout.js').as_posix()
        usage = [{'setlist': 3, 'preset': 32, 'name': 'New Preset', 'slots': [29, 127]}]
        found = node(f'const L = require({json.dumps(layout)});'
                     f'const u = {json.dumps(usage)}, loaded = {{setlist: 3, number: 32}};'
                     'console.log(JSON.stringify([L.workbenchVersionPlace([127], u, loaded, [29]), L.workbenchVersionPlace([29], u, loaded, [29]),'
                     ' L.workbenchVersionPlace([127], u, {setlist: 3, number: 31}, []), L.workbenchLoadedUse(u, null)]));')
        self.assertEqual(found[0], {'slots': [127], 'presets': 1, 'removable': False, 'text': 'On the Floor: slot 127 · 1 preset'})
        self.assertEqual(found[1]['text'], 'On the Floor: slot 29 · 1 preset')
        self.assertEqual(found[2]['text'], 'On the Floor: slot 127 · 1 preset')      # 032 not loaded: an opened preset
        self.assertIsNone(found[3])
        page = text('workbench.html')
        self.assertIn("if (mine && !row.here && mine.slots.includes(row.slot)) row.users.push({setlist: mine.setlist, preset: mine.preset, name: mine.name + ' (as saved)'});", page)

    def test_the_library_card_lines(self):
        page = text('library_card.html')
        start = page.index('  let slotUsage = [], floorConnected = false;')
        snippet = page[start:page.index('  function cell(', start)]
        capture = {'irSlots': [11], 'versionSlots': {'light16': [34], 'light14': []}}
        result = node(snippet + f'\nslotUsage = {json.dumps(self.USAGE)};\nconst c = {json.dumps(capture)};\n'
                      'console.log(JSON.stringify(["original", "light16", "light14", "pedal"].map(k => versionPlace(c, k).text)));')
        self.assertEqual(result, ['On the Floor: slot 11 · 4 presets', 'On the Floor: slot 34 · 1 preset', 'Only on this PC', 'Only on this PC'])
        self.assertIn("if (place.slots.length && !place.presets && onBlock !== key && floorConnected) {", page)
        self.assertIn("host?.postMessage('floorRemove:' + id + ':' + key);", page)
        self.assertIn("slotUsage = Array.isArray(data.usage) ? data.usage : [];", page)

    def test_the_workbench_page_uses_them(self):
        page = text('workbench.html')
        self.assertIn("const place = workbenchVersionPlace(v.key === 'original' ? row.irSlots : (row.versionSlots || {})[v.key], usage, loadedPreset, blockSlots);", page)
        self.assertIn("if (connected && place.removable) {", page)
        self.assertIn("ask2('floorRemove', v.key)", page)


@unittest.skipUnless(NODE, 'Node.js is not installed')
class UnusedVersionsTests(unittest.TestCase):
    """The Floor slots view's leftovers and its one Clear unused versions."""

    def test_which_slots_are_leftovers(self):
        layout = (UI / 'workbench_layout.js').as_posix()
        rows = [{'slot': 3, 'version': 'light16', 'here': False, 'users': []},
                {'slot': 4, 'version': 'light14', 'here': True, 'users': []},
                {'slot': 5, 'version': 'pedal', 'here': False, 'users': [{'setlist': 0, 'preset': 1}]},
                {'slot': 6, 'version': 'original', 'here': False, 'users': []},
                {'slot': 7, 'version': None, 'here': False, 'users': []},
                {'slot': 8, 'version': 'pedal', 'here': False, 'users': []}]
        found = node(f'const L = require({json.dumps(layout)});'
                     f'console.log(JSON.stringify(L.workbenchUnusedVersions({json.dumps(rows)}).map(r => r.slot)));')
        self.assertEqual(found, [3, 8])

    def test_the_view_marks_them_and_clears_them_with_one_question(self):
        page = text('workbench.html')
        self.assertIn("if (workbenchUnusedVersions([row]).length) return ['Unused version', 'spare'];", page)
        self.assertIn("row.version = version ? String(version.version) : row.libRow ? 'original' : null;", page)
        self.assertIn("b.append('Clear unused versions (' + spare.length + ')…');", page)
        self.assertIn("b.onclick = () => askClearUnused(spare);", page)
        start = page.index('function askClearUnused(rows) {')
        asker = page[start:page.index('\nfunction preview128()', start)]
        self.assertIn("el('b', '', 'Slot ' + r.slot)", asker)                       # the question lists the slots
        self.assertIn("ask('clear', {slots: rows.map(r => r.slot)})", asker)          # only its answer clears


class NativeSideTests(unittest.TestCase):
    def test_put_on_block_never_overwrites_the_block_slot(self):
        tone = text('tone_view.js')
        start = tone.index('  function installPermanent(request) {')
        body = tone[start:tone.index('\n  function run(request)', start)]
        for gone in ('versionSlotPlan', 'swapInPlace', 'clearSlot(', 'slotUsers'):
            self.assertNotIn(gone, tone if gone in ('versionSlotPlan', 'swapInPlace') else body)
        self.assertIn('const slot = namView.freeSlots(AUDITION_SLOT).find(value => value >= 1 && value <= 127);', body)
        # (the chosen version shown in a slot only remembered: read back and used, never put on the Floor twice; the
        # slot check reads only while no load runs, and each request restarts its settling: asked once; live 2026-11-30)
        self.assertIn("if ((request.model || request.action === 'use') && !request.planned &&\n"
                      "        (namView.shownCaptureSlots?.(request.identity, request.version) || []).length) {", body)
        self.assertLess(body.index('namView.setWorkflowBusy(false);'), body.index('poll(request, expired => {'))
        self.assertIn('const settle = () => { if (namView.inventoryBusy()) return false; namView.setWorkflowBusy(true); return true; };', body)
        self.assertIn('const ask = !request.asked;', body)
        self.assertIn('namView.verifiedCaptureSlot(request.identity, undefined, request.version, ask)', body)
        self.assertLess(body.index('if (!settle())'), body.index('if (kept) placePermanent(request, kept, null);'))
        self.assertIn('}, 10000);', body)
        view = text('nam_view.js')
        self.assertIn('if (recalled.length && ask) discoveryControls?.requestVerification(', view)
        # its new slot is remembered for the preset's round
        self.assertIn('if (request.versionPick) namView.noteVersionFill?.(slot, request.identity, request.version);', body)

    def test_the_round_ends_at_save_or_at_another_preset(self):
        view = text('nam_view.js')
        self.assertIn("if (event === 'EditBuffer_PresetSavedToDevice') {", view)
        self.assertIn('roundSaveTimer = setTimeout(() => roundSaveRead(), 600);', view)
        self.assertIn('if (slots !== null) { noteRound(key, slots); versionRound.live = slots; }', view)
        start = view.index('  function noteRound(key, slots) {')
        note = view[start:view.index('\n  }', start)]
        self.assertIn('if (versionRound && versionRound.key === key) return;', note)          # an edit: the round goes on
        self.assertIn('if (roundSavedAt > ended.since) return;', note)                          # saved first: no discard
        self.assertLess(note.index('restoreSaved(ended);'), note.index("roundWork = {kind: 'discard'"))   # its saved slots back
        start = view.index('  function roundSaveRead(tries = 0) {')
        save = view[start:view.index('\n  }', start)]
        self.assertIn("if (!ended || ended.key !== key) { if (ended) restoreSaved(ended); return; }", save)   # saved elsewhere: nothing
        self.assertIn("roundWork = {kind: 'save'", save)
        start = view.index('  function runRoundWork() {')
        run = view[start:view.index('\n  }\n  Interceptor.attach', start)]
        self.assertIn('exportPending || discoveryLocked || workflowBusy', run)
        self.assertIn("if (plan.keep.some(k => k.why === 'checking') && !late) return;", run)
        self.assertIn('api.clearSlotsChecked(plan.clear.map(item => item.slot))', run)   # HX Edit's own Clear, never the loaded preset's
        self.assertIn('return namApi = {', view)
        start = view.index('    noteVersionFill(slot, identity, version) {')
        fill = view[start:view.index('\n    },', start)]
        self.assertIn("if (!header || header.setlist + ':' + header.preset !== versionRound.key) return false;", fill)
        launcher = text('start-hx-edit-nam.pyw')
        self.assertIn("if workbench is not None and payload.get('stage') == 'done' and isinstance(payload.get('text'), str) and payload['text']:", launcher)
        self.assertIn("workbench.notice(payload['text'])", launcher)

    def test_remove_from_floor_checks_again(self):
        tone = text('tone_view.js')
        start = tone.index('  function floorRemove(request) {')
        body = tone[start:tone.index('\n  function installPermanent(', start)]
        self.assertIn('slot >= 1 && slot <= 127', body)                              # never 128
        for check in ("users.state !== 'known'", 'users.beside', 'users.presets.length', 'users.favorites', '!holder.checked',
                      'namView.clearSlotsChecked(slots)'):
            self.assertIn(check, body)
        self.assertIn("if (request.action === 'floorRemove') {", tone)

    def test_usage_is_unknown_when_a_preset_was_not_read(self):
        view = text('nam_view.js')
        start = view.index('    slotUsers(slot, place = null) {')
        body = view[start:view.index('\n    },', start)]
        self.assertIn("if (!header) return {state: 'unknown', reason: 'no-header'};", body)
        self.assertIn('else header = lastPresetHeader;', body)                     # the last good header stands in
        self.assertIn('presets: presetsUsing([slot], true, header)', body)
        self.assertIn("!Array.isArray(entry.slots)) return {state: 'unknown', reason: 'unread-preset'", body)
        self.assertIn("if (!raw?.tree) return {state: 'unknown'", body)


    def test_the_round_reads_its_slots_back_after_a_preset_load(self):
        # live 2026-11-30 18:12: a load resets the slot check and dropped the one request; slot 29 stayed "checking"
        view = text('nam_view.js')
        self.assertIn('const ask = !work.asked || (Date.now() >= work.askAt && discoveryControls?.checking?.() === false);', view)
        self.assertIn('if (ask) { work.asked = true; work.askAt = Date.now() + 2000; }', view)
        self.assertIn('if (!checked && ask) discoveryControls?.requestVerification({allowWhileBrowsing:true, slots:[slot]});', view)
        state = text('library_slot_state.js')
        self.assertIn('checking:()=>{const s=automatic.inspect();return s.requested||!!s.pending;},', state)

    def test_the_loaded_preset_keeps_its_saved_slots_while_unsaved(self):
        # live 2026-11-30 18:11: with Light on 032's block, slot 127 (what 032 saved) read "no presets", Remove from Floor
        view = text('nam_view.js')
        self.assertIn('const asSaved = slots !== null && versionRound && versionRound.key === key ? versionRound.saved : [];', view)
        self.assertIn('slots: slots === null ? null : [...new Set([...slots, ...asSaved])].sort((a, b) => a - b)};', view)
        self.assertIn('if (slots !== null) { noteRound(key, slots); versionRound.live = slots; }', view)
        start = view.index('  function presetsUsing(slots, skipCurrent = true, header = undefined) {')
        body = view[start:view.index('\n  }', start)]
        self.assertIn("versionRound.saved.some(slot => slots.includes(slot) && !(versionRound.live || []).includes(slot))", body)
        self.assertIn("(entry.asSaved ? ' (as saved)' : '')", body)
        start = view.index('  function roundSaveRead(tries = 0) {')
        save = view[start:view.index('\n  }', start)]
        self.assertIn('versionRound = {key, saved: slots, live: slots, filled: new Map(), since: Date.now()};', save)
        self.assertIn("send({type: 'presetUsage', ...entry, slots: [...slots], reason: ''});", save)


if __name__ == '__main__':
    unittest.main()
