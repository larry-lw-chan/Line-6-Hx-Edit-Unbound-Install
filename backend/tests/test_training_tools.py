"""The training tools behind Make a lighter version and Hear, downloaded on first use (nam_tools).
No network, git or pip: a stand-in runs each command. No HX Edit, device or browser."""
import json
import os
from pathlib import Path
from queue import Queue
import re
import tempfile
from threading import Event
import unittest
from unittest.mock import Mock, patch

import nam_light
import nam_tools
import workbench
from nam_library import Library
from tone_preview import TonePreview

SRC = Path(__file__).resolve().parents[1] / 'src'
UI = SRC.parent.parent / 'frontend' / 'ui'
ROOT = SRC.parent


class FakeProcess:
    def __init__(self, lines, code):
        self.stdout, self.code, self.terminated = iter(lines), code, False

    def wait(self):
        return self.code

    def poll(self):
        return None if not self.terminated else self.code

    def terminate(self):
        self.terminated = True


class Place(unittest.TestCase):
    """A converter checkout and a LOCALAPPDATA of their own."""

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        base = Path(self.temporary.name)
        self.converter = base / 'helix-lt-nam' / 'tools' / 'nam2ir.py'
        self.converter.parent.mkdir(parents=True)
        self.converter.write_text('', encoding='utf-8')
        self.local = base / 'local'
        self.env = patch.dict(os.environ, {'LOCALAPPDATA': str(self.local)})
        self.env.start()
        os.environ.pop('HX_EDIT_NAM_TRAIN_PYTHON', None)

    def tearDown(self):
        self.env.stop()
        self.temporary.cleanup()

    def scripts(self):
        tools = nam_tools.fit_folder(self.converter) / 'tools'
        tools.mkdir(parents=True, exist_ok=True)
        for name in nam_tools.FIT_FILES:
            (tools / name).write_text('', encoding='utf-8')
        (tools.parent / '.git').mkdir(exist_ok=True)

    def python(self, requirements=None):
        nam_tools.venv_python().parent.mkdir(parents=True, exist_ok=True)
        nam_tools.venv_python().write_text('', encoding='utf-8')
        (nam_tools.venv() / nam_tools.MARKER).write_text(
            json.dumps({'requirements': requirements or nam_tools.requirements_hash()}), encoding='utf-8')


class ReadyTests(Place):
    def test_nothing_there_then_both(self):
        self.assertEqual(nam_tools.view(self.converter),
                         {'ready': False, 'scripts': False, 'python': 'missing', 'removable': False})
        self.scripts()
        self.assertEqual(nam_tools.view(self.converter)['python'], 'missing')
        self.python()
        self.assertEqual(nam_tools.view(self.converter),
                         {'ready': True, 'scripts': True, 'python': 'ready', 'removable': True})
        self.assertEqual(nam_tools.venv(), self.local / 'HX Edit NAM' / 'train-venv')
        self.assertEqual(nam_tools.fit_folder(self.converter).name, 'helix-lt-nam-fit')   # where fitter_path looks

    def test_new_pins_offer_the_download_again(self):
        self.scripts()
        self.python(requirements='older')
        self.assertEqual(nam_tools.view(self.converter)['python'], 'update')
        self.assertFalse(nam_tools.view(self.converter)['ready'])

    def test_a_developers_own_python_counts(self):
        self.scripts()
        own = Path(self.temporary.name, 'python.exe')
        own.write_text('', encoding='utf-8')
        with patch.dict(os.environ, {'HX_EDIT_NAM_TRAIN_PYTHON': str(own)}):
            self.assertTrue(nam_tools.view(self.converter)['ready'])
            self.assertFalse(nam_tools.view(self.converter)['removable'])

    def test_training_looks_for_the_downloaded_python_after_a_developers_own(self):
        self.python()
        own = Path(self.temporary.name, 'own.exe')
        own.write_text('', encoding='utf-8')
        with patch.dict(os.environ, {'HX_EDIT_NAM_TRAIN_PYTHON': str(own)}):
            found = nam_light.python_candidates(self.converter.with_name('nam_refine.py'))
        self.assertEqual(found[:2], [str(own), str(nam_tools.venv_python())])

    def test_remove_keeps_the_helper_scripts(self):
        self.scripts()
        self.python()
        nam_tools.remove()
        self.assertFalse(nam_tools.venv().exists())
        self.assertTrue(nam_tools.scripts_ready(self.converter))


class WordsTests(unittest.TestCase):
    def test_pip_progress(self):
        state, total = {}, 91
        self.assertTrue(nam_tools.pip_line('Collecting torch==2.15.0+cpu (from -r requirements-train.txt (line 87))\n', state, total))
        self.assertEqual(state['text'], 'Getting torch (1 of 91)')
        self.assertTrue(nam_tools.pip_line('  Downloading https://download.pytorch.org/whl/cpu/torch-2.15.0%2Bcpu-cp311-'
                                           'cp311-win_amd64.whl (231.4 MB)\n', state, total))
        self.assertEqual(state['text'], 'Downloading torch (231.4 MB)')
        self.assertTrue(nam_tools.pip_line('  Downloading neural_amp_modeler-0.13.0-py3-none-any.whl (1.2 MB)\n', state, total))
        self.assertEqual(state['text'], 'Downloading neural-amp-modeler (1.2 MB)')
        self.assertTrue(nam_tools.pip_line('Installing collected packages: mpmath, torch\n', state, total))
        self.assertFalse(nam_tools.pip_line('Requirement already satisfied: pip\n', state, total))

    def test_failures_in_words(self):
        self.assertIn('PyTorch has no package for Python',
                      nam_tools.explain('ERROR: No matching distribution found for torch==2.15.0+cpu'))
        self.assertIn('disk is full', nam_tools.explain('OSError: [Errno 28] No space left on device'))
        self.assertIn('internet connection', nam_tools.explain('WARNING: Retrying ... ConnectTimeoutError: connection timed out'))
        self.assertEqual(nam_tools.explain('ERROR: something odd\n\n'), 'The download failed: ERROR: something odd')

    def test_the_pins(self):
        text = (ROOT / 'requirements-train.txt').read_text(encoding='utf-8')
        self.assertIn('--extra-index-url https://download.pytorch.org/whl/cpu', text)
        for pin in ('torch==2.15.0+cpu', 'neural-amp-modeler==0.13.0', 'scipy==1.17.1', 'soundfile==0.14.0'):
            self.assertIn(pin + '\n', text)
        self.assertTrue(all(re.fullmatch(r'[A-Za-z0-9_.\-]+==[\w.+]+', line) for line in text.splitlines()
                            if line and not line.startswith(('#', '--'))))
        self.assertRegex(nam_tools.FIT_COMMIT, r'^[0-9a-f]{40}$')


class DownloadTests(Place):
    def run_job(self, codes=None, cancel_at=None):
        """The job with a stand-in for each command; returns (events, commands)."""
        codes, commands, events, done = codes or {}, [], [], Event()

        def run(command, **_):
            commands.append(command)
            word = 'clone' if 'clone' in command else 'checkout' if 'checkout' in command else \
                'venv' if 'venv' in command else 'pip' if 'pip' in command else command[1]
            if word == 'clone':
                self.scripts()
            if word == 'venv':
                nam_tools.venv_python().parent.mkdir(parents=True, exist_ok=True)
                nam_tools.venv_python().write_text('', encoding='utf-8')
            if word == cancel_at:
                job.cancel()
            lines = ['Collecting torch==2.15.0+cpu\n', '  Downloading torch-2.15.0+cpu-cp311-cp311-win_amd64.whl (231.4 MB)\n'] \
                if word == 'pip' else []
            if codes.get(word):
                lines.append('ERROR: No matching distribution found for torch==2.15.0+cpu\n')
            return FakeProcess(lines, codes.get(word, 0))

        def on_event(state):
            events.append(state)
            if not state.get('running'):
                done.set()

        with patch('nam_tools.shutil.disk_usage', return_value=Mock(free=10 * 1024 ** 3)):
            job = nam_tools.ToolsJob(self.converter, on_event, run=run)
            self.assertTrue(done.wait(10))
        return events, commands

    def test_downloads_the_scripts_then_the_python(self):
        events, commands = self.run_job()
        self.assertEqual([c[1] if c[0] == 'git' else c[1:3] for c in commands][:2], ['clone', '-C'])
        self.assertIn(nam_tools.FIT_COMMIT, commands[1])
        self.assertEqual(commands[2][1:4], ['-m', 'venv', str(nam_tools.venv())])
        self.assertEqual(commands[3][:4], [str(nam_tools.venv_python()), '-m', 'pip', 'install'])
        self.assertIn(str(nam_tools.REQUIREMENTS), commands[3])
        self.assertTrue(any(e.get('text') == 'Downloading torch (231.4 MB)' for e in events))
        self.assertEqual(events[-1]['done'], True)
        self.assertTrue(nam_tools.view(self.converter)['ready'])

    def test_only_what_is_missing(self):
        self.scripts()
        events, commands = self.run_job()
        self.assertNotIn('git', [c[0] for c in commands])
        self.assertTrue(events[-1]['done'])

    def test_a_failure_says_why_and_leaves_no_half_made_python(self):
        self.scripts()
        events, _ = self.run_job(codes={'pip': 1})
        self.assertIn('PyTorch has no package for Python', events[-1]['error'])
        self.assertFalse(nam_tools.venv().exists())
        self.assertFalse(nam_tools.view(self.converter)['ready'])

    def test_cancel_cleans_up(self):
        self.scripts()
        events, _ = self.run_job(cancel_at='pip')
        self.assertTrue(events[-1]['cancelled'])
        self.assertEqual(events[-1]['error'], 'Download cancelled.')
        self.assertFalse(nam_tools.venv().exists())

    def test_a_folder_that_is_not_a_checkout_is_left_alone(self):
        (nam_tools.fit_folder(self.converter) / 'tools').mkdir(parents=True)
        events, commands = self.run_job()
        self.assertIn('is not a Git checkout', events[-1]['error'])
        self.assertEqual(commands, [])

    def test_too_little_disk(self):
        self.scripts()
        events, done = [], Event()
        with patch('nam_tools.shutil.disk_usage', return_value=Mock(free=1024 ** 3)):
            nam_tools.ToolsJob(self.converter, lambda s: (events.append(s), done.set() if not s.get('running') else None),
                               run=Mock())
            self.assertTrue(done.wait(10))
        self.assertIn('need about 3 GB free', events[-1]['error'])


class FlowTests(Place):
    """Make a lighter version without the tools: the page is asked, Download fetches them, then the version starts."""

    def browse(self, library, actions, ready, tools_job):
        browser = Mock()
        browser.actions = Queue()
        for action in actions:
            browser.actions.put(action)
        browser.next_action = lambda: 'finish' if browser.actions.empty() else browser.actions.get_nowait()
        preview = TonePreview(Mock(), self.temporary.name, self.converter, Event(), Mock(),
                              browser_factory=Mock(), library=library, optimize=True)
        started = []
        with patch('nam_tools.view', side_effect=lambda _: {'ready': ready[0], 'scripts': ready[0],
                                                             'python': 'ready' if ready[0] else 'missing',
                                                             'removable': False}), \
                patch('nam_tools.ToolsJob', tools_job), \
                patch('nam_optimize.OptimizeJob', lambda *a: started.append(a) or Mock()):
            preview.browse(browser, 1, '')
        return browser, started

    def capture(self):
        source = Path(self.temporary.name, 'Klon.nam')
        source.write_text('{}', encoding='utf-8')
        library = Library(Path(self.temporary.name, 'library'))
        return library, library.add(source, name='Klon', gear='pedal')

    def test_ask_download_then_the_version(self):
        library, identity = self.capture()
        ready = [False]

        class Job:
            def __init__(self, converter, on_event):
                ready[0] = True
                on_event({'running': True, 'text': 'Downloading torch (231.4 MB)'})
                on_event({'running': False, 'done': True, 'text': 'The training tools are ready.'})

            def cancel(self):
                pass

        browser, started = self.browse(library, [f'optimize:{identity}:pedal', 'toolsDownload'], ready, Job)
        sent = [c.kwargs for c in browser.send.call_args_list if c.args and c.args[0] == 'status']
        offer = next(s['tools']['ask'] for s in sent if (s.get('tools') or {}).get('ask'))
        self.assertEqual((offer['do'], offer['id'], offer['key']), ('optimize', identity, 'pedal'))
        self.assertTrue(any('Downloading torch' in s['text'] for s in sent))
        self.assertEqual(len(started), 1)                           # the version the user asked for, after the download
        self.assertIn('Optimizing "Klon"', sent[-1]['text'])

    def test_not_now_forgets_the_ask(self):
        library, identity = self.capture()
        browser, started = self.browse(library, [f'optimize:{identity}:pedal', 'toolsDismiss'], [False], Mock())
        self.assertEqual(started, [])
        last = [c.kwargs for c in browser.send.call_args_list if c.args and c.args[0] == 'status'][-1]
        self.assertIn('asks again next time', last['text'])
        self.assertNotIn('ask', last['tools'])

    def test_ready_tools_start_at_once(self):
        library, identity = self.capture()
        job = Mock()
        _, started = self.browse(library, [f'optimize:{identity}:pedal'], [True], job)
        self.assertEqual(len(started), 1)
        job.assert_not_called()


class WiringTests(unittest.TestCase):
    def test_no_hidden_switch(self):
        launcher = (SRC / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertNotIn('nam-optimize.flag', launcher)
        self.assertIn("optimize=bool(navigation and os.environ.get('HX_EDIT_NO_OPTIMIZE') != '1')", launcher)

    def test_the_workbench_passes_the_tools_requests(self):
        for do in ('toolsDownload', 'toolsCancel', 'toolsDismiss', 'toolsRemove'):
            self.assertEqual(workbench.checked_floor({'do': do}, {}), do)

    def test_the_pages_offer_the_download_once_per_ask(self):
        page = (UI / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn('if (!offer || offer.n === toolsAsked) return;', page)
        self.assertIn("ask('levels', {do: 'toolsDownload'})", page)
        self.assertIn("'Remove the training tools (1.4 GB)'", page)
        self.assertIn('offerTools(floorStatus.tools);', page)
        card = (UI / 'library_card.html').read_text(encoding='utf-8')
        self.assertIn("host?.postMessage(await ask(", card)
        self.assertIn("host?.postMessage(tools?.running ? 'toolsCancel' : 'optimizeCancel')", card)
        self.assertIn("'tools')", (SRC / 'tone_preview.py').read_text(encoding='utf-8'))   # forwarded to the Workbench


if __name__ == '__main__':
    unittest.main()
