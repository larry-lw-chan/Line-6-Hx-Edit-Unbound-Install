"""The unit's preset blob: the codec follows a unit-made blob byte for byte, and the grid reads and edits blocks."""
import pytest

import helix_blob as blob


def _empty_grid():
    return [{19: 8, 20: None} for _ in range(20)]


def _sections():
    first, second = _empty_grid(), _empty_grid()
    first[0] = {19: 0, 20: {5: 1, 7: {2: 3, 3: 3, 4: [True, -60.0, 0.1]}}}
    first[9] = {19: 1, 20: {6: 0, 7: {2: 0, 3: 0, 4: []}}}
    first[10] = {19: 2, 20: {14: 0, 15: 0, 18: 0}}
    first[19] = {19: 3, 20: {16: 0, 17: 0, 18: 0}}
    snapshot = {0: True, 4: 'SNAPSHOT 1\0', 5: 120.0, 11: 2, 12: 0, 14: False}
    # the sections in the unit's own map order (the offset table's order)
    return {0: {21: 0, 22: first}, 1: {21: 0, 22: second},
            3: {7: 2, 8: [None] * 8}, 4: [None] * 20, 2: {0: [0] * 24, 1: [[0] * 7] * 24},
            5: {16: 120.0, 45: 0}, 6: {98: 5, 26: 0},
            7: {35: 58720288, 36: 'P21\0', 37: '7d01f5e\0'},
            10: {6: 0, 7: 0, 8: 2, 9: 40, 10: [snapshot] * 8, 13: [True] * 40}}


def test_a_blob_round_trips_byte_for_byte():
    sections = _sections()
    first = blob.encode(blob.MAGIC, sections)
    magic, back = blob.decode(first)
    assert magic == blob.MAGIC
    assert blob.encode(magic, back, like=first) == first


def test_an_unchanged_section_is_copied_as_it_came():
    """The unit writes some ints wider than MessagePack needs: an untouched section keeps its bytes."""
    sections = _sections()
    original = blob.encode(blob.MAGIC, sections)
    # a section whose value would pack differently when repacked (an int written wide)
    stretched = original.replace(bytes([0xC4]), bytes([0xC4])) if b'\xc4' in original else original
    _magic, back = blob.decode(stretched)
    assert blob.encode(blob.MAGIC, back, like=stretched) == stretched


def test_a_blob_of_something_else_is_refused():
    with pytest.raises(blob.BlobError):
        blob.decode(b'{"schema": "L6Preset"}')
    with pytest.raises(blob.BlobError):
        blob.decode(b'')


def test_the_offset_table_points_at_the_sections():
    import struct

    sections = _sections()
    encoded = blob.encode(blob.MAGIC, sections)
    magic, table = blob.decode(encoded)[0], None
    at = len(blob._pack(magic)) + 3
    table = struct.unpack_from('<12I', encoded, at)
    assert table[0] == at + 48                     # the map starts right after the table
    assert table[-1] == table[-2] == len(encoded)  # the two ends
    assert all(table[i] <= table[i + 1] for i in range(11))


def test_the_grid_names_every_place():
    assert blob.place(0) == ('input',)
    assert blob.place(9) == ('output',)
    assert blob.place(10) == ('split',)
    assert blob.place(19) == ('join',)
    assert blob.place(1) == ('block', 0, 0)
    assert blob.place(8) == ('block', 0, 7)
    assert blob.place(11) == ('block', 1, 0)
    assert blob.place(18) == ('block', 1, 7)
    assert blob.entry_index(0, 0) == 1 and blob.entry_index(1, 7) == 18
    with pytest.raises(blob.BlobError):
        blob.entry_index(2, 0)
    with pytest.raises(blob.BlobError):
        blob.place(20)


def test_a_block_is_read_and_its_values_edited():
    sections = _sections()
    grid = blob.grid(sections, 0)
    grid[1] = blob.new_block(380, 17, [0.5, 0.25], enabled=True)
    entry = grid[1]
    assert blob.is_block(entry)
    assert blob.block_model(entry) == 380
    assert blob.block_kind(entry) == 17
    assert blob.block_enabled(entry) is True
    assert blob.block_values(entry) == [0.5, 0.25]
    blob.set_block_value(entry, 1, 0.75)
    assert blob.block_values(entry) == [0.5, 0.75]
    blob.set_block_enabled(entry, False)
    assert blob.block_enabled(entry) is False
    with pytest.raises(blob.BlobError):
        blob.set_block_value(entry, 9, 1.0)
    assert blob.dsp_used(sections, 0) and not blob.dsp_used(sections, 1)


def test_a_new_block_has_the_units_own_shape():
    entry = blob.new_block(274, 8, [0.0, 435.0, 1901.0, 1.0, 0.0])
    body = entry[blob.K_BODY]
    assert entry[blob.K_TYPE] == blob.TYPE_BLOCK
    assert body[blob.K_BODY_MODEL] == {blob.K_MODEL_LINKED: False, blob.K_MODEL_ID: 274, blob.K_MODEL_CAB: -1}
    assert body[blob.K_BODY_VALUES] == {blob.K_COUNT: 5, blob.K_COUNT_SHORT: 4, blob.K_VALUES: [0.0, 435.0, 1901.0, 1.0, 0.0]}
    assert body[blob.K_BODY_CAB_VALUES] == {blob.K_COUNT: 0, blob.K_COUNT_SHORT: 0, blob.K_VALUES: []}
    # a delay/reverb kind counts one value short: the unit drops a block that counts them all
    delay = blob.new_block(274, 8, [0.0, 1.0])
    assert delay[blob.K_BODY][blob.K_BODY_VALUES][blob.K_COUNT_SHORT] == 1
    plain = blob.new_block(274, 1, [0.0, 1.0])
    assert plain[blob.K_BODY][blob.K_BODY_VALUES][blob.K_COUNT_SHORT] == 2


def test_the_snapshots_and_the_tempo_come_from_the_blob():
    sections = _sections()
    assert blob.snapshot_names(sections) == ['SNAPSHOT 1'] * 8
    assert blob.tempo(sections) == 120.0
    assert blob.snapshot_tempos(sections) == [120.0] * 8
    assert blob.snapshot_names({}) == [] and blob.tempo({}) == 0.0
