"""NAM Lite 14 on the HX Unbound Floor (NAM_LAYERS=1 builds since 2026-11-28, firmware 594067fd): the 0x4f reply lists
block 572 beside 516, the catalog gets both, and a capture's Lighter version (14 layers) goes on a block as a NAM Lite 14
block, marked 14 / 32. No HX Edit, device or browser (as test_floor_lite16)."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import msgpack

import floor_firmware
import nam_optimize
from floor_capture import LIGHTER_LAYERS, mark_layers, validate_floor_capture_files
from floor_firmware import FloorFirmware
from nam_catalog import prepare_copy
from nam_library import VERSION_TAGS, VERSIONS, Library
from test_floor_lite16 import BASELINE, LITE16, payload_wav, word7
from tests_support_browser import Browser, make_preview

LITE14 = 'HD2_AmpNAMLite14'
REPLY = {'fmt': 1, 'blocks': [[380, 3250], [768, 750], [516, 2750], [572, 2550]], 'feat': []}


class Lite14ProfileTests(unittest.TestCase):
    def setUp(self):
        environment = patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop('HX_EDIT_FLOOR_FIRMWARE', None)

    def test_the_reply_lists_both_blocks_and_their_costs(self):
        firmware = floor_firmware.from_identity(REPLY)
        self.assertEqual((firmware.lite16, firmware.lite14, firmware.lite14_cost, firmware.lite14_load), (True, True, 2550, 25.5))
        self.assertEqual(firmware.declared, {'HD2_AmpNAMLite': 32.5, 'HD2_AmpNAMPedal': 7.5, LITE16: 27.5, LITE14: 25.5})
        self.assertEqual(firmware.describe(), 'NAM A2 Lite 32.5% + NAM Pedal 7.5% + NAM Lite 16 27.5% + NAM Lite 14 25.5%')
        older = floor_firmware.from_identity({'fmt': 1, 'blocks': [[380, 3250], [516, 2750]]})   # 39bac283: no 572
        self.assertFalse(older.lite14)
        self.assertNotIn(LITE14, older.declared)

    def test_settings_remembered_and_recorded(self):
        firmware = floor_firmware.profile({'floorFirmware': {'namCost': 3250, 'lite14': True, 'lite14Cost': 2500}})
        self.assertEqual((firmware.lite14, firmware.lite14_cost), (True, 2500))
        for data in ({'lite14': 'yes'}, {'lite14Cost': 1000}, {'lite14Cost': 6000}):
            with self.assertRaises(ValueError, msg=data):
                floor_firmware.profile({'floorFirmware': data})
        saved = {}
        with patch('nam_catalog.save_setting', side_effect=saved.__setitem__):
            floor_firmware.remember(floor_firmware.from_identity(REPLY))
        self.assertEqual(saved['floorFirmwareSeen']['lite14Cost'], 2550)
        self.assertTrue(floor_firmware.remembered(saved).lite14)
        with tempfile.TemporaryDirectory() as temp:
            floor_firmware.record(temp, floor_firmware.from_identity(REPLY))
            self.assertEqual(floor_firmware.recorded(temp).lite14_cost, 2550)
            # a copy recorded before NAM Lite 14 has no such block
            Path(temp, floor_firmware.RECORD).write_text(json.dumps({'nam_cost': 3250, 'pedal': True, 'pedal_cost': 750,
                                                                    'lite16': True, 'lite16_cost': 2750}), encoding='utf-8')
            self.assertFalse(floor_firmware.recorded(temp).lite14)

    def test_the_versions(self):
        self.assertEqual(VERSIONS['light14'], ('Lighter', '.nam', 'NAM Lite 14'))
        self.assertEqual(VERSION_TAGS['light14'], ' L14')
        self.assertEqual(nam_optimize.LAYER_VERSIONS, {'light16': (16, LITE16), 'light14': (14, LITE14)})


@unittest.skipUnless(BASELINE.is_dir(), 'requires the prepared HX Edit 3.82 baseline (src/build/HX Edit, not in the repo)')
class Lite14CatalogTests(unittest.TestCase):
    def setUp(self):
        for name in ('nam_catalog.load_settings', 'nam_catalog.read_custom_names'):
            mocked = patch(name, return_value={})
            mocked.start()
            self.addCleanup(mocked.stop)

    def test_both_blocks_at_their_costs_and_in_every_category(self):
        from nam_catalog import NAM_CATEGORY_GROUPS, patch_nam_category
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        res = prepare_copy(temp.name, floor=floor_firmware.from_identity(REPLY)).parent / 'res'
        symbols = json.loads((res / 'Helix.sym').read_bytes())
        original = json.loads((BASELINE / 'Helix.sym').read_bytes())
        self.assertEqual([i for i, s in enumerate(symbols) if s != original[i]], [380, 516, 572, 768])   # not the LT's 382
        definitions = msgpack.unpackb((res / 'HelixModelDefs.bin').read_bytes())
        loads = {m['symbolicID\0'].rstrip('\0'): round(m['load\0'], 3) for m in definitions
                 if m['symbolicID\0'].startswith('HD2_AmpNAM')}
        self.assertEqual(loads, {'HD2_AmpNAMLite': 32.5, LITE16: 27.5, LITE14: 25.5, 'HD2_AmpNAMPedal': 7.5})
        patch_nam_category(res)
        catalog = msgpack.unpackb((res / 'HX_ModelCatalog.bin').read_bytes())
        for name, _ in NAM_CATEGORY_GROUPS:
            category = next(c for c in catalog['categories\0'] if c['name\0'] == name + '\0')
            for side in category['subcategories\0']:
                # (the NAM Pedal category lists every NAM block, the pedal's too)
                self.assertEqual([m['id\0'].rstrip('\0') for m in side['models\0']],
                                 ['HD2_AmpNAMLite', LITE16, LITE14] + (['HD2_AmpNAMPedal'] if name == 'NAM Pedal' else []), name)


class LighterPayloadTests(unittest.TestCase):
    def test_a_14_layer_capture_is_accepted_only_with_the_lite14_block(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, 'Klon L14.wav')
            path.write_bytes(payload_wav(14 / 32))
            for flags in ({}, {'lite16': True}, {'pedal': True, 'lite16': True}):
                with self.assertRaises(ValueError, msg=flags):
                    validate_floor_capture_files([path], **flags)
            validate_floor_capture_files([path], lite14=True)
            validate_floor_capture_files([path], pedal=True, lite16=True, lite14=True)
            path.write_bytes(payload_wav(16 / 32))
            with self.assertRaises(ValueError):
                validate_floor_capture_files([path], lite14=True)        # a 16-layer one needs the Lite 16 block
            path.write_bytes(payload_wav(0.0))
            mark_layers(path, LIGHTER_LAYERS)
            self.assertEqual(word7(path), 14 / 32)


class LighterVersionLibraryTests(unittest.TestCase):
    def test_handed_over_as_l14_and_known_by_its_payload(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            capture = folder / 'Plexi Crunch.nam'
            capture.write_text('{"version": "0.5.4"}', encoding='utf-8')
            library = Library(folder / 'library')
            identity = library.add(capture, name='Plexi Crunch', gear='amp')
            made = folder / 'made.nam'
            made.write_text('{"version": "0.5.4", "light": 14}', encoding='utf-8')
            library.add_version(identity, 'light14', made, error=0.024)
            handed = library.export_version(identity, 'light14', folder / 'library-1')
            self.assertEqual(handed.name, 'Plexi Crunch L14.nam')
            converted = folder / 'Plexi Crunch L14.wav'
            converted.write_bytes(payload_wav(14 / 32))
            content = library.register_version_payload(identity, 'light14', converted)
            metadata = Library(library.folder).payload_metadata()
            self.assertEqual((metadata[content]['version'], metadata[content]['name']), ('light14', 'Plexi Crunch (Lighter)'))


class UseLighterVersionTests(unittest.TestCase):
    identity = 'd' * 64

    def preview(self, actions, lite14_block, version_file=None, default='original'):
        b, library = Browser(actions + ['cancel']), Mock()
        library.entries.return_value = {self.identity: {'name': 'Plexi', 'irSlots': [], 'slotState': 'verified',
                                                        'versions': {'light14': {}}}}
        library.version_path.return_value = Path(version_file or 'missing.light14.nam')
        library.payload_metadata.return_value = {}
        library.default_version.return_value = default
        p = make_preview(b, library=library, lite16_block=True, lite16_load=27.5, lite14_block=lite14_block, lite14_load=25.5)
        p.navigation_state.update(bound=True, preview=False)
        p.payload_callback = Mock()
        return b, library, p

    def put_lighter(self, actions, **options):
        with tempfile.TemporaryDirectory() as folder:
            made = Path(folder, 'x.light14.nam')
            made.write_text('{}', encoding='utf-8')
            converted = Path(folder, 'Plexi L14.wav')
            converted.write_bytes(payload_wav(0.0))
            b, library, p = self.preview(actions, True, made, **options)
            library.export_version.return_value = Path(folder, 'Plexi L14.nam')
            p.workspace = folder
            p.command = Mock(return_value={'loadedSlot': 22})
            with patch('tone_preview.Thread'), patch('tone_preview.convert_batch', return_value=[str(converted)]):
                p.browse(b, 5, 't3k_pub_test')
            marked = word7(converted)
        return b, library, p, converted, marked

    def test_lighter_goes_on_as_a_nam_lite14_block_marked_14_layers(self):
        b, library, p, converted, marked = self.put_lighter([f'useVersion:{self.identity}:light14'])
        self.assertEqual(library.export_version.call_args.args[:2], (self.identity, 'light14'))
        self.assertEqual(marked, 14 / 32)
        p.command.assert_called_once_with(5, 'load', identity=self.identity, targetVersion=1, versionPick=True,
                                          model=LITE14, version='light14', file=str(converted))
        library.register_version_payload.assert_called_once_with(self.identity, 'light14', str(converted))
        self.assertTrue(any('Lighter version plays in User IR 22 on a NAM Lite 14 block' in x.get('text', '') for x in b.sent))

    def test_load_on_floor_uses_a_lighter_default(self):
        b, library, p, converted, _ = self.put_lighter([f'load:{self.identity}'], default='light14')
        p.command.assert_called_once_with(5, 'load', identity=self.identity, targetVersion=1,
                                          model=LITE14, version='light14', file=str(converted))

    def test_refused_without_the_block(self):
        b, library, p = self.preview([f'useVersion:{self.identity}:light14'], False)
        p.command = Mock()
        with patch('tone_preview.Thread'):
            p.browse(b, 5, 't3k_pub_test')
        p.command.assert_not_called()
        self.assertTrue(any('needs Floor firmware with the NAM Lite 14 block' in x.get('text', '') for x in b.sent))

    def test_training_runs_14_layers(self):
        b, library, p = self.preview([f'optimize:{self.identity}:light14'], True)
        p.optimize = True
        library.entries.return_value[self.identity]['canTrain'] = True
        library.export.return_value = 'source.nam'
        with tempfile.TemporaryDirectory() as folder:
            p.workspace = folder
            with patch('tone_preview.Thread'), patch('nam_light.LightJob') as job, patch('nam_tools.view', return_value={'ready': True, 'scripts': True, 'python': 'ready', 'removable': False}):
                p.browse(b, 5, 't3k_pub_test')
        self.assertEqual(job.call_args.args[3], 14)
        self.assertTrue(any('Making a Lighter version' in x.get('text', '') for x in b.sent))


if __name__ == '__main__':
    unittest.main()
