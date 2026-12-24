"""The Helix USB link: the MessagePort streams, the editor service's commands, and the device detection, against a
unit that answers on the other end of a fake USB link (no hardware, no pyusb)."""
import struct
import time
from types import SimpleNamespace

import msgpack
import pytest

import floor_usb as usb


class FakeUnit:
    """A unit's side of the MessagePort streams: the SYN handshake, the select-service message and the commands."""

    def __init__(self, blob=b'', presets=None, mtu=512, refuse=None, pending=None, notify_on_current=None):
        self.blob = blob
        self.presets = presets if presets is not None else [b'US Double Nrm\0', b'Brit J-45\0']
        self.mtu = mtu
        self.refuse, self.pending = refuse or {}, pending or set()
        self.notify_on_current = notify_on_current or b''
        self.inbound = bytearray()
        self.streams = {}
        self.commands = []             # (command, params) in order
        self.written_blobs = []
        self.closed = False

    # -- the link's side
    def write(self, data):
        for message in usb.parse_messages(data):
            if message['flags'] is None or message['flags'] & (usb.F_HB | usb.F_WIN):
                continue
            key = message['destination']
            if message['flags'] & usb.F_SYN:
                stream = {'local': key, 'remote': message['source'], 'rx': b'', 'sequence': 0}
                self.streams[key] = stream
                self._send(stream, usb.F_SYN, b'', syn=True)
                continue
            stream = self.streams.get(key)
            if stream is None or message['flags'] & usb.F_FIN:
                continue
            stream['rx'] += message['data']
            self._serve(stream, key)

    def read(self, timeout_ms=100):
        data, self.inbound = bytes(self.inbound), bytearray()
        return data

    def purge(self, seconds=1.0):
        pass

    def close(self):
        self.closed = True

    # -- the unit's side
    def _send(self, stream, flags, payload, syn=False):
        header = usb.stream_header(flags, stream['sequence'], 0x1000)
        if syn:
            body = struct.pack('<I', (self.mtu & 0xFFFF) << 16) + header
            out = usb.transport_header(2, len(body), stream['local'], stream['remote']) + body
        else:
            body = header + payload
            out = usb.transport_header(1, len(body), stream['local'], stream['remote']) + body
        self.inbound += usb.padded(out)
        stream['sequence'] = (stream['sequence'] + 1) & 0xFF

    def _serve(self, stream, key):
        """The host's messages on one stream: {u16 1, u16 svc, u32 length} and the body (a service select when the
        body is that one byte, else a MessagePack request)."""
        while len(stream['rx']) >= 8:
            _one, svc, length = struct.unpack('<HHI', stream['rx'][:8])
            if len(stream['rx']) < 8 + length:
                return
            body, stream['rx'] = stream['rx'][8:8 + length], stream['rx'][8 + length:]
            if length == 1 and body == bytes([svc]):
                self._send(stream, usb.F_DATA, struct.pack('<HHI', 0, 0, 1) + bytes([svc]))
                continue
            self._answer(stream, msgpack.unpackb(body, raw=True, strict_map_key=False))

    def _answer(self, stream, request):
        command, params, sequence = request[usb.K_CMD], request.get(usb.K_PARAMS) or {}, request[usb.K_SEQ]
        self.commands.append((command, params))
        if command in self.pending:
            reply = {usb.K_SEQ: sequence, usb.K_STATUS: 1, usb.K_RESULT: None}
        elif command in self.refuse:
            reply = {usb.K_SEQ: sequence, usb.K_STATUS: 255, usb.K_RESULT: {usb.K_ERR: self.refuse[command]}}
        else:
            result = None
            if command == usb.CMD_GET_CURRENT:
                result = {usb.K_SETLIST: 0, usb.K_PRESET: 0, usb.K_NAME: b'US Double Nrm\0', 0x75: False}
                if self.notify_on_current:
                    notify = self.streams.get(usb.NOTIFY['remote'])
                    if notify is not None:
                        self._send(notify, usb.F_DATA, self.notify_on_current)
            elif command == usb.CMD_GET_EDITBUF:
                result = self.blob
            elif command == usb.CMD_SET_EDITBUF:
                self.written_blobs.append(params[usb.K_PBLOB])
            elif command == usb.CMD_LIB_PRESET_LIST:
                result = [{index: name} for index, name in enumerate(self.presets)]
            reply = {usb.K_SEQ: sequence, usb.K_STATUS: 0, usb.K_RESULT: result}
        payload = msgpack.packb(reply)
        self._send(stream, usb.F_DATA, struct.pack('<HHI', 1, SELECTED.get(stream['local'], 6), len(payload)) + payload)


SELECTED = {usb.EDITOR['remote']: 6, usb.NOTIFY['remote']: 4, usb.LIBRARIAN['remote']: 2}


def test_a_transfer_is_split_into_its_messages():
    body = usb.stream_header(usb.F_DATA, 3, 0x1000) + b'hello'
    syn = (usb.transport_header(2, 12, 0x03ED, 0x1000) + struct.pack('<I', 512 << 16)
           + usb.stream_header(usb.F_SYN, 0, 0))
    transfer = usb.padded(usb.transport_header(1, len(body), 0x03ED, 0x1000) + body) + usb.padded(syn)
    messages = usb.parse_messages(transfer)
    assert messages[0]['flags'] == usb.F_DATA and messages[0]['sequence'] == 3
    assert messages[0]['source'] == 0x03ED and messages[0]['destination'] == 0x1000
    assert messages[0]['data'] == b'hello'
    assert messages[1]['type'] == 2 and messages[1]['mtu'] == 512 and messages[1]['flags'] == usb.F_SYN
    assert messages[1]['sequence'] == 0          # the pad after the SYN is not a message of its own
    assert len(messages) == 2


def test_a_truncated_transfer_is_refused():
    body = usb.stream_header(usb.F_DATA, 3, 0x1000) + b'hello'
    transfer = usb.transport_header(1, len(body) + 12, 0x03ED, 0x1000) + body
    with pytest.raises(usb.ProtocolError):
        usb.parse_messages(transfer)


def test_the_editor_reads_the_current_preset_and_the_edit_buffer():
    blob = b'l6-helix\x00' + b'\x01\x02\x03'
    unit = FakeUnit(blob=blob)
    with usb.Editor(link=unit, trace=lambda *_: None) as editor:
        assert editor.current() == {'setlist': 0, 'preset': 0, 'name': 'US Double Nrm', 'modified': False}
        assert editor.edit_buffer() == blob
        assert [command for command, _ in unit.commands if command != usb.CMD_LIB_PRESET_LIST] == [
            usb.CMD_GET_CURRENT, usb.CMD_GET_EDITBUF]


def test_a_preset_write_carries_the_blob_back_to_the_unit():
    unit = FakeUnit()
    with usb.Editor(link=unit, trace=lambda *_: None) as editor:
        editor.set_edit_buffer(b'l6-helix\x00payload', settle=0.0)
    assert unit.written_blobs == [b'l6-helix\x00payload']


def test_a_loaded_preset_is_read_back():
    unit = FakeUnit()
    with usb.Editor(link=unit, trace=lambda *_: None) as editor:
        assert editor.load_preset(4, setlist=1, settle=0.0)['name'] == 'US Double Nrm'
    assert (usb.CMD_LOAD_PRESET, {usb.K_SETLIST: 1, usb.K_PRESET: 4}) in unit.commands


def test_a_refused_command_raises_with_the_units_error():
    unit = FakeUnit(refuse={usb.CMD_GET_EDITBUF: 2})
    with usb.Editor(link=unit, trace=lambda *_: None) as editor:
        with pytest.raises(usb.FloorUsbError, match='refused'):
            editor.edit_buffer()


def test_an_accepted_request_that_answers_later_is_pending():
    unit = FakeUnit(pending={usb.CMD_SET_EDITBUF})
    with usb.Editor(link=unit, trace=lambda *_: None) as editor:
        editor.editor.request(usb.CMD_SET_EDITBUF, {usb.K_PBLOB: b'x'}, pending_wait=0.05)
        assert editor.editor.sequence == 1


def test_the_stored_presets_names_are_read():
    unit = FakeUnit()
    with usb.Editor(link=unit, trace=lambda *_: None) as editor:
        assert editor.preset_names(0) == ['US Double Nrm', 'Brit J-45']


def test_save_preset_sends_the_save_command_and_waits_for_the_flash_commit():
    unit = FakeUnit()
    with usb.Editor(link=unit, trace=lambda *_: None) as editor:
        waits = []
        editor._settle = waits.append
        editor.save_preset(2, 5, 'My Preset')
    saved = [params for command, params in unit.commands if command == usb.CMD_SAVE_PRESET]
    assert saved == [{usb.K_SETLIST: 2, usb.K_PRESET: 5, usb.K_NAME: b'My Preset\0'}]
    assert waits == [0.75]


def test_a_notification_on_the_notify_port_does_not_lose_the_editors_reply():
    """The unit sends notifications while the editor waits: they belong to the notify stream, and the editor's own
    reply still arrives (the two streams share the link, and unread notifications pile up in the unit)."""
    note = msgpack.packb({0x66: 1, 0x64: 0x0A, 0x65: {}})
    unit = FakeUnit(notify_on_current=struct.pack('<HHI', 1, 4, len(note)) + note)
    with usb.Editor(link=unit, trace=lambda *_: None) as editor:
        assert editor.current()['name'] == 'US Double Nrm'
        notes = editor.notify.drain(0.05)
    assert any(isinstance(note, dict) and note.get(0x64) == 0x0A for note in notes)


def test_the_link_is_closed_when_the_editor_goes():
    unit = FakeUnit()
    editor = usb.Editor(link=unit, trace=lambda *_: None)
    editor.close()
    assert unit.closed is True


class CountingUnit(FakeUnit):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.heartbeats = 0

    def write(self, data):
        for message in usb.parse_messages(data):
            if message['flags'] is not None and message['flags'] & usb.F_HB:
                self.heartbeats += 1
        super().write(data)


def test_the_port_heartbeat_keeps_the_streams_alive(monkeypatch):
    """The unit drops a stream after ~4 s without a heartbeat; the live session's heartbeat thread polls the port,
    which is what sends them while nothing else asks the unit."""
    monkeypatch.setattr(usb, 'HB_INTERVAL', 0.05)
    unit = CountingUnit()
    editor = usb.Editor(link=unit, trace=lambda *_: None)
    try:
        editor.port.start_heartbeat(interval=0.02)
        deadline = time.monotonic() + 2.0
        while unit.heartbeats == 0 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert unit.heartbeats > 0
        editor.port.stop_heartbeat()
        assert editor.port._heartbeat_thread is None
        # the editor still answers after the heartbeat thread is gone
        assert editor.current()['name'] == 'US Double Nrm'
    finally:
        editor.close()


# ---- device detection ----------------------------------------------------------------------------------------------

class FakeUsbCore:
    class USBError(Exception):
        pass

    class USBTimeoutError(USBError):
        pass

    def __init__(self, devices):
        self.devices = devices

    def find(self, find_all=False, idVendor=None, backend=None):
        return [device for device in self.devices if idVendor is None or device.idProduct]


def fake_device(product, serial=''):
    return SimpleNamespace(idProduct=product, serial_number=serial)


def test_devices_lists_the_line6_units_without_claiming_them():
    core = FakeUsbCore([fake_device(0x4248, ' 2658588'), fake_device(0x4246, '0001')])
    found = usb.devices(usb=(core, SimpleNamespace(), None))
    assert found == [{'product': 0x4248, 'model': 'Helix Floor', 'serial': '2658588', 'editable': True},
                     {'product': 0x4246, 'model': 'Line 6 device', 'serial': '0001', 'editable': False}]


def test_detect_takes_the_one_editable_helix():
    one = FakeUsbCore([fake_device(0x4248, '2658588')])
    assert usb.detect(usb=(one, SimpleNamespace(), None))['model'] == 'Helix Floor'
    two = FakeUsbCore([fake_device(0x4248), fake_device(0x424A)])
    assert usb.detect(usb=(two, SimpleNamespace(), None)) is None
    assert usb.detect(usb=(FakeUsbCore([fake_device(0x4246)]), SimpleNamespace(), None)) is None


def test_a_busy_interface_says_to_close_hx_edit():
    class Interface:
        bInterfaceClass, bNumEndpoints = 0xFF, 2
        endpoints = [SimpleNamespace(bmAttributes=2, bEndpointAddress=0x81, wMaxPacketSize=512),
                     SimpleNamespace(bmAttributes=2, bEndpointAddress=0x01, wMaxPacketSize=512)]

        def __iter__(self):
            return iter(self.endpoints)

    interface = Interface()
    device = SimpleNamespace(idProduct=0x4248, get_active_configuration=lambda: {(0, 0): interface})

    def refuse(dev, number):
        raise FakeUsbCore.USBError('Access denied')

    util = SimpleNamespace(endpoint_type=lambda attributes: 2,
                           endpoint_direction=lambda address: 0x80 if address & 0x80 else 0x00,
                           ENDPOINT_TYPE_BULK=2, ENDPOINT_IN=0x80, ENDPOINT_OUT=0x00,
                           claim_interface=refuse, release_interface=lambda dev, number: None,
                           dispose_resources=lambda dev: None)
    with pytest.raises(usb.FloorUsbError, match='Close HX Edit'):
        usb.UsbLink(resources=None, usb=(FakeUsbCore([device]), util, None))


def test_on_windows_the_libusb_is_the_one_libusb_package_brings(monkeypatch, tmp_path):
    dll = tmp_path / 'libusb-1.0.dll'
    dll.write_bytes(b'')
    package = SimpleNamespace(get_library_path=lambda: dll)
    monkeypatch.setitem(__import__('sys').modules, 'libusb_package', package)
    monkeypatch.setattr(usb.sys, 'platform', 'win32')
    assert usb.libusb_library(resources=None) == dll
    # without the package (or its DLL) there is no libusb: the live Workbench falls back to the demo
    monkeypatch.setitem(__import__('sys').modules, 'libusb_package', None)
    assert usb.libusb_library(resources=None) is None
