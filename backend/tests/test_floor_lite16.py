"""NAM Lite 16 on the HX Unbound Floor (NAM_LAYERS=1 builds): the firmware's 0x4f reply lists block 516, the editor's
catalog gets that one block at the Floor's cost, and a capture's Light version (16 layers) goes on a block as a NAM
Lite 16 block. No HX Edit, device or browser: the profile, the catalog files, the converted payload and the worker's
commands."""
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

import msgpack

import floor_firmware
from floor_capture import FORMAT, LIGHT_LAYERS, mark_layers, validate_floor_capture_files
from floor_firmware import FloorFirmware
from nam_catalog import ROOT, prepare_copy
from nam_library import Library
from tests_support_browser import Browser, make_preview


BASELINE = ROOT / 'build' / 'HX Edit' / 'res'
LITE16 = 'HD2_AmpNAMLite16'


def payload_wav(layers=0.0, words=1871):
    """A converted capture as nam2ir.py writes it: the NAM header (word 7 the layers / 32), 2,048 float32 at 48 kHz."""
    data = struct.pack('<8f', .5, -.5, 3, 2.0, words / 1024, 1.0, 0, layers) + bytes(8192 - 32)
    body = b'WAVE' + b'fmt ' + struct.pack('<I', 16) + struct.pack('<HHIIHH', *FORMAT) + b'data' + struct.pack('<I', len(data)) + data
    return b'RIFF' + struct.pack('<I', len(body)) + body


def word7(path):
    raw = Path(path).read_bytes()
    return struct.unpack_from('<f', raw, raw.index(b'data') + 8 + 28)[0]


class Lite16ProfileTests(unittest.TestCase):
    def setUp(self):
        environment = patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop('HX_EDIT_FLOOR_FIRMWARE', None)

    def test_the_reply_lists_the_block_and_its_cost(self):
        firmware = floor_firmware.from_identity({'fmt': 1, 'blocks': [[380, 3250], [768, 750], [516, 2750]], 'feat': []})
        self.assertEqual((firmware.nam_cost, firmware.pedal, firmware.lite16, firmware.lite16_cost, firmware.source),
                         (3250, True, True, 2750, 'floor'))
        self.assertEqual(firmware.lite16_load, 27.5)
        self.assertEqual(firmware.declared, {'HD2_AmpNAMLite': 32.5, 'HD2_AmpNAMPedal': 7.5, LITE16: 27.5})
        self.assertEqual(firmware.describe(), 'NAM A2 Lite 32.5% + NAM Pedal 7.5% + NAM Lite 16 27.5%')
        alone = floor_firmware.from_identity({'fmt': 1, 'blocks': [[380, 3250], [516, 2800]]})
        self.assertEqual((alone.pedal, alone.lite16, alone.lite16_cost), (False, True, 2800))
        self.assertEqual(alone.describe(), 'NAM A2 Lite 32.5% + NAM Lite 16 28%')

    def test_without_the_block_there_is_none(self):
        firmware = floor_firmware.from_identity({'fmt': 1, 'blocks': [[380, 3250], [768, 750]]})
        self.assertFalse(firmware.lite16)
        self.assertNotIn(LITE16, firmware.declared)
        self.assertNotIn('Lite 16', firmware.describe())
        self.assertFalse(FloorFirmware().lite16)

    def test_an_implausible_cost_or_lite16_alone_is_not_understood(self):
        for blocks in ([[380, 3250], [516, 99999]], [[380, 3250], [516, 100]], [[516, 2750]]):
            self.assertIsNone(floor_firmware.from_identity({'fmt': 1, 'blocks': blocks}))

    def test_settings_accept_it_with_bounds(self):
        firmware = floor_firmware.profile({'floorFirmware': {'namCost': 3250, 'lite16': True, 'lite16Cost': 2600}})
        self.assertEqual((firmware.lite16, firmware.lite16_cost, firmware.source), (True, 2600, 'settings'))
        os.environ['HX_EDIT_FLOOR_FIRMWARE'] = '{"lite16": true}'
        self.assertEqual(floor_firmware.profile({}).lite16_cost, 2800)          # the figure measured on the Floor
        del os.environ['HX_EDIT_FLOOR_FIRMWARE']
        for data in ({'lite16': 'yes'}, {'lite16': 1}, {'lite16Cost': 1000}, {'lite16Cost': 6000},
                     {'lite16Cost': 27.5}, {'lite16Cost': True}, {'lite20': True}):
            with self.assertRaises(ValueError, msg=data):
                floor_firmware.profile({'floorFirmware': data})

    def test_remembered_and_recorded(self):
        saved = {}
        with patch('nam_catalog.save_setting', side_effect=saved.__setitem__):
            floor_firmware.remember(FloorFirmware(nam_cost=3250, lite16=True, lite16_cost=2700, source='floor'))
        self.assertEqual(saved, {'floorFirmwareSeen': {'namCost': 3250, 'pedal': False, 'lite16': True, 'lite16Cost': 2700}})
        back = floor_firmware.remembered(saved)
        self.assertEqual((back.lite16, back.lite16_cost, back.source), (True, 2700, 'remembered'))
        with tempfile.TemporaryDirectory() as temp:
            floor_firmware.record(temp, FloorFirmware(nam_cost=3250, lite16=True, lite16_cost=2700, source='floor'))
            back = floor_firmware.recorded(temp)
            self.assertEqual((back.nam_cost, back.lite16, back.lite16_cost, back.source), (3250, True, 2700, 'build'))
            # a copy recorded before NAM Lite 16 has no such block
            Path(temp, floor_firmware.RECORD).write_text(json.dumps({'nam_cost': 3250, 'pedal': True, 'pedal_cost': 750}),
                                                         encoding='utf-8')
            self.assertFalse(floor_firmware.recorded(temp).lite16)

    def test_dsp_costs_count_it_as_a_nam_engine(self):
        import dsp_costs
        import focus_view
        self.assertTrue(dsp_costs.is_nam(LITE16))
        self.assertIn(LITE16, focus_view.NAM_ENGINES)


@unittest.skipUnless(BASELINE.is_dir(), 'requires the prepared HX Edit 3.82 baseline (src/build/HX Edit, not in the repo)')
class Lite16CatalogTests(unittest.TestCase):
    def setUp(self):
        for name in ('nam_catalog.load_settings', 'nam_catalog.read_custom_names'):
            mocked = patch(name, return_value={})
            mocked.start()
            self.addCleanup(mocked.stop)

    def prepared(self, firmware):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        return prepare_copy(temp.name, floor=firmware).parent / 'res'

    def test_a_lite16_floor_adds_only_that_block_at_its_cost(self):
        res = self.prepared(FloorFirmware(nam_cost=3250, pedal=True, lite16=True, lite16_cost=2750))
        symbols = json.loads((res / 'Helix.sym').read_bytes())
        original = json.loads((BASELINE / 'Helix.sym').read_bytes())
        self.assertEqual([i for i, s in enumerate(symbols) if s != original[i]], [380, 516, 768])   # not the LT's 382 / 572
        self.assertEqual(symbols[516]['symbol'], LITE16)
        definitions = msgpack.unpackb((res / 'HelixModelDefs.bin').read_bytes())
        loads = {m['symbolicID\0'].rstrip('\0'): round(m['load\0'], 3) for m in definitions
                 if m['symbolicID\0'].startswith('HD2_AmpNAM')}
        # (NAM A2 Lite keeps the Floor's own cost, not the LT's 36.5 for its layers firmware)
        self.assertEqual(loads, {'HD2_AmpNAMLite': 32.5, LITE16: 27.5, 'HD2_AmpNAMPedal': 7.5})
        self.assertEqual(next(m['name\0'] for m in definitions if m['symbolicID\0'] == LITE16 + '\0'), 'NAM Lite 16\0')
        recorded = floor_firmware.recorded(res)
        self.assertEqual((recorded.lite16, recorded.lite16_cost), (True, 2750))

    def test_without_it_the_catalog_is_unchanged(self):
        res = self.prepared(FloorFirmware(nam_cost=3250))
        definitions = msgpack.unpackb((res / 'HelixModelDefs.bin').read_bytes())
        self.assertFalse(any(m['symbolicID\0'] == LITE16 + '\0' for m in definitions))
        self.assertFalse(floor_firmware.recorded(res).lite16)

    def test_every_nam_category_lists_the_block(self):
        from nam_catalog import NAM_CATEGORY_GROUPS, patch_nam_category
        res = self.prepared(FloorFirmware(nam_cost=3250, lite16=True))
        patch_nam_category(res)
        catalog = msgpack.unpackb((res / 'HX_ModelCatalog.bin').read_bytes())
        for name, _ in NAM_CATEGORY_GROUPS:
            category = next(c for c in catalog['categories\0'] if c['name\0'] == name + '\0')
            for side in category['subcategories\0']:
                self.assertEqual([m['id\0'].rstrip('\0') for m in side['models\0']], ['HD2_AmpNAMLite', LITE16], name)
        plain = self.prepared(FloorFirmware(nam_cost=3250))
        patch_nam_category(plain)
        catalog = msgpack.unpackb((plain / 'HX_ModelCatalog.bin').read_bytes())
        amp = next(c for c in catalog['categories\0'] if c['name\0'] == 'NAM Amp\0')
        self.assertEqual([m['id\0'] for m in amp['subcategories\0'][0]['models\0']], ['HD2_AmpNAMLite\0'])


class LightPayloadTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name, 'Klon L16.wav')

    def test_a_light_capture_is_accepted_only_with_the_lite16_block(self):
        self.path.write_bytes(payload_wav(16 / 32))
        with self.assertRaisesRegex(ValueError, 'shortened NAM layers'):
            validate_floor_capture_files([self.path])
        with self.assertRaisesRegex(ValueError, 'shortened NAM layers'):
            validate_floor_capture_files([self.path], pedal=True)
        validate_floor_capture_files([self.path], lite16=True)
        validate_floor_capture_files([self.path], pedal=True, lite16=True)
        for layers in (14 / 32, 20 / 32):                   # the LT's other lighter blocks are not on the Floor
            self.path.write_bytes(payload_wav(layers))
            with self.assertRaises(ValueError):
                validate_floor_capture_files([self.path], lite16=True)

    def test_marking_writes_word_7_and_nothing_else(self):
        self.path.write_bytes(payload_wav(0.0))
        before = self.path.read_bytes()
        mark_layers(self.path, LIGHT_LAYERS)
        after = self.path.read_bytes()
        self.assertEqual(word7(self.path), 0.5)
        self.assertEqual(len(before), len(after))
        self.assertEqual([i for i in range(len(after)) if before[i] != after[i]],
                         [i for i in range(after.index(b'data') + 8 + 28, after.index(b'data') + 8 + 32) if before[i] != after[i]])
        mark_layers(self.path, LIGHT_LAYERS)                 # marked already: the same
        self.assertEqual(self.path.read_bytes(), after)

    def test_marking_refuses_another_count_or_a_pedal_model(self):
        self.path.write_bytes(payload_wav(14 / 32))
        with self.assertRaisesRegex(ValueError, 'another layer count'):
            mark_layers(self.path, LIGHT_LAYERS)
        self.path.write_bytes(payload_wav(0.0, words=627))
        with self.assertRaisesRegex(ValueError, 'A2 Lite'):
            mark_layers(self.path, LIGHT_LAYERS)
        self.path.write_bytes(b'RIFF\x04\x00\x00\x00WAVE')
        with self.assertRaises(ValueError):
            mark_layers(self.path, LIGHT_LAYERS)


class LightVersionLibraryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        folder = Path(self.temporary.name)
        capture = folder / 'Plexi Crunch.nam'
        capture.write_text('{"version": "0.5.4"}', encoding='utf-8')
        self.library = Library(folder / 'library')
        self.identity = self.library.add(capture, name='Plexi Crunch', gear='amp')
        made = folder / 'made.nam'
        made.write_text('{"version": "0.5.4", "light": 16}', encoding='utf-8')
        self.library.add_version(self.identity, 'light16', made, error=0.004)

    def test_the_light_version_is_handed_over_as_a_readable_nam(self):
        handed = self.library.export_version(self.identity, 'light16', Path(self.temporary.name, 'library-1'))
        self.assertEqual(handed.name, 'Plexi Crunch L16.nam')
        self.assertEqual(handed.read_bytes(), self.library.version_path(self.identity, 'light16').read_bytes())

    def test_its_converted_payload_is_known_as_the_light_version_after_a_restart(self):
        from floor_inventory import inspect_payload
        converted = Path(self.temporary.name, 'Plexi Crunch L16.wav')
        converted.write_bytes(payload_wav(16 / 32))
        content = self.library.register_version_payload(self.identity, 'light16', converted)
        self.assertEqual(content, inspect_payload(converted.read_bytes())['contentId'])
        again = Library(self.library.folder)                 # a new launch reads it from the catalog
        metadata = again.payload_metadata()
        self.assertEqual((metadata[content]['id'], metadata[content]['version']), (self.identity, 'light16'))
        self.assertEqual(metadata[content]['name'], 'Plexi Crunch (Light)')
        self.assertTrue(again.set_slot_inventory({'epoch': 1, 'state': 'verified', 'entries': [[21, content]]}))
        entry = again.entries()[self.identity]
        self.assertEqual((entry['versionSlots'], entry['irSlots']), ({'light16': [21]}, []))   # never the original's

    def test_making_it_again_forgets_the_old_payload(self):
        converted = Path(self.temporary.name, 'Plexi Crunch L16.wav')
        converted.write_bytes(payload_wav(16 / 32))
        self.library.register_version_payload(self.identity, 'light16', converted)
        made = Path(self.temporary.name, 'made2.nam')
        made.write_text('{"version": "0.5.4", "light": 16, "again": 1}', encoding='utf-8')
        self.library.add_version(self.identity, 'light16', made, error=0.003)
        self.assertFalse(any(m.get('version') for m in self.library.payload_metadata().values()))

    def test_refusals(self):
        converted = Path(self.temporary.name, 'x.wav')
        converted.write_bytes(payload_wav(16 / 32))
        with self.assertRaises(ValueError):
            self.library.register_version_payload(self.identity, 'pedal', converted)        # kept as a .wav itself
        other = self.library.add(Path(self.library.version_path(self.identity, 'light16')), name='Other')
        with self.assertRaises(ValueError):
            self.library.register_version_payload(other, 'light16', converted)              # no Light version


class UseLightVersionTests(unittest.TestCase):
    identity = 'c' * 64

    def preview(self, actions, lite16_block, version_file=None, default='original', pedal_block=False):
        b, library = Browser(actions + ['cancel']), Mock()
        library.entries.return_value = {self.identity: {'name': 'Plexi', 'irSlots': [], 'slotState': 'verified',
                                                        'versions': {'light16': {}}}}
        library.version_path.return_value = Path(version_file or 'missing.light16.nam')
        library.payload_metadata.return_value = {}
        library.default_version.return_value = default
        p = make_preview(b, library=library, lite16_block=lite16_block, lite16_load=27.5, pedal_block=pedal_block)
        p.navigation_state.update(bound=True, preview=False)
        p.payload_callback = Mock()
        return b, library, p

    def put_light(self, actions, **options):
        with tempfile.TemporaryDirectory() as folder:
            made = Path(folder, 'x.light16.nam')
            made.write_text('{}', encoding='utf-8')
            converted = Path(folder, 'Plexi L16.wav')
            converted.write_bytes(payload_wav(0.0))         # today's converter: word 7 left at 0
            b, library, p = self.preview(actions, True, made, **options)
            library.export_version.return_value = Path(folder, 'Plexi L16.nam')
            p.workspace = folder
            p.command = Mock(return_value={'loadedSlot': 21})
            with patch('tone_preview.Thread'), patch('tone_preview.convert_batch', return_value=[str(converted)]) as convert:
                p.browse(b, 5, 't3k_pub_test')
            marked = word7(converted)
        return b, library, p, convert, converted, marked

    def test_light_goes_on_as_a_nam_lite16_block_marked_16_layers(self):
        b, library, p, convert, converted, marked = self.put_light([f'useVersion:{self.identity}:light16'])
        library.export_version.assert_called_once()
        self.assertEqual(library.export_version.call_args.args[:2], (self.identity, 'light16'))
        convert.assert_called_once()
        self.assertEqual(marked, 0.5)                        # the NAM Lite 16 block plays it (word 7 = 16 / 32)
        p.command.assert_called_once_with(5, 'load', identity=self.identity, targetVersion=1, versionPick=True,
                                          model=LITE16, version='light16', file=str(converted))
        library.register_version_payload.assert_called_once_with(self.identity, 'light16', str(converted))
        p.payload_callback.assert_called_once()
        library.mark_pending.assert_not_called()
        self.assertTrue(any('Light version plays in User IR 21 on a NAM Lite 16 block' in x.get('text', '') for x in b.sent))

    def test_load_on_floor_uses_a_light_default(self):
        b, library, p, convert, converted, _ = self.put_light([f'load:{self.identity}'], default='light16')
        p.command.assert_called_once_with(5, 'load', identity=self.identity, targetVersion=1,
                                          model=LITE16, version='light16', file=str(converted))

    def test_the_original_goes_back_as_a_nam_a2_lite_block(self):
        b, library, p = self.preview([f'useVersion:{self.identity}:original'], True)
        library.export.return_value = 'source.nam'
        with tempfile.TemporaryDirectory() as folder:
            p.workspace = folder
            p.command = Mock(return_value={'loadedSlot': 3})
            with patch('tone_preview.Thread'), patch('tone_preview.convert_batch', return_value=['converted.wav']):
                p.browse(b, 5, 't3k_pub_test')
        p.command.assert_called_once_with(5, 'load', identity=self.identity, targetVersion=1, versionPick=True,
                                          model='HD2_AmpNAMLite', file='converted.wav')

    def test_refused_without_the_block_or_the_version(self):
        b, library, p = self.preview([f'useVersion:{self.identity}:light16'], False)
        p.command = Mock()
        with patch('tone_preview.Thread'):
            p.browse(b, 5, 't3k_pub_test')
        p.command.assert_not_called()
        self.assertTrue(any('needs Floor firmware with the NAM Lite 16 block' in x.get('text', '') for x in b.sent))
        b, library, p = self.preview([f'useVersion:{self.identity}:light16'], True)       # no version file
        p.command = Mock()
        with patch('tone_preview.Thread'):
            p.browse(b, 5, 't3k_pub_test')
        p.command.assert_not_called()
        self.assertTrue(any('no Light version yet' in x.get('text', '') for x in b.sent))

    def test_without_the_block_a_light_default_loads_the_original(self):
        b, library, p = self.preview([f'use:{self.identity}'], False, default='light16')
        p.command = Mock(return_value={'usedSlot': 9})
        with patch('tone_preview.Thread'):
            p.browse(b, 5, 't3k_pub_test')
        p.command.assert_called_once_with(5, 'use', identity=self.identity, targetVersion=1)

    def test_the_status_carries_the_block_and_its_load(self):
        b, library, p = self.preview([f'useVersion:{self.identity}:light20'], True)
        p.command = Mock()
        with patch('tone_preview.Thread'):
            p.browse(b, 5, 't3k_pub_test')
        p.command.assert_not_called()
        status = next(x for x in b.sent if x.get('text') == 'Unknown version.')
        self.assertEqual((status['lite16_block'], status['lite16_load']), (True, 27.5))


class PageAndNativeTests(unittest.TestCase):
    source = Path(__file__).resolve().parents[1] / 'src'
    ui = Path(__file__).resolve().parents[2] / 'frontend' / 'ui'

    def text(self, name):
        path = self.ui / name
        if not path.is_file():
            path = self.source / name
        return path.read_text(encoding='utf-8')

    def test_the_native_side_switches_to_the_lite16_block(self):
        tone = self.text('tone_view.js')
        self.assertIn("HD2_AmpNAMLite16: 'NAM Lite 16'", tone)
        self.assertIn("light16: 'HD2_AmpNAMLite16'", tone)
        # no full-capture preview on a NAM Lite 16 / 14 block
        self.assertIn("(lite === 'HD2_AmpNAMLite16' || lite === 'HD2_AmpNAMLite14')", tone)
        self.assertIn("['HD2_AmpNAMLite16', 'HD2_AmpNAMLite14'].includes(block.model) ? {...block, pedal: true, light: true}",
                      self.text('focus_view.js'))
        self.assertIn("HD2_AmpNAMLite14: 'NAM Lite 14'", tone)
        self.assertIn("light14: 'HD2_AmpNAMLite14'", tone)

    def test_the_pages_offer_light_when_the_floor_has_the_block(self):
        card, bench = self.text('library_card.html'), self.text('workbench.html')
        for page in (card, bench):
            self.assertIn("key === 'light16' && !lite16Block ? 'Needs a firmware that skips layers'", page)
            self.assertIn('Plays in the NAM Lite 16 block on your Floor.', page)
        self.assertIn('lite16Block = data.lite16_block === true;', card)
        self.assertIn("(pedalBlock || lite16Block || lite14Block)) host?.postMessage('useVersion:'", card)
        self.assertIn("lite16Block = fs.lite16_block === true", bench)

    def test_the_target_binding_takes_every_nam_block(self):
        # (Floor, 2026-11-28 21:27: the binding was installed with no list, so only NAM A2 Lite was a target and the
        # Light version's "Put on block" stopped at "block is no longer a supported NAM engine".)
        import dsp_costs
        self.assertIn(LITE16, dsp_costs.NAM_ENGINES)
        launcher = self.text('start-hx-edit-nam.pyw')
        self.assertIn("binding_options = {'supportedEngines': list(NAM_ENGINES)}", launcher)
        self.assertIn("installTargetBinding({json.dumps(binding_options)})", launcher)
        self.assertIn('options.supportedEngines', self.text('target_binding.js'))

    @unittest.skipUnless(shutil.which('node'), 'Node runs the name check')
    def test_a_shortened_ir_name_is_still_the_upload(self):
        # HX Edit shows keep_end's "~" as "?" (Floor, 2026-11-28 22:23: the Light version's upload was not confirmed).
        source = self.text('nam_view.js')
        start = source.index('function irNameMatches(')
        check = source[start:source.index('\n}\n', start) + 2]
        cases = [['Octavo by?Charm Audio octa L16', 'Octavo by~Charm Audio octa L16', True],
                 ['LA-2A Classic ? Medium', 'LA-2A Classic – Medium', True],
                 ['Deluxe Reverb', 'Deluxe Reverb', True],
                 ['A name HX Edit cut at 31 chars!', 'A name HX Edit cut at 31 chars! and more', True],
                 ['Octavo by?Charm Audio octa L16', 'Octavo by Charm Audio octa L16', False],
                 ['Deluxe Reverb', 'Deluxe Reverb 2', False], ['', 'Deluxe Reverb', False]]
        code = check + f'\nconst cases = {json.dumps(cases)};\n' + \
            'for (const [shown, staged, want] of cases) if (irNameMatches(shown, staged) !== want) ' \
            '{ console.error(shown, staged); process.exit(1); }\n'
        run = subprocess.run(['node'], input=code, capture_output=True, text=True, encoding='utf-8', timeout=15)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)


if __name__ == '__main__':
    unittest.main()
