"""Send to Floor: every picture on the Floor once, then each look change in seconds (hx-unbound-floor auto/floor_look.py).

The Floor and HX Edit share one USB link, and HX Edit holds it while it runs. So:
  - Send to Floor (about 40 min for everything: send_minutes) runs in its own window (floor_send_window.pyw) after HX Edit closes, and opens HX Edit
    Unbound again when it is done.
  - A look change (a background per kind of block, a preset's own background, set A/B) is kept here and reaches the
    Floor in a few seconds whenever the link is free: when HX Edit Unbound starts (before HX Edit takes the link), or
    at once with "Apply now", which closes HX Edit and opens it again.

What this keeps, next to the NAM library:
  floor-send.json      the file the Floor tool reads (floor_store's, plus "cutout", the look's "stored" presets and "mode")
  floor-sent.json      what the last finished send put on the Floor (the tool writes it)
  floor-look.json      the look last applied to the Floor ({"look": hash}); a different hash = a change still to apply

The Floor tools come from an hx-unbound-floor checkout: HX_UNBOUND_FLOOR, settings "floorTools", or the repository's
lib/ folder (setup.ps1 or the Electron bundle's lib/ puts it there, like helix-lt-nam). They need the firmware's developer file
(.live.json, from the firmware builder): settings "floorLiveJson" or HX_LIVE_JSON, else the newest one in Downloads.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile

import floor_store
import ui_assets

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
UI = ui_assets.UI
DATA = Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'HX Edit NAM'
STORE_FILE, SENT_FILE, LOOK_FILE = 'floor-send.json', 'floor-sent.json', 'floor-look.json'
RESTART_FILE = 'floor-restart.json'     # a send (or a look) the Floor shows only after a restart, until it restarts

# The real-gear art pack (Suddl3/hx-unbound-art, release real-gear-2026-12-02; SHA256SUMS.txt there)
ART_REPO = 'Suddl3/hx-unbound-art'
ART_TAG = 'real-gear-2026-12-02'
ART_FILES = {'named': ('real-gear-named.zip', '7634415b68a5a447598ce5f87ce1d875058bba7e5dad5b30f7b8d20b0808227c', 246505714),
             'plain': ('real-gear-plain.zip', '45cca878aaa041b8617694fc83276b475d1a77e430e369f2fa7e6c5655ed2103', 246317851)}
ART_DIR = DATA / 'art' / 'real-gear'
FLOOR_MODELS = DATA / 'floor-art'
# The capture pictures at full size (the re-keyed set of 2026-11-22: shadow-free, 497..526 px), from this editor's own
# release gear-art-2026-11-22: nam-gear-art.zip's full/, the folder setup.ps1 unzips into art/ (ROOT/art/nam-gear-art/full)
# and what the download here puts in CAPTURE_DIR. A send never takes the small icons (nam_capture_icons, 128 px) instead.
CAPTURE_REPO, CAPTURE_TAG = 'Suddl3/hx-edit-unbound', 'gear-art-2026-11-22'
CAPTURE_FILE = ('nam-gear-art.zip', 'ff98e347b425d9f2791d4523fbcd7e7815e251827c53a4dedefe2209e888ae85', 35797418)
CAPTURE_DIR = DATA / 'art' / 'nam-gear-art' / 'full'
CAPTURE_SETUP = ROOT / 'art' / 'nam-gear-art' / 'full'
FULL_SIZE = 480                    # (px: the small sets are 256 and 128; the full ones 497 and up)
CAPTURE_SET_ID, CAPTURE_VERSION = 'nam-gear-art', CAPTURE_TAG       # (packs.captures {id, version}: the Floor keeps them)


class SendError(Exception):
    pass


HANDED_OVER = False     # Send to Floor / Apply now started the send window this run: it has the Floor's link now


def _settings():
    from nam_catalog import load_settings
    return load_settings()


# ---- the Floor tools --------------------------------------------------------------------------------------------------

def tools_root(settings=None):
    """The hx-unbound-floor checkout, or None."""
    settings = _settings() if settings is None else settings
    for candidate in (os.environ.get('HX_UNBOUND_FLOOR'), settings.get('floorTools'),
                      ROOT.parent / 'lib' / 'hx-unbound-floor', ROOT.parent.parent / 'lib' / 'hx-unbound-floor'):
        if candidate and (Path(candidate) / 'helix-floor' / 'floor' / 'auto' / 'floor_look.py').is_file():
            return Path(candidate).resolve()
    return None


# What this editor's files need of the Floor tools (hx-unbound-floor helix-floor/floor/store_input.py CONTRACT): 1 reads
# nam.set, the whole capture picture set (#48, which names no number); 2 a look changes only the capture slots its file
# lists (null unlinks one), a capture picture not on the Floor holds back only its own slot. Older tools would run a
# 30-minute send without the capture pictures, or unlink slots this editor has forgotten: setup.ps1 updates them.
TOOLS_CONTRACT = 2


def tools_contract(root):
    """The contract of the Floor tools at root: store_input.py's CONTRACT; 1 for #48 (reads nam.set, names no number); 0
    for older tools or none."""
    import re
    try:
        text = (Path(root) / 'helix-floor' / 'floor' / 'store_input.py').read_text(encoding='utf-8')
    except (OSError, TypeError, ValueError):
        return 0
    found = re.search(r'^CONTRACT = (\d+)', text, re.M)
    if found:
        return int(found.group(1))
    return 1 if 'nam_set' in text else 0


def tools_current(settings=None):
    """The Floor tools are there and new enough for this editor's send and look files."""
    root = tools_root(settings)
    return bool(root) and tools_contract(root) >= TOOLS_CONTRACT


def live_json(settings=None):
    """The firmware's .live.json (the firmware builder's "Developer file"), or None."""
    settings = _settings() if settings is None else settings
    for candidate in (settings.get('floorLiveJson'), os.environ.get('HX_LIVE_JSON')):
        if candidate and Path(candidate).is_file():
            return Path(candidate)
    downloads = Path.home() / 'Downloads'
    found = sorted(downloads.glob('*.live.json'), key=lambda p: p.stat().st_mtime, reverse=True) if downloads.is_dir() else []
    return found[0] if found else None


def hx_edit_res():
    """HX Edit's own res folder (its model list and pictures), as nam_catalog.prepare_copy finds HX Edit."""
    for base in (ROOT / 'build' / 'HX Edit', os.environ.get('HX_EDIT_SOURCE_DIRECTORY'),
                 Path(os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)')) / 'Line6' / 'HX Edit'):
        if base and (Path(base) / 'res' / 'Helix.sym').is_file():
            return Path(base) / 'res'
    return None


def python():
    """A console-less python.exe of this environment (pythonw cannot give the tool's lines back)."""
    exe = Path(sys.executable)
    console = exe.with_name('python.exe')
    return console if console.is_file() else exe


# The firmware's .live.json, in plain words: what it is and where it came from; the builder's own label once, to find it by.
LIVE_MISSING = 'the small ".live.json" file the firmware builder gave you with your firmware (its "Developer file (.live.json)")'


def readiness(settings=None):
    """(ready, what is missing in words) for the Floor tools."""
    settings = _settings() if settings is None else settings
    missing = []
    root = tools_root(settings)
    if not root:
        missing.append('the Floor tools (hx-unbound-floor next to this editor: run setup.ps1 again)')
    elif tools_contract(root) < TOOLS_CONTRACT:
        missing.append('newer Floor tools (the hx-unbound-floor next to this editor is older than it: run setup.ps1 again)')
    if not live_json(settings):
        missing.append(LIVE_MISSING)
    if not hx_edit_res():
        missing.append('Line 6 HX Edit 3.82')
    try:
        import usb  # noqa: F401
        import libusb_package  # noqa: F401
    except ImportError:
        missing.append('the USB packages (pyusb, libusb-package: run setup.ps1 again)')
    return not missing, missing


def tool_command(action, store, record, settings=None):
    root = tools_root(settings)
    if not root:
        raise SendError('The Floor tools are not there: run setup.ps1 again.')
    return [str(python()), str(root / 'helix-floor' / 'floor' / 'auto' / 'floor_look.py'), action, '--input', str(store),
            '--record', str(record), '--json']


def tool_env(settings=None):
    env = dict(os.environ)
    live = live_json(settings)
    if live:
        env['HX_LIVE_JSON'] = str(live)
    res = hx_edit_res()
    if res:
        env['HX_EDIT_RES'] = str(res)
    env['PYTHONIOENCODING'] = 'utf-8'
    return env


def run_tool(action, store, record, on_event=None, settings=None, timeout=None, command=None):
    """Run floor_look.py; on_event(dict) for each line it says. The last event (done / look / status / error /
    cancelled; {"timeout": True} with it when `timeout` ran out and the tool was stopped)."""
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    process = subprocess.Popen(command or tool_command(action, store, record, settings), stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace',
                               env=tool_env(settings), creationflags=flags)
    last = {'event': 'error', 'message': 'The Floor tool ended without a word.'}
    killed = []

    def kill():
        killed.append(True)
        process.kill()
    timer = threading.Timer(timeout, kill) if timeout else None
    if timer:
        timer.start()
    try:
        for line in process.stdout:
            line = line.strip()
            if not line.startswith('{'):
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            last = event
            if on_event:
                on_event(event)
        process.wait()
    finally:
        if timer:
            timer.cancel()
    if killed:
        return {'event': 'error', 'timeout': True, 'message': f'The Floor took longer than {timeout} s.'}
    if process.returncode and last.get('event') not in ('error', 'cancelled'):
        last = {'event': 'error', 'message': f'The Floor tool stopped (code {process.returncode}).'}
    return last


# ---- what goes on the Floor -------------------------------------------------------------------------------------------

def library_folder():
    from nam_library import FOLDER
    return Path(FOLDER)


def paths(folder=None):
    folder = Path(folder) if folder else library_folder()
    return folder / STORE_FILE, folder / SENT_FILE, folder / LOOK_FILE


def gear_folder(settings=None):
    """The real-gear pictures the Floor gets, or None for the 3D set only. The same as HX Edit shows: Show gear as
    (nam_catalog.real_gear_art, which follows Real gear names), so the PC and the Floor never disagree; the downloaded
    pack when the choice names no folder."""
    settings = _settings() if settings is None else settings
    from nam_catalog import gear_choice, real_gear_art
    folder = real_gear_art(settings)
    if folder is None and gear_choice(settings) in ('real-named', 'real-plain'):
        variant = gear_choice(settings).split('-', 1)[1]
        folder = ART_DIR / variant if (ART_DIR / variant).is_dir() else None
    return folder if folder is not None and any(Path(folder).glob('*.png')) else None


def models_folder(settings=None, out=None):
    """A folder of every model picture under HX Edit's file names, real gear first (when chosen) and the 3D set after it,
    as hx-unbound-floor's hxart_from_pack.py makes it. Only files that changed are copied."""
    table = json.loads((UI / 'helix_model_icons' / 'icons.json').read_text(encoding='utf-8'))['icons']
    real = gear_folder(settings)
    out = Path(out) if out else FLOOR_MODELS / ('models-' + (real.name if real else '3d'))
    out.mkdir(parents=True, exist_ok=True)
    stock = UI / 'helix_model_icons' / 'hxedit'
    sharp = ROOT / 'art' / 'helix-gear-art'          # setup.ps1's art pack: the 3D renders at full size
    counts = {'real': 0, '3d': 0}
    for name, entry in table.items():
        source = real / f"{entry['render']}.png" if real else None
        kind = 'real'
        if not source or not source.is_file():
            source, kind = sharp / str(entry.get('full') or ''), '3d'
        if not entry.get('full') or not source.is_file():
            source = stock / name
        if not source.is_file():
            continue
        target = out / name
        if not target.is_file() or target.stat().st_size != source.stat().st_size or \
                target.stat().st_mtime < source.stat().st_mtime:
            shutil.copyfile(source, target)
        counts[kind] += 1
    return out, counts


def stored_scenes(settings=None):
    """{"<setlist * 128 + preset>": scene} from Focus Mode's preset looks (a whole preset's own background); a block's
    own background inside one preset has no place on the Floor yet."""
    from focus_view import preset_looks
    settings = _settings() if settings is None else settings
    out = {}
    for key, entry in preset_looks(settings).items():
        setlist, preset = (int(x) for x in key.split(':'))
        if entry.get('scene'):
            out[str(setlist * 128 + preset)] = entry['scene']
    return out


def _png_width(path):
    try:
        with open(path, 'rb') as file:
            head = file.read(24)
    except OSError:
        return 0
    return int.from_bytes(head[16:20], 'big') if head[:8] == b'\x89PNG\r\n\x1a\n' else 0


def full_captures(folder):
    """True when the folder holds every capture picture id (capture_icons) at full size: none would fall back to an icon."""
    import capture_icons
    folder = Path(str(folder or ''))
    if not str(folder) or not folder.is_dir():
        return False
    ids = capture_icons.known_icons()
    if not ids or not all((folder / f'{ident}.png').is_file() for ident in ids):
        return False
    return all(_png_width(folder / f'{ident}.png') >= FULL_SIZE for ident in ids[:3] + ids[-3:])


def capture_art(settings=None):
    """The folder of full-size capture pictures a send takes, or None (then a send waits for the download): settings
    "focusArt".captures or "floorLook".gearArt when they are full size, else setup.ps1's art pack, else the download's."""
    settings = _settings() if settings is None else settings
    named = [(settings.get(key) or {}).get(part) if isinstance(settings.get(key), dict) else None
             for key, part in (('focusArt', 'captures'), ('floorLook', 'gearArt'))]
    for folder in (*named, CAPTURE_SETUP, CAPTURE_DIR):
        if isinstance(folder, (str, Path)) and str(folder) and full_captures(folder):
            return Path(folder)
    return None


def store_contents(library, memory, settings=None, models=None):
    """The file the Floor tool reads for a send or a look: floor_store's, with every gear picture see-through ("cutout"),
    the preset looks ("stored") and set A/B ("mode"). The capture pictures: the full-size ones (capture_art) when this PC
    has them; else the small icons, which only a look (no pictures) or the page's comparison uses: a send refuses them."""
    settings = _settings() if settings is None else settings
    look = dict(settings.get('floorLook') or {})
    art = capture_art(settings)
    if art is not None:
        look['gearArt'] = look['captureSet'] = str(art)        # (the whole set goes with a send: nam.set)
    else:
        look.pop('gearArt', None)
    if models:
        look['modelsDir'] = str(models)
    slots = {slot: {'name': name, 'contentId': content} for slot, name, content in memory.slots()} if memory else {}
    store = floor_store.build(slots, library.payload_metadata() if library else {},
                              pictures=getattr(library, 'pictures', None), look=look)
    # A look changes only the capture slots its file lists (hx-unbound-floor CONTRACT 2): a slot this editor does not
    # remember (renamed on the Floor and not read back yet, or no floor-memory.json) keeps the picture it has there. A
    # slot it remembers that has no capture picture now (another IR, or a capture without a picture) is listed as null,
    # so it shows the model's picture, as before.
    listed = store['nam']['slots']
    for slot in slots:
        listed.setdefault(str(slot), None)
    backgrounds = store.get('backgrounds')
    if not backgrounds:
        raise SendError('This editor has no backgrounds folder (frontend/ui/focus_backgrounds).')
    backgrounds['cutout'] = True
    assign = backgrounds['assign']
    if not isinstance(assign.get('scenes'), list):              # (a choice kept without its scenes list)
        assign = floor_store.assignment(assign, [scene['id'] for scene in floor_store.scenes()])
    backgrounds['assign'] = dict(assign, stored=stored_scenes(settings))
    backgrounds['mode'] = 1 if look.get('mode') == 1 and backgrounds.get('theme') else 0
    return store


def slot_map(store):
    """{slot: picture id} for the capture slots whose picture is one of the capture picture set (not one's own)."""
    slots = (store.get('nam') or {}).get('slots') or {}
    return {str(k): v['ident'] for k, v in slots.items() if isinstance(v, dict) and isinstance(v.get('ident'), str)}


def slot_shas(store):
    """{slot: the short hash of the picture it shows}: a picture of the set by its file in nam.set, one's own by its own
    file (what the Floor's manifest keeps per slot, packs.captures.slots)."""
    nam = store.get('nam') or {}
    whole = nam.get('set') or {}
    out = {}
    for k, v in (nam.get('slots') or {}).items():
        if isinstance(v, dict):
            path = whole.get(v['ident']) if isinstance(v.get('ident'), str) else v.get('picture')
            if path:
                out[str(k)] = _sha(path)
    return out


def floor_set(sent):
    """The capture picture set the Floor holds, from this PC's record of its last send or look (floor_look.py's
    "captures".set: {id, version, ids, sha}) as {id, version, count, ids_sha}; None for a record from before the set
    (or one rebuilt from the Floor's manifest, which a look cannot link from: it has no picture indexes)."""
    captures = sent.get('captures') if isinstance(sent, dict) else None
    found = captures.get('set') if isinstance(captures, dict) else None
    if not isinstance(found, dict) or not isinstance(found.get('ids'), list):
        return None
    return {'id': found.get('id'), 'version': found.get('version'), 'count': len(found['ids']), 'ids_sha': _ids_sha(found['ids'])}


def linkable(sent):
    """The short hashes of the capture pictures a look can link (the record's captures.pictures: the set, and pictures
    of one's own sent with it); an empty set when the record has none."""
    captures = sent.get('captures') if isinstance(sent, dict) else None
    return set((captures or {}).get('pictures') or {}) if isinstance(captures, dict) and floor_set(sent) else set()


def look_store(store, sent):
    """The file a look reads: with a record from before the capture set, the capture slots are left out (they stay as
    sent; floor_look.py look would stop on any slot not as sent)."""
    if floor_set(sent):
        return store
    nam = {k: v for k, v in (store.get('nam') or {}).items() if k not in ('slots', 'set')}
    return dict(store, nam=nam)


def look_hash(store, sent=None):
    """What a look change changes (the assignment, theme, mode and stored presets; and, once the Floor holds the whole
    capture picture set, which picture each capture slot shows): equal hashes = nothing to apply."""
    bg = store.get('backgrounds') or {}
    part = {key: bg.get(key) for key in ('assign', 'theme', 'mode')}
    if floor_set(sent):
        part['map'] = slot_shas(store)
    return hashlib.sha256(json.dumps(part, sort_keys=True).encode()).hexdigest()[:16]


def store_packs(store, settings=None):
    """floor-send.json's "packs" (hx-unbound-floor #48's store input): gear, names and by, which the Floor's manifest
    keeps; captures only as the set's name {id, version} (the tool hashes the pictures it really sent itself)."""
    packs = {k: v for k, v in packs_now(store, settings).items() if k in ('gear', 'names', 'by')}
    if (store.get('nam') or {}).get('set'):
        packs['captures'] = {'id': CAPTURE_SET_ID, 'version': CAPTURE_VERSION}
    return packs


def write_store(library, memory, settings=None, with_models=True):
    """Write floor-send.json (with the merged models folder for a send; for a look, look_store's); its path and
    contents."""
    store_path, sent_path, _ = paths(getattr(library, 'folder', None))
    models = models_folder(settings)[0] if with_models else None
    store = store_contents(library, memory, settings, models)
    if not with_models:
        store = look_store(store, _read(sent_path))
    # (what the packs are, for the Floor tool's manifest: it keeps them on the Floor, so a reading says what is there)
    store['packs'] = store_packs(store, settings)
    floor_store.write(store_path, store)
    return store_path, store


def _read(path):
    try:
        found = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) else None


def mark_applied(store, folder=None):
    """The look now on the Floor (floor-look.json): its hash."""
    _, sent_path, look_path = paths(folder)
    entry = {'look': look_hash(store, _read(sent_path))}
    look_path.write_text(json.dumps(entry) + '\n', encoding='utf-8')


def missing_slots(event, store=None):
    """The capture slots floor_look.py look could not link because their picture is not on the Floor, as strings; None
    for any other answer. The tool's answer: {"event": "error", "code": 3, "missing_captures": [a picture of the set by
    its id, one's own by its file name, or "slot N"], "missing_scenes": [...]} (a scene not on the Floor: nothing
    written); or, since hx-unbound-floor CONTRACT 2, the look's success line with "missing_captures" (the rest of the
    look went on, those slots kept what they showed). store (the file the look read) says which slots show those
    pictures. [] when only scenes are missing."""
    event = event if isinstance(event, dict) else {}
    if event.get('event') == 'look':
        if not event.get('missing_captures'):
            return None
    elif event.get('event') != 'error' or event.get('code') != 3:
        return None
    names = {str(n) for n in event.get('missing_captures') or []}
    slots = {n[len('slot '):] for n in names if n.startswith('slot ')}
    for k, v in ((store or {}).get('nam') or {}).get('slots', {}).items():
        if isinstance(v, dict) and (v.get('ident') in names or Path(str(v.get('picture') or '')).name in names):
            slots.add(str(k))
    return sorted(slots, key=lambda k: int(k) if k.isdigit() else 0)


def note_missing(store, folder, event):
    """Keep the tool's "missing" answer for this look (floor-look.json "missing"): the page says it needs one Send to
    Floor, and the look is not tried again at every start and close until it changes."""
    _, sent_path, look_path = paths(folder)
    entry = _read(look_path) or {}
    entry['missing'] = {'hash': look_hash(store, _read(sent_path)), 'slots': missing_slots(event, store) or []}
    look_path.write_text(json.dumps(entry) + '\n', encoding='utf-8')


def note_look(event, folder=None):
    """A look went on (floor_look.py look's success line): when it rewrote the Floor's manifest (a capture slot changed),
    the last reading keeps the new one, so the page does not wait for the next reading to know the slots are linked.
    When the Floor shows it only after a restart (ram or icons_ram "restart"), Art packs says so until it restarts."""
    if isinstance(event, dict) and event.get('event') == 'look' and 'restart' in (event.get('ram'), event.get('icons_ram')):
        note_restart(folder)
    if not (isinstance(event, dict) and event.get('event') == 'look' and isinstance(event.get('manifest'), dict)):
        return
    seen = load_seen(folder)
    if isinstance(seen, dict) and seen.get('ok') and isinstance(seen.get('manifest'), dict):
        save_seen(dict(seen, manifest=event['manifest']), folder)


def unsent(sent, store, settings=None):
    """What the look chosen here needs that the last send did not put on the Floor, in words ([] for nothing): a capture
    slot's picture (floor_look.py's record keeps each slot's picture: "nam"), the gear pictures (real gear or 3D: the
    record's "models_dir"), a background this editor has that was not sent. Only Send to Floor puts pictures there."""
    settings = _settings() if settings is None else settings
    out = []
    if isinstance(sent.get('nam'), dict):
        slots = (store.get('nam') or {}).get('slots') or {}
        now = {str(k): v.get('picture') for k, v in slots.items() if isinstance(v, dict) and v.get('picture')}
        changed = sorted((k for k, picture in now.items() if sent['nam'].get(k) != picture), key=lambda k: int(k) if k.isdigit() else 0)
        if changed:
            out.append(('the capture picture for slot ' if len(changed) == 1 else 'the capture pictures for slots ') + ', '.join(changed))
    if sent.get('models_dir'):
        real = gear_folder(settings)
        want = 'models-' + (real.name if real else '3d')
        if Path(str(sent['models_dir'])).name != want:
            out.append({'named': 'the real-gear pictures with brand names', 'plain': 'the plain real-gear pictures'}.get(
                real.name, 'the real-gear pictures') if real else 'the 3D gear pictures')
    if isinstance(sent.get('scenes'), list) and sent['scenes']:
        new = [scene['id'] for scene in floor_store.scenes() if scene['id'] not in sent['scenes']]
        if new:
            out.append(f'{len(new)} new background' + ('s' if len(new) != 1 else ''))
    return out


def floor_state(library=None, memory=None, settings=None):
    """What the page shows under "On your Floor": {sent: {...} or None, partial, pending, stale: [what the chosen look
    needs that was not sent, in words], ready, missing, gear}."""
    settings = _settings() if settings is None else settings
    folder = getattr(library, 'folder', None)
    store_path, sent_path, look_path = paths(folder)
    sent = None
    try:
        sent = json.loads(sent_path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        pass
    pending, stale = False, []
    if isinstance(sent, dict) and library is not None:
        try:
            applied = json.loads(look_path.read_text(encoding='utf-8')).get('look')
        except (OSError, ValueError):
            applied = None
        try:
            store = store_contents(library, memory, settings)
            pending = applied != look_hash(store, sent)
            stale = unsent(sent, store, settings)
        except (SendError, ValueError, OSError):
            pending = False
    ready, missing = readiness(settings)
    real = gear_folder(settings)
    return {'sent': None if not sent else {
                'when': sent.get('written'), 'pictures': sent.get('pictures'), 'backgrounds': len(sent.get('scenes') or []),
                'size': sent.get('size'), 'lookA': sent.get('look_a'), 'gear': 'real' if 'models-' in str(sent.get('models_dir'))
                and not str(sent.get('models_dir')).endswith('models-3d') else '3d', 'scenes': sent.get('scenes') or []},
            'partial': Path(str(sent_path) + '.partial').is_file(), 'pending': pending, 'stale': stale, 'ready': ready,
            'missing': missing, 'gear': {'real': str(real) if real else None, 'pack': pack_state(settings)}}


# ---- applying a look while the link is free ----------------------------------------------------------------------------

def first_look(sent_path, look_path):
    """floor-sent.json was rebuilt from the Floor's manifest and no look has gone from here since: HX Edit does not know
    which look the Floor shows, so a look goes there only when asked (Apply now), never by itself at start or close."""
    if Path(look_path).is_file():
        return False
    try:
        return json.loads(Path(sent_path).read_text(encoding='utf-8')).get('from_floor') is True
    except (OSError, ValueError, AttributeError):
        return False


def apply_look(library, memory, settings=None, timeout=90):
    """Send the current look to the Floor (floor_look.py look). Only when something was sent from here (or its record
    rebuilt from the Floor and a look applied since) and the look changed. The tool's last event, or None when there was
    nothing to do."""
    settings = _settings() if settings is None else settings
    store_path, sent_path, look_path = paths(getattr(library, 'folder', None))
    if not sent_path.is_file() or not readiness(settings)[0]:
        return None
    if first_look(sent_path, look_path):            # (a record rebuilt from the Floor: its look is not known here)
        return None
    store = store_contents(library, memory, settings)
    state = floor_state(library, memory, settings)
    if not state['pending']:
        return None
    said = (_read(look_path) or {}).get('missing')
    if isinstance(said, dict) and said.get('hash') == look_hash(store, _read(sent_path)):
        return None                                 # (the Floor said this look needs a send: not tried again)
    store = look_store(store, _read(sent_path))
    floor_store.write(store_path, dict(store, packs=store_packs(store, settings)))
    event = run_tool('look', store_path, sent_path, settings=settings, timeout=timeout)
    if missing_slots(event, store) is not None:
        # (the Floor lacks a capture picture of this look: said once, not tried again until the look changes; with
        # tools of CONTRACT 2 the rest of the look went on, and its line carries the manifest it wrote)
        note_missing(store, getattr(library, 'folder', None), event)
        note_look(event, getattr(library, 'folder', None))
    elif event.get('event') == 'look':
        mark_applied(store, getattr(library, 'folder', None))
        note_look(event, getattr(library, 'folder', None))
    return event


# ---- the real-gear art pack ---------------------------------------------------------------------------------------------

def pack_state(settings=None):
    """{variant: True} for the packs unzipped here."""
    return {variant: (ART_DIR / variant).is_dir() and any((ART_DIR / variant).glob('*.png')) for variant in ART_FILES}


def _token():
    """A GitHub token for a private release (someone invited to the art repository): GITHUB_TOKEN, else GitHub CLI's."""
    if os.environ.get('GITHUB_TOKEN'):
        return os.environ['GITHUB_TOKEN']
    gh = shutil.which('gh')
    if not gh:
        return None
    try:
        out = subprocess.run([gh, 'auth', 'token'], capture_output=True, text=True, timeout=10,
                             creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        return out.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def _open_asset(name, repo=ART_REPO, tag=ART_TAG):
    """An HTTP response for the release file: the public download (HX Unbound Art is public since 2026-12-02), else,
    should it ever be private again, through the API with a token. SendError with words a person can act on."""
    public = f'https://github.com/{repo}/releases/download/{tag}/{name}'
    what = f"GitHub has no {name} at {repo.split('/')[-1]}'s release {tag}"
    hint = (" (it may have moved). Update HX Edit Unbound and try again" +
            (", or unzip the pack yourself and set realGearArt to its folder." if repo == ART_REPO else "."))
    try:
        return urllib.request.urlopen(urllib.request.Request(public, headers={'User-Agent': 'hx-edit-unbound'}), timeout=30)
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise SendError(f'The download was refused ({error.code}). Try again later.') from None
    except OSError as error:
        raise SendError(f'No connection to GitHub ({error}).') from None
    token = _token()
    if not token:
        raise SendError(what + hint)
    headers = {'User-Agent': 'hx-edit-unbound', 'Authorization': f'Bearer {token}', 'Accept': 'application/vnd.github+json'}
    try:
        with urllib.request.urlopen(urllib.request.Request(
                f'https://api.github.com/repos/{repo}/releases/tags/{tag}', headers=headers), timeout=30) as reply:
            assets = json.load(reply).get('assets') or []
    except urllib.error.HTTPError as error:
        raise SendError(f'{what} ({error.code}){hint[len(" (it may have moved)"):]}') from None
    except OSError as error:
        raise SendError(f'No connection to GitHub ({error}).') from None
    asset = next((a for a in assets if a.get('name') == name), None)
    if not asset:
        raise SendError(f'The release {tag} has no {name}.')
    try:
        return urllib.request.urlopen(urllib.request.Request(asset['url'], headers=dict(
            headers, Accept='application/octet-stream')), timeout=30)
    except OSError as error:
        raise SendError(f'The download failed ({error}).') from None


def _fetch_unzip(name, digest, size, target, inside, on_progress=None, cancel=None, repo=ART_REPO, tag=ART_TAG):
    """Download a release file, check it (SHA-256), and unzip the PNGs in its folder `inside` (path parts) into target,
    in one step (a staging folder renamed): target holds the whole set or the one before. The zip is removed after."""
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.parent / (name + '.part')
    hasher = hashlib.sha256()
    done = 0
    try:
        with _open_asset(name, repo, tag) as reply, open(part, 'wb') as out:
            total = int(reply.headers.get('Content-Length') or size)
            while True:
                if cancel is not None and cancel.is_set():
                    raise SendError('Download stopped.')
                chunk = reply.read(1 << 20)
                if not chunk:
                    break
                out.write(chunk)
                hasher.update(chunk)
                done += len(chunk)
                if on_progress:
                    on_progress(done, total)
        if hasher.hexdigest() != digest:
            raise SendError('The download came out wrong (its checksum differs). Try again.')
        if on_progress:
            on_progress(total, total, 'unzipping')
        staging = target.with_name(target.name + '.new')
        shutil.rmtree(staging, ignore_errors=True)
        with zipfile.ZipFile(part) as archive:
            for member in archive.infolist():
                path = Path(member.filename)
                if member.is_dir() or path.is_absolute() or '..' in path.parts or path.suffix.lower() != '.png':
                    continue
                if path.parts[:-1] != tuple(inside):
                    continue
                staging.mkdir(parents=True, exist_ok=True)
                with archive.open(member) as source, open(staging / path.name, 'wb') as out:
                    shutil.copyfileobj(source, out)
        if not staging.is_dir():
            raise SendError(f'{name} has no pictures in {"/".join(inside)}.')
        shutil.rmtree(target, ignore_errors=True)
        staging.rename(target)
    finally:
        part.unlink(missing_ok=True)
    return target


NO_CAPTURE_ART = ("Gear art for captures isn't on this PC, so the send waits: without its full-size pictures the Floor "
                  "would get the small 128 px icons, blown up. Art packs downloads it (36 MB).")


def download_captures(on_progress=None, cancel=None):
    """Download, check and unzip the full-size capture pictures (nam-gear-art.zip's full/, this editor's release
    gear-art-2026-11-22) into CAPTURE_DIR. on_progress(done, total) while downloading; cancel: a threading.Event."""
    name, digest, size = CAPTURE_FILE
    target = _fetch_unzip(name, digest, size, CAPTURE_DIR, ('nam-gear-art', 'full'), on_progress, cancel,
                          CAPTURE_REPO, CAPTURE_TAG)
    if not full_captures(target):
        raise SendError('The capture pictures came out incomplete. Try again.')
    return target, sum(1 for _ in target.glob('*.png'))


def download_pack(variant='named', on_progress=None, cancel=None):
    """Download, check (SHA-256) and unzip one real-gear pack into ART_DIR/<variant>, then make it the editor's
    realGearArt. on_progress(done, total) while downloading; cancel: a threading.Event."""
    if variant not in ART_FILES:
        raise SendError(f'No pack {variant!r}.')
    name, digest, size = ART_FILES[variant]
    target = _fetch_unzip(name, digest, size, ART_DIR / variant, (variant,), on_progress, cancel)
    # Where the packs are (a download does not change Show gear as: that is its own choice)
    from nam_catalog import GEAR_CHOICE_KEY, REAL_GEAR_ART_KEY, REAL_GEAR_VARIANTS, gear_choice, save_setting
    settings = _settings()
    if GEAR_CHOICE_KEY not in settings:            # (an older file: the choice it meant, before a folder is named)
        save_setting(GEAR_CHOICE_KEY, gear_choice(settings))
    kept = settings.get(REAL_GEAR_ART_KEY)
    kept = kept.get('variant') if isinstance(kept, dict) else None
    save_setting(REAL_GEAR_ART_KEY, {'folder': str(ART_DIR), 'variant': kept if kept in REAL_GEAR_VARIANTS else variant})
    return target, sum(1 for _ in target.glob('*.png'))


# ---- Art packs: what HX Edit shows, what the Floor has --------------------------------------------------------------------
#
# Floor look's Art packs tab (floor_packs.js) shows each pack (Real gear · with logos, Real gear · plain, 3D renders, My
# captures, Scenes) on this PC and on the Floor. What the Floor has is read from the Floor whenever the link is free
# (floor_look.py status, at start-up and at close, in the launcher; at the end of a send, in the send window) and kept
# in floor-seen.json. While HX Edit runs it holds the only link, so nothing else changes the Floor and that reading stays
# true. Without one, this PC's record of its last send (floor-sent.json) stands in, marked as such.

SEEN_FILE = 'floor-seen.json'
ART_VERSION = ART_TAG[len('real-gear-'):]
LAUNCHED_AT = time.time()          # (a reading from before this start is "the last reading", said so on the page)


def _sha(path):
    """A short hash of a picture file (what the Floor's manifest keeps per capture slot), or None."""
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]
    except (OSError, TypeError, ValueError):
        return None


def _ids_sha(ids):
    return hashlib.sha256('\n'.join(sorted(ids)).encode()).hexdigest()[:12]


def editor_version():
    """This editor's release ("v0.8.0", from a packaged copy's folder name HX-Edit-NAM-v0.8.0-Windows-x64), or "dev"."""
    import re
    found = re.search(r'HX-Edit-NAM-(v\d+\.\d+\.\d+)', str(ROOT))
    return found.group(1) if found else 'dev'


def packs_now(store, settings=None):
    """The packs HX Edit would put on the Floor now, in the Floor's manifest's shapes (hx-unbound-floor #48): {gear: {base,
    overlay: {id, variant, version, count} or None}, captures: {count, slots: {slot: sha of the picture it shows}, map:
    {slot: picture id} (the set's), set: {id, version, count, ids_sha} (with the full-size set here)}, scenes: {count,
    ids, ids_sha}, names: "real" | "helix", by}. floor-send.json carries only part of it (store_packs)."""
    from nam_catalog import gear_choice
    settings = _settings() if settings is None else settings
    real = gear_folder(settings)
    overlay = None
    if real is not None:
        variant = Path(real).name if Path(real).name in ART_FILES else 'named'
        overlay = {'id': 'real-gear', 'variant': variant, 'version': ART_VERSION, 'count': sum(1 for _ in Path(real).glob('*.png'))}
    captures = slot_shas(store)
    ids = [scene['id'] for scene in floor_store.scenes()]
    kept = {'count': len(captures), 'slots': captures, 'map': slot_map(store)}
    whole = (store.get('nam') or {}).get('set') or {}
    if whole:                  # (the whole capture picture set goes with a send: which slot shows which is a look)
        kept['set'] = {'id': CAPTURE_SET_ID, 'version': CAPTURE_VERSION, 'count': len(whole), 'ids_sha': _ids_sha(whole)}
    return {'gear': {'base': '3d', 'overlay': overlay}, 'captures': kept,
            'scenes': {'count': len(ids), 'ids': ids, 'ids_sha': _ids_sha(ids)},
            'names': 'helix' if gear_choice(settings) == 'helix-3d' else 'real', 'by': 'hx-edit-unbound ' + editor_version()}


# How long a send takes: what it writes, at the Floor's USB speed. Nick's full send of 2026-12-04 wrote 73.0 MB (520
# pictures at 240 px for Look A, 25 scenes, the chain icons) in 2361 s: about 31 KB/s. The sizes are floor_look.py's
# (hx-unbound-floor #48): a picture is size x size x 2 bytes in whole sectors, a scene 288 rows x 800 x 2, an icon 36 x 36 x 2.
SEND_RATE = 73.0e6 / 2361          # bytes a second
MODEL_PICTURES = 412               # (the Helix models' pictures: 520 less the 108 of the capture set)
LOOK_A_SIZE, SCENE_BYTES, ICON_BYTES = 240, 288 * 800 * 2, 6 * 512


def _sectors(n):
    return (n + 511) // 512 * 512


def send_bytes(store):
    """About how many bytes a send of this file writes to the Floor (floor_look.py's plan, without building it): every
    model picture, each capture picture once (the set and pictures of one's own), every scene, an icon for each picture."""
    nam = store.get('nam') or {}
    captures = set((nam.get('set') or {}).values())
    for entry in (nam.get('slots') or {}).values():
        if isinstance(entry, dict) and entry.get('picture'):
            captures.add(entry['picture'])
    size = min(int((store.get('pictures') or {}).get('size') or 256), LOOK_A_SIZE)
    pictures = MODEL_PICTURES + len(captures)
    assign = (store.get('backgrounds') or {}).get('assign') or {}
    scenes = len(assign.get('scenes') or []) or len(floor_store.scenes())
    return pictures * (_sectors(size * size * 2) + ICON_BYTES) + scenes * _sectors(SCENE_BYTES)


def send_minutes(nbytes):
    """The minutes a send of nbytes takes, rounded up to 5 (said before it starts: "About 40 min")."""
    return max(5, -(-int(nbytes / SEND_RATE) // 300) * 5)


def record_packs(sent):
    """The packs this PC's last finished send (or look) put on the Floor, from floor-sent.json: its "packs" when the tool
    kept them, else what its older fields say; the capture slots always from the record's own "captures" when it has
    them (floor_look.py since the capture set, kept up to date by every look). A part it does not say is None (no claim
    either way)."""
    if not isinstance(sent, dict):
        return None
    gear = None
    folder = Path(str(sent.get('models_dir') or '')).name
    if folder.startswith('models-'):
        variant = folder[len('models-'):]
        gear = {'base': '3d', 'overlay': None if variant == '3d' else
                {'id': 'real-gear', 'variant': variant if variant in ART_FILES else 'named', 'version': None, 'count': None}}
    scenes = ({'count': len(sent['scenes']), 'ids': list(sent['scenes'])}
              if isinstance(sent.get('scenes'), list) and sent['scenes'] else None)
    if isinstance(sent.get('captures'), dict):
        slots = {str(k): v.get('picture') for k, v in (sent['captures'].get('slots') or {}).items() if isinstance(v, dict)}
        captures = {'count': len(slots), 'slots': slots, 'set': floor_set(sent)}
    elif isinstance(sent.get('packs'), dict):
        return sent['packs']
    else:
        captures = ({'count': len(sent['nam']), 'slots': {str(k): _sha(v) for k, v in sent['nam'].items()}}
                    if isinstance(sent.get('nam'), dict) else None)
    found = {'gear': gear, 'scenes': scenes}
    found.update(sent['packs'] if isinstance(sent.get('packs'), dict) else {})
    found['captures'] = captures
    return found


def compare(now, floor, links_to=None):
    """What the Floor lacks of what HX Edit would put there: {gear: {now, floor} or None, slots: [capture slots whose
    picture needs a send], links: [capture slots whose picture is on the Floor but not shown there yet: a look, Apply
    now], set: {floor, of, older} when the Floor lacks this PC's capture picture set, scenes: [new scene ids] (or a count
    when the Floor keeps only their hash), unknown: [parts the Floor's side does not say]}.
    links_to: the short hashes of the pictures a look can link (linkable: this PC's record); None: those of the set."""
    out = {'gear': None, 'slots': [], 'links': [], 'set': None, 'scenes': [], 'unknown': []}
    floor = floor if isinstance(floor, dict) else {}
    gear = floor.get('gear')
    if isinstance(gear, dict):
        mine, theirs = now['gear']['overlay'], gear.get('overlay')
        key = lambda o: (o.get('id'), o.get('variant')) if isinstance(o, dict) else None
        if key(mine) != key(theirs):
            out['gear'] = {'now': mine['variant'] if mine else '3d', 'floor': theirs.get('variant', 'named') if isinstance(theirs, dict) else '3d'}
    else:
        out['unknown'].append('gear')
    captures = floor.get('captures')
    # (a manifest back-filled from the store header keeps the captures' count without their hashes: no claim either way)
    hashless = isinstance(captures, dict) and not captures.get('slots') and (captures.get('count') or 0) > 0
    if isinstance(captures, dict) and isinstance(captures.get('slots'), dict) and not hashless:
        kept = captures['slots']
        order = lambda k: int(k) if str(k).isdigit() else 0
        mine, theirs = now['captures'].get('set'), captures.get('set')
        whole = isinstance(mine, dict) and isinstance(theirs, dict) and theirs.get('ids_sha') == mine.get('ids_sha') and \
            theirs.get('version', mine.get('version')) == mine.get('version')
        if isinstance(mine, dict) and not whole:   # (Floors sent before the set: the pictures of the slots then in use)
            out['set'] = {'floor': theirs.get('count') if isinstance(theirs, dict) else len({sha for sha in kept.values() if sha}),
                          'of': mine.get('count'), 'older': isinstance(theirs, dict)}
        # (with the whole set there, a slot whose picture the Floor has is a look: linked, or linked by Apply now)
        mapped = set(now['captures'].get('map') or {})
        can = lambda k, sha: whole and (sha in links_to if links_to is not None else k in mapped)
        # (a slot the Floor's side has without a hash, its picture unreadable when it was sent: no claim either way)
        blind = [k for k in now['captures']['slots'] if k in kept and not kept[k]]
        changed = [k for k, sha in now['captures']['slots'].items() if k not in blind and kept.get(k) != sha]
        out['links'] = sorted((k for k in changed if can(k, now['captures']['slots'][k])), key=order)
        out['slots'] = sorted((k for k in changed if k not in out['links']), key=order)
        if blind:
            out['unknown'].append('captures')
    else:
        out['unknown'].append('captures')
    scenes = floor.get('scenes')
    if isinstance(scenes, dict) and isinstance(scenes.get('ids'), list):
        out['scenes'] = [i for i in now['scenes']['ids'] if i not in scenes['ids']]
    elif isinstance(scenes, dict) and scenes.get('ids_sha'):
        out['scenes'] = [] if scenes['ids_sha'] == now['scenes']['ids_sha'] else max(1, now['scenes']['count'] - (scenes.get('count') or 0))
    else:
        out['unknown'].append('scenes')
    return out


def unsent(sent, store, settings=None):
    """What the look chosen here needs that the last send from this PC did not put on the Floor (compare's structure:
    changed capture slots, the gear pictures, new scenes). Only Send to Floor puts pictures there."""
    return compare(packs_now(store, settings), record_packs(sent))


# -- reading the Floor (floor_look.py status), kept in floor-seen.json

WHYS = ('not-connected', 'unsupported', 'busy', 'no-developer-file', 'error')


def seen_from_status(event, when=None):
    """THE one place that knows the Floor tool's answer (floor_look.py status --json, or a send's "done"; the shapes are in
    hx-unbound-floor #47 and its docs/PICTURE_STORE.md): a reading {at, ok: True, via, store (True | False | None: not
    read), pictures, backgrounds, matches_record, partial, manifest (only an "ok" one), manifest_state, firmware: {artPacks,
    names, version}}, or {at, ok: False, why: "not-connected" | "unsupported" | "busy" | "error", message, firmware}.
    "unsupported": a Floor answered whose firmware cannot say what pictures it has (firmware.artPacks false).
    firmware.artPacks None: Floor tools from before #47 say nothing of the firmware ("Can't tell")."""
    when = time.time() if when is None else when
    event = event if isinstance(event, dict) else {}
    given = event.get('firmware')
    firmware = {'artPacks': given.get('artPacks') if isinstance(given.get('artPacks'), bool) else None,
                'names': given.get('names') if given.get('names') in ('helix', 'real') else None,
                'version': given.get('version') if isinstance(given.get('version'), int) else None} \
        if isinstance(given, dict) else {'artPacks': None, 'names': None, 'version': None} if event.get('event') == 'status'         else None                               # (a send's "done" or a failed reading says nothing: save_seen keeps the last)
    if event.get('event') in ('status', 'done'):
        if firmware and firmware['artPacks'] is False:
            return {'at': when, 'ok': False, 'why': 'unsupported', 'message': event.get('message') or '', 'firmware': firmware}
        done = event.get('event') == 'done'
        state = event.get('manifest_state')
        manifest = event.get('manifest') if isinstance(event.get('manifest'), dict) and state in (None, 'ok') else None
        store = event.get('store')
        store = True if done or manifest else store if isinstance(store, bool) else None
        return {'at': when, 'ok': True, 'via': event.get('via'), 'store': store,
                'pictures': event.get('pictures'), 'backgrounds': event.get('backgrounds'),
                'matches_record': True if done else bool(event.get('matches_record')), 'partial': bool(event.get('partial')),
                'manifest': manifest, 'manifest_state': state if isinstance(state, str) else ('ok' if manifest else None),
                # (the manifest checked against the store header: the eMMC way, or a send that just wrote both)
                'verified': True if done else event.get('verified') is True, 'firmware': firmware}
    words = str(event.get('message') or '')
    why = event.get('why')
    if why not in WHYS:                         # (Floor tools from before #47: no "why", so the words say it)
        code, low = str(event.get('code') or ''), words.lower()
        if code == 'unsupported' or 'unsupported' in low or 'does not answer' in low:
            why = 'unsupported'
        elif code == 'busy' or event.get('busy') or 'cannot claim' in low or 'in use' in low:
            why = 'busy'
        elif code == 'not-connected' or any(w in low for w in ('no floor', 'not found', 'not connected', 'no device', 'no helix')):
            why = 'not-connected'
        else:
            why = 'error'
    if why == 'no-developer-file':              # (status never needs it; only a back-fill does)
        why = 'error'
    if why == 'unsupported' and firmware is None:
        firmware = {'artPacks': False, 'names': None, 'version': None}
    return {'at': when, 'ok': False, 'why': why, 'message': words, 'firmware': firmware}


def load_seen(folder=None):
    try:
        seen = json.loads(((Path(folder) if folder else library_folder()) / SEEN_FILE).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return seen if isinstance(seen, dict) and isinstance(seen.get('at'), (int, float)) else None


def save_seen(seen, folder=None):
    """Keep a reading. One that says nothing of the firmware (a send's "done", a Floor not connected) keeps the last
    reading's firmware facts: the firmware does not change while HX Edit runs."""
    if isinstance(seen, dict) and seen.get('firmware') is None:
        before = load_seen(folder)
        seen = dict(seen, firmware=before.get('firmware') if before else None)
    path = (Path(folder) if folder else library_folder()) / SEEN_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(seen, indent=1) + '\n', encoding='utf-8')


def can_read(settings=None):
    """The Floor tools and the USB packages are here: status needs only these (the firmware's identify query, else one
    peek window; no developer file since hx-unbound-floor #47)."""
    missing = readiness(settings)[1]
    return not any('Floor tools' in m or 'USB packages' in m for m in missing)


def status_command(record, settings=None):
    """floor_look.py status. Without a record here, --full: the eMMC too, so the Floor's manifest is checked against its
    store header ("verified") and floor-sent.json can be rebuilt from it (record_from_floor)."""
    root = tools_root(settings)
    if not root:
        raise SendError('The Floor tools are not there: run setup.ps1 again.')
    full = [] if Path(str(record)).is_file() else ['--full']
    return [str(python()), str(root / 'helix-floor' / 'floor' / 'auto' / 'floor_look.py'), 'status', '--record', str(record),
            *full, '--json']


def read_floor(folder=None, settings=None, timeout=6):
    """Read what the Floor holds (floor_look.py status), keep it in floor-seen.json and return it. Only while HX Edit
    does not hold the link (the launcher's start and close; the send window). None, keeping the last reading, when the
    tools cannot read here or the Floor took longer than `timeout` (the launch never waits for it)."""
    settings = _settings() if settings is None else settings
    if not can_read(settings):
        return None
    _, sent_path, _ = paths(folder)
    event = run_tool('status', None, sent_path, settings=settings, timeout=timeout, command=status_command(sent_path, settings))
    if event.get('timeout'):
        return None
    return keep_reading(event, folder)


def keep_reading(event, folder=None):
    """A status line kept as the reading (floor-seen.json); with no record here, one rebuilt from the Floor's manifest."""
    seen = seen_from_status(event)
    save_seen(seen, folder)
    adopt_floor_record(seen, folder)
    return seen


# -- a Floor this PC did not send: its record rebuilt from the Floor's own manifest
#
# floor_look.py look (Apply now, and a look change at start or close) needs floor-sent.json: "format" 1, "cutout" true (the
# gear pictures see-through), "pictures_sha" (the store header it checks before writing a byte) and "scenes" in send order
# (a look names a scene by its place in that list; the header's background count must be its length). A send's manifest
# keeps all four (store.cutout, pictures_sha, packs.scenes.ids). The rest of a send's record ("plan" and
# "sectors_a_picture" for resuming that send, "nam" and "models_dir": this PC's paths) only that send can know, and look
# and status never read them. The packs (gear, the capture slots' hashes, scenes, names, by) are the manifest's, so the
# record claims nothing a reading of the Floor would not.

def record_from_floor(seen):
    """floor-sent.json from a reading whose manifest was checked against the store header: (record, None), or (None, why
    not, in words)."""
    if not (isinstance(seen, dict) and seen.get('ok') and seen.get('manifest_state') == 'ok' and isinstance(seen.get('manifest'), dict)):
        return None, 'no manifest was read'
    if seen.get('verified') is not True:
        return None, 'the manifest was not checked against the store header (status --full)'
    man = seen['manifest']
    store = man.get('store') if isinstance(man.get('store'), dict) else {}
    packs = man.get('packs') if isinstance(man.get('packs'), dict) else {}
    scenes = packs.get('scenes') if isinstance(packs.get('scenes'), dict) else {}
    ids = scenes.get('ids')
    sha = man.get('pictures_sha')
    if not isinstance(sha, str) or len(sha) != 64:
        return None, 'the manifest has no pictures_sha'
    if store.get('cutout') is not True:
        return None, 'the pictures were not sent see-through, for live looks (store.cutout)'
    if not isinstance(ids, list) or not ids or not all(isinstance(i, str) and i for i in ids):
        return None, 'the manifest keeps no scene names, only their count (packs.scenes.ids)'
    if scenes.get('ids_sha') and _ids_sha(ids) != scenes['ids_sha']:
        return None, 'the scene names do not match their hash'
    header = seen.get('backgrounds')                # (the store header's own count, read with the manifest)
    counts = {len(ids), store.get('backgrounds'), header if isinstance(header, int) else len(ids)}
    if len(counts) != 1:
        return None, 'the scene names are not as many as the backgrounds in the store'
    record = {'format': 1, 'from_floor': True, 'written': man.get('written'), 'read_at': seen.get('at'),
              'pictures_sha': sha, 'pictures': store.get('pictures'), 'size': store.get('size'), 'look_a': store.get('look_a'),
              'icons': store.get('icons'), 'cutout': True, 'scenes': list(ids),
              'packs': dict(packs, names=man.get('names'), by=man.get('by'))}
    return record, None


def adopt_floor_record(seen, folder=None):
    """With no floor-sent.json here, write the one record_from_floor makes; never over an existing record (a send from
    this PC, or one rebuilt before). The record, or None."""
    _, sent_path, _ = paths(folder)
    if sent_path.exists():
        return None
    record, _ = record_from_floor(seen)
    if record is None:
        return None
    sent_path.parent.mkdir(parents=True, exist_ok=True)
    temp = sent_path.with_name(sent_path.name + '.floor')
    temp.write_text(json.dumps(record, indent=1) + '\n', encoding='utf-8')
    try:
        os.link(temp, sent_path)                  # (whole or not at all, and never over a record that came meanwhile)
    except FileExistsError:
        return None
    except OSError:
        if sent_path.exists():
            return None
        os.replace(temp, sent_path)
    finally:
        temp.unlink(missing_ok=True)
    return record


def note_send(event, folder=None):
    """A send finished (the window's "done"): the Floor holds what was sent. Kept as a reading, with the manifest when
    the tool reported one."""
    if isinstance(event, dict) and event.get('event') == 'done':
        save_seen(seen_from_status(event), folder)
        note_restart(folder)            # (the firmware reads the store's headers once: the new pictures show after a restart)


def _restart_path(folder=None):
    return paths(folder)[0].parent / RESTART_FILE


def note_restart(folder=None):
    """The Floor holds pictures it shows only after a restart: Art packs says "Restart your Floor" until it does."""
    try:
        _restart_path(folder).write_text(json.dumps({'at': time.time()}), encoding='utf-8')
    except OSError:
        pass


def restart_due(folder=None):
    return _restart_path(folder).is_file()


def floor_restarted(folder=None):
    """The Floor restarted (it left USB while HX Edit Unbound ran: turned off), or the player said they did: the note goes.
    True when there was one."""
    try:
        _restart_path(folder).unlink()
        return True
    except OSError:
        return False


def floor_side(seen, sent, launched_at=None):
    """What the Floor holds, from the best source: {source: "read" (a reading: exact) | "record" (this PC's last send,
    no reading) | "unknown" (pictures on it, from elsewhere) | "none", packs, store, read_at, fresh (read at this
    start), why (the last reading's failure), names (the firmware's: "helix" | "real" | None)}."""
    launched_at = LAUNCHED_AT if launched_at is None else launched_at
    at = seen.get('at') if seen else None
    base = {'read_at': at, 'fresh': bool(at and at >= launched_at - 120), 'why': None, 'names': None, 'store': None}
    if seen and seen.get('ok'):
        base.update(names=(seen.get('firmware') or {}).get('names'), store=seen.get('store'))
        if seen.get('store') is False:
            return dict(base, source='read', packs={'gear': {'base': '3d', 'overlay': None}, 'captures': {'count': 0, 'slots': {}},
                                                    'scenes': {'count': 0, 'ids': []}})
        manifest = seen.get('manifest')
        if isinstance(manifest, dict):
            return dict(base, source='read', packs=manifest.get('packs') if isinstance(manifest.get('packs'), dict) else manifest)
        if seen.get('matches_record') and sent:
            return dict(base, source='read', packs=record_packs(sent))
        if seen.get('store') is None and sent:      # (the store not read: this PC's last send stands in, said so)
            return dict(base, source='record', packs=record_packs(sent))
        return dict(base, source='unknown', packs=None)
    base['why'] = seen.get('why') if seen else None
    if sent:
        return dict(base, source='record', packs=record_packs(sent))
    return dict(base, source='none', packs=None)


def _pc_cell(variant, have, art):
    size = ART_FILES[variant][2]
    if art and art.get('variant') == variant:
        if art.get('running'):
            return {'state': 'unpacking' if art.get('phase') == 'unzipping' else 'downloading',
                    'done': art.get('done') or 0, 'total': art.get('total') or size}
        if art.get('error'):
            return {'state': 'failed', 'error': art['error'], 'size': size}
    if have.get(variant):
        folder = ART_DIR / variant
        try:
            when = time.strftime('%Y-%m-%d', time.localtime(folder.stat().st_mtime))
        except OSError:
            when = None
        return {'state': 'installed', 'date': when, 'size': size}
    return {'state': 'not-downloaded', 'size': size}


def _capture_cell(folder, art):
    """The capture picture set on this PC (the Gear art for captures row): installed (its folder's date) or the download's
    cell (not-downloaded / downloading / unpacking / failed) for nam-gear-art."""
    size = CAPTURE_FILE[2]
    if art and art.get('variant') == 'captures':
        if art.get('running'):
            return {'state': 'unpacking' if art.get('phase') == 'unzipping' else 'downloading',
                    'done': art.get('done') or 0, 'total': art.get('total') or size}
        if art.get('error') and folder is None:
            return {'state': 'failed', 'error': art['error'], 'size': size}
    if folder is None:
        return {'state': 'not-downloaded', 'size': size}
    try:
        when = time.strftime('%Y-%m-%d', time.localtime(Path(folder).stat().st_mtime))
    except OSError:
        when = None
    return {'state': 'installed', 'date': when, 'size': size, 'count': sum(1 for _ in Path(folder).glob('*.png'))}


def _capture_set_floor(captures, ours):
    """The Floor's capture picture set, against this editor's (ours: {count, ids_sha, version}): {state: "on", count} for
    the same set; {state: "not-on", have, of, older} for an older set, or for a Floor sent before the set (the pictures of
    the slots then in use: their distinct hashes); None when the Floor's side does not say."""
    if not isinstance(captures, dict):
        return None
    theirs = captures.get('set')
    if isinstance(theirs, dict):
        if theirs.get('ids_sha') == ours['ids_sha'] and theirs.get('version', ours['version']) == ours['version']:
            return {'state': 'on', 'count': theirs.get('count') or ours['count']}
        return {'state': 'not-on', 'have': theirs.get('count'), 'of': ours['count'], 'older': True}
    kept = captures.get('slots') if isinstance(captures.get('slots'), dict) else {}
    if not kept and (captures.get('count') or 0) > 0:
        return None                                 # (a count without hashes: back-filled from the store header)
    return {'state': 'not-on', 'have': len({sha for sha in kept.values() if sha}), 'of': ours['count'], 'older': False}


def packs_state(library, memory, settings=None, art=None, launched_at=None):
    """The Art packs tab and the chip in Floor look's other tabs, as data (floor_packs.js has the words): {choice,
    rows: [{id, in_use, pc, floor}], floor: floor_side's, headline: {key, ...}, chip: {key, tone, ...} or None, notes,
    pending, partial, ready, missing, connection, art}."""
    settings = _settings() if settings is None else settings
    from nam_catalog import gear_choice
    folder = getattr(library, 'folder', None)
    _, sent_path, look_path = paths(folder)
    try:
        sent = json.loads(sent_path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        sent = None
    sent = sent if isinstance(sent, dict) else None
    store = store_contents(library, memory, settings)
    now = packs_now(store, settings)
    seen = load_seen(folder)
    side = floor_side(seen, sent, launched_at)
    told = _read(look_path) or {}
    floor_packs = side['packs']
    # (a look links only from a record of a send with the set: a Floor read but not sent from here needs one send)
    diff = compare(now, floor_packs, linkable(sent)) if floor_packs is not None else None
    # (without the full-size capture pictures this PC's are the small icons, which no send takes: no comparison either way)
    set_here = capture_art(settings)
    no_capture_art = bool(now['captures']['count']) and set_here is None
    if diff is not None and no_capture_art:
        diff['slots'], diff['links'] = [], []
        if 'captures' not in diff['unknown']:
            diff['unknown'].append('captures')
    choice = gear_choice(settings)
    want = choice.split('-', 1)[1] if choice in ('real-named', 'real-plain') else None
    have = pack_state(settings)
    ready, missing = readiness(settings)
    # (Floor tools older than this editor count as none: the page's own words say to run setup.ps1 again, which updates them)
    tools = tools_current(settings) and hx_edit_res() is not None and not any('USB packages' in m for m in missing)
    partial = Path(str(sent_path) + '.partial').is_file()
    pending, said = False, None
    if sent:
        current = look_hash(store, sent)
        pending = told.get('look') != current
        # (the Floor answered that this look's capture pictures are not on it: one send, said calmly, not tried again)
        said = told['missing']['slots'] if isinstance(told.get('missing'), dict) and told['missing'].get('hash') == current \
            and pending else None
    known = side['source'] in ('read', 'record')
    stale = side['source'] == 'record'
    floor_gear = (side['packs'] or {}).get('gear') if known else None
    floor_overlay = floor_gear.get('overlay') if isinstance(floor_gear, dict) else None

    def floor_cell(on, **more):
        if not known or (isinstance(more.get('unknown'), bool) and more.pop('unknown')):
            return {'state': 'unknown'}
        more.pop('unknown', None)
        if partial:
            return {'state': 'partial', 'stale': stale}
        return dict(more, state='on' if on else 'not-on', stale=stale)

    rows = []
    for variant in ('named', 'plain'):
        rows.append({'id': 'real-' + variant, 'kind': 'gear', 'group': 'helix', 'in_use': want == variant, 'pc': _pc_cell(variant, have, art),
                     'floor': floor_cell(isinstance(floor_overlay, dict) and floor_overlay.get('variant', 'named') == variant,
                                         unknown=not isinstance(floor_gear, dict), showing=True,
                                         count=floor_overlay.get('count') if isinstance(floor_overlay, dict) else None)})
    rows.append({'id': '3d', 'kind': 'gear', 'group': 'helix', 'in_use': want is None, 'pc': {'state': 'built-in'},
                 'floor': floor_cell(side['store'] is not False, unknown=not isinstance(floor_gear, dict),
                                     showing=floor_overlay is None, count=(sent or {}).get('pictures'))})
    slots = (diff or {}).get('slots') or []
    links = [] if said is not None else (diff or {}).get('links') or []
    import capture_icons
    ours = {'count': len(capture_icons.known_icons()), 'ids_sha': _ids_sha(capture_icons.known_icons()), 'version': CAPTURE_VERSION}
    set_floor = _capture_set_floor((side['packs'] or {}).get('captures') if known else None, ours)
    # This PC's NAM captures against the Floor ("mine"): no row of their own; the capture set's Floor cell says how many
    # are linked (a pack row for the pictures, "mine" for which of them the captures show)
    mine = dict(floor_cell(not slots and not links and not said, unknown='captures' in ((diff or {}).get('unknown') or [])),
                count=now['captures']['count'], slots=slots, links=links, linked=set_floor is not None and set_floor['state'] == 'on')
    if said is not None and mine['state'] == 'not-on':
        mine['needs_send'] = said
    if no_capture_art and known and mine['state'] == 'unknown':
        mine['why'] = 'no-art'
    set_cell = floor_cell(set_floor is not None and set_floor['state'] == 'on', unknown=set_floor is None,
                          **{k: v for k, v in (set_floor or {}).items() if k != 'state'})
    # (the Floor itself said a picture of the set is not on it, for a slot of this look that shows one: then it does not
    # hold the whole set, whatever its manifest says, and how many it does hold is not known here: said so, never "108 on
    # the Floor". A picture of one's own that still needs a send says nothing of the set. set_short carries this to the
    # page, so the rule is here only)
    of_set = slot_map(store)
    if any(slot in of_set for slot in mine.get('needs_send') or []):
        mine['set_short'] = True
        if set_cell['state'] == 'on':
            set_cell = dict(set_cell, state='not-on', have=None, of=ours['count'], older=False)
    # (group "captures": the packs for NAM captures; more of them later, e.g. real-name packs by brand, are rows of it)
    rows.append({'id': 'capture-set', 'kind': 'set', 'group': 'captures', 'in_use': bool(now['captures']['count']),
                 'count': ours['count'], 'pc': _capture_cell(set_here, art), 'floor': set_cell, 'mine': mine})
    new = (diff or {}).get('scenes') or []
    rows.append({'id': 'scenes', 'kind': 'scenes', 'group': 'backgrounds', 'in_use': True, 'pc': {'state': 'built-in', 'count': now['scenes']['count']},
                 'floor': dict(floor_cell(not new, unknown='scenes' in ((diff or {}).get('unknown') or [])),
                               new=len(new) if isinstance(new, list) else new, count=now['scenes']['count'])})
    if side['store'] is False:                       # (read: no picture store at all)
        for row in rows:
            row['floor'] = {'state': 'not-on'}

    # The one sentence and its one button (floor_packs.js words each key)
    names_now = 'helix' if choice == 'helix-3d' else 'real'
    names_off = side['names'] is not None and side['names'] != names_now
    behind = {'slots': slots, 'scenes': len(new) if isinstance(new, list) else new, 'set': (diff or {}).get('set')}
    if not tools:
        headline = {'key': 'no-tools'}
    elif side['why'] == 'unsupported':
        headline = {'key': 'unsupported'}
    elif side['why'] == 'not-connected':
        headline = {'key': 'not-connected', 'record': stale}
    elif partial:
        headline = {'key': 'partial'}
    elif want and not have.get(want):
        headline = {'key': 'need-download', 'variant': want}
    elif no_capture_art:
        headline = {'key': 'need-captures', 'count': now['captures']['count']}
    elif side['source'] == 'unknown':
        headline = {'key': 'unknown'}
    elif side['source'] == 'none':
        headline = {'key': 'never-read', 'why': side['why']}
    elif side['store'] is False:
        headline = {'key': 'no-store'}
    elif diff and diff['gear'] and diff['gear']['now'] == '3d':
        headline = {'key': 'floor-ahead', 'floor': diff['gear']['floor']}
    elif diff and diff['gear']:
        headline = dict(diff['gear'], key='gear-behind', **behind)
    elif diff and diff.get('set'):              # (a Floor sent before the whole capture set: once, then looks)
        headline = dict(behind, key='set-missing', **diff['set'])
    elif diff and (slots or new):
        headline = dict(behind, key='pictures-behind')
    elif said is not None:
        headline = {'key': 'needs-send', 'slots': said}
    elif names_off:
        headline = {'key': 'names', 'floor': side['names']}
    else:
        headline = {'key': 'in-step'}
    if links and headline['key'] in ('in-step', 'names'):
        # (a capture whose picture the Floor holds: linked by the look that goes at close or the next start, by itself.
        # Nothing to do, so nothing to warn about: said calmly, with "or now" for whoever wants it at once)
        headline['links'] = links
    headline.update(source=side['source'], read_at=side['read_at'], fresh=side['fresh'])
    notes = ['names'] if names_off and headline['key'] != 'names' else []

    key = headline['key']
    if key == 'no-tools':
        chip = None
    elif key in ('unsupported', 'not-connected', 'never-read'):
        chip = {'key': key, 'tone': 'off'}
    elif key == 'partial':
        chip = {'key': 'stopped', 'tone': 'wait'}
    elif key == 'needs-send':
        chip = {'key': 'needs-send', 'tone': 'wait', 'slots': said}
    elif links and key in ('in-step', 'names'):
        chip = {'key': 'linking', 'tone': 'ok', 'links': links}
    elif pending and not new:
        chip = {'key': 'look', 'tone': 'wait', 'first': first_look(sent_path, look_path)}
    elif key in ('need-download', 'need-captures', 'unknown', 'no-store', 'floor-ahead', 'gear-behind', 'set-missing', 'pictures-behind'):
        chip = dict(behind, key='behind', tone='wait', why=key)
    else:
        chip = {'key': 'in-step', 'tone': 'ok', 'source': side['source']}
    # (a record rebuilt from the Floor's manifest stands in as "last read from the Floor", never "sent from this PC")
    from_floor = bool(sent and sent.get('from_floor'))
    if chip and chip['key'] == 'in-step' and from_floor and side['source'] == 'record':
        chip['from_floor'] = True
    return {'choice': choice, 'rows': rows,
            'floor': dict({k: side[k] for k in ('source', 'read_at', 'fresh', 'why', 'names', 'store')}, sent_at=(sent or {}).get('written'),
                          from_floor=from_floor, sent_read_at=(sent or {}).get('read_at') if from_floor else None),
            'headline': headline, 'chip': chip, 'notes': notes, 'pending': pending, 'partial': partial,
            'ready': ready, 'missing': missing, 'can_send': ready or missing == [LIVE_MISSING],
            'captures_ready': not no_capture_art,
            # (a finished send the Floor shows only after a restart: a calm note until it restarts)
            'restart': restart_due(folder) and not partial,
            'sends': {'overlay': now['gear']['overlay'], 'scenes': now['scenes']['count'],
                      'captures': (now['captures'].get('set') or {}).get('count') or now['captures']['count'],
                      'minutes': send_minutes(send_bytes(store))},
            'connection': {'tools': tools_current(settings),'live': bool(live_json(settings)), 'hx_edit': hx_edit_res() is not None,
                           'usb': not any('USB packages' in m for m in missing), 'can_read': can_read(settings),
                           'last': None if side['read_at'] is None else {'at': side['read_at'], 'why': side['why'],
                                                                         'via': (seen or {}).get('via'),
                                                                         'manifest': (seen or {}).get('manifest_state')},
                           # (the firmware, as the last reading said: artPacks None = Floor tools too old to say)
                           'firmware': (seen or {}).get('firmware') if seen else None},
            'art': art}


# ---- Send to Floor / Apply now: hand over to the window ------------------------------------------------------------------

def start_window(kind, library, memory, relaunch, settings=None):
    """kind "send": write the file (with the models folder) and start the send window; "apply": the look only; "check":
    read the Floor again (Art packs' Check the Floor again). The window waits for HX Edit to close, does the work, and
    opens HX Edit Unbound again with `relaunch` (the launcher's own command line). The window's process."""
    settings = _settings() if settings is None else settings
    ready, missing = readiness(settings)
    if kind == 'check' and not can_read(settings):
        raise SendError('Missing: ' + '; '.join(m for m in missing if 'Floor tools' in m or 'USB packages' in m) + '.')
    if kind != 'check' and not ready and missing != [LIVE_MISSING]:    # (the window asks for that one)
        raise SendError('Missing: ' + '; '.join(missing) + '.')
    _, sent_path, _ = paths(getattr(library, 'folder', None))
    if kind == 'apply' and not sent_path.is_file():
        raise SendError('Nothing has been sent to the Floor from here yet: Send to Floor first.')
    if kind == 'send' and capture_art(settings) is None and \
            any(True for _, _, content in (memory.slots() if memory else []) if content):
        raise SendError(NO_CAPTURE_ART)
    store_path, _ = write_store(library, memory, settings, with_models=kind == 'send')
    window = HERE / 'floor_send_window.pyw'
    exe = Path(sys.executable)
    windowed = exe.with_name('pythonw.exe') if exe.with_name('pythonw.exe').is_file() else exe
    flags = getattr(subprocess, 'DETACHED_PROCESS', 0) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
    return subprocess.Popen([str(windowed), str(window), '--store', str(store_path), '--record', str(sent_path),
                             '--relaunch', json.dumps(relaunch or []), *({'apply': ['--apply'], 'check': ['--check']}.get(kind, []))],
                            cwd=str(HERE), creationflags=flags, close_fds=True)


def close_hx_edit():
    """Ask HX Edit's main window to close, as its own close button does (it asks about unsaved changes itself)."""
    if os.name != 'nt':
        return False
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    buffer = ctypes.create_unicode_buffer(256)
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        if user32.IsWindowVisible(hwnd) and not user32.GetWindow(hwnd, 4):       # GW_OWNER: top level
            user32.GetWindowTextW(hwnd, buffer, 256)
            if buffer.value.startswith(('HX Edit - ', 'HX Edit Unbound - ')) or buffer.value in ('HX Edit', 'HX Edit Unbound'):
                found.append(hwnd)
        return True
    user32.EnumWindows(visit, 0)
    for hwnd in found:
        user32.PostMessageW(hwnd, 0x0010, 0, 0)                                    # WM_CLOSE
    return bool(found)


# ---- Art packs' actions (the classic Floor look page and the Workbench's Floor look) -----------------

def relaunch_command():
    """The launcher's own command line, to open HX Edit Unbound again after the send window's work."""
    return [sys.executable, os.path.abspath(sys.argv[0]), *sys.argv[1:]] if sys.argv and sys.argv[0] else []


class FloorActions:
    """What Art packs does, for either page: its state (floor_state plus the art download), Send to
    Floor / Apply now (the send window, then HX Edit closes), and the real-gear download. Each page routes the answers
    its own way: say(words, busy) for its status line, post(art) for a download's progress (called on the download's
    thread; the page's own thread then hands it to art_event)."""

    def __init__(self, library, memory_of=None, say=None, post=None, relaunch=None, settings=None, close_after=1.5):
        self.library = library
        # (the Floor's slots as this PC remembers them: a FloorMemory for the library's folder, made when it is needed)
        self.memory_of = memory_of or (lambda: _memory(library))
        self.say = say or (lambda words, busy=False: None)
        self.post = post or (lambda art: self.art_event(art))
        self.relaunch = relaunch
        self.settings = settings          # (tests: the settings to use; None reads settings.json each time)
        self.close_after = close_after
        self.art = None                   # {variant, done, total, phase, running, stop, count?, error?}
        self.base = None                  # the last floor_state (state() refreshes it; art_event reuses it)

    def state(self, fresh=True):
        """Art packs' state (packs_state, with the download's progress), or the last one with only the download new."""
        art = {k: v for k, v in self.art.items() if k != 'stop'} if self.art else None
        if fresh or self.base is None:
            try:
                self.base = packs_state(self.library, self.memory_of(), self.settings, art)
            except (OSError, ValueError, SendError) as error:
                self.base = {'error': str(error), 'rows': [], 'headline': {'key': 'error', 'message': str(error)}, 'chip': None,
                             'ready': False, 'missing': [], 'pending': False, 'art': art}
            return dict(self.base)
        base = dict(self.base, art=art)
        if art and base.get('rows'):                 # (only the download's row moves between full readings)
            have = pack_state(self.settings)
            base['rows'] = [dict(row, pc=_pc_cell(row['id'][5:], have, art)) if row['id'] in ('real-named', 'real-plain') else
                            dict(row, pc=_capture_cell(capture_art(self.settings), art))
                            if row['id'] == 'capture-set' and art.get('variant') == 'captures' else row
                            for row in base['rows']]
        return base

    def use(self, choice):
        """Show gear as: names and pictures in one choice (nam_catalog.save_gear_choice). True when it was kept."""
        from nam_catalog import save_gear_choice
        if self.settings is not None:              # (tests: no settings file)
            from nam_catalog import GEAR_CHOICES
            if choice not in GEAR_CHOICES:
                return False
            self.settings.update(showGearAs=choice, realNames=choice != 'helix-3d')
            return True
        return save_gear_choice(choice)

    def hand_over(self, kind):
        """Send to Floor ("send") or Apply now ("apply"): the send window starts and HX Edit closes a moment later (it
        asks about unsaved changes itself). True when the window started."""
        if kind not in ('send', 'apply', 'check'):
            return False
        try:
            start_window(kind, self.library, self.memory_of(), relaunch_command() if self.relaunch is None else self.relaunch,
                         self.settings)
        except (SendError, OSError, ValueError) as error:
            self.say(f'Floor: {error}')
            return False
        global HANDED_OVER
        HANDED_OVER = True
        self.say({'send': 'Sending to the Floor in its own window. HX Edit closes now and opens again when it is done.',
                  'apply': 'Putting the look on the Floor. HX Edit closes now and opens again in a moment.',
                  'check': 'Reading your Floor. HX Edit closes now and opens again in a moment.'}[kind])
        if self.close_after is not None:
            threading.Timer(self.close_after, close_hx_edit).start()
        return True

    def restarted(self):
        """Art packs' "Done" on its "Restart your Floor" note: the player turned the Floor off and on."""
        return floor_restarted(getattr(self.library, 'folder', None))

    def art_get(self, variant, download=None):
        """Get real-gear pictures ("named", "plain") or the full-size capture pictures ("captures"): the pack downloads on
        its own thread. False when one is already downloading or the variant is unknown."""
        if (variant not in ART_FILES and variant != 'captures') or (self.art and self.art.get('running')):
            return False
        stop = threading.Event()
        size = CAPTURE_FILE[2] if variant == 'captures' else ART_FILES[variant][2]
        self.art = {'variant': variant, 'done': 0, 'total': size, 'phase': 'download', 'running': True, 'stop': stop}
        if download is None:
            download = (lambda _, progress, stop: download_captures(progress, stop)) if variant == 'captures' else download_pack

        def run():
            def progress(done, total, phase='download'):
                self.post({'done': done, 'total': total, 'phase': phase, 'running': True})
            try:
                folder, count = download(variant, progress, stop)
                self.post({'running': False, 'count': count, 'folder': str(folder)})
            except (SendError, OSError, ValueError) as error:
                self.post({'running': False, 'error': str(error)})
        threading.Thread(target=run, daemon=True).start()
        self.say(f'Downloading {self.art_words()} ({size / 1e6:.0f} MB) …', True)
        return True

    def art_words(self):
        return 'Gear art for captures' if (self.art or {}).get('variant') == 'captures' else 'the real-gear pictures'

    def art_stop(self):
        if self.art and self.art.get('running'):
            self.art['stop'].set()
            return True
        return False

    def art_event(self, art):
        """A download's progress or end (from post): kept for state(), and said on the status line. The words said."""
        if self.art is None or not isinstance(art, dict):
            return None
        self.art.update(art)
        if art.get('running'):
            mb = (art.get('done') or 0) / 1e6
            words, busy = (f'Unzipping {self.art_words()} …' if art.get('phase') == 'unzipping' else
                           f'Downloading {self.art_words()}: {mb:.0f} of {(art.get("total") or 0) / 1e6:.0f} MB'), True
        elif art.get('error'):
            words, busy = art['error'], False
        else:
            what = self.art_words()
            words, busy = f'{what[0].upper()}{what[1:]} ready ({art.get("count")} pictures). Update your Floor puts them on the Floor.', False
        self.say(words, busy)
        return words


def _memory(library):
    from floor_memory import FloorMemory
    return FloorMemory(library.folder)
