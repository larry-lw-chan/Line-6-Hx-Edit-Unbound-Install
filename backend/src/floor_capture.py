"""Import boundary for the original Floor A2 Lite format, without device access.

Format source: andreidevs/helix-lt-nam, helix-lt-2026-11-13,
tools/nam2ir.py. Header word7 is layers/32 (zero means all23). The Floor
reference supports the ordinary23-layer payload, not the newer shorter engines;
the627-word pedal model only with a NAM Pedal firmware (pedal=True, floor_firmware.py), and a 16-layer capture
(word7 = 16/32) only with a NAM Lite 16 firmware (lite16=True), a 14-layer one (14/32) only with NAM Lite 14 (lite14=True). This verifies format compatibility, not audio quality
or that a particular image is installed. Normal cabinet IRs remain native imports.
"""

from pathlib import Path
import struct


SIGNATURE = (0x3F000000, 0xBF000000, 0x40400000)
A2_WORDS = 0x3FE9E000  # 1871/1024 as float32
PEDAL_WORDS = 0x3F1CC000  # 627/1024: a NAM Pedal model (helix-lt-nam tools/nam_pedal.py)
FORMAT = (3, 1, 48000, 192000, 4, 32)


LIGHT_LAYERS = 16       # the Floor's NAM Lite 16 block (floor_firmware.LITE16_ID) and a Light version (nam_optimize)
LIGHTER_LAYERS = 14     # the Floor's NAM Lite 14 block (floor_firmware.LITE14_ID) and a Lighter version


def validate_floor_capture_files(files, pedal=False, lite16=False, lite14=False):
    """pedal: the Floor's firmware has the NAM Pedal block, so pedal models (627 words) are accepted too. lite16: it
    has the NAM Lite 16 block (layer skipping), so a capture marked as 16 layers (word7 = 16/32) is accepted too; lite14 likewise for NAM Lite 14 (14/32)."""
    for filename in files:
        path = Path(filename)
        if path.suffix.lower() != '.wav':
            continue
        _validate_wav(path, pedal, lite16, lite14)


def _capture_offset(raw, name):
    """Where the one NAM capture's 8,192-byte data chunk of a converted file starts."""
    if len(raw) < 12 or raw[:4] != b'RIFF' or raw[8:12] != b'WAVE':
        raise ValueError(f'{name}: invalid WAV container.')
    position, end, found = 12, min(len(raw), struct.unpack_from('<I', raw, 4)[0] + 8), None
    while position + 8 <= end:
        kind, size = struct.unpack_from('<4sI', raw, position)
        if kind == b'data' and size == 8192 and struct.unpack_from('<3I', raw, position + 8) == SIGNATURE:
            if found is not None:
                raise ValueError(f'{name}: more than one NAM capture.')
            found = position + 8
        position += 8 + size + (size & 1)
    if found is None:
        raise ValueError(f'{name}: not a converted NAM capture.')
    return found


def mark_layers(path, layers=LIGHT_LAYERS):
    """Mark a converted capture as playing `layers` layers (header word7 = layers/32), as the HX Unbound Floor's
    converter does for a light capture (tools/sharc/nam_lite.py layer_count): a NAM Lite 16 block plays only captures
    marked with at most 16 layers (one with word7 0 is all 23: silence). For a Light version (nam_refine --layers 16:
    layers 16..22 all zero, which add exactly nothing), so marking it changes nothing in its sound. A file the
    converter already marked keeps its mark when it is the same; another count is refused."""
    path = Path(path)
    raw = bytearray(path.read_bytes())
    start = _capture_offset(raw, path.name)
    if struct.unpack_from('<I', raw, start + 16)[0] != A2_WORDS:
        raise ValueError(f'{path.name}: only an A2 Lite capture can be marked with its layers.')
    wanted = struct.pack('<f', layers / 32)
    current = bytes(raw[start + 28:start + 32])
    if current == wanted:
        return path
    if current != bytes(4):
        raise ValueError(f'{path.name}: the converter marked another layer count.')
    raw[start + 28:start + 32] = wanted
    path.write_bytes(bytes(raw))
    return path


def _validate_wav(path, pedal=False, lite16=False, lite14=False):
    with path.open('rb') as stream:
        header = stream.read(12)
        if len(header) != 12 or header[:4] != b'RIFF' or header[8:] != b'WAVE':
            raise ValueError(f'{path.name}: invalid WAV container.')
        end = struct.unpack_from('<I', header, 4)[0] + 8
        if end < 12 or end > path.stat().st_size:
            raise ValueError(f'{path.name}: incomplete WAV container.')
        fmt = None
        captures = []
        while stream.tell() < end:
            chunk = stream.read(8)
            if len(chunk) != 8:
                raise ValueError(f'{path.name}: incomplete WAV chunk.')
            kind, size = struct.unpack('<4sI', chunk)
            next_chunk = stream.tell() + size + (size & 1)
            if next_chunk > end:
                raise ValueError(f'{path.name}: incomplete WAV chunk.')
            if kind == b'fmt ' and size >= 16:
                fmt = struct.unpack('<HHIIHH', stream.read(16))
            elif kind == b'data' and size >= 12:
                head = stream.read(min(size, 32))
                if struct.unpack_from('<3I', head) == SIGNATURE:
                    captures.append((size, head))
            stream.seek(next_chunk)
        for size, head in captures:
            if fmt != FORMAT or size != 8192 or len(head) != 32:
                raise ValueError(f'{path.name}: unsupported NAM container for the Floor A2 Lite profile.')
            words = struct.unpack('<8I', head)
            if words[4] == PEDAL_WORDS and pedal:
                if words[6] or words[7]:            # word 5 is the input level, as in an A2 Lite capture
                    raise ValueError(f'{path.name}: unsupported NAM Pedal header.')
            elif words[4] != A2_WORDS:
                raise ValueError(f'{path.name}: this NAM format needs firmware outside the Floor A2 Lite profile.')
            if not (0x3F800000 <= words[3] <= 0x42800000 and words[3] & 0x007FFFFF == 0):
                raise ValueError(f'{path.name}: invalid NAM capture scale.')
            layers = struct.unpack_from('<f', head, 28)[0]
            marks = ((LIGHT_LAYERS / 32,) if lite16 else ()) + ((LIGHTER_LAYERS / 32,) if lite14 else ())
            if words[4] == A2_WORDS and layers not in (0.0, 23 / 32) + marks:
                raise ValueError(f'{path.name}: shortened NAM layers need matching firmware; use the original A2 Lite capture.')
