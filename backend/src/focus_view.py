"""Focus Mode's data: the selected block large in its scene, with its own controls.

Builds what frontend/ui/focus_view.html (and its script) draws from HX Edit's own catalog files: model parameter
definitions and descriptions, scenes, preset looks and the checks behind the page's asks. The session
(workbench_demo / floor_live) supplies the live state; nothing here talks to the device.
"""
import json
import os
from pathlib import Path
import re
import struct
from urllib.parse import quote

import msgpack

import capture_icons
import floor_store
import ui_assets

ROOT = Path(__file__).resolve().parent
UI = ui_assets.UI                              # the page's HTML and pictures (frontend/ui, or ui/ in the bundle)
PAGE = 'focus_view.html'
# The page and its pictures are local folders served under these names.
HOSTS = {'app': 'app.focus.example', 'models': 'models.focus.example', 'full': 'full.focus.example',
         'captures': 'captures.focus.example', 'capturesfull': 'capturesfull.focus.example',
         'scenes': 'scenes.focus.example', 'plates': 'plates.focus.example', 'realgear': 'realgear.focus.example'}
NAM_ENGINES = ('HD2_AmpNAMLite', 'HD2_AmpNAMPedal', 'HD2_AmpNAMLite16', 'HD2_AmpNAMLite14')
NAM_TINT = (0xB0, 0x70, 0xE0)          # nam_catalog.NAM_CATEGORY_COLOR: HX Edit shows NAM blocks in this colour
# The kinds of NAM capture, as the block picker's NAM categories file them by a capture's gear (tone_view.js
# captureGroup; the names are nam_catalog.NAM_CATEGORY_GROUPS). A gear in none of them is "NAM Other".
NAM_KINDS = (('NAM Amp', ('amp', 'preamp')), ('NAM Amp + cab', ('amp-cab', 'amp-pedal-cab')), ('NAM Cab', ('cab',)),
             ('NAM Pedal', ('pedal', 'pedal-amp')), ('NAM Other', ()))
NEUTRAL = (0x98, 0x98, 0x98)
# A block's own switches that the page shows another way (bypass is the stomp switch) or not at all.
HIDDEN = ('@enabled', '@stereo', '@bypassvolume', '@type', '@model', '@position', '@path')
LABEL_KEYS = {label: key for key, label in floor_store.CATEGORY_LABELS.items()}
# The 800 x 480 backgrounds are already framed for the Floor: the gear's base is at 300 of 480.
SMALL_SCENE = {'w': 800, 'h': 480, 'focus': [0.5, 0.625], 'zoom': 1.0, 'gain': 1.0}


def _clean(value):
    """The msgpack files end every string with a NUL."""
    if isinstance(value, dict):
        return {_clean(k): _clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    return value.rstrip('\0') if isinstance(value, str) else value


def _control(controls, display):
    """A display type's rules, following aliases (comp_attack -> time_ms)."""
    spec, seen = controls.get(display) or {}, set()
    while isinstance(spec, dict) and 'alias' in spec and spec['alias'] not in seen:
        seen.add(spec['alias'])
        spec = controls.get(spec['alias']) or {}
    if not isinstance(spec, dict):
        return {}
    return {key: spec[key] for key in ('format', 'formatUnits', 'dspToDisplayScale', 'minimumValue', 'maximumValue',
                                       'isDiscrete') if key in spec}


def parameters(model, order, controls):
    """A model's controls, in the order HX Edit lists them: [{id, name, min, max, default, display, kind, sync}].

    order: the catalog's "params" for the model (None: the definition's own order). An entry that is a list,
    [{TempoSyncN}, {SyncSelectN}, {parameter}], is a time or rate control that can follow the tempo: one control
    with a Sync switch. kind: "knob" (a range), "switch" (two positions) or "steps" (a few named positions)."""
    known = {str(p.get('symbolicID', '')): p for p in model.get('params') or [] if isinstance(p, dict)}

    def usable(key):
        p = known[key]
        return not (p.get('stereo-only') or key.startswith(('SyncSelect', 'TempoSync')) or key in HIDDEN)

    keys = []
    for entry in order or []:
        try:
            if isinstance(entry, list):
                sync, note = next(iter(entry[0])), next(iter(entry[1]))
                key, label = next(iter(entry[2].items()))
                keys.append((key, label, (sync, note)))
            else:
                key, label = next(iter(entry.items()))
                keys.append((key, label, None))
        except (AttributeError, IndexError, StopIteration, TypeError):
            continue
    keys = [k for k in keys if k[0] in known and k[0] not in HIDDEN]
    listed = {k[0] for k in keys}
    keys += [(key, None, None) for key in known if key not in listed and usable(key)]
    result = []
    for key, label, sync in keys:
        p = known[key]
        spec = _control(controls, p.get('displayType', ''))
        positions = spec.get('format') if spec.get('isDiscrete') and isinstance(spec.get('format'), list) else None
        kind = 'switch' if p.get('valueType') == 2 or (positions and len(positions) == 2) else 'steps' if positions else 'knob'
        item = {'id': key, 'name': label or p.get('name') or key, 'min': p.get('min'), 'max': p.get('max'),
                'default': p.get('default'), 'display': p.get('displayType', ''), 'kind': kind}
        if p.get('valueType') == 0:
            item['whole'] = True                         # whole numbers only (a slot, a number of semitones)
        if sync and sync[0] in known and sync[1] in known:
            item['sync'] = {'switch': sync[0], 'note': sync[1], 'min': known[sync[1]].get('min', 1)}
        result.append(item)
    return result


def _tint(text):
    try:
        value = int(str(text), 16)
    except ValueError:
        return list(NEUTRAL)
    return [(value >> 16) & 255, (value >> 8) & 255, value & 255]


def _png_size(path):
    with open(path, 'rb') as file:
        head = file.read(24)
    if head[:8] != b'\x89PNG\r\n\x1a\n':
        raise ValueError('not a PNG')
    return struct.unpack('>II', head[16:24])


def _folder(value):
    path = Path(value) if isinstance(value, str) and value else None
    return path if path and path.is_dir() else None


# Larger pictures found without any setting, when they are there: the art pack (release gear-art-*, three zips unzipped
# into the clone's art/ folder, which git ignores) and the checkout's own full-size folders. Named folders come first.
PACK = ROOT.parent / 'art'
LOCAL_ART = {'full': (UI / 'helix_model_icons' / 'full', PACK / 'helix-gear-art' / 'full'),
             # (and the capture pictures Art packs downloads: floor_send.CAPTURE_DIR)
             'capturesfull': (PACK / 'nam-gear-art' / 'full',
                              Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'HX Edit NAM' / 'art' / 'nam-gear-art' / 'full'),
             'plates': (UI / 'focus_backgrounds' / 'plates', PACK / 'focus-backgrounds' / 'sources')}


def art_folders(resources, settings=None):
    """The folders the page's pictures come from: {name: folder}. Always: the prepared copy's model pictures
    (256 px), the capture pictures (128 px) and the Floor's backgrounds (800 x 480). Larger ones when this PC has
    them (settings.json "focusArt": {"models", "captures", "scenes"}, the same as JSON in HX_EDIT_FOCUS_ART, else
    LOCAL_ART: the art pack unzipped into art/, or the checkout's own full-size renders). With "Real gear names" on, the
    real-gear pictures this PC has (settings.json "realGearArt", nam_catalog.real_gear_art) as "realgear"."""
    art = (settings or {}).get('focusArt') if isinstance((settings or {}).get('focusArt'), dict) else {}
    try:                                           # a test build names this PC's folders without touching settings.json
        named = json.loads(os.environ.get('HX_EDIT_FOCUS_ART') or '{}')
        art = {**art, **named} if isinstance(named, dict) else art
    except ValueError:
        pass
    look = (settings or {}).get('floorLook') if isinstance((settings or {}).get('floorLook'), dict) else {}
    # (floorLook.gearArt counts only when it is a full-size set, the same rule as the Floor's send (floor_send.capture_art):
    # an older setting may still name the 256 px flash-day set, which would show the old pictures before the re-keyed ones)
    from floor_send import full_captures
    gear_art = look.get('gearArt') if full_captures(look.get('gearArt')) else None
    # Focus is a separate, sandboxed WebView. Use the installed 3D pack for its model URLs rather than the per-launch
    # HX Edit copy under build/: that copy can have a higher integrity level when HX Edit is run elevated.
    stable_models = UI / 'helix_model_icons' / 'hxedit'
    gear = Path(resources) / 'icons_models_3d'
    prepared = Path(resources)
    try:
        in_build = prepared.resolve().is_relative_to((ROOT / 'build').resolve())
    except (OSError, ValueError):
        in_build = False
    model_folder = stable_models if in_build and stable_models.is_dir() else \
        gear if gear.is_dir() else prepared / 'icons_models'
    folders = {'app': UI, 'models': model_folder, 'captures': UI / 'nam_capture_icons',
               'scenes': UI / 'focus_backgrounds' / 'backgrounds'}
    for name, choices in (('full', (art.get('models'),)),
                          ('capturesfull', (art.get('captures'), gear_art)),
                          ('plates', (art.get('scenes'),))):
        choices = (*choices, *(str(folder) for folder in LOCAL_ART.get(name, ())))
        found = next((folder for folder in map(_folder, choices) if folder), None)
        if found:
            folders[name] = found
    from nam_catalog import real_gear_art          # (only the settings given: a test or pane never reads this PC's)
    real = real_gear_art(settings if isinstance(settings, dict) else {})
    if real:
        folders['realgear'] = real
    return {name: folder for name, folder in folders.items() if Path(folder).is_dir()}


def _url(host, name):
    return f'https://{HOSTS[host]}/{quote(name)}'


def scenes(folders):
    """{scene: {name, pictures: [urls, best first], w, h, focus, zoom, gain}}: where the gear stands in each."""
    try:
        styles = json.loads((UI / 'focus_backgrounds' / 'styles.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        styles = {}
    result = {}
    for entry in floor_store.scenes():
        ident, style = entry['id'], styles.get(entry['id']) if isinstance(styles.get(entry['id']), dict) else {}
        scene = {'name': entry['name'], 'pictures': [_url('scenes', f'{ident}.png')], **SMALL_SCENE}
        plate = folders.get('plates') and folders['plates'] / str(style.get('plate') or f'{ident}.png')
        if plate and plate.is_file():
            try:
                width, height = _png_size(plate)
            except (OSError, ValueError, struct.error):
                width = height = 0
            if width and height:
                focus = style.get('focus') if isinstance(style.get('focus'), list) and len(style['focus']) == 2 else [0.5, 0.56]
                scene.update(pictures=[_url('plates', plate.name), *scene['pictures']], w=width, h=height, focus=focus,
                             zoom=float(style.get('zoom', 1.0)), gain=float(style.get('gain', 1.0)))
                scene['small'] = {**SMALL_SCENE, 'picture': _url('scenes', f'{ident}.png')}
        result[ident] = scene
    return result


def assignment(settings=None):
    """Category -> scene, as the Floor look page has it (floor_store: the Floor tool's defaults until changed)."""
    look = (settings or {}).get('floorLook') if isinstance((settings or {}).get('floorLook'), dict) else {}
    chosen = look.get('assign') if isinstance(look.get('assign'), dict) else {}
    category = dict(floor_store.DEFAULT_ASSIGN['category'])
    category.update({key: value for key, value in (chosen.get('category') or {}).items()
                     if isinstance(key, str) and isinstance(value, str)})
    default = chosen.get('default') if isinstance(chosen.get('default'), str) else floor_store.DEFAULT_ASSIGN['default']
    return {'default': default, 'category': category}


# ---- looks: one background per kind of block (the defaults), and what a preset changes ----------------------------
# settings.json "presetLooks": {"<setlist>:<preset>": {"name": the preset's name when its look was chosen,
#   "scene": one background for the whole preset (optional),
#   "blocks": {<model symbol> or "slot:<capture slot>": {"scene": ..., "picture": ...}}}}
# The most specific choice wins: the block's own in this preset, then the preset's, then the default for its kind.
# A block is known by its model (a NAM block by its capture slot), not by its place in the chain: the Floor can look
# that up, and it stays with the block when the chain is rearranged.
LOOKS_KEY = 'presetLooks'
PRESET_KEY = re.compile(r'(\d{1,2}):(\d{1,3})')
SCENE_ID = re.compile(r'[a-z0-9_]{1,40}')
SLOT_KEY = re.compile(r'slot:(\d{1,3})')
MODEL_KEY = re.compile(r'[A-Za-z0-9_]{1,64}')
PICTURE_ID = re.compile(r'(?:model|capture):[A-Za-z0-9_. -]{1,80}')


def _block_key(key):
    if not isinstance(key, str):
        return False
    slot = SLOT_KEY.fullmatch(key)
    return 1 <= int(slot[1]) <= 128 if slot else bool(MODEL_KEY.fullmatch(key))


def _choice(value):
    """A block's own look as it is kept: {"scene"?, "picture"?}, each only if well formed."""
    value = value if isinstance(value, dict) else {}
    kept = {}
    if isinstance(value.get('scene'), str) and SCENE_ID.fullmatch(value['scene']):
        kept['scene'] = value['scene']
    if isinstance(value.get('picture'), str) and PICTURE_ID.fullmatch(value['picture']):
        kept['picture'] = value['picture']
    return kept


def preset_looks(settings=None):
    """The looks chosen for presets, as settings.json keeps them; anything malformed is left out."""
    stored = (settings or {}).get(LOOKS_KEY)
    looks = {}
    for key, value in stored.items() if isinstance(stored, dict) else ():
        where = PRESET_KEY.fullmatch(key) if isinstance(key, str) else None
        if not where or int(where[1]) > 31 or int(where[2]) > 127 or not isinstance(value, dict):
            continue
        blocks = value.get('blocks') if isinstance(value.get('blocks'), dict) else {}
        entry = {'name': str(value.get('name') or '')[:32],
                 'blocks': {block: _choice(choice) for block, choice in blocks.items() if _block_key(block) and _choice(choice)}}
        if isinstance(value.get('scene'), str) and SCENE_ID.fullmatch(value['scene']):
            entry['scene'] = value['scene']
        if 'scene' in entry or entry['blocks']:
            looks[f'{int(where[1])}:{int(where[2])}'] = entry
    return looks


def _kind_scene(assign, kind, scenes):
    """The default background of a kind of block, as the page works it out: the kind's, else "everything else"."""
    chosen = assign['category'].get(kind)
    return chosen if chosen in scenes else assign['default'] if assign['default'] in scenes else None


def tidy_looks(looks, assign, scenes, models):
    """The looks without what says nothing: a block's own background that is the one it would have anyway (the
    preset's, else the default for its kind) is not a choice of its own, so it is not kept, and it does not hold the
    block back when that default is changed later. A NAM block (kept by its capture slot) is an amp to the Floor."""
    for key in list(looks):
        entry = looks[key]
        whole = entry.get('scene') if entry.get('scene') in scenes else None
        for block in list(entry['blocks']):
            own = entry['blocks'][block]
            kind = 'amp' if SLOT_KEY.fullmatch(block) else str((models.get(block) or {}).get('key') or '')
            if 'scene' in own and own['scene'] == (whole or _kind_scene(assign, kind, scenes)):
                del own['scene']
            if not own:
                del entry['blocks'][block]
        if 'scene' not in entry and not entry['blocks']:
            del looks[key]
    return looks


FLOOR_ASKS = ('refresh', 'send', 'apply', 'check', 'use', 'artGet', 'artStop', 'restarted')
ART_VARIANTS = ('named', 'plain', 'captures')   # floor_send.ART_FILES (the real-gear pack with brand names, or plain), or the full-size capture pictures
GEAR_CHOICES = ('helix-3d', 'real-3d', 'real-named', 'real-plain')     # nam_catalog.GEAR_CHOICES: Show gear as


def checked_floor_ask(value):
    """Floor look's Art packs tab or its chip asking (floor_packs.js, in either pane: {do, variant?, choice?}), as (do,
    argument) or None: "refresh" (its state again), "send" (Update your Floor, asked on the page first: HX Edit closes),
    "apply" (Apply now), "check" (Check the Floor again: HX Edit closes for a moment), "use" with a Show gear as choice,
    "artGet" with the variant ("named", "plain" or "captures"), "artStop", "restarted" (Done on "Restart your Floor")."""
    if not isinstance(value, dict) or value.get('do') not in FLOOR_ASKS:
        return None
    if value['do'] == 'artGet':
        return ('artGet', value['variant']) if value.get('variant') in ART_VARIANTS else None
    if value['do'] == 'use':
        return ('use', value['choice']) if value.get('choice') in GEAR_CHOICES else None
    return value['do'], None


def floor_view(state):
    """Art packs' state for the page (floor_send.FloorActions.state, with what it last said): only what JSON carries;
    {} for anything else."""
    try:
        found = json.loads(json.dumps(state if isinstance(state, dict) else {}, default=str))
    except (TypeError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def look_view(settings=None):
    """What the page's Change look panel works with: the defaults in force, the Floor tool's own defaults (for the
    "Default" marks and for putting them back), the kinds of block, and every preset's look."""
    return {'assign': assignment(settings),
            'factory': {'default': floor_store.DEFAULT_ASSIGN['default'], 'category': dict(floor_store.DEFAULT_ASSIGN['category'])},
            'categories': [[key, label] for key, label in floor_store.CATEGORY_LABELS.items()],
            'presets': preset_looks(settings)}


def look_change(settings, change, preset, scenes, pictures, models):
    """One change asked for in the Change look panel, as the settings.json keys to save ({} when it is refused).

    preset: the loaded preset {setlist, number, name} (HX Edit's own header), which a preset's or a block's change
    must name. scenes / pictures / models: what this editor has (the catalog's), so nothing unknown is kept.
      {"scope": "block", "preset": {setlist, number}, "key": model or "slot:n", "scene": id | None}   (or "picture")
      {"scope": "preset", "preset": {...}, "scene": id | None}     one background for the whole preset, or none
      {"scope": "preset", "preset": {...}, "clear": True}          back on the defaults
      {"scope": "preset", "preset": {...}, "adopt": True}          a look kept under another name here is this preset's
      {"scope": "default", "category": kind or "default", "scene": id}
      {"scope": "default", "reset": True}"""
    settings = settings if isinstance(settings, dict) else {}
    if not isinstance(change, dict):
        return {}
    scope = change.get('scope')

    def scene(value):
        return value if isinstance(value, str) and SCENE_ID.fullmatch(value) and value in scenes else None

    # What showed as a default before this change follows the default (tidy_looks), before and after it.
    before = preset_looks(settings)
    looks = tidy_looks(preset_looks(settings), assignment(settings), scenes, models)

    def kept(extra=None):
        changed = dict(extra or {})
        after = tidy_looks(looks, assignment({**settings, **changed}), scenes, models)
        if after != before:
            changed[LOOKS_KEY] = after
        return changed

    if scope == 'default':
        look = dict(settings.get('floorLook')) if isinstance(settings.get('floorLook'), dict) else {}
        if change.get('reset') is True:
            look.pop('assign', None)
            return kept({'floorLook': look})
        chosen, kind = scene(change.get('scene')), change.get('category')
        if not chosen or (kind != 'default' and kind not in floor_store.CATEGORY_LABELS):
            return {}
        now = assignment(settings)
        if kind == 'default':
            now['default'] = chosen
        else:
            now['category'][kind] = chosen
        look['assign'] = floor_store.assignment(now, list(scenes))
        return kept({'floorLook': look})

    if scope not in ('block', 'preset') or not isinstance(preset, dict) or not isinstance(change.get('preset'), dict):
        return {}
    setlist, number = preset.get('setlist'), preset.get('number')
    if type(setlist) is not int or type(number) is not int or not 0 <= setlist <= 31 or not 0 <= number <= 127:
        return {}
    if change['preset'].get('setlist') != setlist or change['preset'].get('number') != number:
        return {}                                      # asked for a preset that is no longer the loaded one
    name = str(preset.get('name') or '')[:32]
    key = f'{setlist}:{number}'
    saved = looks.get(key)
    if scope == 'preset' and change.get('adopt') is True:
        if not saved or saved['name'] == name:
            return {}
        saved['name'] = name
        return kept()
    if scope == 'preset' and change.get('clear') is True:
        if key not in looks:
            return {}
        del looks[key]
        return kept()
    # A look kept under another name was another preset's (this number has been written over or the presets moved).
    entry = saved if saved and saved['name'] == name else {'name': name, 'blocks': {}}
    if scope == 'preset':
        if 'scene' not in change or (change['scene'] is not None and not scene(change['scene'])):
            return {}
        if change['scene'] is None:
            entry.pop('scene', None)
        else:
            entry['scene'] = change['scene']
    else:
        block = change.get('key')
        slot = SLOT_KEY.fullmatch(block) if isinstance(block, str) else None
        if not _block_key(block) or (not slot and block not in models):
            return {}
        own = dict(entry['blocks'].get(block) or {})
        touched = False
        if 'scene' in change:
            if change['scene'] is not None and not scene(change['scene']):
                return {}
            touched = True
            own.pop('scene', None) if change['scene'] is None else own.update(scene=change['scene'])
        if 'picture' in change:
            if change['picture'] is not None and change['picture'] not in pictures:
                return {}
            touched = True
            own.pop('picture', None) if change['picture'] is None else own.update(picture=change['picture'])
        if not touched:
            return {}
        if own:
            entry['blocks'][block] = own
        else:
            entry['blocks'].pop(block, None)
    if 'scene' in entry or entry['blocks']:
        looks[key] = entry
    else:
        looks.pop(key, None)
    return kept()


def catalog(resources, settings=None):
    """Everything the page needs to draw any block of this copy of HX Edit.

    {"models": {symbol: {name, category, key, tint, pictures, picture, scene, params}}, "controls": {display type: rules},
     "scenes": {...}, "captures": {"pictures": [url templates with {icon}]}, "nam": [NAM engine symbols],
     "pictures": {picture id: {name, group, urls}}: every picture a block can be given in place of its own (the models'
     renders as "model:<HX Edit's picture file>", the capture pictures as "capture:<id>"),
     "nam_kinds": [{name, gears}]: the kinds of NAM capture, in the block picker's order (the last takes the rest)}"""
    resources = Path(resources)
    definitions = _clean(msgpack.unpackb((resources / 'HelixModelDefs.bin').read_bytes()))
    tree = _clean(msgpack.unpackb((resources / 'HX_ModelCatalog.bin').read_bytes()))
    controls = json.loads((resources / 'HelixControls.json').read_text(encoding='utf-8', errors='replace'))
    folders = art_folders(resources, settings)
    from nam_catalog import real_gear_picture
    try:
        renders = json.loads((UI / 'helix_model_icons' / 'icons.json').read_text(encoding='utf-8')).get('icons') or {}
    except (OSError, ValueError):
        renders = {}
    assigned = assignment(settings)
    known_scenes = scenes(folders)

    def scene_for(key):
        scene = assigned['category'].get(key, assigned['default'])
        return scene if scene in known_scenes else assigned['default'] if assigned['default'] in known_scenes else None

    # A model's entry in the catalog: the first category that lists it (the NAM categories list the NAM block again).
    listed = {}
    for category in tree.get('categories') or []:
        name = str(category.get('name') or '')
        if name in ('Favorites', 'Connected Devices') or name.startswith('NAM '):
            continue
        for folder in [category, *(category.get('subcategories') or [])]:
            for entry in folder.get('models') or []:
                if isinstance(entry, dict) and entry.get('id'):
                    listed.setdefault(entry['id'], (category, entry))
    models, used, gallery = {}, set(), {}
    for model in definitions:
        if not isinstance(model, dict) or not model.get('symbolicID'):
            continue
        symbol = model['symbolicID']
        category, entry = listed.get(symbol, ({}, {}))
        label = str(category.get('name') or '')
        key = LABEL_KEYS.get(label, '')
        nam = symbol in NAM_ENGINES
        if nam:
            label, key = 'NAM', 'amp'                     # the Floor files it under Amp: the same scene
        image = str(entry.get('image') or '')
        pictures = []
        render = renders.get(image) if isinstance(renders.get(image), dict) else None
        real = render and real_gear_picture(folders.get('realgear'), render.get('render'))
        if real:
            pictures.append(_url('realgear', real.name))  # Real gear names: the real gear's picture first
        if render and 'full' in folders and (folders['full'] / Path(str(render.get('full'))).name).is_file():
            pictures.append(_url('full', Path(str(render['full'])).name))
        if image and not image.startswith('icon-') and (folders['models'] / image).is_file():
            pictures.append(_url('models', image))        # (the stock input/output pictures are strips of glyphs)
        params = parameters(model, entry.get('params'), controls)
        used.update(p['display'] for p in params)
        title = str(entry.get('name') or model.get('name') or symbol).strip()
        own = f'model:{image}' if pictures and PICTURE_ID.fullmatch(f'model:{image}') else None
        if own and not nam:
            gallery.setdefault(own, {'name': title, 'group': label, 'urls': pictures})
        models[symbol] = {'name': title, 'category': label, 'key': key,
                          'tint': list(NAM_TINT) if nam else _tint(category.get('color')) if category else list(NEUTRAL),
                          'pictures': pictures, 'picture': own, 'scene': scene_for(key), 'params': params,
                          # what HX Edit can bypass has an "@enabled" switch of its own (an input or an output has none)
                          'bypass': any(isinstance(p, dict) and p.get('symbolicID') == '@enabled' for p in model.get('params') or []),
                          # a model that plays in mono or in stereo has an "@stereo" switch of its own: HX Edit's Mono
                          # and Stereo folders are its two versions, and a stereo one costs more (load_stereo)
                          'stereo': any(isinstance(p, dict) and p.get('symbolicID') == '@stereo' for p in model.get('params') or [])}
    used.add('sync_note')
    # The models a block can be changed to, as HX Edit's own picker groups them. A model can be listed in its
    # category's Mono folder and its Stereo folder both: HX Edit offers both versions of the effect (the Stereo
    # folder is how a block is given a model's stereo version), and the reverbs' Stereo folder is theirs. An entry
    # that only points at another folder's tile (use_subcategory: the same model, in this folder too) is that tile.
    # "All" repeats the folders beside it; inputs, outputs, splits and merges are not models of a block.
    lists = []
    for category in tree.get('categories') or []:
        name = str(category.get('name') or '')
        if name in ('None', 'Favorites', 'Connected Devices', 'Input', 'Output', 'Split', 'Merge') or name.startswith('NAM '):
            continue
        folders_of = category.get('subcategories') or [category]
        tiles = {folder.get('id'): {entry['id']: entry for entry in folder.get('models') or []
                                    if isinstance(entry, dict) and entry.get('id')} for folder in folders_of}
        shelves = []
        for folder in folders_of:
            if str(folder.get('name') or '') == 'All' and len(folders_of) > 1:
                continue
            symbols = []
            for entry in folder.get('models') or []:
                if not isinstance(entry, dict) or not entry.get('id'):
                    continue
                tile = entry
                if entry.get('use_subcategory') is not None or not entry.get('name'):
                    tile = (tiles.get(entry.get('use_subcategory'), {}).get(entry['id'])
                            or listed.get(entry['id'], (None, {}))[1])
                symbol = str(entry['id'])
                if (symbol in models and tile.get('name') and not tile.get('hidden')     # HX Edit's own picker leaves these out
                        and symbol not in NAM_ENGINES and symbol not in symbols):
                    symbols.append(symbol)
            if symbols:
                shelves.append({'name': str(folder.get('name') or '') if folder is not category else '', 'models': symbols})
        if shelves:
            lists.append({'name': name, 'tint': _tint(category.get('color')), 'folders': shelves})
    capture_pictures = [_url(host, '{icon}.png').replace('%7Bicon%7D', '{icon}')
                        for host in ('capturesfull', 'captures') if host in folders]
    try:
        icons = capture_icons.known_icons()
    except (OSError, ValueError, KeyError):
        icons = ()
    for icon in icons if capture_pictures else ():
        gallery[f'capture:{icon}'] = {'name': icon.replace('_', ' ').capitalize(), 'group': 'NAM',
                                      'urls': [url.replace('{icon}', quote(icon)) for url in capture_pictures]}
    return {'models': models, 'controls': {display: _control(controls, display) for display in sorted(used) if display},
            'scenes': known_scenes, 'captures': {'pictures': capture_pictures}, 'nam': list(NAM_ENGINES), 'lists': lists,
            'pictures': gallery, 'nam_kinds': [{'name': name, 'gears': list(gears)} for name, gears in NAM_KINDS]}


def model_loads(resources):
    """{model: DSP load} as HX Edit counts it (HelixModelDefs.bin) for a block as HX Edit makes it, for checking a
    DSP's room before a model is changed and what a block costs. A model's figure is its own (`load`); one that is
    stereo only has no mono figure in HX Edit's definitions (the legacy reverbs, Ping Pong, the rotary speakers...):
    its `load_stereo` is what it costs. (A model that plays in mono or in stereo has @stereo off as a new block;
    model_stereo_loads has the stereo figure.)
    """
    return {symbol: mono if mono is not None else stereo
            for symbol, (mono, stereo) in _loads(resources).items() if mono is not None or stereo is not None}


def model_stereo_loads(resources):
    """{model: DSP load in stereo} as HX Edit counts it (HelixModelDefs.bin's load_stereo): what a model with an
    @stereo switch of its own costs with it on, and a stereo-only model costs always (model_loads has that one). A
    model HX Edit gives no load_stereo is absent: it has no stereo version (or no figure at all)."""
    return {symbol: stereo for symbol, (_, stereo) in _loads(resources).items() if stereo is not None}


def _loads(resources):
    """{model: (its mono `load`, its stereo `load_stereo`)} of HelixModelDefs.bin, each None where HX Edit has none."""
    try:
        definitions = _clean(msgpack.unpackb((Path(resources) / 'HelixModelDefs.bin').read_bytes()))
    except (OSError, ValueError, msgpack.exceptions.ExtraData):
        return {}

    def figure(value):
        return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None

    return {model['symbolicID']: (figure(model.get('load')), figure(model.get('load_stereo')))
            for model in definitions if isinstance(model, dict) and model.get('symbolicID')}
