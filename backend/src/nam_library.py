"""NAM captures kept on this PC: original .nam files plus a small JSON catalog."""

from datetime import date
from hashlib import sha256
from html import escape
import json
import os
from pathlib import Path
import re
import shutil
from string import Template
from threading import Lock

import base64
import capture_icons
from capture_icons import UPLOADED, icon_for, known_icons, pick as pick_icon, picker_groups, small_data_uri
from nam_convert import IR_NAME_LIMIT, ascii_name, keep_end


FOLDER = Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'HX Edit NAM' / 'NAM Library'
PAGE = Path(__file__).with_name('library_card.html')
FLOOR_PACKS = Path(__file__).with_name('floor_packs.js')
GEARS = {'amp': 'Amp', 'amp-cab': 'Amp + cab', 'pedal': 'Pedal', 'preamp': 'Preamp',
         'cab': 'Cab capture', 'studio': 'Studio', 'outboard': 'Outboard', 'experimental': 'Experimental',
         'space': 'Space', 'pedal-amp': 'Pedal + amp', 'amp-pedal-cab': 'Pedal + amp + cab', '': 'Unsorted'}
INSTRUMENTS = {'guitar': 'Guitar', 'bass': 'Bass', 'any': 'Both'}   # 'any' is shown as Both
# Optimized versions of one capture (PRODUCT-VISION "Optimize: versions of one capture"): kept next to
# the original as <identity>.<key><ext>, recorded under the original's catalog entry; the original is
# never replaced. key -> (chip label, file type, the Floor block that plays it)
VERSIONS = {'pedal': ('Pedal', '.wav', 'NAM Pedal'), 'light16': ('Light', '.nam', 'NAM Lite 16'),
            'light14': ('Lighter', '.nam', 'NAM Lite 14')}
VERSION_TAGS = {'pedal': ' PED', 'light16': ' L16', 'light14': ' L14'}     # the end of a version's User IR name (nam_modes.light_name)
# A version whose fit error (ESR against the original) is above this is shown as "may sound different".
# Upstream measured boosts and overdrives at 0.4-1.7%, a fuzz at 6%, amps at 10-18%.
SOUNDS_SAME_ERROR = 0.03
# Amps, cabs and amp rigs are split by instrument (like HX Edit's own Amp and Preamp categories);
# pedals, studio gear and the rest suit either and default to Any.
AMP_GEARS = {'amp', 'amp-cab', 'preamp', 'cab', 'pedal-amp', 'amp-pedal-cab', ''}
# A capture is for bass only when its name says so: the word "bass" or well-known bass gear. Whole
# words only, so a Fender Bassman or Bassbreaker (guitar amps) stays guitar.
BASS_NAME = re.compile(r'(?<![a-z0-9])(bass|svt|darkglass|aguilar|markbass|gallien[- ]?krueger|b7k)(?![a-z0-9])',
                       re.IGNORECASE)


def version_quality(error):
    """'same', 'different', or 'unknown' when the fit reported no error."""
    if not isinstance(error, (int, float)) or error != error or error < 0:
        return 'unknown'
    return 'same' if error <= SOUNDS_SAME_ERROR else 'different'


def instrument_auto(entry):
    """'bass' when the capture's name says bass; else 'guitar' for amps and cabs, 'any' for the rest."""
    if BASS_NAME.search(f"{entry.get('name') or ''} {entry.get('irName') or ''}"):
        return 'bass'
    return 'guitar' if (entry.get('gear') or '') in AMP_GEARS else 'any'


def instrument_of(entry):
    """The user's choice if there is one, else the automatic one."""
    chosen = entry.get('instrument')
    return chosen if chosen in INSTRUMENTS else instrument_auto(entry)


def capture_gear(path):
    try:
        return data_gear(Path(path).read_bytes())
    except OSError:
        return ''


MAX_NAM_FILE = 64 * 1024 * 1024


def check_nam(data):
    """Raise ValueError unless data is a NAM model file (.nam: JSON with an architecture and its weights)."""
    if len(data) > MAX_NAM_FILE:
        raise ValueError('too large for a NAM capture')
    try:
        model = json.loads(data.decode('utf-8-sig'))
    except (UnicodeDecodeError, ValueError):
        raise ValueError('not a NAM capture (not a .nam model file)') from None
    if not isinstance(model, dict) or not isinstance(model.get('architecture'), str) or not isinstance(model.get('weights'), list):
        raise ValueError('not a NAM capture (no model architecture and weights)')


def data_gear(data):
    try:
        gear = json.loads(data.decode('utf-8-sig')).get('metadata', {}).get('gear_type')
    except (UnicodeDecodeError, ValueError, AttributeError):
        return ''
    # NAM trainer metadata names -> TONE3000 gear names used by the library.
    return {'amp': 'amp', 'preamp': 'amp', 'amp_cab': 'amp-cab', 'amp_pedal_cab': 'amp-cab',
            'pedal': 'pedal', 'pedal_amp': 'pedal', 'studio': 'outboard'}.get(gear, '')


def slot_names(entries):
    """The User IR name of each kept capture, {identity: name}: its irName. Different captures whose names were cut to the
    same irName would look alike on the Floor, so those get a name that keeps the end of their own, then " 2", " 3" for
    names that are the same all the way through (oldest first). Nothing in the catalog changes."""
    names = {identity: entry['irName'] for identity, entry in entries.items() if isinstance(entry.get('irName'), str)}
    groups = {}
    for identity, name in names.items():
        groups.setdefault(name.casefold(), []).append(identity)
    taken = {key for key, group in groups.items() if len(group) == 1}
    for key, group in sorted(groups.items()):
        if len(group) == 1:
            continue
        for identity in sorted(group, key=lambda item: (str(entries[item].get('added') or ''), item)):
            own = str(entries[identity].get('name') or names[identity])
            wanted = ascii_name(re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', own))
            name, number = keep_end(wanted), 2
            while name.casefold() in taken:
                tag = f' {number}'
                name, number = keep_end(wanted, IR_NAME_LIMIT - len(tag)) + tag, number + 1
            taken.add(name.casefold())
            names[identity] = name
    return names


class CatalogError(ValueError):
    """The catalog exists but could not be read, so it must not be written. A ValueError, which every
    caller that reports library failures to the user already handles."""


class Library:
    def __init__(self, folder=FOLDER):
        self.folder = Path(folder)
        self.catalog = self.folder / 'catalog.json'
        self.pictures = self.folder / 'pictures'   # uploaded gear pictures, u_<hash>.png
        self.editor_pictures = None   # the running HX Edit copy's res/icons_models (publish_pictures)
        self.backup = self.folder / 'catalog.json.bak'
        self.lock = Lock()
        self._slot_inventory = {'entries': [], 'state': 'unverified', 'generation': -1, 'remembered': set()}
        self._payload_index = {}
        self._pending_slots = {}
        self._listeners = set()
        self._view = dict(selected=None, query='', filter='*', instrument='*', layout='list', sortKey='name',
                          sortDirection=1, revision=0)
        # Filters, layout and sort as last left (library-view.json); search text and selection start empty.
        self.view_file = self.folder / 'library-view.json'
        self._load_view()

    def subscribe(self, callback):
        """Observe this collection, not a second catalog owned by a presentation."""
        with self.lock:
            self._listeners.add(callback)
        def unsubscribe():
            with self.lock:
                self._listeners.discard(callback)
        return unsubscribe

    def _changed(self):
        with self.lock:
            listeners = tuple(self._listeners)
        for callback in listeners:
            try:
                callback()
            except Exception:
                # A closed presentation must not undo a successfully kept capture.
                pass

    def view_state(self):
        with self.lock:
            return dict(self._view)

    KEPT_VIEW = ('filter', 'instrument', 'layout', 'sortKey', 'sortDirection')

    def _view_valid(self, view):
        return (view['filter'] in (*GEARS, '*') and view['instrument'] in (*INSTRUMENTS, '*')
                and view['layout'] in ('list', 'grid')
                and view['sortKey'] in ('name', 'gear', 'instrument', 'irSlots', 'added')
                and type(view['sortDirection']) is int and view['sortDirection'] in (-1, 1))

    def _load_view(self):
        try:
            saved = json.loads(self.view_file.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return
        if not isinstance(saved, dict):
            return
        for key in self.KEPT_VIEW:      # each value on its own: one bad field keeps its default
            if key in saved:
                candidate = dict(self._view, **{key: saved[key]})
                if self._view_valid(candidate):
                    self._view = candidate

    def _save_view(self, view):
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            temporary = self.view_file.with_name(f'library-view.{os.getpid()}.tmp')
            temporary.write_text(json.dumps({key: view[key] for key in self.KEPT_VIEW}) + '\n', encoding='utf-8')
            temporary.replace(self.view_file)
        except OSError:
            pass                        # a failed write only costs the filters next launch

    def update_view(self, value):
        if not isinstance(value, dict):
            return False
        allowed = {'selected', 'query', 'filter', 'instrument', 'layout', 'sortKey', 'sortDirection',
                   'revision'}
        if set(value) - allowed:
            return False
        candidate = self.view_state()
        candidate.update({key: item for key, item in value.items() if key != 'revision'})
        if (candidate['selected'] is not None and (not isinstance(candidate['selected'], str) or candidate['selected'] not in self._read())
                or not isinstance(candidate['query'], str) or len(candidate['query']) > 300
                or not self._view_valid(candidate)):
            return False
        with self.lock:
            if all(candidate[key] == self._view[key] for key in allowed - {'revision'}):
                return True
            candidate['revision'] = self._view['revision'] + 1
            kept_changed = any(candidate[key] != self._view[key] for key in self.KEPT_VIEW)
            self._view = candidate
        if kept_changed:
            self._save_view(candidate)
        self._changed()
        return True

    def _read(self, for_write=False):
        """The catalog as a dict. A missing catalog is an empty library; an unreadable one is not.

        Readers get {} for a catalog that cannot be read right now, so a view can stay open. A writer
        (for_write) gets CatalogError instead: saving over a catalog we could not read would replace
        every kept name, type, date and source link with the one entry being written."""
        try:
            # utf-8-sig: a catalog saved by another tool with a byte-order mark is still this catalog.
            text = self.catalog.read_text(encoding='utf-8-sig')
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as error:
            if for_write:
                raise CatalogError(f'The NAM library catalog could not be read ({error}). Nothing was changed.')
            return {}
        try:
            entries = json.loads(text)
        except ValueError:
            entries = None
        if not isinstance(entries, dict):
            if for_write:
                raise CatalogError('The NAM library catalog is damaged. Nothing was changed; '
                                   f'restore {self.catalog.name} from {self.backup.name} in {self.folder}.')
            return {}
        return entries

    def catalog_problem(self):
        """Why the catalog cannot be read right now, in plain words, or None (it reads, or there is none yet).
        _read gives a view {} for both, so the Workbench says this instead of "No captures yet"."""
        try:
            text = self.catalog.read_text(encoding='utf-8-sig')
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as error:
            return f"its list of captures could not be opened: {getattr(error, 'strerror', None) or error}"
        try:
            entries = json.loads(text)
        except ValueError:
            entries = None
        return None if isinstance(entries, dict) else 'its list of captures is damaged'

    def entries(self):
        """Local captures, decorated with this running editor's evidence only."""
        entries = self._read()
        versions_by_content = self.version_payloads(entries)
        with self.lock:
            payload_index = {identity: set(payloads) for identity, payloads in self._payload_index.items()}
            slot_inventory = dict(self._slot_inventory)
            pending_slots = dict(self._pending_slots)
        for identity, entry in entries.items():
            entry['canTrain'] = entry.get('format', '.nam') == '.nam' or self.original_path(identity, entry) is not None
            versions = entry.get('versions')
            entry['versions'] = {key: dict(value, quality=version_quality(value.get('error')))
                                 for key, value in (versions.items() if isinstance(versions, dict) else ())
                                 if key in VERSIONS and isinstance(value, dict)}
            payloads = payload_index.get(identity, set())
            entry['irSlots'] = sorted({slot for slot, content in slot_inventory['entries']
                                       if content in payloads})
            # User IR slots holding a version that plays as an IR (the NAM Pedal model), by version
            entry['versionSlots'] = {key: sorted({slot for slot, content in slot_inventory['entries'] if content == wanted})
                                     for wanted, (owner, key) in versions_by_content.items() if owner == identity}
            entry['slotState'] = slot_inventory['state']
            # Slots shown from this PC's memory, not read back on this connection (R8): read again before Use on Floor.
            entry['rememberedSlots'] = [slot for slot in entry['irSlots'] if slot in slot_inventory['remembered']]
            entry['pendingSlots'] = sorted(slot for slot, capture in pending_slots.items() if capture == identity)
        return entries

    def mark_pending(self, identity, slot):
        """Acknowledge a successful permanent import; amber is not readback proof."""
        if type(slot) is not int or not 1 <= slot <= 127 or identity not in self._read():
            return False
        with self.lock:
            self._pending_slots[slot] = identity
        self._changed()
        return True

    def _source(self, identity, entry):
        if not isinstance(identity, str) or len(identity) != 64 or any(c not in '0123456789abcdef' for c in identity):
            raise ValueError('Invalid local capture identity')
        extension = entry.get('format', '.nam')
        if extension not in ('.nam', '.wav'):
            raise ValueError('Unsupported local capture format')
        source = self.folder / (identity + extension)
        if source.is_symlink() or source.resolve().parent != self.folder.resolve():
            raise ValueError('Local capture path changed')
        return source, extension

    def original_path(self, identity, entry=None):
        """The capture's original .nam (what Optimize and lighter versions start from): a .nam entry's own file,
        or the original attached to a kept WAV (attach_original). None when there is none."""
        entry = self._read().get(identity) if entry is None else entry
        if not isinstance(entry, dict):
            return None
        if entry.get('format', '.nam') == '.nam':
            try:
                return self._source(identity, entry)[0]
            except ValueError:
                return None
        original = entry.get('original')
        if not isinstance(original, str) or len(original) != 64 or any(c not in '0123456789abcdef' for c in original):
            return None
        path = self.folder / f'{original}.nam'
        return path if path.is_file() and not path.is_symlink() else None

    def attach_original(self, identity, capture):
        """Keep the original .nam with a kept WAV (a capture known only as the Floor's copy), so it can be optimized
        and made lighter. The entry keeps its identity, so its User IR slots still show. The caller checks it is the
        same capture (its weights convert to this WAV's); the original file is kept unchanged."""
        data = Path(capture).read_bytes()
        original = sha256(data).hexdigest()
        with self.lock:
            entries = self._read(for_write=True)
            entry = entries.get(identity)
            if entry is None:
                raise KeyError(identity)
            if entry.get('format', '.nam') != '.wav':
                raise ValueError('Only a kept WAV takes an original .nam')
            if original in entries or any(other is not entry and other.get('original') == original
                                          for other in entries.values() if isinstance(other, dict)):
                raise ValueError('That .nam is already in the library')
            self.folder.mkdir(parents=True, exist_ok=True)
            target = self.folder / f'{original}.nam'
            if not target.is_file():
                temporary = target.with_name(target.name + '.part')
                temporary.write_bytes(data)
                temporary.replace(target)
            entry['original'] = original
            self._write(entries)
        self._changed()
        return original

    def register_payload(self, identity, wav):
        """Index a known conversion without changing the user's capture/catalog."""
        from floor_inventory import inspect_payload
        entry = self._read().get(identity)
        if entry is None:
            raise ValueError('Library capture identity changed')
        source, extension = self._source(identity, entry)
        if not source.is_file():
            raise ValueError('Library capture identity changed')
        original = source.read_bytes()
        actual = inspect_payload(original)['contentId'] if extension == '.wav' else sha256(original).hexdigest()
        if actual != identity:
            raise ValueError('Library capture identity changed')
        found = inspect_payload(Path(wav).read_bytes())
        if found['kind'] != 'nam':
            raise ValueError('Converted capture is not a NAM payload')
        with self.lock:
            self._payload_index.setdefault(identity, set()).add(found['contentId'])
        self._changed()
        return found['contentId']

    def register_version_payload(self, identity, key, wav):
        """Remember the payload a .nam version (Light) was converted to for the Floor, so the slot it goes in is known as
        that version (version_payloads), also after a restart. The version's record keeps it until the version is made
        again or removed."""
        from floor_inventory import inspect_payload
        if key not in VERSIONS or VERSIONS[key][1] != '.nam':
            raise ValueError(f'Not a converted version: {key}')
        found = inspect_payload(Path(wav).read_bytes())
        if found['kind'] != 'nam':
            raise ValueError('Converted version is not a NAM payload')
        with self.lock:
            entries = self._read(for_write=True)
            versions = (entries.get(identity) or {}).get('versions')
            if not isinstance(versions, dict) or not isinstance(versions.get(key), dict):
                raise ValueError('This capture has no such version')
            if versions[key].get('payload') != found['contentId']:
                versions[key]['payload'] = found['contentId']
                self._write(entries)
        self._changed()
        return found['contentId']

    def payload_metadata(self):
        entries = self._read()
        with self.lock:
            payload_index = {identity: set(payloads) for identity, payloads in self._payload_index.items()}
        metadata = {payload: dict(id=identity, name=entries[identity].get('name', ''),
                                  gear=entries[identity].get('gear', ''), instrument=instrument_of(entries[identity]),
                                  icon=icon_for(entries[identity], self.pictures))
                    for identity, payloads in payload_index.items() if identity in entries
                    for payload in payloads}
        # A version installed in a slot is the same capture to the player, marked with its version, so a slot
        # holding the Pedal model is never taken for the original (nam_view.verifiedCaptureSlot compares both).
        for payload, (identity, key) in self.version_payloads(entries).items():
            entry = entries[identity]
            metadata.setdefault(payload, dict(id=identity, version=key, name=f"{entry.get('name', '')} ({VERSIONS[key][0]})",
                                              gear=entry.get('gear', ''), instrument=instrument_of(entry),
                                              icon=icon_for(entry, self.pictures)))
        return metadata

    def version_payloads(self, entries=None):
        """{payload content id: (identity, version key)} of the kept versions that play as a User IR (.wav: the NAM
        Pedal model). Read from the version files, remembered by size and modification time. A .nam version (Light)
        is known by the payload it was converted to when it was last put on a block (register_version_payload)."""
        from floor_inventory import inspect_payload
        entries = self._read() if entries is None else entries
        found = {}
        for identity, entry in entries.items():
            versions = entry.get('versions')
            for key in (versions if isinstance(versions, dict) else ()):
                if key not in VERSIONS:
                    continue
                if VERSIONS[key][1] != '.wav':
                    payload = versions[key].get('payload') if isinstance(versions[key], dict) else None
                    if isinstance(payload, str) and re.fullmatch(r'[0-9a-f]{64}', payload):
                        found[payload] = (identity, key)
                    continue
                try:
                    path = self.version_path(identity, key)
                    status = path.stat()
                except (OSError, ValueError):
                    continue
                stamp = (str(path), status.st_size, status.st_mtime_ns)
                cache = self.__dict__.setdefault('_version_content', {})
                if stamp not in cache:
                    try:
                        cache[stamp] = inspect_payload(path.read_bytes())['contentId']
                    except (OSError, ValueError):
                        cache[stamp] = None
                if cache[stamp]:
                    found[cache[stamp]] = (identity, key)
        return found

    def set_slot_inventory(self, value):
        """Consume the native observer's accepted, atomic view; never load disk mappings."""
        if (not isinstance(value, dict) or type(value.get('epoch')) is not int
                or value['epoch'] < 0
                or value.get('state') not in ('verified', 'refreshing', 'unverified', 'partial')):
            return False
        rows = value.get('entries')
        if not isinstance(rows, list):
            return False
        clean = []
        for row in rows:
            if (not isinstance(row, (list, tuple)) or len(row) != 2 or type(row[0]) is not int
                    or not 1 <= row[0] <= 127 or not isinstance(row[1], str)
                    or len(row[1]) != 64 or any(c not in '0123456789abcdef' for c in row[1])
                    or any(slot == row[0] for slot, _ in clean)):
                return False
            clean.append(list(row))
        # The slots of entries shown from memory only (nam_view: recalled, not read on this connection). Optional.
        remembered = value.get('remembered', [])
        if not isinstance(remembered, list) or any(type(slot) is not int for slot in remembered):
            return False
        with self.lock:
            if value['epoch'] < self._slot_inventory['generation']:
                return False
            self._slot_inventory = {'generation': value['epoch'], 'state': value['state'], 'entries': clean,
                                    'remembered': set(remembered)}
            if value['state'] in ('verified', 'partial', 'unverified'):
                self._pending_slots.clear()
        self._changed()
        return True

    def _write(self, entries):
        """Replace the catalog in one step, keeping the version it replaces as catalog.json.bak.

        Callers hold self.lock and read with for_write=True first, so the file being backed up is one
        that parsed a moment ago."""
        self.folder.mkdir(parents=True, exist_ok=True)
        temporary = self.catalog.with_name(f'catalog.{os.getpid()}.tmp')
        try:
            with open(temporary, 'w', encoding='utf-8') as handle:
                handle.write(json.dumps(entries, indent=1, ensure_ascii=False) + '\n')
                handle.flush()
                os.fsync(handle.fileno())
            if self.catalog.is_file():
                shutil.copy2(self.catalog, self.backup)
            temporary.replace(self.catalog)
        finally:
            temporary.unlink(missing_ok=True)

    def add(self, capture, *, name=None, gear=None, source=''):
        """Keep a .nam file; the same capture added twice stays one entry with its first date."""
        return self.add_data(Path(capture).read_bytes(), Path(capture).name, name=name, gear=gear, source=source)[0]

    def add_data(self, data, file_name, *, name=None, gear=None, source='', notify=True):
        """Keep a capture given as the bytes of a .nam file and its file name. (identity, True when it was new).
        notify=False leaves telling the library's listeners to the caller (an import of many files: once at the end)."""
        identity = sha256(data).hexdigest()
        stem = Path(file_name).stem
        ir_name = stem[:IR_NAME_LIMIT].rstrip(' .') or 'NAM'
        with self.lock:
            entries = self._read(for_write=True)
            new = identity not in entries
            entry = entries.setdefault(identity, {'added': date.today().isoformat()})
            entry.setdefault('name', name or stem)
            entry.setdefault('irName', ir_name)
            entry.setdefault('gear', gear if gear is not None else data_gear(data))
            if source and (source != 'file' or 'source' not in entry):   # a file import never hides where it came from first
                entry['source'] = source
            self.folder.mkdir(parents=True, exist_ok=True)
            if not (self.folder / f'{identity}.nam').is_file():
                (self.folder / f'{identity}.nam').write_bytes(data)
            self._write(entries)
        if notify:
            self._changed()
        return identity, new

    def changed(self):
        """Tell the library's listeners once, after add_data(..., notify=False) calls."""
        self._changed()

    def update(self, identity, *, gear=None, name=None):
        with self.lock:
            entries = self._read(for_write=True)
            if identity not in entries:
                raise KeyError(identity)
            if gear is not None:
                if gear not in GEARS:
                    raise ValueError(f'Unknown type: {gear}')
                entries[identity].setdefault('sourceGear', entries[identity].get('gear', ''))
                entries[identity]['gear'] = gear
                entries[identity]['gearOverride'] = gear
            if name is not None and name.strip():
                entries[identity]['name'] = name.strip()[:200]
            self._write(entries)
        self._changed()

    def picture_path(self, ident):
        """The PNG file of a built-in or uploaded picture ('' when there is none)."""
        if UPLOADED.fullmatch(str(ident or '')):
            path = self.pictures / f'{ident}.png'
            return str(path) if path.is_file() else ''
        return capture_icons.icon_path('', ident=ident) if ident in known_icons() else ''

    def icon_for(self, entry):
        return icon_for(entry, self.pictures)

    def add_picture(self, data):
        """Keep an uploaded picture (a PNG of at most MAX_PICTURE pixels a side, already shrunk by the
        library page) and return its id. The same picture uploaded twice is kept once."""
        if len(data) > 512 * 1024 or data[:8] != b'\x89PNG\r\n\x1a\n' or data[12:16] != b'IHDR':
            raise ValueError('The picture must be a PNG made by the library window.')
        width, height = int.from_bytes(data[16:20], 'big'), int.from_bytes(data[20:24], 'big')
        if not (0 < width <= MAX_PICTURE and 0 < height <= MAX_PICTURE):
            raise ValueError(f'The picture must be at most {MAX_PICTURE} pixels a side.')
        ident = 'u_' + sha256(data).hexdigest()[:16]
        path = self.pictures / f'{ident}.png'
        with self.lock:
            if not path.is_file():
                self.pictures.mkdir(parents=True, exist_ok=True)
                temporary = path.with_suffix('.tmp')
                temporary.write_bytes(data)
                temporary.replace(path)
        self._publish(ident)
        return ident

    def publish_pictures(self, models):
        """Give the running HX Edit copy (its res/icons_models) every uploaded picture, as
        NAMCAP_<id>.png like the built-in ones, and later uploads as they come."""
        self.editor_pictures = Path(models)
        for ident in uploaded_pictures(self.pictures):
            self._publish(ident)

    def _publish(self, ident):
        if self.editor_pictures is None:
            return
        try:
            shutil.copyfile(self.pictures / f'{ident}.png', self.editor_pictures / f'NAMCAP_{ident}.png')
        except OSError:
            pass   # the lists then show the block's own picture for this capture

    def remove_picture(self, ident):
        """Delete an uploaded picture; the captures that used it go back to their automatic one.
        Built-in pictures cannot be deleted. Returns how many captures changed."""
        if not UPLOADED.fullmatch(str(ident or '')):
            raise ValueError('Only uploaded icons can be deleted.')
        with self.lock:
            entries = self._read(for_write=True)
            users = [entry for entry in entries.values() if entry.get('icon') == ident]
            for entry in users:
                entry.pop('icon', None)
            if users:
                self._write(entries)
            (self.pictures / f'{ident}.png').unlink(missing_ok=True)
        if self.editor_pictures is not None:
            try:
                (self.editor_pictures / f'NAMCAP_{ident}.png').unlink(missing_ok=True)
            except OSError:
                pass   # HX Edit may still hold it; nothing uses it any more
        self._changed()
        return len(users)

    def set_icon(self, identity, icon):
        """The capture's picture, chosen in the library window; '' goes back to the automatic one."""
        if icon and icon not in known_icons() and not (
                UPLOADED.fullmatch(icon) and (self.pictures / f'{icon}.png').is_file()):
            raise ValueError(f'Unknown icon: {icon}')
        with self.lock:
            entries = self._read(for_write=True)
            if icon:
                entries[identity]['icon'] = icon
            else:
                entries[identity].pop('icon', None)
            self._write(entries)
        self._changed()

    def set_instrument(self, identity, instrument):
        """'guitar', 'bass' or 'any' chosen by the user; '' or None goes back to automatic."""
        if instrument and instrument not in INSTRUMENTS:
            raise ValueError(f'Unknown instrument: {instrument}')
        with self.lock:
            entries = self._read(for_write=True)
            if instrument:
                entries[identity]['instrument'] = instrument
            else:
                entries[identity].pop('instrument', None)
            self._write(entries)
        self._changed()

    def set_default(self, identity, key):
        """The version Load on Floor puts on a block: a kept version's key, or None / 'original' for the original."""
        if key in (None, '', 'original'):
            key = None
        elif key not in VERSIONS:
            raise ValueError(f'Unknown version: {key}')
        with self.lock:
            entries = self._read(for_write=True)
            entry = entries[identity]
            if key is not None and key not in (entry.get('versions') or {}):
                raise ValueError('This capture has no such version.')
            if key is None:
                entry.pop('defaultVersion', None)
            else:
                entry['defaultVersion'] = key
            self._write(entries)
        self._changed()

    def default_version(self, identity):
        """The capture's default version: a kept version's key, else 'original'."""
        entry = self._read().get(identity) or {}
        key = entry.get('defaultVersion')
        return key if key in VERSIONS and key in (entry.get('versions') or {}) else 'original'

    def reset_gear(self, identity):
        with self.lock:
            entries = self._read(for_write=True)
            entry = entries[identity]
            if 'sourceGear' in entry:
                entry['gear'] = entry['sourceGear']
            entry.pop('gearOverride', None)
            self._write(entries)
        self._changed()

    def version_path(self, identity, key):
        """Where a version of this capture is kept (it may not exist)."""
        if key not in VERSIONS:
            raise ValueError(f'Unknown version: {key}')
        self._source(identity, {'format': '.nam'})          # validates the identity
        return self.folder / f'{identity}.{key}{VERSIONS[key][1]}'

    def add_version(self, identity, key, made, *, error=None, converter=''):
        """Keep an optimized version of a .nam capture (replacing an older one of the same kind)."""
        data = Path(made).read_bytes()
        if not data:
            raise ValueError('The optimized version is empty')
        target = self.version_path(identity, key)
        with self.lock:
            entries = self._read(for_write=True)
            entry = entries.get(identity)
            if entry is None:
                raise KeyError(identity)
            if self.original_path(identity, entry) is None:
                raise ValueError('Only a capture with its original .nam can be optimized')
            self.folder.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(target.name + '.part')
            temporary.write_bytes(data)
            temporary.replace(target)
            record = {'added': date.today().isoformat(), 'size': len(data), 'converter': str(converter)[:80]}
            if isinstance(error, (int, float)) and error == error and error >= 0:
                record['error'] = round(float(error), 6)
            versions = entry.get('versions') if isinstance(entry.get('versions'), dict) else {}
            versions[key] = record
            entry['versions'] = versions
            self._write(entries)
        self._changed()
        return key

    def remove_version(self, identity, key):
        target = self.version_path(identity, key)
        with self.lock:
            entries = self._read(for_write=True)
            entry = entries.get(identity)
            versions = entry.get('versions') if entry and isinstance(entry.get('versions'), dict) else {}
            if key not in versions:
                return False
            versions.pop(key)
            if entry.get('defaultVersion') == key:     # a deleted default: back to the original
                entry.pop('defaultVersion', None)
            if versions:
                entry['versions'] = versions
            else:
                entry.pop('versions', None)
            self._write(entries)              # catalog first, then the file
            target.unlink(missing_ok=True)
        self._changed()
        return True

    def remove(self, identity):
        with self.lock:
            entries = self._read(for_write=True)
            entry = entries.pop(identity, None)
            if entry is not None:
                source, _ = self._source(identity, entry)
                original = self.original_path(identity, entry) if entry.get('format', '.nam') == '.wav' else None
                # Catalog first: a failed write must not leave a record whose file is already gone.
                self._write(entries)
                source.unlink(missing_ok=True)
                if original is not None:
                    original.unlink(missing_ok=True)
                for key in (entry.get('versions') or {}) if isinstance(entry.get('versions'), dict) else ():
                    if key in VERSIONS:
                        self.version_path(identity, key).unlink(missing_ok=True)
            if self._view['selected'] == identity:
                self._view.update(selected=None, revision=self._view['revision'] + 1)
        self._changed()

    def export_pedal(self, identity, directory):
        return self.export_version(identity, 'pedal', directory)

    def export_version(self, identity, key, directory):
        """Copy a kept version for HX Edit, as "<IR name> PED.wav" (Pedal) or "<IR name> L16.nam" (Light, converted
        afterwards like any .nam): HX Edit names the User IR after the file, and the editor hands it files from its
        own working folder only. The kept file is named by the capture's hash."""
        source = self.version_path(identity, key)
        entries = self.entries()
        name = slot_names(entries).get(identity) or str(entries[identity].get('name') or '')
        tag = VERSION_TAGS[key]
        name = keep_end(ascii_name(re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', name)), IR_NAME_LIMIT - len(tag)) + tag
        folder = Path(directory).resolve()
        destination = folder / (name + VERSIONS[key][1])
        if destination.is_symlink() or destination.resolve().parent != folder:
            raise ValueError('Local capture export path changed')
        raw = source.read_bytes()
        folder.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(raw)
        return destination

    def export(self, identity, directory, original=False):
        """Copy a kept capture under its IR name (slot_names) so HX Edit shows a readable slot name. original: its
        original .nam instead (for training), also when the entry is a kept WAV with one attached."""
        entries = self.entries()
        entry = entries[identity]
        source, extension = self._source(identity, entry)
        expected = identity
        if original and extension == '.wav':
            source, extension, expected = self.original_path(identity, entry), '.nam', entry.get('original')
            if source is None:
                raise ValueError('This capture has no original .nam')
        name = slot_names(entries).get(identity)
        if (not isinstance(name, str) or not name or name in ('.', '..') or
                any(ord(c) < 32 or c in '<>:"/\\|?*' for c in name) or name != name.rstrip(' .')):
            raise ValueError('Local capture export name is not a filename')
        folder = Path(directory).resolve()
        destination = folder / (name + extension)
        if destination.is_symlink() or destination.resolve().parent != folder:
            raise ValueError('Local capture export path changed')
        raw = source.read_bytes()
        if extension == '.wav':
            from floor_inventory import inspect_payload
            if inspect_payload(raw) != {'contentId': identity, 'kind': 'nam'}:
                raise ValueError('Kept WAV no longer matches its library identity')
        elif sha256(raw).hexdigest() != expected:
            raise ValueError('Kept NAM no longer matches its library identity')
        folder.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(raw)
        return destination


MAX_PICTURE = 256


def uploaded_pictures(pictures):
    """Ids of the uploaded pictures in a library's pictures folder, oldest first."""
    try:
        files = [path for path in Path(pictures).glob('u_*.png') if UPLOADED.fullmatch(path.stem)]
        return [path.stem for path in sorted(files, key=lambda path: (path.stat().st_mtime, path.name))]
    except OSError:
        return []


def uploaded_data_uri(path):
    try:
        return 'data:image/png;base64,' + base64.b64encode(Path(path).read_bytes()).decode('ascii')
    except OSError:
        return ''


def library_row(key, value, pictures=None):
    """One capture of the library as its pages show it (the library window's and the Workbench's)."""
    icon = icon_for(value, pictures)
    return dict(id=key, name=value.get('name', ''), gear=value.get('gear', ''),
                gearLabel=GEARS.get(value.get('gear', ''), 'Unsorted'), aliases=[value.get('irName', '')],
                added=value.get('added', ''), source=value.get('source', ''),
                irSlots=value.get('irSlots', []), versionSlots=value.get('versionSlots', {}),
                slotState=value.get('slotState', 'unverified'),
                rememberedSlots=value.get('rememberedSlots', []),
                canTrain=value.get('canTrain', True), pendingSlots=value.get('pendingSlots', []),
                icon=icon, iconChosen=icon == value.get('icon'),
                iconAuto=pick_icon(value.get('name', ''), value.get('gear') or None),
                instrument=instrument_of(value),
                instrumentChosen=value.get('instrument') in INSTRUMENTS,
                versions=[dict(key=k, label=VERSIONS[k][0], block=VERSIONS[k][2],
                               quality=v.get('quality', 'unknown'), error=v.get('error'))
                          for k, v in sorted((value.get('versions') or {}).items()) if k in VERSIONS],
                defaultVersion=value.get('defaultVersion') if value.get('defaultVersion') in
                (value.get('versions') or {}) else 'original')


def render_library(entries, view_state=None, pictures=None):
    """The library page. pictures: the library's folder of uploaded pictures, if any."""
    uploaded = uploaded_pictures(pictures) if pictures else []
    rows = [library_row(key, value, pictures) for key, value in entries.items()]
    # Every gear picture once, as a small data: URI (the picker shows them all); rows refer to them by id.
    icons = {ident: small_data_uri(ident) for ident in known_icons()}
    icons.update({ident: uploaded_data_uri(Path(pictures) / f'{ident}.png') for ident in uploaded})
    options = ''.join(f'<option value="{escape(key)}">{escape(label)}</option>' for key, label in GEARS.items())
    # JSON inside <script>: escape "<" so a capture name cannot close the element.
    data = json.dumps(rows, ensure_ascii=False).replace('<', '\\u003c')
    view = json.dumps(view_state or {}, ensure_ascii=False).replace('<', '\\u003c')
    pictures = json.dumps(icons).replace('<', '\\u003c')
    groups = ([dict(label='Your icons', ids=uploaded[::-1], uploaded=True)] if uploaded else []) + picker_groups()
    groups = json.dumps(groups)   # fixed labels and [a-z0-9_] ids: nothing to escape
    # (the Floor look's "On your Floor" strip: the same script as the Workbench's and Focus Mode's, inline here)
    packs = FLOOR_PACKS.read_text(encoding='utf-8').replace('</', r'<\/')
    return Template(PAGE.read_text(encoding='utf-8')).substitute(rows=data, gears=options, view=view, icons=pictures,
                                                                 iconGroups=groups, floorPacks=packs)
