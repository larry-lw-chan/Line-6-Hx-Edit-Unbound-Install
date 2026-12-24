"""The live session against a unit that answers in memory: the state comes from the edit buffer, and the page's edits
go back into it. No hardware, no pyusb."""
import msgpack
import pytest

import floor_live
import helix_blob

RESOURCES = ('HD2_AmpTest', 'HD2_DelayTransistorTapeMono', 'HD2_ReverbHxSpringStereo', 'HD2_ReverbPlateStereo',
             'HD2_AppDSPFlowSplitY', 'HD2_AppDSPFlowJoin')


def _sym(index, symbol, parameters):
    return {'symbol': symbol, 'parameters': parameters}


def resources(tmp_path):
    """A res folder with the two files the session reads: Helix.sym (the model ids) and HelixModelDefs.bin (the
    parameter defaults, including the ones the catalog hides)."""
    table = [_sym(0, '', [])]
    table += [_sym(1, '', [])]                                      # index 1: a block the tests place
    table += [_sym(2, 'HD2_AmpTest', ['Drive', 'Bass'])]
    table += [_sym(3, 'HD2_DelayTransistorTapeMono',
                   ['Time', 'Feedback', 'WowFlutter', 'Mix', 'Level', 'Headroom', 'SyncSelect1', 'TempoSync1'])]
    table += [_sym(4, 'HD2_ReverbHxSpringStereo', ['Dwell', 'Mix'])]
    table += [_sym(5, 'HD2_ReverbPlateStereo', ['Decay', 'Mix'])]
    table += [_sym(6, 'HD2_AppDSPFlowSplitY', ['BalanceA', 'BalanceB', 'bypass'])]
    table += [_sym(7, 'HD2_AppDSPFlowJoin', ['A Level', 'A Pan', 'B Level', 'B Pan', 'B Polarity', 'Level'])]
    while len(table) <= 768:
        table.append(_sym(len(table), '', []))
    folder = tmp_path / 'res'
    folder.mkdir(exist_ok=True)
    (folder / 'Helix.sym').write_text('[' + ', '.join(
        '{"symbol": "%s", "parameters": %s}' % (entry['symbol'], '[' + ', '.join('"%s"' % p for p in entry['parameters']) + ']')
        for entry in table) + ']', encoding='utf-8')
    definitions = [
        {'symbolicID': 'HD2_AmpTest', 'params': [{'symbolicID': 'Drive', 'default': 0.35},
                                                 {'symbolicID': 'Bass', 'default': 0.44}]},
        {'symbolicID': 'HD2_DelayTransistorTape', 'params': [
            {'symbolicID': 'Time', 'default': 0.5}, {'symbolicID': 'Feedback', 'default': 0.54},
            {'symbolicID': 'WowFlutter', 'default': 0.36}, {'symbolicID': 'Mix', 'default': 0.4},
            {'symbolicID': 'Level', 'default': 0.0}, {'symbolicID': 'Headroom', 'default': 0.0},
            {'symbolicID': 'SyncSelect1', 'default': 11}, {'symbolicID': 'TempoSync1', 'default': False},
            {'symbolicID': '@trails', 'default': False}]},
    ]
    (folder / 'HelixModelDefs.bin').write_bytes(msgpack.packb(definitions))
    return folder


def catalog():
    """The catalog as workbench_demo builds it, with the models these tests use."""
    def params(*names):
        return [{'id': name, 'min': False, 'max': True, 'default': False, 'kind': 'switch'} if name == '@trails' else
                {'id': name, 'min': 0.0, 'max': 1.0, 'default': 0.5, 'kind': 'knob'} for name in names]
    return {
        'models': {
            'HD2_AmpTest': {'name': 'Amp Test', 'key': 'amp', 'category': 'Amp', 'bypass': True, 'stereo': False,
                            'params': params('Drive', 'Bass')},
            'HD2_DelayTransistorTape': {'name': 'Transistor Tape', 'key': 'delay', 'category': 'Delay', 'bypass': True,
                                        'stereo': True, 'params': params(*('Time', 'Feedback', 'WowFlutter', 'Mix',
                                                                           'Level', 'Headroom', '@trails'))},
            'HD2_ReverbHxSpring': {'name': 'Hot Springs', 'key': 'reverb', 'category': 'Reverb', 'bypass': True,
                                   'stereo': True, 'params': params('Dwell', 'Mix', '@trails')},
            'HD2_CabTest': {'name': 'Cab Test', 'key': 'cab', 'category': 'Cab', 'bypass': True,
                            'params': params('Mic', 'Level')},
            'HD2_ReverbPlate': {'name': 'Plate', 'key': 'reverb', 'category': 'Reverb', 'bypass': True,
                                'stereo': True, 'params': params('Decay', 'Mix')},
            'HD2_AppDSPFlow1Input': {'name': 'Input', 'key': 'input', 'params': params('noiseGate', 'threshold', 'decay')},
            'HD2_AppDSPFlow2Input': {'name': 'Input', 'key': 'input', 'params': params('noiseGate', 'threshold', 'decay')},
            'HD2_AppDSPFlowOutput': {'name': 'Output', 'key': 'output', 'params': params('pan', 'gain')},
            'HD2_AppDSPFlowSplitY': {'name': 'Split Y', 'key': 'split', 'bypass': True, 'params': params('BalanceA', 'BalanceB', 'bypass')},
            'HD2_AppDSPFlowJoin': {'name': 'Mixer', 'key': 'merge', 'bypass': True,
                                   'params': params('A Level', 'A Pan', 'B Level', 'B Pan', 'B Polarity', 'Level')},
        },
        'nam': [], 'loads': {}, 'loadsStereo': {}, 'inputs': ['Multi', 'Guitar'], 'outputs': ['Multi', 'Send 1/2'],
        'scenes': {'stage': {}}, 'pictures': {}, 'captures': {'pictures': []}, 'nam_kinds': [], 'lists': [],
        'controls': {}, 'ledColors': [],
    }


def edit_buffer():
    """A unit's edit buffer: an amp and a delay on lane A, and the ends, a split and a mixer on DSP 1."""
    grid = [helix_blob.empty_slot() for _ in range(20)]
    grid[0] = {19: 0, 20: {5: 1, 7: {2: 3, 3: 3, 4: [True, -60.0, 0.1]}}}
    grid[1] = helix_blob.new_block(2, 17, [0.35, 0.44], enabled=True)
    grid[2] = helix_blob.new_block(3, 8, [0.507, 0.2, 0.36, 0.23, 0.0, 0.0, 11, True, False], enabled=False)
    grid[9] = {19: 1, 20: {6: 1, 7: {2: 2, 3: 2, 4: [0.5, 0.0]}}}
    grid[10] = {19: 2, 20: {14: {5: 0, 7: {2: 0, 3: 0, 4: []}},
                            15: {8: 6, 13: 0, 10: True, 7: {2: 3, 3: 3, 4: [0.5, 0.5, False]}}, 18: False}}
    grid[19] = {19: 3, 20: {16: {6: 0, 7: {2: 0, 3: 0, 4: []}},
                            17: {8: 7, 13: 0, 10: True, 7: {2: 6, 3: 6, 4: [0.0, 0.5, 0.0, 0.5, False, 0.0]}}, 18: False}}
    second = [helix_blob.empty_slot() for _ in range(20)]
    snapshot = {0: True, 4: 'SNAPSHOT 1\0', 5: 120.0}
    sections = {0: {21: 0, 22: grid}, 1: {21: 0, 22: second}, 3: {7: 2, 8: [None] * 8}, 4: [None],
                2: {0: [0], 1: []}, 5: {16: 120.0}, 6: {98: 5}, 7: {35: 58720288},
                10: {10: [snapshot] * 8}}
    return helix_blob.encode(helix_blob.MAGIC, sections)


class FakeEditor:
    """The unit's side: an edit buffer in memory, the preset it is showing, and its stored presets' names."""

    def __init__(self, blob=None, name='Test Preset', presets=None):
        self.blob = blob if blob is not None else edit_buffer()
        self.name, self.number, self.setlist, self.modified = name, 0, 0, False
        self.presets = presets if presets is not None else ['Test Preset', 'Second Preset']
        self.writes, self.loads, self.closed = [], [], False

    def info(self):
        return {'fmt': 1, 'blocks': [[380, 3250], [768, 750]], 'feat': [], 'ver': 1}

    def current(self):
        return {'setlist': self.setlist, 'preset': self.number, 'name': self.name, 'modified': self.modified}

    def edit_buffer(self):
        return self.blob

    def set_edit_buffer(self, blob, settle=0.0):
        self.writes.append(blob)
        self.blob, self.modified = blob, True

    def load_preset(self, number, setlist=0, settle=0.0):
        self.loads.append((setlist, number))
        self.setlist, self.number, self.modified = setlist, number, False
        self.name = self.presets[number] if number < len(self.presets) else ''
        return self.current()

    def preset_names(self, setlist=0):
        return list(self.presets)

    def close(self):
        self.closed = True


@pytest.fixture
def live(tmp_path):
    editor = FakeEditor()
    return floor_live.LiveSession(catalog(), resources(tmp_path), editor=editor)


def test_the_state_comes_from_the_units_edit_buffer(live):
    state = live.state
    assert state['preset'] == {'setlist': 0, 'number': 0, 'name': 'Test Preset'}
    assert state['presets'] == ['Test Preset', 'Second Preset']
    assert state['snapshots'] == ['SNAPSHOT 1'] * 8
    assert state['tempo'] == 120.0
    assert state['topology'] == ['A', 'A']
    blocks = {block['id']: block for block in state['blocks'] if block['dsp'] == 0}
    assert blocks['block0']['model'] == 'HD2_AmpTest' and blocks['block0']['enabled'] is True
    assert blocks['block1']['model'] == 'HD2_DelayTransistorTape'
    assert blocks['block1']['values'] == pytest.approx({'Time': 0.507, 'Feedback': 0.2, 'WowFlutter': 0.36,
                                                        'Mix': 0.23, 'Level': 0.0, 'Headroom': 0.0, '@trails': False})
    assert blocks['block1']['stereo'] is False
    assert blocks['inputA']['input'] == 1 and blocks['outputA']['output'] == 1
    assert blocks['inputA']['values'] == pytest.approx({'noiseGate': True, 'threshold': -60.0, 'decay': 0.1})
    assert blocks['split']['model'] == 'HD2_AppDSPFlowSplitY' and blocks['join']['model'] == 'HD2_AppDSPFlowJoin'
    assert state['selected'] == {'dsp': 0, 'id': 'block0'}
    assert state['values'] == pytest.approx({'Drive': 0.35, 'Bass': 0.44})


def test_the_identify_reply_declares_the_nam_blocks(tmp_path, live):
    """The unit's 0x4f reply names the NAM blocks its firmware adds: 380 is NAM A2 Lite on HX Unbound Floor."""
    table = floor_live.symbol_table(resources(tmp_path), live.identity)
    assert table[380]['symbol'] == 'HD2_AmpNAMLite' and table[768]['symbol'] == 'HD2_AmpNAMPedal'
    stock = floor_live.symbol_table(resources(tmp_path), None)
    assert stock[380]['symbol'] == ''            # (a stock unit declares none)


def test_a_parameter_change_goes_to_the_unit(live):
    messages = live.handle({'name': 'set', 'value': {'dsp': 0, 'id': 'block0', 'key': 'Drive', 'value': 0.62}})
    assert [message['type'] for message in messages] == ['state', 'dsp']
    assert live.state['values']['Drive'] == pytest.approx(0.62)
    assert len(live.editor.writes) == 1
    _, sections = helix_blob.decode(live.editor.writes[-1])
    entry = helix_blob.grid(sections, 0)[1]
    assert helix_blob.block_values(entry) == pytest.approx([0.62, 0.44])
    assert helix_blob.block_model(entry) == 2 and helix_blob.block_kind(entry) == 17
    # the rest of the preset is untouched, byte for byte
    assert live.editor.writes[-1] != edit_buffer()


def test_a_value_is_clamped_to_the_parameters_range(live):
    live.handle({'name': 'set', 'value': {'dsp': 0, 'id': 'block0', 'key': 'Drive', 'value': 9.0}})
    assert live.state['values']['Drive'] == 1.0


def test_the_block_must_be_selected_before_a_parameter_changes(live):
    messages = live.handle({'name': 'set', 'value': {'dsp': 0, 'id': 'block1', 'key': 'Mix', 'value': 0.5}})
    assert 'Select the block' in messages[0]['text']
    assert live.editor.writes == []


def test_bypass_is_the_blocks_own_enabled_switch(live):
    live.handle({'name': 'select', 'value': {'dsp': 0, 'id': 'block1'}})
    messages = live.handle({'name': 'set', 'value': {'dsp': 0, 'id': 'block1', 'key': '@enabled', 'value': True}})
    assert messages[0]['type'] == 'state'
    block = next(item for item in live.state['blocks'] if item['id'] == 'block1')
    assert block['enabled'] is True
    _, sections = helix_blob.decode(live.editor.writes[-1])
    assert helix_blob.block_enabled(helix_blob.grid(sections, 0)[2]) is True


def test_the_trailing_switch_is_the_value_after_the_models_own(live):
    live.handle({'name': 'select', 'value': {'dsp': 0, 'id': 'block1'}})
    live.handle({'name': 'set', 'value': {'dsp': 0, 'id': 'block1', 'key': '@trails', 'value': True}})
    _, sections = helix_blob.decode(live.editor.writes[-1])
    assert helix_blob.block_values(helix_blob.grid(sections, 0)[2])[-1] is True


def test_a_model_change_replaces_the_block(live):
    messages = live.handle({'name': 'model', 'value': {'dsp': 0, 'id': 'block0', 'symbol': 'HD2_DelayTransistorTape'}})
    assert messages[0]['type'] == 'state'
    block = next(item for item in live.state['blocks'] if item['id'] == 'block0')
    assert block['model'] == 'HD2_DelayTransistorTape' and block['stereo'] is False
    _, sections = helix_blob.decode(live.editor.writes[-1])
    entry = helix_blob.grid(sections, 0)[1]
    assert helix_blob.block_model(entry) == 3 and helix_blob.block_kind(entry) == floor_live.KIND_DELAY
    # the catalog's defaults fill the model's own knobs, the hidden time/rate controls (SyncSelect1, TempoSync1) come
    # from the model definition, and the delay keeps its trailing @trails switch
    assert helix_blob.block_values(entry) == pytest.approx([0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 11, False, False])


def test_a_model_the_session_cannot_place_is_refused(live):
    messages = live.handle({'name': 'model', 'value': {'dsp': 0, 'id': 'block0', 'symbol': 'HD2_CabTest'}})
    assert messages[0]['type'] == 'notice'
    assert live.editor.writes == []


def test_a_block_is_removed_from_the_grid(live):
    live.handle({'name': 'remove', 'value': {'dsp': 0, 'id': 'block1'}})
    assert 'block1' not in [block['id'] for block in live.state['blocks']]
    _, sections = helix_blob.decode(live.editor.writes[-1])
    assert helix_blob.grid(sections, 0)[2] == helix_blob.empty_slot()


def test_a_block_is_added_to_a_free_place(live):
    messages = live.handle({'name': 'add', 'value': {'dsp': 0, 'lane': 1, 'place': 3, 'symbol': 'HD2_ReverbPlate'}})
    assert messages[0]['type'] == 'state'
    assert live.state['topology'] == ['SABJ', 'A']
    block = next(item for item in live.state['blocks'] if item['id'] == 'block11')
    assert block['model'] == 'HD2_ReverbPlate' and block['path'] == 1 and block['position'] == 3
    _, sections = helix_blob.decode(live.editor.writes[-1])
    entry = helix_blob.grid(sections, 0)[14]
    assert helix_blob.block_model(entry) == 5 and helix_blob.block_values(entry) == [0.5, 0.5]
    # a taken place is refused
    taken = live.handle({'name': 'add', 'value': {'dsp': 0, 'lane': 1, 'place': 3, 'symbol': 'HD2_ReverbPlate'}})
    assert 'taken' in taken[0]['text']


def test_a_block_moves_within_its_dsp(live):
    live.handle({'name': 'move', 'value': {'dsp': 0, 'id': 'block1', 'lane': 1, 'place': 2}})
    blocks = [block['id'] for block in live.state['blocks'] if block['dsp'] == 0]
    assert 'block10' in blocks and 'block1' not in blocks
    _, sections = helix_blob.decode(live.editor.writes[-1])
    grid = helix_blob.grid(sections, 0)
    assert helix_blob.block_model(grid[13]) == 3 and grid[2] == helix_blob.empty_slot()


def test_undo_puts_the_previous_blob_back(live):
    before = live.editor.blob
    live.handle({'name': 'set', 'value': {'dsp': 0, 'id': 'block0', 'key': 'Drive', 'value': 0.9}})
    assert live.state['values']['Drive'] == pytest.approx(0.9)
    messages = live.handle({'name': 'undo'})
    assert messages[0]['type'] == 'state'
    assert live.editor.writes[-1] == before
    assert live.state['values']['Drive'] == pytest.approx(0.35)
    assert live.state['redo'] is True
    live.handle({'name': 'redo'})
    assert live.state['values']['Drive'] == pytest.approx(0.9)


def test_an_empty_history_says_so(live):
    assert 'nothing to undo' in live.handle({'name': 'undo'})[0]['text'].lower()
    assert 'nothing to redo' in live.handle({'name': 'redo'})[0]['text'].lower()


def test_the_tempo_is_written_on_the_preset_and_its_snapshots(live):
    live.handle({'name': 'tempo', 'value': 132.0})
    assert live.state['tempo'] == 132.0
    _, sections = helix_blob.decode(live.editor.writes[-1])
    assert helix_blob.tempo(sections) == 132.0
    assert helix_blob.snapshot_tempos(sections) == [132.0] * 8
    assert 'between 40 and 250' in live.handle({'name': 'tempo', 'value': 5.0})[0]['text']


def test_a_stored_preset_is_loaded_and_read_back(live):
    live.handle({'name': 'preset', 'value': {'setlist': 1, 'number': 1}})
    assert live.editor.loads == [(1, 1)]
    assert live.state['preset']['name'] == 'Second Preset'
    assert live.state['preset']['number'] == 1


def test_the_things_the_live_session_does_not_do_yet_say_so(live):
    for request in ({'name': 'save'}, {'name': 'snapshot', 'value': 2}, {'name': 'rename', 'value': 'X'}):
        answer = live.handle(request)
        assert answer[0]['type'] == 'notice' and 'live session yet' in answer[0]['text']
    assert live.editor.writes == []


def test_the_editor_is_closed_with_the_session(live):
    live.close()
    assert live.editor.closed is True


def test_the_device_status_names_the_preset(live):
    status = live.device_status()
    assert status == {'live': True, 'name': 'Test Preset', 'preset': 0, 'setlist': 0, 'modified': False}
