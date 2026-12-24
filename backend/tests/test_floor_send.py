"""Send to Floor (floor_send.py): the models folder, the file for the Floor tool, the look waiting to be applied, the
real-gear pack download and the tool's lines; no device and no network."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

import floor_send


class FakeLibrary:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.pictures = self.folder / 'pictures'

    def payload_metadata(self):
        return {}


class FakeMemory:
    def slots(self):
        return []


class FloorSendTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        # (HX_UNBOUND_FLOOR comes before the settings' floorTools: the contract test's run sets it for a real checkout)
        patch = mock.patch.dict('os.environ')
        patch.start()
        self.addCleanup(patch.stop)
        import os
        os.environ.pop('HX_UNBOUND_FLOOR', None)

    def test_models_folder_takes_real_gear_first_and_the_3d_set_for_the_rest(self):
        table = json.loads((floor_send.HERE / 'helix_model_icons' / 'icons.json').read_text(encoding='utf-8'))['icons']
        (stock, first), (other, second) = list(table.items())[:2]
        pack = self.root / 'named'
        pack.mkdir()
        (pack / f"{first['render']}.png").write_bytes(b'real gear')
        with mock.patch.object(floor_send, 'gear_folder', return_value=pack):
            out, counts = floor_send.models_folder({}, self.root / 'out')
        self.assertEqual((out / stock).read_bytes(), b'real gear')
        self.assertTrue((out / other).is_file() and (out / other).read_bytes() != b'real gear')
        self.assertEqual(counts['real'], 1)
        self.assertGreater(counts['3d'], 400)
        (pack / f"{first['render']}.png").write_bytes(b'real gear, newer')          # only a changed file is copied again
        with mock.patch.object(floor_send, 'gear_folder', return_value=pack):
            floor_send.models_folder({}, self.root / 'out')
        self.assertEqual((out / stock).read_bytes(), b'real gear, newer')

    def test_gear_folder_follows_the_choice_and_the_pack(self):
        art = self.root / 'art'
        (art / 'plain').mkdir(parents=True)
        (art / 'plain' / 'x.png').write_bytes(b'')
        chosen = {'realGearArt': {'folder': str(art), 'variant': 'plain'}}
        with mock.patch.object(floor_send, 'ART_DIR', art):
            self.assertEqual(floor_send.gear_folder(dict(chosen, realNames=True)), art / 'plain')
            # Show gear as decides, as in HX Edit: Helix names (Real gear names off) or real names on 3D renders send
            # the 3D set, even with a pack chosen (it used to send real gear under Helix names)
            self.assertIsNone(floor_send.gear_folder(chosen))
            self.assertIsNone(floor_send.gear_folder(dict(chosen, realNames=False, showGearAs='real-plain')))
            self.assertIsNone(floor_send.gear_folder(dict(chosen, realNames=True, showGearAs='real-3d')))
            # the downloaded pack when the choice names no folder; nothing when that pack is not here
            self.assertEqual(floor_send.gear_folder({'realNames': True, 'showGearAs': 'real-plain'}), art / 'plain')
            self.assertIsNone(floor_send.gear_folder({'realNames': True, 'showGearAs': 'real-named'}))
            self.assertIsNone(floor_send.gear_folder({}))

    def test_the_file_is_see_through_with_the_preset_looks_and_the_set(self):
        settings = {'floorLook': {'assign': {'default': 'studio', 'category': {'amp': 'synthwave'}}},
                    'presetLooks': {'1:5': {'name': 'Lead', 'scene': 'space', 'blocks': {}},
                                    '0:0': {'name': 'Clean', 'blocks': {'HD2_AmpUSDeluxeNrm': {'scene': 'aurora'}}}}}
        store = floor_send.store_contents(FakeLibrary(self.root), FakeMemory(), settings)
        bg = store['backgrounds']
        self.assertTrue(bg['cutout'])
        self.assertEqual(bg['assign']['stored'], {str(1 * 128 + 5): 'space'})     # a block's own scene stays off the Floor
        self.assertEqual(bg['mode'], 0)
        changed = dict(settings, presetLooks={'1:5': {'name': 'Lead', 'scene': 'deep_sea', 'blocks': {}}})
        self.assertNotEqual(floor_send.look_hash(store),
                            floor_send.look_hash(floor_send.store_contents(FakeLibrary(self.root), FakeMemory(), changed)))
        self.assertEqual(floor_send.look_hash(store),
                         floor_send.look_hash(floor_send.store_contents(FakeLibrary(self.root), FakeMemory(), settings)))

    def test_a_remembered_slot_without_a_capture_picture_is_listed_as_null(self):
        """Capture-set review E1: a look changes only the slots it lists, so a slot this editor remembers that holds no NAM
        capture now (another IR) is listed as null (the model's picture, as before); a slot it does not remember is not
        listed at all (it keeps its picture on the Floor)."""
        class Remembered:
            def slots(self):
                return [[3, 'Room IR', None], [9, 'Deluxe Reverb', 'ab' * 32]]
        store = floor_send.store_contents(FakeLibrary(self.root), Remembered(), {})
        slots = store['nam']['slots']
        self.assertEqual(set(slots), {'3', '9'})
        self.assertIsNone(slots['3'])
        self.assertIsInstance(slots['9'], dict)
        self.assertEqual(set(floor_send.slot_shas(store)), {'9'})
        self.assertEqual(floor_send.store_contents(FakeLibrary(self.root), FakeMemory(), {})['nam']['slots'], {})

    def test_a_look_waits_until_it_is_applied(self):
        lib = FakeLibrary(self.root)
        settings = {'floorLook': {'assign': {'default': 'studio', 'category': {}}}}
        (self.root / floor_send.SENT_FILE).write_text(json.dumps({'written': '2026-12-02T20:00:00', 'pictures': 428,
                                                                  'scenes': ['a', 'b'], 'models_dir': 'x/models-named'}))
        state = floor_send.floor_state(lib, FakeMemory(), settings)
        self.assertTrue(state['pending'])
        self.assertEqual(state['sent']['gear'], 'real')
        floor_send.mark_applied(floor_send.store_contents(lib, FakeMemory(), settings), self.root)
        self.assertFalse(floor_send.floor_state(lib, FakeMemory(), settings)['pending'])
        settings['floorLook']['assign']['default'] = 'space'
        self.assertTrue(floor_send.floor_state(lib, FakeMemory(), settings)['pending'])

    def _pack(self, variant, extra=()):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as z:
            z.writestr(f'{variant}/amp_one.png', b'png one')
            z.writestr(f'{variant}/amp_two.png', b'png two')
            for name in extra:
                z.writestr(name, b'nope')
        return buffer.getvalue()

    def _download(self, data, digest, settings=None):
        class Reply(io.BytesIO):
            headers = {'Content-Length': str(len(data))}

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        art = self.root / 'art'
        saved = {}
        files = {'named': ('real-gear-named.zip', digest, len(data))}
        with mock.patch.object(floor_send, 'ART_DIR', art), mock.patch.object(floor_send, 'ART_FILES', files), \
                mock.patch.object(floor_send, '_open_asset', return_value=Reply(data)), \
                mock.patch('nam_catalog.save_setting', side_effect=lambda k, v: saved.update({k: v})),                 mock.patch.object(floor_send, '_settings', return_value=dict(settings or {})):
            seen = []
            result = floor_send.download_pack('named', lambda *a: seen.append(a))
        return art, saved, seen, result

    def test_the_pack_is_checked_unzipped_and_chosen(self):
        data = self._pack('named', extra=('../evil.png', 'named/../../evil2.png', 'readme.txt', 'other/x.png'))
        art, saved, seen, (folder, count) = self._download(data, hashlib.sha256(data).hexdigest())
        self.assertEqual(folder, art / 'named')
        self.assertEqual(count, 2)
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ['amp_one.png', 'amp_two.png'])
        self.assertFalse((self.root / 'evil.png').exists() or (art / 'evil2.png').exists())
        # where the pack is; Show gear as is kept as it was (an older file gets the choice it already meant)
        self.assertEqual(saved, {'showGearAs': 'helix-3d', 'realGearArt': {'folder': str(art), 'variant': 'named'}})
        self.assertEqual(seen[-1][:2], (len(data), len(data)))
        self.assertFalse(any(art.glob('*.part')))

    def test_a_download_does_not_change_show_gear_as(self):
        data = self._pack('named')
        art, saved, _, _ = self._download(data, hashlib.sha256(data).hexdigest(),
                                          {'showGearAs': 'real-3d', 'realNames': True, 'realGearArt': {'folder': 'x', 'variant': 'plain'}})
        self.assertEqual(saved, {'realGearArt': {'folder': str(art), 'variant': 'plain'}})

    def test_a_download_that_comes_out_wrong_is_refused(self):
        data = self._pack('named')
        with self.assertRaises(floor_send.SendError):
            self._download(data, '0' * 64)
        self.assertFalse((self.root / 'art' / 'named').exists())

    def test_a_missing_pack_says_what_to_do(self):
        import urllib.error
        error = urllib.error.HTTPError('u', 404, 'Not Found', {}, None)
        with mock.patch('urllib.request.urlopen', side_effect=error), mock.patch.object(floor_send, '_token', return_value=None):
            with self.assertRaises(floor_send.SendError) as raised:
                floor_send._open_asset('real-gear-named.zip')
        self.assertIn("unzip the pack yourself", str(raised.exception))

    def test_the_tools_lines_come_back_as_events(self):
        script = self.root / 'fake_tool.py'
        script.write_text('import json\nprint("noise")\nprint(json.dumps({"event": "progress", "done": 1, "total": 2}))\n'
                          'print(json.dumps({"event": "done", "message": "ok"}))\n', encoding='utf-8')
        events = []
        with mock.patch.object(floor_send, 'tool_command', return_value=[sys.executable, str(script)]):
            last = floor_send.run_tool('send', 'a', 'b', on_event=events.append, settings={})
        self.assertEqual(last['event'], 'done')
        self.assertEqual([e['event'] for e in events], ['progress', 'done'])

    def test_a_tool_that_dies_is_an_error(self):
        script = self.root / 'fake_tool.py'
        script.write_text('import sys\nsys.exit(5)\n', encoding='utf-8')
        with mock.patch.object(floor_send, 'tool_command', return_value=[sys.executable, str(script)]):
            last = floor_send.run_tool('look', 'a', 'b', settings={})
        self.assertEqual(last['event'], 'error')

    def test_the_tools_are_found_next_to_the_editor_or_where_settings_say(self):
        tools = self.root / 'hx-unbound-floor'
        (tools / 'helix-floor' / 'floor' / 'auto').mkdir(parents=True)
        (tools / 'helix-floor' / 'floor' / 'auto' / 'floor_look.py').write_text('')
        self.assertEqual(floor_send.tools_root({'floorTools': str(tools)}), tools.resolve())
        live = self.root / 'x.hxf.live.json'
        live.write_text('{}')
        self.assertEqual(floor_send.live_json({'floorLiveJson': str(live)}), live)

    def test_floor_tools_older_than_this_editor_are_not_used(self):
        """Capture-set review X1: Floor tools from before the capture set read no nam.set, so a send of this editor's file
        would run 30 minutes and put no capture picture on the Floor; tools from #48 unlink the slots a look leaves out.
        Either is "run setup.ps1 again" (which updates the checkout), never a send or a look."""
        tools = self.root / 'hx-unbound-floor'
        (tools / 'helix-floor' / 'floor' / 'auto').mkdir(parents=True)
        (tools / 'helix-floor' / 'floor' / 'auto' / 'floor_look.py').write_text('')
        store_input = tools / 'helix-floor' / 'floor' / 'store_input.py'
        settings = {'floorTools': str(tools)}
        lib = FakeLibrary(self.root)
        (self.root / floor_send.SENT_FILE).write_text(json.dumps({'written': '2026-12-02T20:00:00', 'scenes': ['a']}))
        for text, contract in (('FORMAT = 1\n', 0),                                          # before #48 (37bfc61)
                               ('FORMAT = 1\n    out["nam_set"] = None\n', 1),               # #48
                               ('FORMAT = 1\nCONTRACT = 2\n    out["nam_set"] = None\n', 2)):
            store_input.write_text(text, encoding='utf-8')
            self.assertEqual(floor_send.tools_contract(tools), contract)
            with mock.patch.object(floor_send, 'live_json', return_value=self.root / 'x.live.json'), \
                    mock.patch.object(floor_send, 'hx_edit_res', return_value=self.root), \
                    mock.patch.object(floor_send, 'run_tool') as tool:
                ready, missing = floor_send.readiness(settings)
                self.assertEqual(floor_send.tools_current(settings), contract >= floor_send.TOOLS_CONTRACT)
                if contract >= floor_send.TOOLS_CONTRACT:
                    self.assertFalse(any('Floor tools' in m for m in missing), missing)
                    continue
                self.assertFalse(ready)
                self.assertTrue(any('older than it: run setup.ps1 again' in m for m in missing), missing)
                with self.assertRaises(floor_send.SendError) as said:
                    floor_send.start_window('send', lib, FakeMemory(), [], settings)
                self.assertIn('run setup.ps1 again', str(said.exception))
                self.assertIsNone(floor_send.apply_look(lib, FakeMemory(), settings))        # (not at start or close)
                tool.assert_not_called()
        self.assertEqual(floor_send.tools_contract(self.root / 'nothing here'), 0)

    def test_setup_updates_floor_tools_older_than_this_editor(self):
        """setup.ps1 used to skip an existing hx-unbound-floor checkout: now it pulls one older than the contract."""
        setup = (floor_send.ROOT.parent / 'packaging' / 'windows' / 'setup.ps1').read_text(encoding='utf-8')
        self.assertIn(f'$FloorToolsContract = {floor_send.TOOLS_CONTRACT}', setup)
        self.assertIn("(Get-FloorToolsContract) -ge $FloorToolsContract", setup)
        self.assertIn('git -C $FloorTools pull --quiet --ff-only', setup)


if __name__ == '__main__':
    unittest.main()
