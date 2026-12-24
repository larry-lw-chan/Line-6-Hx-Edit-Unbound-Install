"""The unit's preset blob ("l6-helix"): the edit buffer's bytes, read and edited.

A blob is a MessagePack fixstr "l6-helix\\0", a str16 of 48 bytes holding twelve little-endian u32 buffer offsets
(the map, then sections 0, 1, 3, 4, 2, 5, 6, 7, 10, and two ends), then the map of sections. Read back from a Helix
Floor's edit buffer (command 0x16) and written back with 0x15; this module follows helix-lt-nam's hx_ctl.py, whose
round trip of a unit-made blob is byte for byte (unchanged sections are copied as they came).

Per DSP the grid is `sections[dsp][22]`, twenty entries {19: type, 20: body}:
    index  0      input A      type 0   body {5: input route, 7: {2, 3, 4: [values]}}
    index  1..8   lane A 0..7  type 6 (or 8 when empty)
    index  9      output A     type 1   body {6: output route, 7: {…}}
    index 10      split        type 2   body {14, 15, 18}
    index 11..18  lane B 0..7  type 6 (or 8 when empty)
    index 19      join         type 3   body {16, 17, 18}
A block (type 6) is {24: {23: linked, 25: model id, 26: cab id or -1}, 9: kind, 10: enabled, 11: {2: count,
3: count but the short kinds, 4: [values]}, 12: {…} the cab half's values}. The model id is the position of the model
in HX Edit's HelixModelDefs.bin (the Floor's "preset ID": 380 is NAM A2 Lite on HX Unbound Floor, where stock 3.82
has Mutant Filter).
"""
from __future__ import annotations

import struct

MAGIC = 'l6-helix\0'
TABLE_BYTES = 48
SECTION_ORDER = (0, 1, 3, 4, 2, 5, 6, 7, 10)
SECTION_DSP = (0, 1)                      # sections 0 and 1 are DSP 1's and DSP 2's grids

K_GRID = 22
K_TYPE, K_BODY = 19, 20
TYPE_INPUT, TYPE_OUTPUT, TYPE_SPLIT, TYPE_JOIN, TYPE_BLOCK, TYPE_EMPTY = 0, 1, 2, 3, 6, 8
GRID_SIZE = 20
LANES = {0: tuple(range(1, 9)), 1: tuple(range(11, 19))}
ENDS = {'input': 0, 'output': 9, 'split': 10, 'join': 19}
BLOCKS_PER_LANE = 8

K_BODY_MODEL, K_BODY_KIND, K_BODY_ENABLED, K_BODY_VALUES, K_BODY_CAB_VALUES = 24, 9, 10, 11, 12
K_MODEL_LINKED, K_MODEL_ID, K_MODEL_CAB = 23, 25, 26
K_COUNT, K_COUNT_SHORT, K_VALUES = 2, 3, 4
# kinds whose values list carries one more value than key 3 counts (delay and reverb kinds 8, 9, 15, 16: every such
# block of the factory presets). A block written with key 3 = len(values) for these is dropped by the unit, and a few
# such presets in a row hang it. (helix-lt-nam's hx_ctl.py, on an HX Stomp, 2026-10.)
SHORT_COUNT_KINDS = frozenset({8, 9, 15, 16})

# snapshots: section 10 key 10 is the eight of them, each {0: on, 2: values, 3: on/off, 4: name, 5: tempo, …};
# section 10 key 6 is the snapshot that is on. Snapshot values are rows [flag, row index or 64, value] in key 2,
# indexed by the records in section 4 (20 slots): each [{0: row index, 1: {0: slot, 5: grid index,
# 6: {28: DSP, 29: parameter index}, …}}]. Snapshot on/off is a row per grid place (DSP 0 then DSP 1, 20 each) in key 3,
# [flag, enabled]. Recalling a snapshot writes its on/off and its values into the grid.
K_SNAPSHOTS = 10
K_SNAPSHOT_CURRENT = 6
SNAPSHOT_VALUES, SNAPSHOT_ENABLED, SNAPSHOT_NAME, SNAPSHOT_TEMPO = 2, 3, 4, 5
SNAPSHOT_ROW_EMPTY = 64
SNAPSHOT_ENABLED_ROWS = 40
SNAPSHOT_PARAM_SLOTS = 20
SECTION_SNAPSHOT_PARAMS = 4
K_SNAPSHOT_PARAM_DSP, K_SNAPSHOT_PARAM_INDEX = 28, 29
K_TEMPO = 16                              # section 5 key 16: the preset's tempo


class BlobError(ValueError):
    """Not a preset blob, or a request the blob cannot hold."""


def _unpack(data: bytes):
    import msgpack

    return msgpack.unpackb(data, raw=False, strict_map_key=False, unicode_errors='surrogateescape')


def _pack(value) -> bytes:
    import msgpack

    return msgpack.packb(value, use_bin_type=True, use_single_float=True, unicode_errors='surrogateescape')


def decode(blob: bytes) -> tuple[str, dict]:
    """The blob's magic and sections. Raises BlobError for anything that is not one."""
    import msgpack

    unpacker = msgpack.Unpacker(raw=False, strict_map_key=False, unicode_errors='surrogateescape')
    unpacker.feed(blob)
    try:
        magic, _table, sections = unpacker.unpack(), unpacker.unpack(), unpacker.unpack()
    except Exception as error:
        raise BlobError('not a preset blob: %s' % error) from error
    if not (isinstance(magic, str) and magic.startswith('l6-helix') and isinstance(sections, dict)):
        raise BlobError('not a preset blob')
    if unpacker.tell() != len(blob):
        raise BlobError('trailing bytes after the preset map (%d of %d used)' % (unpacker.tell(), len(blob)))
    return magic, sections


def raw_sections(blob: bytes) -> dict:
    """{section key: (decoded value, the value's exact bytes)}: the bytes to copy for a section left alone."""
    import msgpack

    unpacker = msgpack.Unpacker(raw=False, strict_map_key=False, unicode_errors='surrogateescape')
    unpacker.feed(blob)
    unpacker.unpack(), unpacker.unpack()
    at = unpacker.tell()
    if blob[at] & 0xF0 != 0x80:
        raise BlobError('the preset map is not a fixmap')
    count, at = blob[at] & 0x0F, at + 1
    unpacker = msgpack.Unpacker(raw=False, strict_map_key=False, unicode_errors='surrogateescape')
    unpacker.feed(blob[at:])
    out = {}
    for _ in range(count):
        key = unpacker.unpack()
        start = unpacker.tell()
        value = unpacker.unpack()
        out[key] = (value, blob[at + start:at + unpacker.tell()])
    return out


def encode(magic: str, sections: dict, like: bytes | None = None) -> bytes:
    """Sections to a blob with its offset table recomputed. `like` is the original blob: a section whose value is
    unchanged is copied byte for byte (the unit writes some ints wider than MessagePack needs)."""
    raw = raw_sections(like) if like else {}
    head = _pack(magic)
    table_header = b'\xda' + struct.pack('>H', TABLE_BYTES)
    map_offset = len(head) + len(table_header) + TABLE_BYTES
    if len(sections) > 15:
        raise BlobError('too many sections for the table')
    body, offsets = bytes([0x80 | len(sections)]), {}
    for key, value in sections.items():
        offsets[key] = map_offset + len(body)
        kept = raw[key][1] if key in raw and raw[key][0] == value else _pack(value)
        body += _pack(key) + kept
    end = map_offset + len(body)
    words = [map_offset] + [offsets.get(key, end) for key in SECTION_ORDER] + [end, end]
    return head + table_header + struct.pack('<12I', *words) + body


# ---- the grid -----------------------------------------------------------------------------------------------------

def grid(sections: dict, dsp: int) -> list:
    """The twenty entries of one DSP (0 or 1); raises BlobError when the section is not a grid."""
    section = sections.get(dsp)
    if not isinstance(section, dict) or not isinstance(section.get(K_GRID), list) \
            or len(section[K_GRID]) != GRID_SIZE:
        raise BlobError('section %s is not a DSP grid' % dsp)
    return section[K_GRID]


def entry_index(lane: int, position: int) -> int:
    """The grid index of lane (0 = A, 1 = B) position 0..7."""
    if lane not in LANES or not 0 <= position < BLOCKS_PER_LANE:
        raise BlobError('no block at lane %r position %r' % (lane, position))
    return LANES[lane][position]


def place(index: int) -> tuple:
    """('block', lane, position), ('input',), ('output',), ('split',) or ('join',) for a grid index."""
    for name, at in ENDS.items():
        if index == at:
            return (name,)
    for lane, indexes in LANES.items():
        if index in indexes:
            return ('block', lane, indexes.index(index))
    raise BlobError('no grid place at %r' % index)


def empty_slot() -> dict:
    return {K_TYPE: TYPE_EMPTY, K_BODY: None}


def is_block(entry: object) -> bool:
    return isinstance(entry, dict) and entry.get(K_TYPE) == TYPE_BLOCK and isinstance(entry.get(K_BODY), dict)


def block_model(entry: dict) -> int:
    """The model id (its position in HelixModelDefs.bin)."""
    body = entry.get(K_BODY) if isinstance(entry, dict) else None
    model = body.get(K_BODY_MODEL) if isinstance(body, dict) else None
    if not isinstance(model, dict) or not isinstance(model.get(K_MODEL_ID), int):
        raise BlobError('the block has no model')
    return model[K_MODEL_ID]


def block_kind(entry: dict) -> int:
    return int((entry.get(K_BODY) or {}).get(K_BODY_KIND, 0) or 0)


def block_enabled(entry: dict) -> bool:
    return bool((entry.get(K_BODY) or {}).get(K_BODY_ENABLED, True))


def set_block_enabled(entry: dict, enabled: bool) -> None:
    body = entry.get(K_BODY)
    if not isinstance(body, dict):
        raise BlobError('that entry is not a block')
    body[K_BODY_ENABLED] = bool(enabled)


def block_values(entry: dict) -> list:
    """The block's parameter values, in the model's own order."""
    body = entry.get(K_BODY)
    values = (body.get(K_BODY_VALUES) or {}).get(K_VALUES) if isinstance(body, dict) else None
    if not isinstance(values, list):
        raise BlobError('the block has no parameter values')
    return values


def set_block_value(entry: dict, index: int, value) -> None:
    """One parameter value; the count keys stay as the unit wrote them."""
    values = block_values(entry)
    if not 0 <= index < len(values):
        raise BlobError('no parameter %r on this block (%d values)' % (index, len(values)))
    values[index] = value


def new_block(model_id: int, kind: int, values: list, enabled: bool = True) -> dict:
    """A block as the unit writes one: the body {24, 9, 10, 11, 12} the Floor's edit buffer holds."""
    count = len(values)
    short = 1 if kind in SHORT_COUNT_KINDS else 0
    return {K_TYPE: TYPE_BLOCK, K_BODY: {
        K_BODY_MODEL: {K_MODEL_LINKED: False, K_MODEL_ID: int(model_id), K_MODEL_CAB: -1},
        K_BODY_KIND: int(kind), K_BODY_ENABLED: bool(enabled),
        K_BODY_VALUES: {K_COUNT: count, K_COUNT_SHORT: count - short, K_VALUES: list(values)},
        K_BODY_CAB_VALUES: {K_COUNT: 0, K_COUNT_SHORT: 0, K_VALUES: []}}}


def dsp_used(sections: dict, dsp: int) -> bool:
    """Whether the DSP has any block at all."""
    return any(is_block(entry) for entry in grid(sections, dsp))


# ---- snapshots and tempo ------------------------------------------------------------------------------------------

def snapshot_names(sections: dict) -> list:
    """The preset's snapshot names (the unit keeps eight, "SNAPSHOT 1"… unless renamed)."""
    section = sections.get(10) if isinstance(sections.get(10), dict) else {}
    names = []
    for snapshot in section.get(K_SNAPSHOTS) or []:
        if not isinstance(snapshot, dict):
            continue
        name = snapshot.get(SNAPSHOT_NAME) or ''
        if isinstance(name, (bytes, bytearray)):
            name = bytes(name).decode('utf-8', 'replace')
        names.append(str(name).split('\0')[0].strip())
    return names


def tempo(sections: dict) -> float:
    """The preset's tempo from section 5 (0.0 when it is not there)."""
    section = sections.get(5) if isinstance(sections.get(5), dict) else {}
    value = section.get(K_TEMPO)
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


def snapshot_tempos(sections: dict) -> list:
    """Each snapshot's own tempo, when the preset follows its snapshots (section 10 key 5)."""
    section = sections.get(10) if isinstance(sections.get(10), dict) else {}
    out = []
    for snapshot in section.get(K_SNAPSHOTS) or []:
        value = snapshot.get(SNAPSHOT_TEMPO) if isinstance(snapshot, dict) else None
        out.append(float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None)
    return out


def _snapshot_section(sections: dict) -> dict:
    section = sections.get(10) if isinstance(sections.get(10), dict) else {}
    return section if isinstance(section.get(K_SNAPSHOTS), list) else {}


def _snapshot_entry(sections: dict, index: int) -> dict | None:
    entries = _snapshot_section(sections).get(K_SNAPSHOTS) or []
    if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(entries):
        return None
    entry = entries[index]
    return entry if isinstance(entry, dict) else None


def snapshot_index(sections: dict) -> int:
    """The snapshot that is on (section 10 key 6), 0 when the blob does not say."""
    section = sections.get(10) if isinstance(sections.get(10), dict) else {}
    value = section.get(K_SNAPSHOT_CURRENT)
    entries = _snapshot_section(sections).get(K_SNAPSHOTS) or []
    if isinstance(value, int) and not isinstance(value, bool) and 0 <= value < max(len(entries), 1):
        return value
    return 0


def set_snapshot_index(sections: dict, index: int) -> None:
    section = sections.get(10)
    if not isinstance(section, dict):
        raise BlobError('the preset has no snapshot section')
    entries = _snapshot_section(sections).get(K_SNAPSHOTS) or []
    if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < max(len(entries), 1):
        raise BlobError('no snapshot %r' % (index,))
    section[K_SNAPSHOT_CURRENT] = index


def set_snapshot_name(sections: dict, index: int, name: str) -> None:
    """Rename a snapshot in the edit buffer: the unit keeps the name as text with a NUL after it."""
    snapshot = _snapshot_entry(sections, index)
    if snapshot is None:
        raise BlobError('no snapshot %r' % (index,))
    snapshot[SNAPSHOT_NAME] = str(name) + '\0'


def snapshot_records(sections: dict) -> list:
    """The snapshot-controlled parameter records of section 4: [{slot, row, dsp, grid, param, inner}]."""
    records = []
    slots = sections.get(SECTION_SNAPSHOT_PARAMS)
    if not isinstance(slots, list):
        return records
    for slot, entry in enumerate(slots):
        if not isinstance(entry, list) or not entry or not isinstance(entry[0], dict):
            continue
        outer = entry[0]
        inner = outer.get(1)
        if not isinstance(inner, dict):
            continue
        address = inner.get(6)
        grid_index, row = inner.get(5), outer.get(0)
        if not isinstance(address, dict) or not isinstance(grid_index, int) or isinstance(grid_index, bool) \
                or not isinstance(row, int) or isinstance(row, bool):
            continue
        dsp = address.get(K_SNAPSHOT_PARAM_DSP, 0)
        param = address.get(K_SNAPSHOT_PARAM_INDEX)
        if isinstance(dsp, bool) or not isinstance(dsp, int) or not dsp in SECTION_DSP \
                or isinstance(param, bool) or not isinstance(param, int):
            continue
        records.append({'slot': slot, 'row': row, 'dsp': dsp, 'grid': grid_index, 'param': param,
                        'inner': inner})
    return records


def snapshot_record(sections: dict, dsp: int, grid_index: int, param: int) -> dict | None:
    """The section 4 record for a parameter of a block at a grid place, or None."""
    return next((record for record in snapshot_records(sections)
                 if record['dsp'] == dsp and record['grid'] == grid_index and record['param'] == param), None)


def snapshot_values(sections: dict, index: int) -> dict:
    """{row index: value} for one snapshot (section 10 key 10's key 2 rows)."""
    snapshot = _snapshot_entry(sections, index)
    rows = snapshot.get(SNAPSHOT_VALUES) if snapshot else None
    out = {}
    for row in rows or []:
        if isinstance(row, list) and len(row) >= 2 and isinstance(row[1], int) and not isinstance(row[1], bool) \
                and row[1] != SNAPSHOT_ROW_EMPTY:
            out[row[1]] = row[2] if len(row) > 2 else None
    return out


def set_snapshot_value(sections: dict, index: int, row_index: int, value) -> bool:
    """One snapshot's value for a section 4 record (its row index), or False when the blob has no such row."""
    snapshot = _snapshot_entry(sections, index)
    rows = snapshot.get(SNAPSHOT_VALUES) if snapshot else None
    if not isinstance(rows, list):
        return False
    row = next((item for item in rows if isinstance(item, list) and len(item) >= 3
                and isinstance(item[1], int) and not isinstance(item[1], bool) and item[1] == row_index), None)
    if row is None:
        return False
    row[2] = value
    return True


def _snapshot_enabled_row(sections: dict, index: int, dsp: int, grid_index: int):
    snapshot = _snapshot_entry(sections, index)
    rows = snapshot.get(SNAPSHOT_ENABLED) if snapshot else None
    if dsp not in SECTION_DSP or isinstance(grid_index, bool) or not isinstance(grid_index, int) \
            or not 0 <= grid_index < GRID_SIZE:
        return None
    at = dsp * GRID_SIZE + grid_index
    if not isinstance(rows, list) or not 0 <= at < len(rows):
        return None
    row = rows[at]
    return row if isinstance(row, list) and len(row) >= 2 else None


def snapshot_enabled(sections: dict, index: int, dsp: int, grid_index: int) -> bool | None:
    """The block at a grid place's on/off in one snapshot (key 3), or None when the blob has no row."""
    row = _snapshot_enabled_row(sections, index, dsp, grid_index)
    return bool(row[1]) if row is not None else None


def set_snapshot_enabled(sections: dict, index: int, dsp: int, grid_index: int, enabled: bool) -> bool:
    """Set a block's on/off in one snapshot's key 3 row; False when the blob has no such row."""
    row = _snapshot_enabled_row(sections, index, dsp, grid_index)
    if row is None:
        return False
    row[1] = bool(enabled)
    return True


def apply_snapshot(sections: dict, index: int) -> None:
    """Make the grid show one snapshot: its index, its blocks' on/off and its snapshot-controlled values."""
    set_snapshot_index(sections, index)
    values = snapshot_values(sections, index)
    for dsp in SECTION_DSP:
        try:
            entries = grid(sections, dsp)
        except BlobError:
            continue
        for position, entry in enumerate(entries):
            if is_block(entry):
                enabled = snapshot_enabled(sections, index, dsp, position)
                if enabled is not None:
                    set_block_enabled(entry, enabled)
    for record in snapshot_records(sections):
        if record['row'] not in values:
            continue
        try:
            entry = grid(sections, record['dsp'])[record['grid']]
        except (BlobError, IndexError):
            continue
        if not is_block(entry):
            continue
        try:
            set_block_value(entry, record['param'], values[record['row']])
        except BlobError:
            pass
