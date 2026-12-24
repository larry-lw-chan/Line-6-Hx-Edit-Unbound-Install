"""Version knobs (Nick, 2026-11-30, before v0.7.8): a version put on a block that plays in another NAM block (Original
<-> Pedal <-> Light / Lighter) changes the block's model, and HX Edit gives the new model its defaults. The knobs both
models have go back to the player's values, as one Undo step of their own; the rest keep the new model's defaults.
Also the Captures tab's slot meter, which added up the same slot twice while the slot check ran after a preset change
(56 of 128 while Floor slots said 33). No HX Edit, device or browser."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
UI = ROOT.parent / 'frontend' / 'ui'
NODE = shutil.which('node')
TONE = (UI / 'tone_view.js').read_text(encoding='utf-8')


def function(name):
    return re.search(r'^  function ' + name + r'\(.*?^  }$', TONE, re.S | re.M).group(0)


def constant(name):
    return re.search(r'^  const ' + name + r' = .*?;$', TONE, re.M).group(0)


def js(source):
    return json.loads(subprocess.run([NODE, '-e', source], capture_output=True, text=True, check=True, timeout=10).stdout)


DEFAULTS = {'Drive': 0.5, 'Bass': 0.5, 'Mid': 0.5, 'Treble': 0.5, 'Presence': 0.5, 'ChVol': 0.5, 'Polarity': False,
            '@enabled': True, '@bypassvolume': 1}
PLAYER = {**DEFAULTS, 'Drive': 1.0, 'Bass': 0.04, 'Treble': 0.625, 'Polarity': True}


@unittest.skipUnless(NODE, 'Node.js is not installed')
class KnobTests(unittest.TestCase):
    def test_shared_knobs_keep_the_players_values_and_the_rest_their_defaults(self):
        result = js(constant('VERSION_KNOBS') + function('versionKnobs') + '''
          const player=''' + json.dumps(PLAYER) + ''', defaults=''' + json.dumps(DEFAULTS) + ''';
          const fewer={...defaults}; delete fewer.Presence; delete fewer.ChVol;      // a block without those knobs
          console.log(JSON.stringify([
            versionKnobs(player, defaults),
            versionKnobs({...player, Presence: 0.9}, fewer),
            versionKnobs({...player, Polarity: 1}, defaults),                         // not of the same kind: default
            versionKnobs(player, player),                                             // nothing changed: nothing written
            versionKnobs({}, defaults), versionKnobs(player, {}), versionKnobs(null, null)]));
        ''')
        self.assertEqual(result[0], {'Drive': 1.0, 'Bass': 0.04, 'Treble': 0.625, 'Polarity': True})
        self.assertEqual(result[1], {'Drive': 1.0, 'Bass': 0.04, 'Treble': 0.625, 'Polarity': True})   # no Presence
        self.assertEqual(result[2], {'Drive': 1.0, 'Bass': 0.04, 'Treble': 0.625})
        self.assertEqual(result[3:], [{}, {}, {}, {}])

    def scenario(self, current, target, fail=False, binding=True):
        return js(constant('VERSION_KNOBS') + ''.join(function(name) for name in ('blockKnobs', 'versionKnobs', 'keepKnobs', 'switchModel')) + '''
          const NAM_BLOCKS={HD2_AmpNAMLite:'NAM A2 Lite',HD2_AmpNAMPedal:'NAM Pedal',HD2_AmpNAMLite16:'NAM Lite 16',HD2_AmpNAMLite14:'NAM Lite 14'};
          let model=''' + json.dumps(current) + ''', next=null; const knobs=''' + json.dumps(PLAYER) + ''';
          const calls=[], sent=[], list={isNull:()=>false}, selectionEvent=1, NULL=0;
          const active={controller:{add:o=>({readPointer:()=>o===0x58?list:'editor',readS32:()=>0})},block:'block3'};
          const boundModel=()=>model, undoIndex=()=>0, pickModel=()=>true, controllerReady=()=>true, block=()=>'block3', position=()=>2;
          const modelEvent=()=>{ calls.push('model'); model=''' + json.dumps(target) + '''; Object.assign(knobs,''' + json.dumps(DEFAULTS) + '''); };
          const poll=(_r,cb)=>{next=cb;}, captureTarget=()=>calls.push('capture'), send=v=>sent.push(v);
          const targetBinding=''' + ('''{peekValue:(e,d,b,k)=>{if(e!=='editor'||d!==0||b!=='block3')throw new Error('wrong block');return knobs[k];},
            setValues:(e,d,b,v)=>{calls.push(['knobs',v]);''' + ("throw new Error('refused');" if fail else 'Object.assign(knobs,v);return Object.keys(v);') + '''}}'''
                                     if binding else 'null') + ''';
          switchModel({model:''' + json.dumps(target) + '''}, ()=>calls.push('slot'));
          const answer = next ? next(false) : null;
          console.log(JSON.stringify({calls, knobs, answer, traces: sent.filter(s=>s.reason==='version-knobs')}));
        ''')

    def test_a_model_switch_puts_the_knobs_back_before_the_slot(self):
        for current, target in (('HD2_AmpNAMLite', 'HD2_AmpNAMLite16'), ('HD2_AmpNAMLite16', 'HD2_AmpNAMLite'),
                                ('HD2_AmpNAMLite', 'HD2_AmpNAMPedal'), ('HD2_AmpNAMPedal', 'HD2_AmpNAMLite14')):
            with self.subTest(current=current, target=target):
                result = self.scenario(current, target)
                written = {'Drive': 1.0, 'Bass': 0.04, 'Treble': 0.625, 'Polarity': True}
                self.assertEqual(result['calls'], ['model', ['knobs', written], 'capture', 'slot'])
                self.assertEqual(result['knobs'], PLAYER)
                self.assertEqual(result['answer'], {})
                self.assertEqual(result['traces'], [{'type': 'toneTrace', 'reason': 'version-knobs', 'kept': list(written), 'missed': []}])

    def test_the_same_model_changes_nothing(self):
        result = self.scenario('HD2_AmpNAMLite16', 'HD2_AmpNAMLite16')
        self.assertEqual(result['calls'], ['slot'])
        self.assertEqual(result['knobs'], PLAYER)

    def test_a_refused_write_is_traced_and_the_version_still_goes_on(self):
        result = self.scenario('HD2_AmpNAMLite', 'HD2_AmpNAMLite16', fail=True)
        self.assertEqual([c if isinstance(c, str) else c[0] for c in result['calls']], ['model', 'knobs', 'capture', 'slot'])
        self.assertEqual(result['traces'][0]['kept'], [])
        self.assertIn('refused', result['traces'][0]['error'])

    def test_without_the_native_binding_the_switch_works_as_before(self):
        result = self.scenario('HD2_AmpNAMLite', 'HD2_AmpNAMPedal', binding=False)
        self.assertEqual(result['calls'], ['model', 'capture', 'slot'])
        self.assertEqual(result['traces'], [])

    def test_the_native_write_is_one_undo_step(self):
        # target_binding setValues under a mock HX Edit: open, the writes with flags 0, close, then refresh writes
        subprocess.run([NODE, str(ROOT / 'tests' / 'target_binding_values_probe.cjs')], check=True, timeout=10,
                       capture_output=True, text=True)

    def test_the_knobs_are_read_before_the_model_list_pick(self):
        body = function('switchModel')
        self.assertLess(body.index('const knobs = blockKnobs();'), body.index('modelEvent(active.controller, selectionEvent, list, NULL, NULL);'))
        self.assertLess(body.index('keepKnobs(knobs);'), body.rindex('then();'))
        self.assertNotIn("'Index'", constant('VERSION_KNOBS'))


@unittest.skipUnless(NODE, 'Node.js is not installed')
class SlotCountTests(unittest.TestCase):
    def test_each_slot_counts_once(self):
        layout = (UI / 'workbench_layout.js').as_posix()
        # (during the slot check after a preset change: the captures seen before are still listed, and the same slots
        # again as other captures)
        captures = [{'slot': s, 'name': 'c%d' % s} for s in range(1, 24)]
        others = [{'slot': s, 'name': 'o%d' % s} for s in range(1, 31)]
        irs = [{'slot': s, 'name': 'ir'} for s in (40, 41, 42)] + [{'slot': 128, 'name': 'preview'}]
        found = js(f'const L = require({json.dumps(layout)});' + f'''
          console.log(JSON.stringify([L.workbenchSlotCount({json.dumps(captures)}, {json.dumps(irs)}, {json.dumps(others)}),
                                      L.workbenchSlotCount(null, undefined, [])]));''')
        self.assertEqual(found[0], {'captures': 30, 'irs': 3, 'used': 33})
        self.assertEqual(found[1], {'captures': 0, 'irs': 0, 'used': 0})

    def test_the_captures_meter_and_the_tray_count_that_way(self):
        page = (UI / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn('const slotCount = workbenchSlotCount(state.captures, state.irs, state.otherCaptures);', page)
        self.assertIn("const caps = slotCount.captures + (state.slot128 ? 1 : 0), irs = slotCount.irs,", page)
        self.assertIn('const floorUsed = () => workbenchSlotCount(state.captures, state.irs, state.otherCaptures).used;', page)
        self.assertNotIn('(state.captures || []).length + (state.otherCaptures || []).length', page)


if __name__ == '__main__':
    unittest.main()
