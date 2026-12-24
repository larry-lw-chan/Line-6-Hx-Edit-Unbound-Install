"""The Helix's USB link: the MessagePort stream layer and the editor service's requests, without HX Edit.

HX Edit talks to the unit over interface 0 (two bulk endpoints, vendor class 0xff). The wire format is Line 6's
MessagePort: a transport header (type, length, source, destination), then for the editor a stream header (flags,
sequence, window) and the data; stream data from the host is the device's MessagePack request
{0x66: sequence, 0x64: command, 0x65: params} and the reply is {0x66: sequence, 0x67: status, 0x68: result}
(a result of {0x6f: code} is a refusal). Three streams share the link: the editor (service 6), the librarian
(service 2) and the notify port (service 4), each opened with a SYN and selected with {u16 1, u16 service, u32 1,
u8 service}. Every open stream keeps its heartbeat, and the notify port must be read: unread notifications pile up
in the unit (see hx_ctl.py in helix-lt-nam, which this follows).

Nothing here decides what to write: floor_live.py is the Workbench's reader and writer, helix_blob.py the preset
blob. This module only moves bytes.
"""
from __future__ import annotations

import struct
import sys
import threading
import time

VID_LINE6 = 0x0E41
PRODUCTS = {0x4248: 'Helix Floor', 0x424A: 'Helix LT'}
LIBUSB_NAME = 'libusb-1.0.0.dylib'

EDITOR = {'local': 0x1000, 'remote': 0x03ED, 'svc': 6}
LIBRARIAN = {'local': 0x1001, 'remote': 0x03EF, 'svc': 2}
NOTIFY = {'local': 0x1002, 'remote': 0x03F0, 'svc': 4}

K_SEQ, K_CMD, K_PARAMS, K_STATUS, K_RESULT, K_ERR = 0x66, 0x64, 0x65, 0x67, 0x68, 0x6F
K_SETLIST, K_PRESET, K_NAME, K_PBLOB = 0x6B, 0x6C, 0x6D, 0x6E
CMD_LOAD_PRESET, CMD_SET_EDITBUF, CMD_GET_EDITBUF, CMD_GET_CURRENT = 0x14, 0x15, 0x16, 0x17
CMD_SAVE_PRESET = 0x47        # HX Edit's File > Save Preset: stores the edit buffer in the preset's slot (flash)
CMD_LIB_PRESET_LIST = 0x01
INFO_COMMAND = 0x4F          # HX Unbound Floor's identify query (hx-unbound-floor #18): its NAM blocks and costs

F_SYN, F_FIN, F_DATA, F_WIN, F_HB, F_HBREQ = 0x01, 0x02, 0x04, 0x08, 0x10, 0x20
RX_BUF = 0x1000                # the initial window edge HX Edit advertises
HB_INTERVAL = 1.0              # heartbeat interval; the unit drops a stream after ~4 s without one

PENDING = object()             # the unit accepted the request (status 1); the effect is read back, not waited for


def _name(value) -> str:
    """A preset's or a model's name as the unit sends it: bytes up to the NUL, decoded."""
    if isinstance(value, (bytes, bytearray)):
        return bytes(value).split(b'\0')[0].decode('utf-8', 'replace')
    return str(value or '')


class FloorUsbError(OSError):
    """The link, the device or the editor service said no."""


class ProtocolError(FloorUsbError):
    pass


# ---- the transport header and the stream layer (Line 6 MessagePort) ----------------------------------------------

def transport_header(kind: int, length: int, source: int, destination: int, version: int = 2) -> bytes:
    word0 = ((kind & 0xF) << 28) | ((version & 3) << 26) | (length & 0xFFFF)
    word1 = (source & 0xFFFF) | ((destination & 0xFFFF) << 16)
    return struct.pack('<II', word0, word1)


def stream_header(flags: int, sequence: int, window: int) -> bytes:
    return struct.pack('<II', ((flags & 0xFF) << 24) | ((sequence & 0xFF) << 8), window & 0xFFFFFFFF)


def padded(data: bytes) -> bytes:
    return data + b'\0' * (-len(data) % 4)


def parse_messages(buf: bytes) -> list[dict]:
    """One IN transfer as messages: [{type, source, destination, flags, sequence, window, data, mtu}]."""
    out, offset = [], 0
    while offset + 8 <= len(buf):
        word0, word1 = struct.unpack_from('<II', buf, offset)
        kind, version, length = word0 >> 28, (word0 >> 26) & 3, word0 & 0xFFFF
        if offset + 8 + length > len(buf):
            raise ProtocolError('truncated message at %d' % offset)
        body = buf[offset + 8:offset + 8 + length]
        message = {'type': kind, 'version': version, 'source': word1 & 0xFFFF, 'destination': word1 >> 16,
                   'flags': None, 'sequence': 0, 'window': 0, 'data': b'', 'mtu': 0}
        at = 0
        if kind == 2:
            if len(body) < 4:
                raise ProtocolError('SYN without an mtu word')
            message['mtu'] = struct.unpack_from('<I', body, 0)[0] >> 16
            at = 4
        if len(body) - at >= 8:
            word2, word3 = struct.unpack_from('<II', body, at)
            message.update(flags=word2 >> 24, sequence=(word2 >> 8) & 0xFF, window=word3, data=body[at + 8:])
        out.append(message)
        offset += (8 + length + 3) & ~3
    return out


class Stream:
    """One MessagePort stream (a SYN with its reply, then sequenced DATA frames and window updates)."""

    def __init__(self, port, local: int, remote: int, heartbeat: bool = True):
        self.port, self.local, self.remote = port, local, remote
        self.tx_sequence = 1
        self.rx_sequence = None
        self.consumed = 0
        self.sent = 0
        self.peer_window = 0
        self.peer_mtu = 0
        self.rx = b''
        self.heartbeat = heartbeat
        self.last_tx = time.monotonic()

    def send(self, flags: int, data: bytes = b'') -> None:
        with self.port.lock:                      # (the sequence number and the frame go together)
            header = stream_header(flags, self.tx_sequence, RX_BUF + self.consumed)
            if flags & F_SYN:
                body = struct.pack('<I', (self.port.mtu & 0xFFFF) << 16) + header + data
                message = transport_header(2, len(body), self.local, self.remote & 0x3FF) + body
            else:
                body = header + data
                message = transport_header(1, len(body), self.local, self.remote & 0x3FF) + body
            self.port.write(padded(message))
            self.tx_sequence = (self.tx_sequence + 1) & 0xFF
            self.sent += len(data)
            self.last_tx = time.monotonic()

    def receive(self, message: dict) -> None:
        if message['flags'] is None:
            return
        if (message['source'] & 0xFF) != (self.remote & 0xFF) or message['destination'] != self.local:
            raise ProtocolError('a message for another stream reached %04x' % self.local)
        flags = message['flags']
        if flags & F_SYN:
            if self.rx_sequence is not None:
                raise ProtocolError('the unit sent a second SYN')
            self.rx_sequence = message['sequence']
            self.peer_mtu = message['mtu']
            self.peer_window = message['window']
            return
        if self.rx_sequence is None:
            raise ProtocolError('the unit sent data before its SYN')
        if ((message['sequence'] - self.rx_sequence) & 0xFF) != 1:
            raise ProtocolError('stream sequence gap: %d after %d' % (message['sequence'], self.rx_sequence))
        self.rx_sequence = message['sequence']
        if flags & (F_DATA | F_WIN):
            self.peer_window = message['window']
            if flags & F_DATA and message['data']:
                self.rx += message['data']
        if flags & F_FIN:
            raise ProtocolError('the unit closed the stream')

    def connect(self, timeout: float = 3.0) -> None:
        self.send(F_SYN | (F_HBREQ if self.heartbeat else 0))
        end = time.monotonic() + timeout
        while self.rx_sequence is None:
            if time.monotonic() > end:
                raise ProtocolError('no SYN reply from the unit within %.1f s' % timeout)
            self.port.poll(for_stream=self)

    def write(self, data: bytes, timeout: float = 3.0) -> None:
        end = time.monotonic() + timeout
        while self.sent + len(data) > self.peer_window:
            if time.monotonic() > end:
                raise ProtocolError('the unit kept its window closed for %.1f s' % timeout)
            self.port.poll(for_stream=self)
        if self.peer_mtu and len(data) > self.peer_mtu - 16:
            raise ProtocolError('a payload larger than the unit takes in one message')
        self.send(F_DATA, data)

    def read(self, count: int, timeout: float = 3.0) -> bytes:
        end = time.monotonic() + timeout
        while len(self.rx) < count:
            if time.monotonic() > end:
                raise ProtocolError('timed out waiting for the unit (%d of %d bytes)' % (len(self.rx), count))
            self.port.poll(for_stream=self)
        out, self.rx = self.rx[:count], self.rx[count:]
        self.consumed += count
        return out

    def sleep(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.port.poll(int(max(1, min(100, (end - time.monotonic()) * 1000))), for_stream=self)

    def window_update(self) -> None:
        self.send(F_WIN)


class Port:
    """The USB link with its open streams: every inbound message goes to the stream it is for, and every stream
    keeps its heartbeat (a notify message arriving while the editor waits for its reply would otherwise be lost,
    and the unit would stall on its notify window)."""

    def __init__(self, link, trace=None):
        self.link = link
        self.mtu = link.mtu
        self.streams: list[Stream] = []
        self.trace = trace or (lambda *_: None)
        # (all port I/O is under this lock: a heartbeat thread and the page's requests share the same streams)
        self.lock = threading.RLock()
        self._heartbeat_stop: threading.Event | None = None
        self._heartbeat_thread: threading.Thread | None = None

    def write(self, data: bytes) -> None:
        with self.lock:
            self.link.write(data)

    def poll(self, timeout_ms: int = 100, for_stream: Stream | None = None) -> bool:
        with self.lock:
            buf = self.link.read(timeout_ms)
            for message in parse_messages(buf) if buf else []:
                target = self._stream_for(message) or for_stream or self.streams[0]
                try:
                    target.receive(message)
                except ProtocolError:
                    if target is for_stream or not self.streams or target is self.streams[0]:
                        raise
                    self.trace('floor usb: stream %04x dropped' % target.local)
            now = time.monotonic()
            open_streams = [for_stream] if for_stream is not None else []
            open_streams += [stream for stream in self.streams if stream is not for_stream]
            for stream in open_streams:
                if stream.heartbeat and stream.rx_sequence is not None and now - stream.last_tx >= HB_INTERVAL:
                    stream.send(F_HB)
            return bool(buf)

    def start_heartbeat(self, interval: float = 0.4) -> None:
        """Keep the streams alive while nothing else polls the unit: the unit drops a stream after ~4 s without a
        heartbeat. A small thread polls the port every `interval` s (which sends the heartbeats); all port I/O is
        under self.lock, so requests from the page and the heartbeat take turns."""
        if self._heartbeat_thread is not None and self._heartbeat_thread.is_alive():
            return
        stop = threading.Event()

        def beat() -> None:
            while not stop.wait(interval):
                try:
                    self.poll(50)
                except Exception as error:
                    self.trace(f'floor usb: the heartbeat stopped ({error})')
                    return

        thread = threading.Thread(target=beat, name='floor-usb-heartbeat', daemon=True)
        self._heartbeat_stop, self._heartbeat_thread = stop, thread
        thread.start()

    def stop_heartbeat(self) -> None:
        stop, thread = self._heartbeat_stop, self._heartbeat_thread
        self._heartbeat_stop = self._heartbeat_thread = None
        if stop is not None:
            stop.set()
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)

    def _stream_for(self, message: dict) -> Stream | None:
        if message['flags'] is not None:
            for stream in self.streams:
                if (message['source'] & 0xFF) == (stream.remote & 0xFF) and message['destination'] == stream.local:
                    return stream
        return None


class Channel:
    """One opened stream to a device service, with the select-service handshake done."""

    def __init__(self, port: Port, local: int, remote: int, svc: int, timeout: float = 3.0, trace=None):
        self.port, self.svc, self.timeout = port, svc, timeout
        self.trace = trace or port.trace
        self.sequence = 0
        for attempt in range(4):
            stream = Stream(port, local, remote, heartbeat=True)
            # the unit keeps a stream that was not closed until its heartbeat timeout (~4 s), and ignores a new
            # SYN meanwhile: retry for a while before giving up
            try:
                stream.connect(timeout)
                break
            except ProtocolError:
                if attempt == 3:
                    raise
        self.stream = stream
        port.streams.append(stream)
        self.write(struct.pack('<HHIB', 1, svc, 1, svc), timeout)
        _a, _s, body = self._read_message(timeout)
        if body != bytes([svc]):
            raise FloorUsbError('service %d select answered %r' % (svc, body))

    def write(self, data: bytes, timeout: float = 3.0) -> None:
        limit = (self.stream.peer_mtu or 512) - 16
        for at in range(0, len(data), limit):
            self.stream.write(data[at:at + limit], timeout)

    def _read_message(self, timeout: float) -> tuple[int, int, bytes]:
        header = self.stream.read(8, timeout)
        source, svc, length = struct.unpack('<HHI', header)
        body = b''
        while len(body) < length:
            body += self.stream.read(min(length - len(body), 0x400), timeout)
            self.stream.window_update()
        if not length:
            self.stream.window_update()
        return source, svc, body

    def request(self, command: int, params: object = None, timeout: float | None = None,
                pending_wait: float = 1.5) -> object:
        """Send {sequence, command, params}; the result (key 0x68), or PENDING when the unit said "accepted" and
        nothing more came back on this stream (the caller reads the effect back)."""
        import msgpack

        timeout = timeout or self.timeout
        self.sequence = (self.sequence + 1) & 0xFFFF
        payload = msgpack.packb({K_SEQ: self.sequence, K_CMD: command, K_PARAMS: params}, use_bin_type=False)
        self.write(struct.pack('<HHI', 1, self.svc, len(payload)) + payload, timeout)
        _a, _s, body = self._read_message(timeout)
        reply = msgpack.unpackb(body, raw=True, strict_map_key=False)
        if not isinstance(reply, dict):
            raise ProtocolError('command 0x%02x: reply is not a map' % command)
        if reply.get(K_STATUS) == 1:
            end = time.monotonic() + pending_wait
            while time.monotonic() < end and len(self.stream.rx) < 8:
                self.port.poll(50, self.stream)
            if len(self.stream.rx) < 8:
                return PENDING
            _a, _s, body = self._read_message(timeout)
            reply = msgpack.unpackb(body, raw=True, strict_map_key=False)
        if reply.get(K_STATUS) != 0:
            result = reply.get(K_RESULT)
            error = result.get(K_ERR) if isinstance(result, dict) else None
            raise FloorUsbError('command 0x%02x refused: status %s, error %s' % (command, reply.get(K_STATUS), error))
        return reply.get(K_RESULT)

    def drain(self, seconds: float) -> list[object]:
        """Every message that arrives within `seconds` (the notify stream)."""
        import msgpack

        got, end = [], time.monotonic() + seconds
        while time.monotonic() < end:
            if len(self.stream.rx) < 8:
                self.port.poll(50, self.stream)
                continue
            _a, _s, body = self._read_message(self.timeout)
            try:
                got.append(msgpack.unpackb(body, raw=True, strict_map_key=False))
            except Exception:
                got.append(body)
        return got

    def idle(self, seconds: float) -> None:
        self.stream.sleep(seconds)

    def close(self) -> None:
        """Send FIN so the unit frees the port at once."""
        if self.stream in self.port.streams:
            self.port.streams.remove(self.stream)
        try:
            self.stream.send(F_FIN)
            self.stream.sleep(0.2)
        except Exception:
            pass


# ---- the USB link ------------------------------------------------------------------------------------------------

def libusb_library(resources=None):
    """The libusb to use: on Windows the DLL libusb_package brings (pyusb needs a libusb there), on macOS HX Edit's
    own (Contents/MacOS/libusb-1.0.0.dylib, beside the res folder). None when there is none."""
    from pathlib import Path

    if sys.platform == 'win32':
        try:
            import libusb_package
            library = libusb_package.get_library_path()
        except Exception:                      # (not installed: no live Workbench over USB, the demo still works)
            return None
        return Path(library) if library else None
    if not resources:
        return None
    candidate = Path(resources).resolve().parent / 'MacOS' / LIBUSB_NAME
    return candidate if candidate.is_file() else None


def _usb(resources=None):
    """(usb.core, usb.util, backend): pyusb with HX Edit's libusb when there is one (imported here so the rest of
    the app imports this module without pyusb)."""
    try:
        import usb.core
        import usb.util
        import usb.backend.libusb1
    except ImportError as error:
        raise FloorUsbError('pyusb is not installed in this Python runtime.') from error
    library = libusb_library(resources)
    backend = usb.backend.libusb1.get_backend(find_library=(lambda _: str(library)) if library else None)
    if backend is None:
        raise FloorUsbError('libusb was not found' + (f' ({library} is not there).' if library else '.'))
    return usb.core, usb.util, backend


def devices(resources=None, *, usb=None) -> list[dict]:
    """The Line 6 devices on USB, without claiming any interface (a running HX Edit keeps working).

    [{product, model, serial, editable}]: model is the product's name, editable whether the editor service is this
    app's to read and write (the Helix Floor and Helix LT)."""
    if usb is None:
        core, _util, backend = _usb(resources)
    else:
        core, _util, backend = usb
    found = []
    for device in core.find(find_all=True, idVendor=VID_LINE6, backend=backend):
        try:
            serial = device.serial_number
        except Exception:
            serial = ''
        found.append({'product': device.idProduct, 'model': PRODUCTS.get(device.idProduct, 'Line 6 device'),
                      'serial': str(serial or '').strip(), 'editable': device.idProduct in PRODUCTS})
    return found


def detect(resources=None, *, usb=None) -> dict | None:
    """The one editable Helix on USB (the Floor or the LT), or None."""
    found = [device for device in devices(resources, usb=usb) if device['editable']]
    return found[0] if len(found) == 1 else None


class UsbLink:
    """Interface 0 of one Helix: two bulk endpoints (MTU 512), claimed for this process."""

    def __init__(self, product: int | None = None, resources=None, *, usb=None, timeout_ms: int = 1000):
        if usb is None:
            core, util, backend = _usb(resources)
        else:
            core, util, backend = usb
        self.core, self.util, self.timeout_ms = core, util, timeout_ms
        products = [product] if product else list(PRODUCTS)
        found = [device for device in core.find(find_all=True, idVendor=VID_LINE6, backend=backend)
                 if device.idProduct in products]
        if not found:
            raise FloorUsbError('No Helix Floor or Helix LT is connected.')
        if len(found) > 1:
            raise FloorUsbError('More than one Helix is connected: keep one on USB.')
        self.device = found[0]
        self.product = self.device.idProduct
        interface = self.device.get_active_configuration()[(0, 0)]
        endpoints = list(interface)
        bulk = [endpoint for endpoint in endpoints
                if util.endpoint_type(endpoint.bmAttributes) == util.ENDPOINT_TYPE_BULK]
        if interface.bInterfaceClass != 0xFF or len(endpoints) != 2 or len(bulk) != 2:
            raise FloorUsbError('The Helix editor interface has unexpected USB endpoints.')
        self.in_endpoint = next(endpoint for endpoint in bulk
                                if util.endpoint_direction(endpoint.bEndpointAddress) == util.ENDPOINT_IN)
        self.out_endpoint = next(endpoint for endpoint in bulk
                                 if util.endpoint_direction(endpoint.bEndpointAddress) == util.ENDPOINT_OUT)
        self.mtu = self.in_endpoint.wMaxPacketSize
        try:
            util.claim_interface(self.device, 0)
        except core.USBError as error:
            raise FloorUsbError('HX Edit (or another program) is using the Helix on USB. Close HX Edit, then try '
                                f'again. ({error})') from error
        self.purge(0.3)

    def write(self, data: bytes) -> None:
        try:
            written = self.device.write(self.out_endpoint, data, timeout=5000)
        except self.core.USBError as error:
            raise ProtocolError(f'the USB write failed: {error}') from error
        if written != len(data):
            raise ProtocolError('short USB write (%d of %d bytes)' % (written, len(data)))

    def read(self, timeout_ms: int = 100) -> bytes:
        try:
            return bytes(self.device.read(self.in_endpoint, self.mtu, timeout=timeout_ms))
        except self.core.USBTimeoutError:
            return b''
        except self.core.USBError as error:
            if getattr(error, 'errno', None) in (60, 110, 10060) or 'timed out' in str(error).lower():
                return b''
            raise ProtocolError(f'the USB read failed: {error}') from error

    def purge(self, seconds: float = 1.0) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.read(50)

    def close(self) -> None:
        try:
            self.util.release_interface(self.device, 0)
        except Exception:
            pass
        try:
            self.util.dispose_resources(self.device)
        except Exception:
            pass


# ---- the editor service -------------------------------------------------------------------------------------------

class Editor:
    """The unit's editor (service 6) and notify (service 4) streams: the preset, its edit buffer, the preset list."""

    def __init__(self, link=None, *, product=None, resources=None, timeout: float = 3.0, notify: bool = True,
                 trace=None):
        self.link = link if link is not None else UsbLink(product, resources)
        self.timeout, self.trace = timeout, trace or (lambda *_: None)
        self.port = Port(self.link, self.trace)
        self.editor = Channel(self.port, timeout=timeout, trace=self.trace, **EDITOR)
        # HX Edit keeps the notify stream open and reads it: unread, notifications piled up in the unit and it hung
        # on the 31st preset write of a boot (read, 41 writes passed: helix-lt-nam's hx_ctl.py, 2026-11-01)
        self.notify = Channel(self.port, timeout=timeout, trace=self.trace, **NOTIFY) if notify else None
        self._librarian = None

    # -- streams
    @property
    def librarian(self) -> Channel:
        if self._librarian is None:
            self._librarian = Channel(self.port, timeout=self.timeout, trace=self.trace, **LIBRARIAN)
        return self._librarian

    def _settle(self, seconds: float) -> None:
        """Consume the notify stream's messages after a preset or edit-buffer write (no wait at all for <= 0)."""
        if seconds <= 0:
            return
        if self.notify is not None:
            self.notify.drain(max(seconds, 1.0))
        else:
            self.editor.idle(seconds)

    # -- the editor service
    def current(self) -> dict:
        """{setlist, preset, name, modified} of the preset the unit is showing (command 0x17)."""
        reply = self.editor.request(CMD_GET_CURRENT, {})
        if not isinstance(reply, dict):
            raise FloorUsbError('the current preset reply was not a map')
        return {'setlist': int(reply.get(K_SETLIST, 0) or 0), 'preset': int(reply.get(K_PRESET, 0) or 0),
                'name': _name(reply.get(K_NAME)), 'modified': bool(reply.get(0x75, False))}

    def info(self) -> dict | None:
        """The unit's identify reply (command 0x4f): {"fmt", "blocks": [[model id, cost], ...], "feat", "ver", "mf"}.
        Only HX Unbound Floor firmware answers it; None for a stock unit (which refuses the command)."""
        try:
            reply = self.editor.request(INFO_COMMAND, {}, timeout=max(self.timeout, 4))
        except FloorUsbError:
            return None
        return reply if isinstance(reply, dict) else None

    def edit_buffer(self) -> bytes:
        """The edit buffer's preset blob (command 0x16)."""
        reply = self.editor.request(CMD_GET_EDITBUF, {}, timeout=max(self.timeout, 5))
        if isinstance(reply, dict):
            reply = reply.get(K_PBLOB)
        if not isinstance(reply, (bytes, bytearray)):
            raise FloorUsbError('the edit buffer reply was not a preset blob')
        return bytes(reply)

    def set_edit_buffer(self, blob: bytes, settle: float = 0.5) -> None:
        """Replace the edit buffer (command 0x15): the unit's sound changes, its stored presets do not."""
        reply = self.editor.request(CMD_SET_EDITBUF, {K_PBLOB: blob}, timeout=max(self.timeout, 10))
        if reply is not PENDING and reply is not None:
            self.trace('floor usb: edit buffer write answered %r' % (reply,))
        self._settle(settle)

    def save_preset(self, setlist: int = 0, preset: int = 0, name: str = '', settle: float = 0.75) -> None:
        """Store the edit buffer in a preset slot (command 0x47, HX Edit's File > Save Preset): a flash write.
        The name is the unit's own text with its trailing NUL, as HX Edit sends it. The unit replies at once and
        commits a moment later: wait (settle) before the next flash write."""
        reply = self.editor.request(CMD_SAVE_PRESET, {K_SETLIST: setlist, K_PRESET: preset,
                                                        K_NAME: (name or '') + '\0'})
        if reply is not PENDING and reply is not None:
            self.trace('floor usb: save preset answered %r' % (reply,))
        self._settle(settle)

    def load_preset(self, preset: int, setlist: int = 0, settle: float = 0.6) -> dict:
        """Switch the unit to a stored preset (command 0x14); no flash write."""
        self.editor.request(CMD_LOAD_PRESET, {K_SETLIST: setlist, K_PRESET: preset}, timeout=max(self.timeout, 10))
        self._settle(settle)
        return self.current()

    # -- the librarian service
    def preset_names(self, setlist: int = 0) -> list[str]:
        """The stored presets' names of one setlist (librarian command 0x01): the reply is one {number: name} map per
        preset, in the unit's own order."""
        reply = self.librarian.request(CMD_LIB_PRESET_LIST, {K_SETLIST: setlist}, timeout=max(self.timeout, 5))
        numbered = {}
        for entry in reply if isinstance(reply, list) else []:
            if not isinstance(entry, dict):
                continue
            for number, name in entry.items():
                if isinstance(number, int) and not isinstance(number, bool):
                    numbered[number] = _name(name)
        return [numbered[number] for number in sorted(numbered)]

    def close(self) -> None:
        self.port.stop_heartbeat()
        if self.notify is not None:
            try:
                self.notify.drain(0.2)
            except Exception:
                pass
        for channel in (self._librarian, self.editor, self.notify):
            if channel is not None:
                try:
                    channel.close()
                except Exception:
                    pass
        try:
            self.link.close()
        except Exception:
            pass

    def __enter__(self) -> 'Editor':
        return self

    def __exit__(self, *error) -> None:
        self.close()
