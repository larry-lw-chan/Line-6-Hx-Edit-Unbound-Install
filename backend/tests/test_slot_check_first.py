"""Slot check first (Nick, 2026-12-01, found in the Pedal live test): Use on the selected block, Put on the Floor and Put
on block decide the capture's slot before the block's model changes. A slot only remembered from an earlier launch is
read back first (Use waited for nothing and refused after the block had already switched from NAM Lite 16 to NAM A2
Lite); no free slot and a failed upload refuse with the block untouched, the upload going in before the switch; and a
step that fails after the switch puts the block back with HX Edit's own Undo. No HX Edit, device or browser."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT.parent / 'frontend' / 'ui'          # the pages, their scripts and pictures
TONE = (UI / 'tone_view.js').read_text(encoding='utf-8')
NODE = shutil.which('node')
ID = 'a' * 64


def function(name):
    return re.search(r'^  function ' + name + r'\(.*?^  }$', TONE, re.S | re.M).group(0)


def constant(name):
    return re.search(r'^  const ' + name + r' = .*?;$', TONE, re.M).group(0)


def js(source):
    return json.loads(subprocess.run([NODE, '-e', source], capture_output=True, text=True, check=True, timeout=10).stdout)


@unittest.skipUnless(NODE, 'Node.js is not installed')
class OrderTests(unittest.TestCase):
    """installPermanent with the model switch, the read-back wait and the upload as steps that are recorded."""

    def run_install(self, request, verified=(None,), shown=(), free=(31,), upload_error=None, expire_after=3):
        return js(function('placePermanent') + function('installPermanent') + '''
          const VERSION_BLOCKS={pedal:'HD2_AmpNAMPedal',light16:'HD2_AmpNAMLite16',light14:'HD2_AmpNAMLite14'};
          const AUDITION_SLOT=128, calls=[], request=''' + json.dumps(request) + ''';
          const verified=''' + json.dumps(list(verified)) + ''';
          let reads=0, polls=0;
          const active={};
          const namView={
            verifiedCaptureSlot:(id,_u,version,ask)=>{const v=verified[Math.min(reads,verified.length-1)];reads++;calls.push(['read',ask===true]);return v;},
            shownCaptureSlots:()=>''' + json.dumps(list(shown)) + ''',
            setWorkflowBusy:v=>calls.push(['busy',v]), inventoryBusy:()=>false,
            freeSlots:()=>''' + json.dumps(list(free)) + ''',
            importPreview:(file,slot)=>{calls.push(['upload',slot]);return {slot};},
            noteVersionFill:(slot,id,version)=>calls.push(['fill',slot,version||null])};
          const atTarget=()=>true;
          // poll: run the step until it answers, the last try as expired (as the message hook does)
          const poll=(_r,step)=>{for(let i=0;;i++){polls++;const r=step(i>=''' + str(expire_after) + ''');if(r!==null)return;}};
          const awaitImport=(_r,transfer,next)=>{''' + (f"throw new Error({json.dumps(upload_error)});" if upload_error else 'next();') + '''};
          const switchModel=(r,then)=>{calls.push(['switch',r.model]);then();};
          const applyPermanent=(_r,slot,transfer)=>calls.push(['apply',slot,!!transfer]);
          let error=null;
          try { installPermanent(request); } catch (e) { error=e.message; }
          console.log(JSON.stringify({calls, error, uploaded: request.uploaded || null}));
        ''')

    def steps(self, result):
        return [c[0] for c in result['calls'] if c[0] in ('switch', 'apply', 'upload', 'fill')]

    def test_use_reads_a_remembered_slot_back_before_the_block_changes(self):
        # the live case: Friedman Brit 50 on slot 22, only remembered, the block on NAM Lite 16
        result = self.run_install({'identity': ID, 'action': 'use', 'model': 'HD2_AmpNAMLite'}, verified=(None, None, 22),
                                  shown=(22,))
        self.assertIsNone(result['error'])
        self.assertEqual(self.steps(result), ['switch', 'apply'])
        self.assertEqual(result['calls'][-2:], [['switch', 'HD2_AmpNAMLite'], ['apply', 22, False]])
        self.assertIn(['busy', False], result['calls'])                       # the slot check may read meanwhile
        self.assertEqual([c for c in result['calls'] if c[0] == 'read'][1], ['read', True])   # asked for once

    def test_use_that_cannot_read_the_slot_back_changes_nothing(self):
        result = self.run_install({'identity': ID, 'action': 'use', 'model': 'HD2_AmpNAMLite'}, verified=(None,),
                                  shown=(22,))
        self.assertIn('could not be read back', result['error'])
        self.assertIn('Nothing was changed', result['error'])
        self.assertEqual(self.steps(result), [])

    def test_use_without_a_slot_on_the_floor_changes_nothing(self):
        for model in ('HD2_AmpNAMLite', None):
            with self.subTest(model=model):
                request = {'identity': ID, 'action': 'use', **({'model': model} if model else {})}
                result = self.run_install(request, verified=(None,), shown=())
                self.assertIn('Nothing was changed', result['error'])
                self.assertEqual(self.steps(result), [])

    def test_use_without_the_extra_blocks_also_waits_for_the_read(self):
        result = self.run_install({'identity': ID, 'action': 'use'}, verified=(None, 22), shown=(22,))
        self.assertIsNone(result['error'])
        self.assertEqual(self.steps(result), ['apply'])

    def test_no_free_slot_refuses_before_the_switch(self):
        result = self.run_install({'identity': ID, 'action': 'load', 'model': 'HD2_AmpNAMPedal', 'version': 'pedal',
                                   'file': 'x.wav'}, free=(128,))
        self.assertIn('No empty permanent User IR slot', result['error'])
        self.assertEqual(self.steps(result), [])

    def test_the_upload_goes_in_before_the_switch_and_is_remembered_at_once(self):
        result = self.run_install({'identity': ID, 'action': 'load', 'model': 'HD2_AmpNAMPedal', 'version': 'pedal',
                                   'file': 'x.wav', 'versionPick': True})
        self.assertIsNone(result['error'])
        self.assertEqual(result['calls'][-4:], [['upload', 31], ['fill', 31, 'pedal'], ['switch', 'HD2_AmpNAMPedal'],
                                                ['apply', 31, True]])
        self.assertEqual(result['uploaded'], 31)

    def test_a_failed_upload_leaves_the_block_alone(self):
        result = self.run_install({'identity': ID, 'action': 'load', 'model': 'HD2_AmpNAMPedal', 'version': 'pedal',
                                   'file': 'x.wav', 'versionPick': True}, upload_error='HX Edit did not confirm the import.')
        self.assertEqual(result['error'], 'HX Edit did not confirm the import.')
        self.assertEqual(self.steps(result), ['upload'])

    def test_a_put_on_the_floor_without_a_version_pick_is_not_a_round_fill(self):
        result = self.run_install({'identity': ID, 'action': 'load', 'model': 'HD2_AmpNAMLite', 'file': 'x.wav'})
        self.assertEqual(self.steps(result), ['upload', 'switch', 'apply'])

    def test_a_verified_slot_switches_then_applies(self):
        result = self.run_install({'identity': ID, 'action': 'load', 'model': 'HD2_AmpNAMLite16', 'version': 'light16',
                                   'file': 'x.wav'}, verified=(29,))
        self.assertEqual(result['calls'][-2:], [['switch', 'HD2_AmpNAMLite16'], ['apply', 29, False]])

    def test_without_the_extra_blocks_nothing_switches(self):
        result = self.run_install({'identity': ID, 'action': 'load', 'file': 'x.wav'})
        self.assertEqual(self.steps(result), ['upload', 'apply'])

    def test_a_version_for_another_block_is_refused_first(self):
        result = self.run_install({'identity': ID, 'action': 'load', 'model': 'HD2_AmpNAMLite', 'version': 'pedal',
                                   'file': 'x.wav'})
        self.assertEqual(result['error'], 'This version does not play in that block.')
        self.assertEqual(result['calls'], [])


@unittest.skipUnless(NODE, 'Node.js is not installed')
class RollBackTests(unittest.TestCase):
    """rollBack: the block back to where Undo stood before the switch."""

    def roll(self, now, before=10, refuse=False, uploaded=None):
        return js('''
          const NAM_BLOCKS={HD2_AmpNAMLite:'NAM A2 Lite',HD2_AmpNAMPedal:'NAM Pedal',HD2_AmpNAMLite16:'NAM Lite 16',HD2_AmpNAMLite14:'NAM Lite 14'};
        ''' + constant('ROLLBACK_STEPS') + function('rollBack') + '''
          let index=''' + str(now) + ''', undos=0, captured=0; const sent=[];
          const vtable={add:o=>({readPointer:()=>o===0xdc?'undo':null})};
          const active={editor:{readPointer:()=>vtable}, block:'block5', position:9, model:'NAM Pedal'};
          function NativeFunction(address){ if(address!=='undo') throw new Error('wrong slot');
            return editor=>{ if(editor!==active.editor) throw new Error('wrong editor'); undos++;''' +
                  ('return -1;' if refuse else 'index--; return 0;') + '''}; }
          const undoIndex=()=>index, send=v=>sent.push(v), captureTarget=()=>captured++;
          const request={rollback:{undo:''' + str(before) + ''', model:'HD2_AmpNAMLite16', block:'block3', position:2, active:'NAM Lite 16'}''' +
                  (f", uploaded:{uploaded}" if uploaded else '') + '''};
          const text=rollBack(request, 'Could not confirm Model 31. Check the selected NAM block.');
          console.log(JSON.stringify({text, index, undos, captured, rollback:request.rollback,
            target:[active.block, active.position, active.model], sent}));
        ''')

    def test_the_switch_and_its_knobs_are_undone(self):
        result = self.roll(now=12)
        self.assertEqual((result['index'], result['undos'], result['rollback']), (10, 2, None))
        self.assertEqual(result['text'], 'Could not confirm Model 31. Check the selected NAM block. '
                                         'The block was put back on NAM Lite 16 with its knobs.')
        self.assertEqual((result['target'], result['captured']), (['block3', 2, 'NAM Lite 16'], 1))
        self.assertEqual(result['sent'], [{'type': 'toneTrace', 'reason': 'version-model', 'stage': 'rolled-back',
                                           'to': 'HD2_AmpNAMLite16', 'left': 0}])

    def test_nothing_to_undo_says_so(self):
        result = self.roll(now=10)
        self.assertEqual(result['undos'], 0)
        self.assertTrue(result['text'].endswith('The block was not changed.'))

    def test_more_steps_than_the_switch_made_are_never_undone_for_the_player(self):
        result = self.roll(now=14)
        self.assertEqual((result['undos'], result['index']), (0, 14))
        self.assertIn('Undo the model change (Edit > Undo) to put the block back on NAM Lite 16.', result['text'])

    def test_a_refused_undo_says_how_many_are_left(self):
        result = self.roll(now=12, refuse=True)
        self.assertEqual(result['undos'], 1)
        self.assertTrue(result['text'].endswith('Press Undo 2 times to put the block back on NAM Lite 16.'), result['text'])
        self.assertEqual(result['target'], ['block5', 9, 'NAM Pedal'])        # not claimed back

    def test_an_uploaded_capture_is_named(self):
        result = self.roll(now=11, uploaded=31)
        self.assertTrue(result['text'].endswith('with its knobs. The capture stays in User IR 31.'), result['text'])


class WiringTests(unittest.TestCase):
    def test_the_switch_records_where_undo_stood_and_a_failure_rolls_back(self):
        switch = function('switchModel')
        self.assertLess(switch.index('request.rollback = {undo: undoIndex(), model: current'),
                        switch.index('modelEvent(active.controller, selectionEvent, list, NULL, NULL);'))
        self.assertLess(switch.index('modelEvent(active.controller, selectionEvent, list, NULL, NULL);'),
                        switch.index('    poll(request, expired => {'))
        hook = TONE[TONE.index('      } catch (error) {\n        const result = { error: String(error.message) };'):]
        hook = hook[:hook.index('publishTarget(result.error);')]
        self.assertIn('if (request.rollback) result.error = rollBack(request, result.error);', hook)
        # (a switch refused before it began, after an upload: the upload's slot is named)
        self.assertIn("else if (request.uploaded && !result.error.includes('User IR')) result.error += ` The capture stays in User IR ${request.uploaded}.`;", hook)

    def test_install_never_switches_before_its_slot_is_known(self):
        body = function('installPermanent')
        self.assertNotIn('switchModel(', body)
        self.assertNotIn('applyPermanent(', body)       # placePermanent: the switch, then the slot
        # the round fill moved to the confirmed upload; applyPermanent no longer notes it
        self.assertNotIn('noteVersionFill', function('applyPermanent'))
        self.assertLess(body.index('const transfer = namView.importPreview(request.file, slot, false);'),
                        body.index('placePermanent(request, slot, transfer);'))


if __name__ == '__main__':
    unittest.main()
