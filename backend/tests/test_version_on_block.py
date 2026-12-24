"""What Nick found trying Light / Lighter versions on the Floor (2026-11-29): the Workbench's versions panel said which
version was the default but not which one the block played; a block on a version's slot was "IR slot 29 / Not in the
NAM library"; Hear played on Windows' default output without saying which. No HX Edit, device or browser."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import nam_library
from nam_library import Library

SRC = Path(__file__).resolve().parents[1] / 'src'
UI = SRC.parent.parent / 'frontend' / 'ui'


def text(name):
    path = UI / name
    if not path.is_file():
        path = SRC / name
    return path.read_text(encoding='utf-8')


class VersionOnBlockTests(unittest.TestCase):
    def test_a_library_row_carries_its_version_slots(self):
        with tempfile.TemporaryDirectory() as temp:
            capture = Path(temp, 'Deluxe.nam')
            capture.write_text('{"version": "0.5.4"}', encoding='utf-8')
            library = Library(Path(temp, 'library'))
            identity = library.add(capture, name='Deluxe Reverb', gear='amp')
            entry = dict(library.entries()[identity], versionSlots={'light16': [29]})
            self.assertEqual(nam_library.library_row(identity, entry)['versionSlots'], {'light16': [29]})

    @unittest.skipUnless(shutil.which('node'), 'Node runs the page code')
    def test_the_panel_marks_the_version_the_block_plays(self):
        page = text('workbench.html')
        start = page.index('  const onBlock = (() => {')
        snippet = page[start:page.index('  })();', start) + len('  })();')]
        cases = [  # (block model, block slot, expected)
            ['HD2_AmpNAMLite16', 29, 'light16'], ['HD2_AmpNAMLite14', 30, 'light14'], ['HD2_AmpNAMLite', 127, 'original'],
            ['HD2_AmpNAMLite16', 30, None],          # a Lite 16 block on the Lighter's slot: not this capture's Light
            ['HD2_AmpNAMLite', 29, None], ['HD2_AmpNAMLite', None, None]]
        code = ('const row = {irSlots: [127], versionSlots: {light16: [29], light14: [30]}};\n'
                f'const cases = {json.dumps(cases)};\n'
                'for (const [model, slot, want] of cases) {\n'
                '  const fs = {block_model: model, block_slot: slot};\n'
                f'{snippet}\n'
                '  if (onBlock !== want) { console.error(model, slot, onBlock, want); process.exit(1); }\n'
                '}\n')
        run = subprocess.run(['node'], input=code, capture_output=True, text=True, encoding='utf-8', timeout=15)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertIn("(connected && v.key === onBlock ? ' playing' : '')", page)
        self.assertIn("'\\u25cf On the block'", page)

    def test_a_block_on_a_version_slot_is_named_after_its_capture(self):
        view, focus, page = text('nam_view.js'), text('focus_view.js'), text('workbench.html')
        self.assertIn('versionCaptures() {', view)
        self.assertIn("if (!capture || slot === AUDITION_SLOT || !capture.version) continue;", view)
        self.assertIn('state.versionCaptures = versionCaptures;', focus)
        self.assertIn('(state.versionCaptures || []).find(c => c.slot === block.slot)', page)

    def test_hear_says_where_it_plays(self):
        self.assertIn('device = nam_ab.default_output()', text('tone_preview.py'))
        self.assertIn('f\'({listening["source"]}){f" through {device}" if device else ""}.\'', text('tone_preview.py'))


if __name__ == '__main__':
    unittest.main()
