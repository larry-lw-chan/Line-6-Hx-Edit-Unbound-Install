"""Real-gear pictures for "Real gear names": an optional folder of <render>.png kept on this PC (never in the
repository), used only while the choice is on, per render with the normal picture where it has none, ignored when the
folder is not there; HX Edit's own sized pictures are made in the prepared copy only. No HX Edit, no device."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import msgpack
from PIL import Image

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import focus_view  # noqa: E402
import nam_catalog  # noqa: E402
from test_focus_view import nul, resources  # noqa: E402

IN_PACK, NOT_IN_PACK = 'AMP_HX_BASS_Agua51.png', 'AMP_HX_BASS_AguaSledge.png'     # renders bass_agua51 / bass_aguasledge


def picture(path, size=(1024, 1024), box=(200, 400, 824, 700), colour=(200, 30, 30, 255)):
    image = Image.new('RGBA', size, (0, 0, 0, 0))
    image.paste(Image.new('RGBA', (box[2] - box[0], box[3] - box[1]), colour), box[:2])
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return path


class RealGearArtTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.pack = self.folder / 'pack'
        picture(self.pack / 'named' / 'bass_agua51.png')
        picture(self.pack / 'plain' / 'bass_agua51.png', colour=(30, 30, 200, 255))
        for item in (patch.object(nam_catalog, 'SETTINGS', self.folder / 'settings.json'),
                     patch.dict('os.environ', {nam_catalog.REAL_GEAR_ART_ENV: ''}),
                     patch.object(focus_view, 'LOCAL_ART', {})):
            item.start()
            self.addCleanup(item.stop)

    def chosen(self, value=None, on=True):
        return {nam_catalog.REAL_NAMES_KEY: on, nam_catalog.REAL_GEAR_ART_KEY: str(self.pack) if value is None else value}

    # ---- which folder ----------------------------------------------------------------------------------------------
    def test_off_by_default(self):
        self.assertIsNone(nam_catalog.real_gear_art())                               # (no settings file at all)
        self.assertIsNone(nam_catalog.real_gear_art({}))
        self.assertIsNone(nam_catalog.real_gear_art({nam_catalog.REAL_NAMES_KEY: True}))   # names on, no folder named
        self.assertIsNone(nam_catalog.real_gear_art(self.chosen(on=False)))          # a folder named, names off
        self.assertIsNone(nam_catalog.real_gear_art(self.chosen(on='yes')))

    def test_the_named_set_unless_plain_is_chosen(self):
        self.assertEqual(nam_catalog.real_gear_art(self.chosen()), self.pack / 'named')
        self.assertEqual(nam_catalog.real_gear_art(self.chosen({'folder': str(self.pack), 'variant': 'plain'})),
                         self.pack / 'plain')
        self.assertEqual(nam_catalog.real_gear_art(self.chosen({'folder': str(self.pack), 'variant': 'odd'})),
                         self.pack / 'named')
        self.assertEqual(nam_catalog.real_gear_art(self.chosen(str(self.pack / 'plain'))), self.pack / 'plain')
        nam_catalog.save_setting(nam_catalog.REAL_NAMES_KEY, True)                   # read from settings.json when not given
        nam_catalog.save_setting(nam_catalog.REAL_GEAR_ART_KEY, str(self.pack))
        self.assertEqual(nam_catalog.real_gear_art(), self.pack / 'named')

    def test_ignored_when_the_folder_is_not_there(self):
        for value in (str(self.folder / 'missing'), {'folder': str(self.folder / 'missing')}, '', 5, {'variant': 'plain'},
                      ['x']):
            self.assertIsNone(nam_catalog.real_gear_art(self.chosen(value)), value)

    def test_a_test_build_names_it_without_the_settings_file(self):
        on = {nam_catalog.REAL_NAMES_KEY: True}
        with patch.dict('os.environ', {nam_catalog.REAL_GEAR_ART_ENV: str(self.pack)}):
            self.assertEqual(nam_catalog.real_gear_art(on), self.pack / 'named')
            self.assertIsNone(nam_catalog.real_gear_art({}))                         # still only with Real gear names on
        with patch.dict('os.environ', {nam_catalog.REAL_GEAR_ART_ENV: json.dumps({'folder': str(self.pack), 'variant': 'plain'})}):
            self.assertEqual(nam_catalog.real_gear_art(on), self.pack / 'plain')
        with patch.dict('os.environ', {nam_catalog.REAL_GEAR_ART_ENV: '{not json'}):
            self.assertIsNone(nam_catalog.real_gear_art(on))

    def test_a_render_id_is_only_a_file_name(self):
        named = self.pack / 'named'
        self.assertEqual(nam_catalog.real_gear_picture(named, 'bass_agua51'), named / 'bass_agua51.png')
        for render in ('bass_aguasledge', '', None, '../named/bass_agua51', 'x\\y'):
            self.assertIsNone(nam_catalog.real_gear_picture(named, render), render)
        self.assertIsNone(nam_catalog.real_gear_picture(None, 'bass_agua51'))

    # ---- Focus View and the Workbench ------------------------------------------------------------------------------
    def models(self, settings, name='copy'):
        res = resources(self.folder / name)
        for image in (IN_PACK, NOT_IN_PACK):
            (res / 'icons_models' / image).write_bytes(b'png')
        tree = msgpack.unpackb((res / 'HX_ModelCatalog.bin').read_bytes())
        tree['categories\0'][0]['subcategories\0'][1]['models\0'] += nul([
            {'id': 'HD2_AmpAgua51', 'name': 'Agua 51', 'image': IN_PACK, 'params': []},
            {'id': 'HD2_AmpAguaSledge', 'name': 'Agua Sledge', 'image': NOT_IN_PACK, 'params': []}])
        (res / 'HX_ModelCatalog.bin').write_bytes(msgpack.packb(tree, use_single_float=True))
        definitions = msgpack.unpackb((res / 'HelixModelDefs.bin').read_bytes())
        definitions += nul([{'symbolicID': 'HD2_AmpAgua51', 'name': 'Agua 51', 'params': []},
                            {'symbolicID': 'HD2_AmpAguaSledge', 'name': 'Agua Sledge', 'params': []}])
        (res / 'HelixModelDefs.bin').write_bytes(msgpack.packb(definitions, use_single_float=True))
        return res, focus_view.catalog(res, settings)['models']

    def test_focus_view_shows_the_real_gear_first_and_falls_back_per_render(self):
        res, models = self.models(self.chosen())
        self.assertEqual(models['HD2_AmpAgua51']['pictures'],
                         ['https://realgear.focus.example/bass_agua51.png', f'https://models.focus.example/{IN_PACK}'])
        self.assertEqual(models['HD2_AmpAguaSledge']['pictures'], [f'https://models.focus.example/{NOT_IN_PACK}'])
        self.assertEqual(models['HD2_DelayTest']['pictures'], ['https://models.focus.example/FX_Delay.png'])
        self.assertEqual(focus_view.art_folders(res, self.chosen())['realgear'], self.pack / 'named')
        self.assertIn('realgear.focus.example=' + str(self.pack / 'named'),
                      focus_view.pane_command('FocusView.exe', 1, 'profile', focus_view.art_folders(res, self.chosen())))

    def test_focus_view_is_unchanged_when_off_or_missing(self):
        for number, settings in enumerate(({}, self.chosen(on=False), self.chosen(str(self.folder / 'missing')), None)):
            with self.subTest(settings=settings):
                res, models = self.models(settings, f'copy{number}')
                self.assertEqual(models['HD2_AmpAgua51']['pictures'], [f'https://models.focus.example/{IN_PACK}'])
                self.assertNotIn('realgear', focus_view.art_folders(res, settings))

    def test_focus_view_never_reads_this_pcs_settings_when_given_none(self):
        nam_catalog.save_setting(nam_catalog.REAL_NAMES_KEY, True)
        nam_catalog.save_setting(nam_catalog.REAL_GEAR_ART_KEY, str(self.pack))
        self.assertNotIn('realgear', focus_view.art_folders(resources(self.folder / 'copy'), None))

    # ---- HX Edit's own pictures ------------------------------------------------------------------------------------
    def prepared(self):
        res = self.folder / 'build' / 'res'
        (res / 'icons_models').mkdir(parents=True)
        for image in (IN_PACK, NOT_IN_PACK):
            picture(res / 'icons_models' / image, size=(256, 256), box=(10, 10, 246, 246), colour=(1, 2, 3, 255))
        return res

    @staticmethod
    def repository_files():
        return {path: path.stat().st_mtime_ns for path in (ROOT / 'helix_model_icons').rglob('*') if path.is_file()}

    def test_hx_edits_pictures_are_made_at_their_size_in_the_prepared_copy_only(self):
        res, before = self.prepared(), self.repository_files()
        pack_before = sorted(self.pack.rglob('*'))
        self.assertEqual(nam_catalog.patch_model_art(res, self.pack / 'named'), 2)
        made, rendered = res / 'icons_models_realgear' / IN_PACK, nam_catalog.MODEL_ART / IN_PACK
        self.assertEqual(sorted(path.name for path in made.parent.iterdir()), [IN_PACK])
        self.assertEqual((res / 'icons_models' / IN_PACK).read_bytes(), made.read_bytes())
        self.assertEqual((res / 'icons_models_3d' / IN_PACK).read_bytes(), made.read_bytes())
        with Image.open(made) as ours, Image.open(rendered) as theirs:
            self.assertEqual(ours.size, theirs.size)                                 # 256 px, HX Edit's size
            box, theirs_box = ours.getchannel('A').getbbox(), theirs.getchannel('A').getbbox()
            self.assertEqual(ours.getpixel(((box[0] + box[2]) // 2, (box[1] + box[3]) // 2))[:3], (200, 30, 30))
        # within the box the 3D picture fills (the stock margins), touching it on one side at least
        self.assertTrue(theirs_box[0] <= box[0] and theirs_box[1] <= box[1] and box[2] <= theirs_box[2] and box[3] <= theirs_box[3])
        self.assertTrue(box[0] - theirs_box[0] <= 1 or box[1] - theirs_box[1] <= 1)
        # the render the pack lacks keeps the 3D picture; HX Edit's own is kept as stock
        self.assertEqual((res / 'icons_models' / NOT_IN_PACK).read_bytes(), (nam_catalog.MODEL_ART / NOT_IN_PACK).read_bytes())
        with Image.open(res / 'icons_models_stock' / IN_PACK) as stock:
            self.assertEqual(stock.getpixel((128, 128)), (1, 2, 3, 255))
        self.assertEqual(self.repository_files(), before)                            # nothing written into the repository
        self.assertEqual(sorted(self.pack.rglob('*')), pack_before)                  # nor into the pack

    def test_hx_edits_pictures_are_the_3d_ones_without_a_folder(self):
        res = self.prepared()
        self.assertEqual(nam_catalog.patch_model_art(res, self.pack / 'named'), 2)
        self.assertEqual(nam_catalog.patch_model_art(res), 2)                       # turned off: a reused copy goes back
        self.assertFalse((res / 'icons_models_realgear').exists())
        self.assertEqual((res / 'icons_models' / IN_PACK).read_bytes(), (nam_catalog.MODEL_ART / IN_PACK).read_bytes())
        with Image.open(res / 'icons_models_stock' / IN_PACK) as stock:             # the stock copy was not lost
            self.assertEqual(stock.getpixel((128, 128)), (1, 2, 3, 255))

    def test_without_pillow_the_3d_pictures_stay(self):
        res = self.prepared()
        with patch.dict('sys.modules', {'PIL': None}):
            self.assertEqual(nam_catalog.patch_model_art(res, self.pack / 'named'), 2)
        self.assertEqual((res / 'icons_models' / IN_PACK).read_bytes(), (nam_catalog.MODEL_ART / IN_PACK).read_bytes())

    def test_the_launch_passes_the_choice_and_builds_never_carry_the_pack(self):
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn("patch_model_art(exe.parent / 'res', real_gear_art(load_settings()))", launcher)
        for build in ('build-windows.py', 'build-macos.py'):
            self.assertNotIn('real-gear-art', (ROOT / build).read_text(encoding='utf-8'), build)


if __name__ == '__main__':
    unittest.main()
