"""The training tools behind Make a lighter version and Hear, downloaded the first time someone needs them.

Two pieces, both pinned:
- the helper scripts: andreidevs/helix-lt-nam at FIT_COMMIT (nam_refine.py --layers, nam_pedal.py, nam2ir.py, their
  sharc helpers), cloned into helix-lt-nam-fit beside the converter, where nam_optimize.fitter_path looks;
- the training Python: a venv in %LOCALAPPDATA%\\HX Edit NAM\\train-venv with requirements-train.txt (torch CPU,
  neural-amp-modeler and what they need: about 1.4 GB on disk). A small file in the venv keeps that file's hash, so
  new pins make the editor offer the download again.

HX_EDIT_NAM_TRAIN_PYTHON (a developer's own training Python) counts as the training Python being there.
ToolsJob downloads what is missing in a thread, reporting each step; Cancel stops it and removes the half-made venv.
"""

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS = ROOT / 'requirements-train.txt'
FIT_REPO = 'https://github.com/andreidevs/helix-lt-nam.git'
FIT_COMMIT = '9688e64debf3d667a98ad6cb438346255fc4b0fe'   # dev: "Docs: how NAM Pedal and lighter captures work"
FIT_FILES = ('nam_refine.py', 'nam_pedal.py', 'nam2ir.py')
MARKER = 'hx-edit-unbound-tools.json'
FREE_NEEDED = 3 * 1024 ** 3        # bytes free before the download starts (1.4 GB installed, the downloads beside it)
NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0

DOWNLOADING = re.compile(r'Downloading (?:\S*/)?([A-Za-z0-9_.]+?)-\d[^ ]*\.whl \(([\d.]+ [kMG]B)\)')
COLLECTING = re.compile(r'Collecting ([A-Za-z0-9_.\-]+)')


def home():
    """%LOCALAPPDATA%\\HX Edit NAM (the editor's own per-user folder)."""
    base = os.environ.get('LOCALAPPDATA') or str(Path.home() / 'AppData' / 'Local')
    return Path(base) / 'HX Edit NAM'


def venv():
    return home() / 'train-venv'


def venv_python():
    return venv() / 'Scripts' / 'python.exe'


def fit_folder(converter):
    """helix-lt-nam-fit beside the converter's checkout (converter = <parent>/helix-lt-nam/tools/nam2ir.py)."""
    return Path(converter).resolve().parents[2] / 'helix-lt-nam-fit'


def requirements_hash():
    try:
        return hashlib.sha256(REQUIREMENTS.read_bytes().replace(b'\r\n', b'\n')).hexdigest()[:16]
    except OSError:
        return ''


def scripts_ready(converter):
    tools = fit_folder(converter) / 'tools'
    return all((tools / name).is_file() for name in FIT_FILES)


def own_python():
    """A developer's training Python (HX_EDIT_NAM_TRAIN_PYTHON), if it names a file."""
    named = os.environ.get('HX_EDIT_NAM_TRAIN_PYTHON', '')
    return named if named and Path(named).is_file() else None


def python_state():
    """'ready', 'update' (made for other pins) or 'missing'."""
    if own_python():
        return 'ready'
    try:
        kept = json.loads((venv() / MARKER).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return 'missing'
    if not venv_python().is_file():
        return 'missing'
    return 'ready' if kept.get('requirements') == requirements_hash() else 'update'


def view(converter):
    """What the page needs to know: are the tools there, and what a download would fetch."""
    scripts, python = scripts_ready(converter), python_state()
    return {'ready': scripts and python == 'ready', 'scripts': scripts, 'python': python,
            'removable': venv().is_dir() and not own_python()}


def base_python():
    """The Python to make the venv with: the one this editor's .venv was made from."""
    for candidate in (getattr(sys, '_base_executable', ''), Path(sys.base_prefix) / 'python.exe'):
        if candidate and Path(candidate).is_file() and Path(candidate).name.lower() == 'python.exe':
            return str(candidate)
    return 'py'


def remove():
    """Delete the training Python (the helper scripts are small and stay)."""
    if venv().is_dir():
        shutil.rmtree(venv())


def pip_line(line, state, total):
    """Update state from one line of pip's output; True when the words changed."""
    found = DOWNLOADING.search(line)
    if found:
        state['text'] = f'Downloading {found.group(1).replace("_", "-")} ({found.group(2)})'
        return True
    found = COLLECTING.match(line.strip())
    if found:
        state['step'] = min(total, state.get('step', 0) + 1)
        state['text'] = f'Getting {found.group(1)} ({state["step"]} of {total})'
        return True
    if line.startswith('Installing collected packages'):
        state['text'] = 'Installing (a few minutes)'
        return True
    return False


def explain(output):
    """A pip / git failure in words a user can act on."""
    text = output.lower()
    if 'no matching distribution found for torch' in text or 'could not find a version that satisfies the requirement torch' in text:
        return (f'PyTorch has no package for Python {sys.version_info.major}.{sys.version_info.minor} yet. Install Python '
                '3.11 (64-bit) from python.org, run setup again, then try again.')
    if 'no space left' in text or 'not enough space' in text or 'errno 28' in text:
        return 'The disk is full. The training tools need about 1.5 GB free.'
    if any(word in text for word in ('connection', 'timed out', 'name resolution', 'getaddrinfo', 'could not resolve', 'ssl')):
        return 'The download failed: check the internet connection, then try again.'
    last = [line for line in output.strip().splitlines() if line.strip()][-1:] or ['unknown error']
    return 'The download failed: ' + last[0].strip()[:200]


class Cancelled(Exception):
    pass


class ToolsJob:
    """Download what is missing: the helper scripts (git), then the training Python (venv + pip).
    on_event(state) after every change; the last one has 'done', or 'error' (and 'cancelled' after Cancel)."""

    def __init__(self, converter, on_event, run=subprocess.Popen):
        self.converter, self.on_event, self.run = Path(converter), on_event, run
        self.process, self.cancelled = None, False
        self.total = sum(1 for line in REQUIREMENTS.read_text(encoding='utf-8').splitlines()
                         if line.strip() and not line.lstrip().startswith(('#', '-')))
        self.state = {'running': True, 'step': 0, 'steps': self.total, 'text': 'Starting the download'}
        self.thread = Thread(target=self.work, daemon=True)
        self.thread.start()

    def cancel(self):
        self.cancelled = True
        process = self.process
        if process is not None and process.poll() is None:
            process.terminate()

    def say(self, **changes):
        self.state.update(changes)
        self.on_event(dict(self.state))

    def call(self, command, on_line=None):
        """Run a command, feeding each output line to on_line; the whole output if it fails."""
        if self.cancelled:
            raise Cancelled()
        try:
            self.process = self.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                    encoding='utf-8', errors='replace', creationflags=NO_WINDOW)
        except FileNotFoundError:
            raise RuntimeError('Git was not found. Install Git for Windows (setup needs it too), then try again.'
                               if command[0] == 'git' else f'Could not start {command[0]}.')
        lines = []
        for line in self.process.stdout:
            lines.append(line)
            if on_line and on_line(line):
                self.on_event(dict(self.state))
        code = self.process.wait()
        self.process = None
        if self.cancelled:
            raise Cancelled()
        if code != 0:
            raise RuntimeError(explain(''.join(lines[-40:])))

    def scripts(self):
        folder = fit_folder(self.converter)
        if folder.exists() and not (folder / '.git').exists():
            raise RuntimeError(f'There is a folder {folder} that is not a Git checkout. Move it away, then try again.')
        self.say(text='Getting the helper scripts (helix-lt-nam)')
        if not folder.exists():
            self.call(['git', 'clone', '--quiet', '--filter=blob:none', '--no-checkout', FIT_REPO, str(folder)])
        else:
            self.call(['git', '-C', str(folder), 'fetch', '--quiet', 'origin'])
        self.call(['git', '-C', str(folder), '-c', 'advice.detachedHead=false', 'checkout', '--quiet', FIT_COMMIT])

    def python(self):
        target = venv()
        free = shutil.disk_usage(target.parent if target.parent.exists() else Path(target.anchor)).free
        if free < FREE_NEEDED:
            raise RuntimeError(f'The training tools need about 3 GB free on {target.anchor} while they download '
                               f'(1.4 GB once installed); {free / 1024 ** 3:.1f} GB is free.')
        if target.exists():                      # half-made, or made for other pins: start clean
            self.say(text='Removing the old training tools')
            shutil.rmtree(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        self.say(text='Making the training Python')
        self.call([base_python(), '-m', 'venv', str(target)])
        self.say(text='Getting the training packages (PyTorch and Neural Amp Modeler, a few minutes)')
        self.call([str(venv_python()), '-m', 'pip', 'install', '--disable-pip-version-check', '--no-input',
                   '--progress-bar', 'off', '-r', str(REQUIREMENTS)],
                  lambda line: pip_line(line, self.state, self.total))
        (target / MARKER).write_text(json.dumps({'requirements': requirements_hash(),
                                                 'python': '.'.join(map(str, sys.version_info[:3]))}), encoding='utf-8')

    def work(self):
        try:
            if not scripts_ready(self.converter):
                self.scripts()
            if python_state() != 'ready':
                self.python()
            self.say(running=False, done=True, text='The training tools are ready.')
        except Cancelled:
            self.clean()
            self.say(running=False, error='Download cancelled.', cancelled=True, text='Download cancelled.')
        except (OSError, RuntimeError) as error:
            self.clean()
            self.say(running=False, error=str(error), text=str(error))

    def clean(self):
        """A venv without the marker is half-made: remove it so the next try starts clean."""
        if venv().is_dir() and not (venv() / MARKER).is_file():
            shutil.rmtree(venv(), ignore_errors=True)
