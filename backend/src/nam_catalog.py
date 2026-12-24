"""Build the NAM catalog from the local HX Edit 3.82 resources."""

import copy
import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import tempfile
import threading
import time
from xml.etree import ElementTree as ET

import msgpack

from nam_inventory import HX_NAM_DEVICES

import ui_assets


ROOT = Path(__file__).resolve().parent
UI = ui_assets.UI                              # the pictures and display names (frontend/ui, or ui/ in the bundle)
EXE_HASH = 'f7faac4996164f9039c9ae3ca8d85cd135c5bceae8a511c8921a1244046cab66'
NAM_SYMBOL = 'HD2_AmpNAMLite'
NAM_ID = 380
# helix-lt-nam's NAM4_LAYERS firmware (lt_port.py --layers) adds three lighter NAM blocks. HX Edit sums the
# DSP load itself, so it has to know them (load = the firmware's cost / 100) or it greys out blocks that fit.
# On with "namLayers": true in settings.json or HX_EDIT_NAM_LAYERS=1: other firmwares lack these blocks.
# (symbol, Helix.sym id = the firmware's preset id, name, load)
NAM_LAYER_MODELS = (('HD2_AmpNAMLite20', 382, 'NAM Lite 20', 33.0), ('HD2_AmpNAMLite16', 516, 'NAM Lite 16', 29.5),
                    ('HD2_AmpNAMLite14', 572, 'NAM Lite 14', 27.7))
NAM_LAYERS_LOAD = 36.5                    # NAM A2 Lite on that firmware (3650: its layer check)
# The NAM5_PEDAL firmware (lt_port.py --pedal) adds a fifth block for pedal models (tools/nam_pedal.py).
# On with "namPedal": true or HX_EDIT_NAM_PEDAL=1 (on the Helix LT it implies the three lighter blocks:
# nam_layers()). The Floor's pedal port has the pedal block only, so patch_catalog takes them apart.
NAM_PEDAL_MODEL = ('HD2_AmpNAMPedal', 768, 'NAM Pedal', 7.5)    # the firmware's 750 (hx-unbound-floor#15)
# The HX Unbound Floor's NAM_LAYERS=1 build has two of the LT's lighter blocks, NAM Lite 16 and (since 2026-11-28) NAM
# Lite 14 (same symbols and preset ids), at their own costs (floor_firmware.FloorFirmware.lite16_cost / lite14_cost); the
# LT's Lite 20 is not on the Floor.
NAM_LITE16_MODEL = NAM_LAYER_MODELS[1]
NAM_LITE14_MODEL = NAM_LAYER_MODELS[2]
HX_NAM_ID = 555
HX_NAM_SYMBOL = 'HD2_DistNAMLite'
DEVICE_IDS = (0x00210004, 0x00210001)  # Helix LT and Helix Floor
SETTINGS = Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'HX Edit NAM' / 'settings.json'
SIDEBAR_WIDTHS = (220, 600)  # Stock width to the widest nam_view.js allows


def nul(value):
    return value + '\0'


# The "Real gear names" choice (HX Unbound menu, settings.json "realNames"; off unless turned on): the names the HX
# Unbound Floor firmware can show on the unit (hx-unbound-floor helix-floor/names/real_names.csv).
REAL_NAMES = UI / 'real_names.csv'
REAL_NAMES_KEY = 'realNames'


def real_names_on():
    return load_settings().get(REAL_NAMES_KEY) is True


# Optional real-gear pictures for "Real gear names": a folder of <render>.png (the render ids of
# helix_model_icons/icons.json, any size, transparent) kept on this PC only. The pack is never part of this repository
# or its releases; only this code reads it. settings.json "realGearArt": the folder, or {"folder": ..., "variant":
# "named" | "plain"} (a folder holding named/ and plain/ uses the variant's subfolder, "named" unless set);
# HX_EDIT_REAL_GEAR_ART names one for a test build (the same, as a folder or JSON). Used only while "realNames" is
# true; a render the folder lacks keeps its normal picture.
REAL_GEAR_ART_KEY = 'realGearArt'
REAL_GEAR_ART_ENV = 'HX_EDIT_REAL_GEAR_ART'
REAL_GEAR_VARIANTS = ('named', 'plain')


# "Show gear as" (Floor look's Art packs): one choice for the names and the pictures, in HX Edit and on the Floor
# (settings.json "showGearAs", written with "realNames" and "realGearArt" so the three never disagree). The menu's Real
# gear names switch still moves "realNames": with it off the choice is Helix names whatever "showGearAs" says.
GEAR_CHOICE_KEY = 'showGearAs'
GEAR_CHOICES = ('helix-3d', 'real-3d', 'real-named', 'real-plain')
REAL_GEAR_HOME = Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'HX Edit NAM' / 'art' / 'real-gear'   # (the download's)


def _chosen_art(settings):
    """settings "realGearArt" (or HX_EDIT_REAL_GEAR_ART): (folder or None, variant or None); False when it is unreadable."""
    chosen = os.environ.get(REAL_GEAR_ART_ENV) or settings.get(REAL_GEAR_ART_KEY)
    if isinstance(chosen, str) and chosen.lstrip().startswith('{'):
        try:
            chosen = json.loads(chosen)
        except ValueError:
            return False
    folder, variant = (chosen.get('folder'), chosen.get('variant')) if isinstance(chosen, dict) else (chosen, None)
    return (folder if isinstance(folder, str) and folder.strip() else None), (variant if variant in REAL_GEAR_VARIANTS else None)


def gear_choice(settings=None):
    """How gear shows: "helix-3d" (Helix names, 3D renders), "real-3d" (real names, 3D renders), "real-named" or
    "real-plain" (real names, the real-gear pictures with or without logos). From "showGearAs"; an older settings file
    without it: real names with a real-gear folder named = that folder's variant, real names alone = "real-3d"."""
    settings = load_settings() if settings is None else settings
    if not isinstance(settings, dict) or settings.get(REAL_NAMES_KEY) is not True:
        return 'helix-3d'
    said = settings.get(GEAR_CHOICE_KEY)
    if said in GEAR_CHOICES[1:]:
        return said
    art = _chosen_art(settings)
    if not art or not art[0]:
        return 'real-3d'
    return 'real-' + (art[1] or REAL_GEAR_VARIANTS[0])


def save_gear_choice(choice):
    """Show gear as: "showGearAs", "realNames" and, for real-gear pictures, "realGearArt"'s variant, in one write (the
    folder stays; the download's own folder when none was named). False for an unknown choice."""
    if choice not in GEAR_CHOICES:
        return False
    with SETTINGS_LOCK:
        settings = load_settings()
        settings[GEAR_CHOICE_KEY] = choice
        settings[REAL_NAMES_KEY] = choice != 'helix-3d'
        if choice in ('real-named', 'real-plain'):
            art = settings.get(REAL_GEAR_ART_KEY)
            folder = art.get('folder') if isinstance(art, dict) else art if isinstance(art, str) and not art.lstrip().startswith('{') else None
            settings[REAL_GEAR_ART_KEY] = {'folder': folder or str(REAL_GEAR_HOME), 'variant': choice.split('-', 1)[1]}
        write_settings(settings)
    return True


def real_gear_art(settings=None):
    """The folder of real-gear <render>.png pictures to use now, or None (Show gear as is not a real-gear choice, Real
    gear names off, nothing chosen, or the folder is not there). settings: settings.json's contents (read when None)."""
    settings = load_settings() if settings is None else settings
    if not isinstance(settings, dict) or settings.get(REAL_NAMES_KEY) is not True:
        return None
    choice = gear_choice(settings)
    if choice not in ('real-named', 'real-plain'):
        return None
    art = _chosen_art(settings)
    if art is False:
        return None
    folder = art[0] or (str(REAL_GEAR_HOME) if settings.get(GEAR_CHOICE_KEY) == choice else None)
    if not folder:
        return None
    folder = Path(folder.strip()).expanduser()
    variant = choice.split('-', 1)[1]
    if (folder / variant).is_dir():
        folder = folder / variant
    return folder if folder.is_dir() else None


def real_gear_picture(folder, render):
    """The real-gear picture of one render id in that folder, or None."""
    if not folder or not isinstance(render, str) or not render or '/' in render or '\\' in render:
        return None
    picture = Path(folder) / f'{render}.png'
    return picture if picture.is_file() else None


def model_names(custom_path):
    """The names to show instead of HX Edit's own: the real gear names when chosen, and on top of them the player's own
    file (read_custom_names), which wins for the models it lists."""
    return {**(read_names(REAL_NAMES) if real_names_on() else {}), **read_custom_names(custom_path)}


def read_custom_names(default_path):
    return read_names(Path(os.environ.get('HX_EDIT_NAM_NAMES') or default_path).expanduser())


def read_names(path):
    if not path.is_file():
        return {}
    names = {}
    with path.open(newline='', encoding='utf-8-sig') as rows:
        reader = csv.DictReader(rows)
        if not {'internal', 'real_name'}.issubset(reader.fieldnames or ()):
            raise ValueError(f'{path} must have internal and real_name columns.')
        for row in reader:
            symbol = (row['internal'] or '').strip()
            name = (row['real_name'] or '').strip()
            if not symbol or not name:
                continue
            if '\0' in symbol or '\0' in name:
                raise ValueError(f'{path} contains a NUL character on line {reader.line_num}.')
            names[nul(symbol)] = nul(name)
            # HX Edit can share one entry between Mono and Stereo variants.
            for suffix in ('Mono', 'Stereo'):
                if symbol.endswith(suffix):
                    names.setdefault(nul(symbol.removesuffix(suffix)), nul(name))
    names.pop(nul(NAM_SYMBOL), None)
    names.pop(nul(HX_NAM_SYMBOL), None)
    return names


def rename_stock_models(resources, names):
    definitions_path = resources / 'HelixModelDefs.bin'
    catalog_path = resources / 'HX_ModelCatalog.bin'
    definitions = msgpack.unpackb(definitions_path.read_bytes())
    catalog = msgpack.unpackb(catalog_path.read_bytes())
    for model in definitions:
        symbol = model['symbolicID\0']
        if symbol in names:
            model['name\0'] = names[symbol]
    for category in catalog['categories\0']:
        for folder in [category, *category.get('subcategories\0', [])]:
            for model in folder.get('models\0', []):
                if 'name\0' in model and model['id\0'] in names:
                    model['name\0'] = names[model['id\0']]
    definitions_path.write_bytes(msgpack.packb(definitions, use_single_float=True))
    catalog_path.write_bytes(msgpack.packb(catalog, use_single_float=True))


def nam_pedal():
    return os.environ.get('HX_EDIT_NAM_PEDAL') == '1' or load_settings().get('namPedal') is True


def nam_layers():
    return (os.environ.get('HX_EDIT_NAM_LAYERS') == '1' or load_settings().get('namLayers') is True
            or nam_pedal())


def patch_catalog(resources, layers=False, pedal=False, *, nam_load=None, pedal_load=None, lite16_load=None,
                  lite14_load=None):
    """Add the NAM blocks to HX Edit's catalog. nam_load / pedal_load: the firmware's costs / 100 (the Floor's
    profile, floor_firmware.py); None keeps the defaults (36.0, 36.5 with the LT's layers, the pedal's 7.5).
    lite16_load: the Floor's NAM Lite 16 block at this load (its cost / 100); None: no such block (layers=True, the
    LT's three lighter blocks, has its own). lite14_load: the same for NAM Lite 14."""
    symbols_path = resources / 'Helix.sym'
    definitions_path = resources / 'HelixModelDefs.bin'
    catalog_path = resources / 'HX_ModelCatalog.bin'

    symbols = json.loads(symbols_path.read_bytes())
    if symbols[NAM_ID]['symbol'] != 'HelixPlugin_AppDSPFlow1Input':
        raise ValueError('Unexpected HX Edit symbol table at model ID 380.')

    definitions = msgpack.unpackb(definitions_path.read_bytes())
    by_symbol = {model['symbolicID\0']: model for model in definitions}
    model = copy.deepcopy(by_symbol['HD2_AmpLine6Clarity\0'])
    amp_params = {p['symbolicID\0']: p for p in model['params\0']}
    slot = dict(by_symbol['HD2_ImpulseResponse1024\0']['params\0'][0])
    slot['name\0'] = 'Model\0'
    polarity = next(p for p in by_symbol['HD2_PreampVintagePre\0']['params\0']
                    if p['symbolicID\0'] == 'Polarity\0')
    parameters = [slot]
    for name in ('Drive', 'Bass', 'Mid', 'Treble', 'Presence', 'ChVol'):
        parameter = amp_params[nul(name)]
        parameter['default\0'] = 0.5
        if name == 'Drive':
            parameter['name\0'] = 'Input\0'
        parameters.append(parameter)
    parameters.append(polarity)
    model['devices\0'] = [{'id\0': device, 'version\0': '0x03800000\0'} for device in DEVICE_IDS]
    model['params\0'] = parameters + [amp_params['@enabled\0'], amp_params['@bypassvolume\0']]
    del model['cablink\0'], model['ircablink\0']
    if nam_load is None:
        nam_load = NAM_LAYERS_LOAD if layers else 36.0
    blocks = [(NAM_SYMBOL, NAM_ID, 'NAM A2 Lite', nam_load)]
    blocks += list(NAM_LAYER_MODELS) if layers else []
    blocks += [NAM_LITE16_MODEL[:3] + (lite16_load,)] if lite16_load is not None and not layers else []
    blocks += [NAM_LITE14_MODEL[:3] + (lite14_load,)] if lite14_load is not None and not layers else []
    blocks += [NAM_PEDAL_MODEL[:3] + (NAM_PEDAL_MODEL[3] if pedal_load is None else pedal_load,)] if pedal else []
    for symbol, sym_id, name, load in blocks:
        if sym_id != NAM_ID and not symbols[sym_id]['symbol'].startswith(('Helix', 'HD2_MikeFiller')):
            raise ValueError(f'Unexpected HX Edit symbol table at model ID {sym_id}.')
        symbols[sym_id] = {'symbol': symbol, 'parameters': [p['symbolicID\0'].rstrip('\0') for p in parameters]}
        block = copy.deepcopy(model)
        block.update({'name\0': nul(name), 'symbolicID\0': nul(symbol), 'load\0': load})
        definitions.append(block)

    catalog = msgpack.unpackb(catalog_path.read_bytes())
    amp = next(c for c in catalog['categories\0'] if c['name\0'] == 'Amp\0')
    folders = amp['subcategories\0']
    guitar = next(c for c in folders if c['name\0'] == 'Guitar\0')
    tile = next(m for m in guitar['models\0'] if m['id\0'] == 'HD2_AmpLine6Clarity\0')
    folders.append({'id\0': max(c['id\0'] for c in folders) + 1, 'name\0': 'NAM\0', 'models\0': [{
        'id\0': nul(symbol),
        'name\0': nul(name),
        'image\0': tile['image\0'],
        'params\0': [{p['symbolicID\0']: p['name\0']} for p in parameters],
    } for symbol, _, name, _ in blocks]})

    symbols_path.write_text(json.dumps(symbols, indent=2) + '\n', encoding='utf-8')
    definitions_path.write_bytes(msgpack.packb(definitions, use_single_float=True))
    catalog_path.write_bytes(msgpack.packb(catalog, use_single_float=True))


# The NAM block categories, in list order: (name, icon file, the block row's trailing spaces).
# Each is a top-level category of its own, so a capture type is one click, with no dropdown. The
# block row in category n is the model name followed by n spaces; tone_view.js (captureGroup)
# maps a capture's type to the same number and lists that type's captures under the row.
# Numbered in this order (tone_view.captureGroup, the row tags). Favorites are HX Edit's own.
NAM_CATEGORY_GROUPS = (('NAM Amp', 'FX_HX_Category_NAM_Amp.png'), ('NAM Amp + cab', 'FX_HX_Category_NAM_AmpCab.png'),
                       ('NAM Cab', 'FX_HX_Category_NAM_Cab.png'), ('NAM Pedal', 'FX_HX_Category_NAM_Pedal.png'),
                       ('NAM Other', 'FX_HX_Category_NAM_Other.png'))
NAM_CATEGORY_COLOR = '0xB070E0'
# The block picker's side dropdown: All (first, so a category opens on it the first time), Guitar
# and Bass. Ids: stock Amp's Guitar 1 and Bass 2; All is 99 (no stock subcategory uses it).
PICKER_SIDES = (('All', 99), ('Guitar', 1), ('Bass', 2))
SIDED_STOCK_CATEGORIES = ('Amp', 'Preamp')   # get an All side over their own subcategories
NAM_CATEGORY_ICONS = UI / 'nam_category_icons'
CAPTURE_ICONS = UI / 'nam_capture_icons'  # capture_icons.py
# The row after which the NAM categories start. tone_view.js asks HX Edit to draw its own
# one-pixel separator along the bottom of this row (list item flag bit 1), so the divider costs
# no row of its own and cannot be hovered or chosen.
NAM_SECTION_AFTER = 'Looper'


def nam_category_rows(index, models):
    """The NAM A2 Lite block row(s) for category `index`, marked by `index` trailing spaces."""
    rows = copy.deepcopy(models)
    for row in rows:
        row['name\0'] = row['name\0'].rstrip('\0') + ' ' * index + '\0'
    return rows


# Model lock buttons: two padlock images added to HX Edit's main image bundle, and two hidden
# push buttons in every parameter row (res/slider.xml), just left of the value menu. nam_view
# shows one of them on a NAM block's Model row only.
MODEL_LOCK_IMAGES = ((7001, 'model_locked.png'), (7002, 'model_unlocked.png'))
MODEL_LOCK_BUTTONS = (('nlkd', 'Model locked', 7001), ('nulk', 'Model unlocked', 7002))


def add_bundle_images(bundle, images):
    """Append (id, png bytes, frames) entries to an XGIM image bundle.

    Layout (main.imb of HX Edit 3.82): 'XGIM', u32 table offset, u32 count, u32 0, the PNGs back
    to back, then the table: per image u32 id, offset, size, frame count (stacked vertically), 1.
    Big-endian. XML <image> values are these ids. HX Edit keeps the first image it loads for an id
    across all bundles (ids 104 and 105 were taken: the padlocks never drew), so new ids are 7000+.
    Images already present by id are left alone.
    """
    if bundle[:4] != b'XGIM':
        raise ValueError('Not an XGIM image bundle')
    table, count, zero = struct.unpack('>III', bundle[4:16])
    if zero != 0 or table + 20 * count != len(bundle):
        raise ValueError('Unexpected XGIM image bundle layout')
    entries = [struct.unpack('>5I', bundle[table + 20 * k:table + 20 * (k + 1)]) for k in range(count)]
    known = {entry[0] for entry in entries}
    data = bytearray(bundle[:table])
    for identity, png, frames in images:
        if identity in known:
            continue
        if png[:8] != b'\x89PNG\r\n\x1a\n':
            raise ValueError('Bundle images must be PNG')
        entries.append((identity, len(data), len(png), frames, 1))
        data += png
    if len(entries) == count:
        return bundle
    data[4:16] = struct.pack('>III', len(data), len(entries), 0)
    return bytes(data) + b''.join(struct.pack('>5I', *entry) for entry in entries)


def model_lock_slider_xml(source):
    root = ET.fromstring(source)
    views = root.findall("./panel_widget[@id='slvw']")
    if len(views) != 1 or len(views[0].findall("text_menu_widget[@id='menu']")) != 1:
        raise ValueError('Model lock requires the stock slider view')
    view = views[0]
    ours = {identity for identity, _, _ in MODEL_LOCK_BUTTONS}
    present = {node.get('id') for node in view if node.get('id') in ours}
    if present:
        if present != ours:
            raise ValueError('Partial model lock resources')
        return source
    for identity, name, image in MODEL_LOCK_BUTTONS:
        button = ET.SubElement(view, 'pushbutton_widget', {
            'height': '16', 'id': identity, 'left': '0', 'name': name, 'top': '0', 'width': '16'})
        # The value menu is 150 wide and 23 from the right edge: the padlock sits 5 px left of it.
        ET.SubElement(button, 'anchor_pos', right='178', top='1')
        ET.SubElement(button, 'visible').text = 'no'
        ET.SubElement(button, 'bg_color').text = '0x00000000'
        ET.SubElement(button, 'image').text = str(image)
        ET.SubElement(button, 'button_repeat').text = 'no'
    return ET.tostring(root, encoding='utf-8')


def patch_model_lock(resources):
    """Add the Model lock padlocks to a prepared copy (part of the NAM category experiment)."""
    bundle = resources / 'main.imb'
    source = bundle.read_bytes()
    patched = add_bundle_images(source, [(identity, (NAM_CATEGORY_ICONS / name).read_bytes(), 4)
                                         for identity, name in MODEL_LOCK_IMAGES])
    if patched != source:
        bundle.write_bytes(patched)
    slider = resources / 'slider.xml'
    source = slider.read_bytes()
    patched = model_lock_slider_xml(source)
    if patched != source:
        slider.write_bytes(patched)


def add_capture_pictures(resources):
    """The gear pictures of nam_capture_icons/, as res/icons_models/NAMCAP_<id>.png: tone_view
    loads them by name for the capture rows of the NAM categories."""
    models = resources / 'icons_models'
    for picture in sorted(CAPTURE_ICONS.glob('*.png')):
        shutil.copyfile(picture, models / f'NAMCAP_{picture.name}')
    # Pictures uploaded in the library window are added when the editor starts (Library.publish_pictures).


MODEL_ART = UI / 'helix_model_icons' / 'hxedit'   # helix_model_icons/README.md


MODEL_STOCK, MODEL_GEAR = 'icons_models_stock', 'icons_models_3d'
MODEL_REAL_GEAR = 'icons_models_realgear'      # in the prepared copy only: the real-gear pictures at HX Edit's sizes


def model_renders():
    """HX Edit's picture file -> its render id (helix_model_icons/icons.json)."""
    try:
        icons = json.loads((UI / 'helix_model_icons' / 'icons.json').read_text(encoding='utf-8')).get('icons') or {}
    except (OSError, ValueError):
        return {}
    return {name: entry['render'] for name, entry in icons.items()
            if isinstance(entry, dict) and isinstance(entry.get('render'), str)}


def fit_real_gear(source, like, target):
    """target: the real-gear picture source made at the size of the 3D picture like, filling the box its gear fills
    there (so the stock picture's margins stay), centred in it. Needs Pillow; False when it cannot be made."""
    try:
        from PIL import Image
    except ImportError:
        return False
    try:
        with Image.open(like) as shape:
            size, box = shape.size, shape.convert('RGBA').getchannel('A').getbbox()
        with Image.open(source) as art:
            art = art.convert('RGBA')
            cut = art.getchannel('A').getbbox()
            if not cut:
                return False
            art = art.crop(cut)
    except (OSError, ValueError):
        return False
    left, top, right, bottom = box or (0, 0, *size)
    scale = min((right - left) / art.width, (bottom - top) / art.height)
    width, height = max(1, round(art.width * scale)), max(1, round(art.height * scale))
    art = art.resize((width, height), Image.LANCZOS)
    canvas = Image.new('RGBA', size, (0, 0, 0, 0))
    canvas.alpha_composite(art, (left + (right - left - width) // 2, top + (bottom - top - height) // 2))
    target.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(target, optimize=False)
    return True


def patch_model_art(resources, real_gear=None):
    """Optional: HX Edit's own model pictures (res/icons_models) replaced by the matching 3D renders
    of helix_model_icons, each made at its stock picture's size and named after it. Pictures with no
    replacement (the input/output frame strips) stay stock. Returns how many were replaced.

    Both sets are kept beside them (Reveal B12): res/icons_models_stock (HX Edit's own, saved before the first
    replacement; a picture already replaced is never saved as stock) and res/icons_models_3d (every model picture as
    the Workbench and Focus Mode show them: the renders, the stock ones where there is no render), so the launch can
    put either in place (choose_model_art) and the panes keep the 3D gear whichever HX Edit shows.

    real_gear: a folder of real-gear <render>.png (real_gear_art()); where it has a model's render, that picture is
    used instead of the 3D one, made at the same size here in the prepared copy (res/icons_models_realgear)."""
    resources = Path(resources)
    models = resources / 'icons_models'
    stock, gear = resources / MODEL_STOCK, resources / MODEL_GEAR
    renders = model_renders() if real_gear else {}
    made = resources / MODEL_REAL_GEAR
    shutil.rmtree(made, ignore_errors=True)        # (a reused copy: the last launch's, perhaps with another choice)
    replaced = 0
    for picture in sorted(MODEL_ART.glob('*.png')):
        target = models / picture.name
        if target.is_file():
            source = picture
            real = real_gear_picture(real_gear, renders.get(picture.name))
            if real and fit_real_gear(real, picture, made / picture.name):
                source = made / picture.name
            kept = stock / picture.name
            if not kept.is_file() and target.read_bytes() not in (picture.read_bytes(), source.read_bytes()):
                stock.mkdir(exist_ok=True)
                shutil.copyfile(target, kept)
            shutil.copyfile(source, target)
            replaced += 1
    if replaced:
        gear.mkdir(exist_ok=True)
        for picture in models.glob('*.png'):
            if not picture.name.startswith('CHAIN'):
                shutil.copyfile(picture, gear / picture.name)
    return replaced


def choose_model_art(resources, gear):
    """HX Edit's model pictures as "Chain pictures" chooses them (Reveal B12): its own (gear False: the saved stock
    ones back in res/icons_models) or the 3D renders (gear True). Only pictures a set holds are copied; a copy that
    never saved its stock pictures keeps what it has. Returns how many were copied."""
    source = Path(resources) / (MODEL_GEAR if gear else MODEL_STOCK)
    models = Path(resources) / 'icons_models'
    copied = 0
    for picture in sorted(source.glob('*.png')) if source.is_dir() else []:
        target = models / picture.name
        if target.is_file() and target.read_bytes() != picture.read_bytes():
            shutil.copyfile(picture, target)
            copied += 1
    return copied


CHAIN_MODELS = UI / 'helix_model_icons' / 'chain'      # make_chain_pictures.py
CHAIN_CAPTURES = CAPTURE_ICONS / 'chain'
# The same with a grey ring, for bypassed blocks: (folder of the coloured ones, of the grey ones, file prefixes).
CHAIN_SETS = ((CHAIN_MODELS, UI / 'helix_model_icons' / 'chain_off', ''),
              (CHAIN_CAPTURES, CAPTURE_ICONS / 'chain_off', 'NAMCAP_'))
# The large ones ("Large pictures in the signal chain"), copied as CHAINL_ / CHAINL_OFF_.
CHAIN_LARGE_SETS = ((UI / 'helix_model_icons' / 'chain_large', UI / 'helix_model_icons' / 'chain_large_off', ''),
                    (CAPTURE_ICONS / 'chain_large', CAPTURE_ICONS / 'chain_large_off', 'NAMCAP_'))


# The large ones without the glow ("Glow behind them" turned off), copied as CHAINP_.
CHAIN_PLAIN_SETS = ((UI / 'helix_model_icons' / 'chain_large_plain', ''), (CAPTURE_ICONS / 'chain_large_plain', 'NAMCAP_'))


def patch_chain_art(resources):
    """The signal-chain pictures (HX Unbound menu, Options: "3D pictures in the signal chain"): each stock model's
    3D render and each NAM capture picture at the chain icon's size, as res/icons_models/CHAIN_<stock file> and
    CHAIN_NAMCAP_<id>.png, and CHAIN_OFF_... dimmed for bypassed blocks; the large set ("Large pictures in the
    signal chain") as CHAINL_ / CHAINL_OFF_, and the large ones without their glow as CHAINP_. tone_view shows them
    only while the option is on. Returns how many were added."""
    models = resources / 'icons_models'
    added = 0
    for sets, tag in ((CHAIN_SETS, 'CHAIN'), (CHAIN_LARGE_SETS, 'CHAINL')):
        for on, off, prefix in sets:
            for picture in sorted(on.glob('*.png')):
                if not prefix and not (models / picture.name).is_file():
                    continue                  # a stock picture this copy of HX Edit does not have
                shutil.copyfile(picture, models / f'{tag}_{prefix}{picture.name}')
                added += 1
                if (off / picture.name).is_file():
                    shutil.copyfile(off / picture.name, models / f'{tag}_OFF_{prefix}{picture.name}')
                    added += 1
    for plain, prefix in CHAIN_PLAIN_SETS:
        for picture in sorted(plain.glob('*.png')):
            if not prefix and not (models / picture.name).is_file():
                continue
            shutil.copyfile(picture, models / f'CHAINP_{prefix}{picture.name}')
            added += 1
    return added


def chain_art_files(resources):
    """The CHAIN*.png pictures a prepared copy has (tone_view asks HX Edit only for these)."""
    try:
        return sorted(path.name for path in (Path(resources) / 'icons_models').glob('CHAIN*.png'))
    except OSError:
        return []


def patch_nam_category(resources):
    """Experiment: NAM capture categories in the block selector, under their own heading.

    Run after patch_catalog on a prepared copy. HX Edit lists catalog categories it does not
    know (experiments of November 13: a "NAM" category showed after IR, was usable, and the block
    took its colour; capture rows under it worked; a heading or divider row of its own showed but
    took a full row and highlighted on hover). The list is laid out as:

        None, Favorites, Distortion ... Looper     stock, unchanged; a thin line under Looper
        NAM Amp / NAM Amp + cab / NAM Pedal / NAM Other

    Every NAM category has All, Guitar and Bass sides (the dropdown HX Edit's own Amp has), and
    stock Amp and Preamp get an All side first. Each side holds the NAM A2 Lite block row, tagged by
    trailing spaces: the group's number plus 4 per side (tone_view.captureView).
    The Amp > NAM subcategory that patch_catalog adds is removed, so the stock section is stock.
    No model, parameter or firmware identity changes. Only with the launcher's --nam-category.
    """
    patch_model_lock(resources)
    catalog_path = resources / 'HX_ModelCatalog.bin'
    catalog = msgpack.unpackb(catalog_path.read_bytes())
    categories = catalog['categories\0']
    if any(category['name\0'] == nul(NAM_CATEGORY_GROUPS[0][0]) for category in categories):
        return
    amp = next(category for category in categories if category['name\0'] == 'Amp\0')
    folder = next(folder for folder in amp['subcategories\0'] if folder['name\0'] == 'NAM\0')
    models = folder['models\0']
    amp['subcategories\0'].remove(folder)

    icons = resources / 'icons_category'
    for _, name in NAM_CATEGORY_GROUPS:
        shutil.copyfile(NAM_CATEGORY_ICONS / name, icons / name)
    add_capture_pictures(resources)
    patch_chain_art(resources)

    identifier = max(category['id\0'] for category in categories)
    after_stock = next(index for index, category in enumerate(categories)
                       if category['name\0'] == nul(NAM_SECTION_AFTER)) + 1
    section = []
    for index, (name, icon) in enumerate(NAM_CATEGORY_GROUPS, 1):
        category = {'id\0': identifier + index, 'name\0': nul(name), 'shortName\0': 'NAM\0',
                    'image\0': nul(icon), 'color\0': nul(NAM_CATEGORY_COLOR)}
        # Each side holds the NAM A2 Lite row tagged with group + 4 x side spaces (All 1-4, Guitar
        # 5-8, Bass 9-12): tone_view.captureView reads the group and side back from it.
        # The NAM Pedal block (pedal firmware builds) is listed in NAM Pedal only (pedal captures): everywhere else a
        # capture is reached through its own row, and a pedal version through its library chip.
        # The Floor's NAM Lite 16 block (when its firmware has it) is listed in every category: a Light version can be
        # made of any capture, and Put on block switches the block to it by this row (tone_view.switchModel).
        # (NAM Lite 14 likewise, for a Lighter version)
        lite = [nul(m[0]) for m in (NAM_LITE16_MODEL, NAM_LITE14_MODEL)
                if any(row['id\0'] == nul(m[0]) for row in models)] \
            if not any(m['id\0'] == nul(NAM_LAYER_MODELS[0][0]) for m in models) else []
        rows = models if name == 'NAM Pedal' else [m for m in models if m['id\0'] in [nul(NAM_SYMBOL)] + lite]
        category['subcategories\0'] = [
            {'name\0': nul(side), 'id\0': ident,
             'models\0': nam_category_rows(index + len(NAM_CATEGORY_GROUPS) * position, rows)}
            for position, (side, ident) in enumerate(PICKER_SIDES)]
        section.append(category)
    categories[after_stock:after_stock] = section
    # HX Edit's own Amp and Preamp: an All side first, listing every model of their subcategories.
    for category in categories:
        if category['name\0'].rstrip('\0') in SIDED_STOCK_CATEGORIES and category.get('subcategories\0'):
            folders = category['subcategories\0']
            if any(folder['name\0'] == 'All\0' for folder in folders):
                continue
            every = [copy.deepcopy(model) for folder in folders for model in folder['models\0']]
            folders.insert(0, {'name\0': 'All\0', 'id\0': PICKER_SIDES[0][1], 'models\0': every})
    catalog_path.write_bytes(msgpack.packb(catalog, use_single_float=True))



def patch_hx_catalog(resources, hx_nam):
    symbols_path = resources / 'Helix.sym'
    definitions_path = resources / 'HelixModelDefs.bin'
    catalog_path = resources / 'HX_ModelCatalog.bin'
    controls_path = resources / 'HelixControls.json'
    symbols = json.loads(symbols_path.read_bytes())
    donor = symbols[HX_NAM_ID]
    if donor['symbol'] != 'HD2_DistXenomorphFuzzMono':
        raise ValueError('Unexpected HX Edit symbol table at model ID 555.')

    definitions = msgpack.unpackb(definitions_path.read_bytes())
    stock_id = 'HD2_DistXenomorphFuzz\0'
    model = copy.deepcopy(next(model for model in definitions if model['symbolicID\0'] == stock_id))
    params = model['params\0'][:10]
    labels = ('Input', 'Treble', 'Output', 'Polarity', 'Bass', 'Mid', 'Model', 'Mid Freq', 'Q', 'High Cut')
    defaults = (0.5, 0.5, 0.5, 0, 0.5, 0.5, 1.0, 650.0, 0, 1.0)
    for param, label, default in zip(params, labels, defaults):
        param['name\0'] = nul(label)
        param['default\0'] = default
    # ID 555 still uses the donor's parameter positions and types on the wire.
    params[3]['displayType\0'] = 'polarity\0'
    params[6].update({'displayType\0': 'ir_select\0', 'min\0': 1.0, 'max\0': 128.0})
    params[7].update({'min\0': 150.0, 'max\0': 3000.0})
    params[8]['displayType\0'] = 'nam_hx_q\0'
    symbols[HX_NAM_ID] = {**donor, 'symbol': HX_NAM_SYMBOL}
    model.update({
        'name\0': 'NAM A2 Lite\0', 'symbolicID\0': nul(HX_NAM_SYMBOL), 'stereo\0': False,
        'load\0': 22.75, 'devices\0': [{'id\0': HX_NAM_DEVICES[hx_nam][1], 'version\0': '0x03800000\0'}],
        'params\0': params + [param for param in model['params\0'] if param['symbolicID\0'] == '@enabled\0'],
    })
    del model['load_stereo\0']
    definitions.append(model)

    catalog = msgpack.unpackb(catalog_path.read_bytes())
    categories = {category['name\0']: category for category in catalog['categories\0']}
    mono, stereo = (next(folder['models\0'] for folder in categories['Distortion\0']['subcategories\0']
                         if folder['name\0'] == name) for name in ('Mono\0', 'Stereo\0'))
    mono_index = next(index for index, tile in enumerate(mono) if tile['id\0'] == stock_id)
    stereo_index = next(index for index, tile in enumerate(stereo) if tile['id\0'] == stock_id)
    stock_tile = mono[mono_index]
    # The stock stereo tile inherits the mono tile, which now has to stand on its own.
    stereo[stereo_index] = stock_tile
    nam_tile = {**stock_tile, 'id\0': nul(HX_NAM_SYMBOL), 'name\0': model['name\0'],
                'params\0': [{p['symbolicID\0']: p['name\0']} for p in params]}
    if hx_nam == 'stomp':
        del mono[mono_index]
        folder = next(folder for folder in categories['Amp\0']['subcategories\0'] if folder['name\0'] == 'NAM\0')
        folder['models\0'] = [nam_tile]
    else:
        mono[mono_index] = nam_tile

    controls = json.loads(controls_path.read_bytes())
    controls['nam_hx_q'] = {'isDiscrete': True, 'controlType': 'segmented', 'format': ['0.7', '1.4', '2.8']}
    controls_path.write_text(json.dumps(controls, indent=2) + '\n', encoding='utf-8')
    symbols_path.write_text(json.dumps(symbols, indent=2) + '\n', encoding='utf-8')
    definitions_path.write_bytes(msgpack.packb(definitions, use_single_float=True))
    catalog_path.write_bytes(msgpack.packb(catalog, use_single_float=True))


def patch_library(resources, scan_error):
    path = resources / 'librarian.xml'
    tree = ET.parse(path)
    library = tree.getroot().find("panel_widget[@id='livw']")
    tabs = library.find("radio_widget[@id='lbtb']")
    button = copy.deepcopy(tabs.find("radio_button_widget[@id='2']"))
    button.set('id', '4')
    button.set('name', 'NAM Profiles Button')
    button.find('text/label').text = 'NAM'
    # nam_view.js shows NAM before Favorites, so Favorites keeps the rounded corner.
    tabs.append(button)
    for tab in tabs.findall('radio_button_widget'):
        tab.find('text/font').set('size', '11')
        tab.find('icon_placement').set('spacing', '2')

    view = copy.deepcopy(library.find("panel_widget[@id='irvw']"))
    view.attrib.update(id='namv', name='NAM Profiles')
    view.remove(view.find("panel_widget[@id='^ipr']"))
    group = view.find("panel_widget[@id='irgp']")
    group.attrib.update(id='nmgp', name='NAM Group')
    frame = group.find('panel_widget')
    toolbar = frame.find("panel_widget[@id='ibar']")
    toolbar.set('id', 'nbar')
    for action, left in zip(toolbar.findall('pushbutton_widget'), (12, 48, 86, 128, 170)):
        action.set('id', 'n' + action.get('id')[1:])
        action.set('left', str(left))
    for left in (47, 85, 127, 169):
        divider = ET.SubElement(toolbar, 'panel_widget', left=str(left), top='9', width='1', height='11')
        ET.SubElement(divider, 'bg_color').text = '0xFF393939'
    rows = frame.find("listbox_widget[@id='ilst']")
    rows.attrib.update(id='nlst', name='NAM Listbox')
    message = ET.fromstring('''
        <text_widget height="1" id="nmsg" left="8" top="34" width="1">
            <anchor_pos left="8" right="8" top="34" bottom="8"/>
            <visible>no</visible>
            <text><label/><font name="Roboto" size="12"/><align horz="left" vert="top"/>
                <multiline>yes</multiline><text_color>0xFFC4C4C4</text_color></text>
        </text_widget>
    ''')
    status = ('Connect your Helix and restart to scan profiles.' if scan_error
              else 'No NAM profiles on this Helix.')
    message.find('text/label').text = status + '\nUse Import to add a profile to a free slot.'
    frame.append(message)
    library.append(view)
    tree.write(path, encoding='utf-8')


def ir_parameters(resources):
    """Map every model symbol to its IR-slot parameters; Clear protection fails on unknown models."""
    catalog = {}
    for model in msgpack.unpackb((resources / 'HelixModelDefs.bin').read_bytes()):
        symbol = model['symbolicID\0'].rstrip('\0')
        params = [p['symbolicID\0'].rstrip('\0') for p in model.get('params\0', [])
                  if p.get('displayType\0') == 'ir_select\0']
        if catalog.setdefault(symbol, params) != params:
            raise ValueError(f'Conflicting IR parameters for {symbol}.')
    return catalog


def model_loads(resources):
    """{model symbol: DSP load} from this copy's HelixModelDefs.bin, as HX Edit sums them; {} if unreadable.
    A stereo-only model has no mono `load` (the legacy reverbs, Ping Pong, the rotary speakers...): its `load_stereo`
    is its figure."""
    try:
        definitions = msgpack.unpackb(Path(resources, 'HelixModelDefs.bin').read_bytes())
        loads = {}
        for model in definitions:
            if not isinstance(model, dict) or not model.get('symbolicID\0'):
                continue
            figure = next((model[key] for key in ('load\0', 'load_stereo\0')
                           if isinstance(model.get(key), (int, float)) and not isinstance(model.get(key), bool)), None)
            if figure is not None:
                loads[str(model['symbolicID\0']).rstrip('\0')] = float(figure)
        return loads
    except (OSError, ValueError, TypeError, KeyError, msgpack.exceptions.ExtraData):
        return {}


# @type of a block, as HX Edit's 0x54fac0 derives it from the model definition's category (single
# blocks; Amp+Cab and dual cabs are 3 and 4). Others: 7 with a @trails parameter, else 0.
BLOCK_TYPES = {1: 1, 13: 1, 2: 2, 19: 2, 16: 5, 15: 6}


def model_types(resources):
    """{model symbol: @type} for a one-block favorite of each model (dragging from the block picker)."""
    try:
        definitions = msgpack.unpackb(Path(resources, 'HelixModelDefs.bin').read_bytes())
    except (OSError, ValueError, msgpack.exceptions.ExtraData):
        return {}
    types = {}
    for model in definitions:
        if not isinstance(model, dict) or not model.get('symbolicID\0'):
            continue
        category = model.get('category\0')
        if not isinstance(category, int) or category == 0:
            continue
        trails = any(isinstance(p, dict) and str(p.get('symbolicID\0', '')).rstrip('\0') == '@trails'
                     for p in model.get('params\0') or [])
        types[str(model['symbolicID\0']).rstrip('\0')] = BLOCK_TYPES.get(category, 7 if trails else 0)
    return types


def load_settings():
    try:
        settings = json.loads(SETTINGS.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return settings if isinstance(settings, dict) else {}


SETTINGS_LOCK = threading.RLock()


def write_settings(settings):
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='settings-', suffix='.tmp', dir=SETTINGS.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as file:
            file.write(json.dumps(settings, indent=2) + '\n')
        for attempt in range(5):
            try:
                os.replace(temporary, SETTINGS)
                return
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.02)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)


def save_setting(key, value):
    with SETTINGS_LOCK:
        settings = load_settings()
        settings[key] = value
        write_settings(settings)


def sidebar_width():
    width = load_settings().get('sidebarWidth')
    return width if type(width) is int and SIDEBAR_WIDTHS[0] <= width <= SIDEBAR_WIDTHS[1] else 0


def patch_sidebar(resources, width):
    if not width:
        return
    main = resources / 'main.xml'
    tree = ET.parse(main)
    root = tree.getroot()
    placeholder = root.find(".//panel_widget[@id='livw']")
    editor = root.find(".//panel_widget[@id='edvw']/anchor_pos")
    if placeholder is None or editor is None or editor.get('left') != '228':
        raise ValueError('Unexpected HX Edit sidebar layout.')
    placeholder.set('width', str(width))
    editor.set('left', str(width + 8))
    tree.write(main, encoding='utf-8')
    librarian = resources / 'librarian.xml'
    tree = ET.parse(librarian)
    tree.getroot().find("panel_widget[@id='livw']").set('width', str(width))
    tree.write(librarian, encoding='utf-8')


def prepare_copy(working_directory, scan_error=False, *, hx_nam=None, floor=None):
    """floor: a floor_firmware.FloorFirmware for a Floor launch (its blocks and costs, recorded in res)."""
    baseline = ROOT / 'build' / 'HX Edit'
    if not (baseline / 'HX Edit.exe').is_file():
        program_files = Path(os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)'))
        installed = program_files / 'Line6' / 'HX Edit'
        baseline = Path(os.environ.get('HX_EDIT_SOURCE_DIRECTORY') or installed)
    source_exe = baseline / 'HX Edit.exe'
    if not source_exe.is_file():
        raise FileNotFoundError('Install Line 6 HX Edit 3.82. If it is installed outside the default folder, '
                                'set HX_EDIT_SOURCE_DIRECTORY to its installation directory.')
    if hashlib.sha256(source_exe.read_bytes()).hexdigest() != EXE_HASH:
        raise ValueError('The baseline executable does not match HX Edit 3.82.')
    destination = Path(working_directory) / 'HX Edit NAM'
    shutil.copytree(baseline, destination, ignore=shutil.ignore_patterns('HX Edit Uninstaller.exe'))
    exe = destination / 'HX Edit NAM.exe'
    (destination / source_exe.name).rename(exe)
    resources = destination / 'res'
    if floor is not None:
        import floor_firmware
        patch_catalog(resources, False, floor.pedal, nam_load=floor.nam_load, pedal_load=floor.pedal_load,
                      lite16_load=floor.lite16_load if floor.lite16 else None,
                      lite14_load=floor.lite14_load if floor.lite14 else None)
        floor_firmware.record(resources, floor)
    else:
        patch_catalog(resources, nam_layers(), nam_pedal())
    if hx_nam:
        patch_hx_catalog(resources, hx_nam)
    if names := model_names(ROOT / 'custom-names.csv'):
        rename_stock_models(resources, names)
    patch_library(resources, scan_error)
    patch_sidebar(resources, sidebar_width())
    return exe
