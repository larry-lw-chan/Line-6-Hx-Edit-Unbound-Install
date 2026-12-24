"""Put on block for a capture's Pedal version (Nick, 2026-12-01, after v0.7.8): the selected NAM block switches to the
NAM Pedal model by itself, as it does for Light and Lighter, and back again. NAM Pedal is listed only in HX Edit's own
NAM Pedal category, so when the model column on show lacks its row, switchModel opens that category (it lists every
NAM block) as a click would, holding HX Edit's own model writes meanwhile, and then picks the row. The catalog is
unchanged: a Pedal block keeps its own category and picture, and an amp's list offers no pedal block.
No HX Edit, device or browser."""
import json
import shutil
import tempfile
import unittest
from unittest.mock import patch

import msgpack

from test_floor_lite16 import BASELINE, LITE16
from test_version_knobs import DEFAULTS, PLAYER, constant, function, js

NODE = shutil.which('node')
LITE14 = 'HD2_AmpNAMLite14'

# The model column of each category, as nam_catalog.patch_nam_category lays it out (rows tagged by trailing spaces).
COLUMNS = {
    'NAM Amp': ['NAM A2 Lite ', 'NAM Lite 16 ', 'NAM Lite 14 ', '12: Klon Gain 6'],
    'NAM Other': ['NAM A2 Lite     ', 'NAM Lite 16     ', 'NAM Lite 14     '],
    'NAM Pedal': ['NAM A2 Lite    ', 'NAM Pedal    ', 'NAM Lite 16    ', 'NAM Lite 14    ', '13: Klon Gain 6'],
    'Distortion': ['Minotaur', 'Teemah!'],
}
SYMBOLS = {'NAM A2 Lite': 'HD2_AmpNAMLite', 'NAM Pedal': 'HD2_AmpNAMPedal', 'NAM Lite 16': LITE16,
           'NAM Lite 14': LITE14}


@unittest.skipUnless(NODE, 'Node.js is not installed')
class PedalSwitchTests(unittest.TestCase):
    def scenario(self, current, target, shown, columns=COLUMNS, nam_category=True, owner=True, known=True):
        names = ('holdsCategoryList', 'rowIndex', 'pick', 'pickModel', 'showEveryNamBlock', 'blockKnobs',
                 'versionKnobs', 'keepKnobs', 'switchModel')
        return js(constant('VERSION_KNOBS') + constant('EVERY_NAM_BLOCK') +
                  ''.join(function(name) for name in names) + '''
          const NAM_BLOCKS={HD2_AmpNAMLite:'NAM A2 Lite',HD2_AmpNAMPedal:'NAM Pedal',HD2_AmpNAMLite16:'NAM Lite 16',HD2_AmpNAMLite14:'NAM Lite 14'};
          const columns=''' + json.dumps(columns) + ''', symbols=''' + json.dumps(SYMBOLS) + ''';
          const profile={namCategory:''' + json.dumps(nam_category) + '''};
          let model=''' + json.dumps(current) + ''', next=null, choosingSide=false;
          const knobs=''' + json.dumps(PLAYER) + ''', calls=[], sent=[], selectionEvent=1;
          const NULL={isNull:()=>true,equals:o=>o===NULL};
          const thing=tag=>({tag,isNull:()=>false,equals(o){return o===this;}});
          const categoryList=Object.assign(thing('categories'),{rows:Object.keys(columns),selected:0,marked:0});
          categoryList.selected=categoryList.rows.indexOf(''' + json.dumps(shown) + ''');
          const column=Object.assign(thing('column'),{rows:columns[''' + json.dumps(shown) + '''],selected:null});
          const editor=thing('editor'), other=thing('other');
          const keepModel={flag:{value:0,writeU8(v){this.value=v;}}};
          const holder=''' + ('categoryList' if owner else 'other') + ''';
          const active={controller:{add:o=>({readPointer:()=>o===0x58?column:o===0x50?holder:o===0x34?editor:other,
                                             readS32:()=>0})},block:'block3'};
          const rowCount=list=>list.rows.length;
          const getIrRow=(list,i)=>({isNull:()=>false,readUtf8String:()=>list.rows[i]});
          const clearSelection=list=>{list.selected=null;};
          const selectRow=(list,_one,index)=>{list.selected=index;};
          const markCurrentRow=(list,index)=>{list.marked=index;};
          const undoIndex=()=>0, boundModel=()=>''' + ('model' if known else 'null') + ''', controllerReady=()=>true, block=()=>'block3', position=()=>2;
          // HX Edit: a category row shows its column (a model write while the flag is down would be a "Change Model");
          // a model row changes the block's model, with that model's defaults
          const modelEvent=(controller,event,sender)=>{
            if(sender===categoryList){
              const name=categoryList.rows[categoryList.selected];
              calls.push(['category',name,keepModel.flag.value,choosingSide]);
              column.rows=columns[name]; column.selected=null; return;
            }
            const text=column.rows[column.selected];
            calls.push(['model',text]); model=symbols[text.trimEnd()]; Object.assign(knobs,''' + json.dumps(DEFAULTS) + ''');
          };
          const poll=(_r,cb)=>{next=cb;}, captureTarget=()=>calls.push('capture'), send=v=>sent.push(v);
          const targetBinding={peekValue:(e,d,b,k)=>{if(e!==editor||d!==0||b!=='block3')throw new Error('wrong block');return knobs[k];},
            setValues:(e,d,b,v)=>{calls.push(['knobs',v]);Object.assign(knobs,v);return Object.keys(v);}};
          let error=null, answer=null;
          try { switchModel({model:''' + json.dumps(target) + '''}, ()=>calls.push('slot')); answer = next ? next(false) : null; }
          catch (e) { error=e.message; }
          console.log(JSON.stringify({calls, knobs, model, answer, error, flag: keepModel.flag.value, choosingSide,
            shown: categoryList.rows[categoryList.selected], marked: categoryList.rows[categoryList.marked],
            traces: sent.map(({type, ...rest}) => rest)}));
        ''')

    WRITTEN = {'Drive': 1.0, 'Bass': 0.04, 'Treble': 0.625, 'Polarity': True}

    def test_pedal_from_an_amp_list_opens_the_nam_pedal_category_first(self):
        for current, shown in (('HD2_AmpNAMLite', 'NAM Amp'), (LITE16, 'NAM Other'), (LITE14, 'Distortion')):
            with self.subTest(current=current, shown=shown):
                result = self.scenario(current, 'HD2_AmpNAMPedal', shown)
                self.assertIsNone(result['error'])
                # the category is opened with HX Edit's model writes held (no Undo step) and no side remembered
                self.assertEqual(result['calls'], [['category', 'NAM Pedal', 1, True], ['model', 'NAM Pedal    '],
                                                   ['knobs', self.WRITTEN], 'capture', 'slot'])
                self.assertEqual((result['model'], result['knobs'], result['answer']), ('HD2_AmpNAMPedal', PLAYER, {}))
                self.assertEqual((result['flag'], result['choosingSide']), (0, False))
                self.assertEqual((result['shown'], result['marked']), ('NAM Pedal', 'NAM Pedal'))
                self.assertEqual(result['traces'], [
                    {'reason': 'version-model', 'stage': 'category-opened', 'category': 'NAM Pedal'},
                    {'reason': 'version-model', 'from': current, 'to': 'HD2_AmpNAMPedal'},
                    {'reason': 'version-knobs', 'kept': list(self.WRITTEN), 'missed': []}])

    def test_back_from_pedal_uses_the_list_on_show(self):
        for target in ('HD2_AmpNAMLite', LITE16, LITE14):
            with self.subTest(target=target):
                result = self.scenario('HD2_AmpNAMPedal', target, 'NAM Pedal')
                self.assertIsNone(result['error'])
                self.assertEqual([c if isinstance(c, str) else c[0] for c in result['calls']],
                                 ['model', 'knobs', 'capture', 'slot'])
                self.assertEqual((result['model'], result['knobs']), (target, PLAYER))

    def test_a_row_on_show_opens_nothing(self):
        result = self.scenario('HD2_AmpNAMLite', LITE16, 'NAM Amp')
        self.assertEqual(result['calls'][0], ['model', 'NAM Lite 16 '])
        self.assertEqual(result['shown'], 'NAM Amp')

    def test_back_from_pedal_while_a_stock_category_is_browsed(self):
        result = self.scenario('HD2_AmpNAMPedal', 'HD2_AmpNAMLite', 'Distortion')
        self.assertEqual(result['calls'][:2], [['category', 'NAM Pedal', 1, True], ['model', 'NAM A2 Lite    ']])
        self.assertEqual((result['model'], result['knobs']), ('HD2_AmpNAMLite', PLAYER))

    def test_a_catalog_without_the_pedal_block_changes_nothing(self):
        columns = {**COLUMNS, 'NAM Pedal': ['NAM A2 Lite    ', 'NAM Lite 16    ']}
        result = self.scenario('HD2_AmpNAMLite', 'HD2_AmpNAMPedal', 'NAM Amp', columns=columns)
        self.assertIn('has no NAM Pedal block', result['error'])
        self.assertIn('Nothing was changed', result['error'])
        self.assertEqual(result['calls'], [['category', 'NAM Pedal', 1, True]])     # shown only, never chosen
        self.assertEqual((result['model'], result['knobs'], result['flag']), ('HD2_AmpNAMLite', PLAYER, 0))

    def test_without_the_nam_categories_or_this_selectors_list_it_asks_as_before(self):
        for options in ({'nam_category': False}, {'owner': False}):
            with self.subTest(**options):
                result = self.scenario('HD2_AmpNAMLite', 'HD2_AmpNAMPedal', 'NAM Amp', **options)
                self.assertEqual(result['error'], "Open the selected block's model list in HX Edit, then choose this "
                                                  'version again (NAM Pedal).')
                self.assertEqual((result['calls'], result['shown'], result['model']), ([], 'NAM Amp', 'HD2_AmpNAMLite'))

    def test_an_unreadable_block_opens_nothing(self):
        result = self.scenario('HD2_AmpNAMLite', 'HD2_AmpNAMPedal', 'NAM Amp', known=False)
        self.assertIn('Could not read the model', result['error'])
        self.assertEqual(result['calls'], [])

    def test_the_knobs_are_read_before_any_list_is_touched(self):
        body = function('switchModel')
        self.assertLess(body.index('const knobs = blockKnobs();'), body.index('active.controller.add(0x58)'))
        self.assertLess(body.index('const knobs = blockKnobs();'), body.index('showEveryNamBlock(active.controller)'))


@unittest.skipUnless(BASELINE.is_dir(), 'requires the prepared HX Edit 3.82 baseline (src/build/HX Edit, not in the repo)')
class PedalCatalogTests(unittest.TestCase):
    """The catalog stays as it was (option b, a NAM Pedal row in every NAM category, was not taken): HX Edit keeps the
    last catalog record of a model id, so a Pedal block listed in all of them would draw as NAM Other."""

    def setUp(self):
        for name in ('nam_catalog.load_settings', 'nam_catalog.read_custom_names'):
            mocked = patch(name, return_value={})
            mocked.start()
            self.addCleanup(mocked.stop)

    def test_nam_pedal_lists_every_nam_block_and_only_it_lists_the_pedal_block(self):
        from floor_firmware import FloorFirmware
        from nam_catalog import NAM_CATEGORY_GROUPS, patch_nam_category, prepare_copy
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        res = prepare_copy(temp.name, floor=FloorFirmware(nam_cost=3250, pedal=True, lite16=True, lite16_cost=2750,
                                                           lite14=True, lite14_cost=2500)).parent / 'res'
        patch_nam_category(res)
        catalog = msgpack.unpackb((res / 'HX_ModelCatalog.bin').read_bytes())
        holding = []
        for category in catalog['categories\0']:
            for side in category.get('subcategories\0') or []:
                if any(m['id\0'] == 'HD2_AmpNAMPedal\0' for m in side['models\0']):
                    holding.append(category['name\0'].rstrip('\0'))
        self.assertEqual(set(holding), {'NAM Pedal'})
        for name, _ in NAM_CATEGORY_GROUPS:
            category = next(c for c in catalog['categories\0'] if c['name\0'] == name + '\0')
            for side in category['subcategories\0']:
                rows = {m['id\0'].rstrip('\0') for m in side['models\0']}
                wanted = {'HD2_AmpNAMLite', LITE16, LITE14} | ({'HD2_AmpNAMPedal'} if name == 'NAM Pedal' else set())
                self.assertEqual(rows, wanted, name)


if __name__ == '__main__':
    unittest.main()
