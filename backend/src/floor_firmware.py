"""Which HX Unbound Floor firmware the editor is set up for: one place for what used to be scattered flags.

HX Unbound Floor firmware answers editor command 0x4f with its NAM blocks and costs (from_identity): on in every build
since hx-unbound-floor #18 (NAM_UNBOUND_INFO=0 leaves it out). It was 0x53 before; that stock command wins at boot and
never answered.
Otherwise the profile comes from, first to last:
  - HX_EDIT_FLOOR_FIRMWARE: JSON, e.g. {"namCost": 3250, "pedal": true, "lite16": true, "lite14": true} (builds and tests)
  - settings.json "floorFirmware": the same JSON object
  - the defaults: the standard image (NAM A2 Lite at cost 3600, no NAM Pedal or NAM Lite 16 / 14 block)

HX Edit sums each block's load itself (load = the firmware's cost / 100), so the catalog must carry the
firmware's own costs, or HX Edit greys out blocks that would fit (a PAIR build runs NAM at 3250).

A prepared HX Edit copy records the profile its catalog was built with in res/floor-firmware.json, so what
runs (pedal block offered, pedal files accepted) always matches the catalog HX Edit was given.
"""

from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path

RECORD = 'floor-firmware.json'
NAM_COSTS = (2000, 5000)       # sane bounds for a declared NAM block cost (the Floor's budget is 9000 a DSP)
PEDAL_COSTS = (300, 3000)
LITE16_COSTS = (1500, 5000)    # NAM Lite 16: 2800 (measured on the Floor 2026-11-29: 0.857 of A2 Lite's cycles x 3250)
LITE14_COSTS = (1500, 5000)    # NAM Lite 14: 2575 (measured the same way: 0.787 x 3250)


BUDGET = 75                    # a DSP's block units on the Floor's meter (dsp_meter.js), as HX Edit counts them


def share(load):
    """A load in the meter's units (the firmware's cost / 100) as the share of a DSP the picker and the Floor show:
    load / 75 * 100, rounded (NAM 3250 -> 32.5 -> 43%, 3600 -> 36 -> 48%, NAM Pedal 750 -> 7.5 -> 10%)."""
    return round(load / BUDGET * 100)


@dataclass(frozen=True)
class FloorFirmware:
    nam_cost: int = 3600       # HD2_AmpNAMLite, id 380
    pedal: bool = False        # HD2_AmpNAMPedal, id 768 (NAM_PEDAL=1 builds)
    pedal_cost: int = 750      # the Floor's, measured on the faster pedal loop (hx-unbound-floor#15, November 18)
    lite16: bool = False       # HD2_AmpNAMLite16, id 516 (NAM_LAYERS=1 builds): plays captures of at most 16 layers
    lite16_cost: int = 2800
    lite14: bool = False       # HD2_AmpNAMLite14, id 572 (NAM_LAYERS=1 builds since 2026-11-28): at most 14 layers
    lite14_cost: int = 2575
    source: str = 'default'

    @property
    def nam_load(self):
        return self.nam_cost / 100

    @property
    def pedal_load(self):
        return self.pedal_cost / 100

    @property
    def lite16_load(self):
        return self.lite16_cost / 100

    @property
    def lite14_load(self):
        return self.lite14_cost / 100

    @property
    def declared(self):
        """{model symbol: load} the firmware declares for its NAM blocks: what every NAM block counts on the Floor's
        meter, whatever capture it plays (the meter shows declared costs, not measured load: hx-unbound-floor
        floor/dsp_meter.py)."""
        return {NAM_SYMBOL: self.nam_load, **({PEDAL_SYMBOL: self.pedal_load} if self.pedal else {}),
                **({LITE16_SYMBOL: self.lite16_load} if self.lite16 else {}),
                **({LITE14_SYMBOL: self.lite14_load} if self.lite14 else {})}

    def describe(self):
        text = f'NAM A2 Lite {self.nam_load:g}%'
        text += f' + NAM Pedal {self.pedal_load:g}%' if self.pedal else ''
        text += f' + NAM Lite 16 {self.lite16_load:g}%' if self.lite16 else ''
        return text + (f' + NAM Lite 14 {self.lite14_load:g}%' if self.lite14 else '')


def _cost(value, bounds, name):
    if isinstance(value, bool) or not isinstance(value, int) or not bounds[0] <= value <= bounds[1]:
        raise ValueError(f'Floor firmware: {name} must be a whole number from {bounds[0]} to {bounds[1]}.')
    return value


def from_dict(data, source):
    if not isinstance(data, dict):
        raise ValueError('Floor firmware settings must be a JSON object.')
    unknown = set(data) - {'namCost', 'pedal', 'pedalCost', 'lite16', 'lite16Cost', 'lite14', 'lite14Cost'}
    if unknown:
        raise ValueError('Floor firmware: unknown setting ' + ', '.join(sorted(unknown)) + '.')
    pedal, lite16, lite14 = data.get('pedal', False), data.get('lite16', False), data.get('lite14', False)
    for name, value in (('pedal', pedal), ('lite16', lite16), ('lite14', lite14)):
        if not isinstance(value, bool):
            raise ValueError(f'Floor firmware: {name} must be true or false.')
    return FloorFirmware(nam_cost=_cost(data.get('namCost', 3600), NAM_COSTS, 'namCost'), pedal=pedal,
                         pedal_cost=_cost(data.get('pedalCost', 750), PEDAL_COSTS, 'pedalCost'), lite16=lite16,
                         lite16_cost=_cost(data.get('lite16Cost', 2800), LITE16_COSTS, 'lite16Cost'), lite14=lite14,
                         lite14_cost=_cost(data.get('lite14Cost', 2575), LITE14_COSTS, 'lite14Cost'), source=source)


def profile(settings=None):
    """The configured profile (see the module text). settings: settings.json's contents (read when None)."""
    if text := os.environ.get('HX_EDIT_FLOOR_FIRMWARE'):
        try:
            data = json.loads(text)
        except ValueError:
            raise ValueError('HX_EDIT_FLOOR_FIRMWARE is not valid JSON.') from None
        return from_dict(data, 'environment')
    if settings is None:
        from nam_catalog import load_settings
        settings = load_settings()
    if 'floorFirmware' in settings:
        return from_dict(settings['floorFirmware'], 'settings')
    return FloorFirmware()


NAM_ID, PEDAL_ID, LITE16_ID, LITE14_ID = 380, 768, 516, 572
NAM_SYMBOL, PEDAL_SYMBOL = 'HD2_AmpNAMLite', 'HD2_AmpNAMPedal'     # their models (focus_view.NAM_ENGINES)
LITE16_SYMBOL = 'HD2_AmpNAMLite16'      # helix-lt-nam's symbol and preset id (nam_catalog.NAM_LAYER_MODELS)
LITE14_SYMBOL = 'HD2_AmpNAMLite14'      # (likewise)


def from_identity(reply):
    """The profile from the Floor's own answer to editor command 0x4f (hx-unbound-floor unbound_info.py, format 1):
    {"fmt": 1, "blocks": [[preset id, DSP cost], ...], "feat": [...]}. None for a reply this editor does not understand
    (a newer format, no NAM block): the caller then keeps the configured profile."""
    if not isinstance(reply, dict) or reply.get('fmt') != 1 or not isinstance(reply.get('blocks'), list):
        return None
    costs = {}
    for block in reply['blocks']:
        if isinstance(block, list) and len(block) == 2 and all(isinstance(v, int) for v in block):
            costs[block[0]] = block[1]
    if NAM_ID not in costs:
        return None
    try:
        data = {'namCost': costs[NAM_ID], 'pedal': PEDAL_ID in costs, 'lite16': LITE16_ID in costs,
                'lite14': LITE14_ID in costs}
        if PEDAL_ID in costs:
            data['pedalCost'] = costs[PEDAL_ID]
        if LITE16_ID in costs:
            data['lite16Cost'] = costs[LITE16_ID]
        if LITE14_ID in costs:
            data['lite14Cost'] = costs[LITE14_ID]
        return from_dict(data, 'floor')
    except ValueError:
        return None


INFO_COMMAND = 0x4f                     # hx-unbound-floor #18 (was 0x53, a stock command)


def _text(value):
    if isinstance(value, bytes):
        return value.decode('ascii', 'replace')
    if isinstance(value, dict):
        return {_text(k): _text(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_text(v) for v in value]
    return value


def ask_floor(firmware_tools, *, find=None, opener=None, timeout=1.5):
    """Ask the connected Floor which firmware it runs (editor command 0x4f), before HX Edit takes the USB editor
    interface: one request on the editor service through the same WinUSB link the LT profile scan uses. The profile
    from its reply, or None (no Floor, stock firmware or a build without the command, no answer in time: right after
    a power-on the Floor does not answer USB for about a minute). Never raises: the caller keeps the configured profile."""
    try:
        import nam_inventory
        find = find or nam_inventory.device_path
        opener = opener or nam_inventory.open_link
        path = find()
        if not path:
            return None
        import sys
        sys.path.insert(0, str(firmware_tools))
        try:
            from hx_ctl import Channel, EDITOR, HxError
        finally:
            sys.path.pop(0)
        with opener(path) as link:
            channel = Channel(link, timeout=timeout, **EDITOR)
            try:
                reply = channel.request(INFO_COMMAND)
            except HxError:
                return None
            finally:
                channel.close()
        return from_identity(_text(reply))
    except Exception as error:                  # a probe: any failure means "not known", never a failed launch
        print(f'Could not ask the Floor which firmware it runs: {error}')
        return None


SEEN = 'floorFirmwareSeen'      # settings.json: what the Floor answered last time ({namCost, pedal, pedalCost, ...})


def remembered(settings=None):
    """The Floor's last answer, or None."""
    if settings is None:
        from nam_catalog import load_settings
        settings = load_settings()
    try:
        return from_dict(settings[SEEN], 'remembered') if SEEN in settings else None
    except ValueError:
        return None


def remember(firmware):
    from nam_catalog import save_setting
    data = {'namCost': firmware.nam_cost, 'pedal': firmware.pedal}
    if firmware.pedal:
        data['pedalCost'] = firmware.pedal_cost
    if firmware.lite16:
        data.update(lite16=True, lite16Cost=firmware.lite16_cost)
    if firmware.lite14:
        data.update(lite14=True, lite14Cost=firmware.lite14_cost)
    save_setting(SEEN, data)


def asking(settings):
    """Whether a launch asks the Floor (settings "floorFirmwareAsk": false or HX_EDIT_FLOOR_ASK=0 turn it off)."""
    return settings.get('floorFirmwareAsk') is not False and os.environ.get('HX_EDIT_FLOOR_ASK') != '0'


# Where a launch's profile came from, in the four words trace.log and the Workbench use (the profile's source):
# the Floor's own answer, its last answer, a profile set by hand, or the basic firmware.
ORIGINS = {'floor': 'floor', 'remembered': 'remembered', 'environment': 'configured', 'settings': 'configured',
           'assumed': 'assumed', 'default': 'assumed'}


def origin(firmware):
    """'floor', 'remembered', 'configured' or 'assumed' (ORIGINS); None without a profile, or for a copy's record."""
    return ORIGINS.get(getattr(firmware, 'source', None)) if firmware is not None else None


def detect(firmware_tools, *, ask=None, settings=None):
    """The firmware the Floor runs, for this launch: its own answer (kept for next time); without one (no Floor, the
    first minute after power-on, a build without command 0x4f), a profile set by hand (HX_EDIT_FLOOR_FIRMWARE or
    settings "floorFirmware"), else its last answer, else the basic NAM firmware (no NAM Pedal block, no layer
    skipping): what the Floor cannot be shown to play is never offered. settings "floorFirmwareAsk": false skips
    asking. Never raises."""
    if settings is None:
        from nam_catalog import load_settings
        settings = load_settings()
    asked = None
    if asking(settings):
        asked = (ask or ask_floor)(firmware_tools)
    if asked is not None:
        try:
            remember(asked)
        except Exception as error:                # remembering is a convenience: never a failed launch
            print(f'Could not remember the Floor firmware: {error}')
        return asked
    try:
        configured = profile(settings)
    except ValueError:
        configured = FloorFirmware()
    if configured.source != 'default':
        return configured
    return remembered(settings) or FloorFirmware(source='assumed')


def record(resources, firmware):
    """Write the profile a prepared copy's catalog was built with into its res folder."""
    data = {k: v for k, v in asdict(firmware).items() if k != 'source'}
    Path(resources, RECORD).write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')


def recorded(resources):
    """The profile a prepared copy was built with, or the default for a copy prepared before records existed
    (a res/nam-pedal.flag from those builds still means the pedal block is in its catalog)."""
    path = Path(resources, RECORD)
    if path.is_file():
        data = json.loads(path.read_text(encoding='utf-8'))
        return from_dict({'namCost': data['nam_cost'], 'pedal': data['pedal'], 'pedalCost': data['pedal_cost'],
                          # (a record from before NAM Lite 16 has neither: no Lite 16 block in its catalog)
                          'lite16': data.get('lite16', False), 'lite16Cost': data.get('lite16_cost', 2800),
                          'lite14': data.get('lite14', False), 'lite14Cost': data.get('lite14_cost', 2575)}, 'build')
    return FloorFirmware(pedal=Path(resources, 'nam-pedal.flag').is_file(), source='build')
