"""Host-only ZBIC decoder and copy-on-write NSO preparation.

The GPL-2.0 decoder in third_party/zbic is built into external/ on first use.
Only prepared copies go to the console; the user's original dump is unchanged.
"""
import ctypes
import hashlib
import os
from pathlib import Path
import shutil
import struct
import subprocess

ROOT = Path(__file__).resolve().parents[2]
_LIB = None


def decoder():
    global _LIB
    if _LIB is not None:
        return _LIB
    source = ROOT / 'third_party/zbic'
    names = ('zstd.c', 'zstd.h', 'zstd_errors.h')
    digest = hashlib.sha256(b''.join((source / n).read_bytes() for n in names)).hexdigest()[:16]
    folder = ROOT / 'external/zbic'
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / ('zbic-' + digest + '.so')
    if not target.exists():
        cc = shutil.which('cc')
        if cc is None:
            raise RuntimeError('ZBIC modules need a host C compiler (cc); install build-essential')
        temporary = target.with_suffix('.%d.tmp' % os.getpid())
        try:
            subprocess.run([cc, '-O2', '-shared', '-fPIC', '-DZSTD_ZBIC_SUPPORT=1',
                            '-I', str(source), str(source / 'zstd.c'), '-o', str(temporary)], check=True)
            os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)
    _LIB = ctypes.CDLL(str(target))
    _LIB.ZSTD_decompress.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]
    _LIB.ZSTD_decompress.restype = ctypes.c_size_t
    return _LIB


def decompress(data, expected_size):
    if not 0 <= expected_size <= 0x80000000:
        raise ValueError('ZBIC segment exceeds the 2 GiB module limit')
    if data[:4] != b'ZBIC':
        raise ValueError('NSO marks a segment as ZBIC but its frame has no ZBIC signature')
    destination = ctypes.create_string_buffer(expected_size)
    result = decoder().ZSTD_decompress(destination, expected_size, data, len(data))
    if result != expected_size:
        raise ValueError('ZBIC decoded %d of %d bytes' % (result, expected_size))
    return destination.raw


def normalize(data):
    """An ordinary NSO is returned verbatim. A ZBIC NSO is checked and made plain."""
    if data[:4] != b'NSO0':
        return data
    if len(data) < 0x100:
        raise ValueError('truncated NSO header')
    flags = struct.unpack_from('<I', data, 12)[0]
    if not flags & 0x80:
        return data
    if flags & ~0xff:
        raise ValueError('unknown NSO flags 0x%x' % flags)
    segments = [struct.unpack_from('<III', data, 0x10 + i * 16) for i in range(3)]
    sizes = struct.unpack_from('<III', data, 0x60)
    prefix = min(s[0] for s in segments)
    if prefix < 0x100 or prefix > len(data):
        raise ValueError('invalid NSO segment offset')
    output = bytearray(data[:prefix])  # preserve module-name metadata before the text
    for i, ((offset, memory, size), stored) in enumerate(zip(segments, sizes)):
        if offset < 0x100 or offset + stored > len(data):
            raise ValueError('NSO segment %d extends past the file' % i)
        if memory + size > 0x80000000:
            raise ValueError('NSO segment %d exceeds the 2 GiB module limit' % i)
        raw = data[offset:offset + stored]
        plain = decompress(raw, size) if flags & (1 << i) else raw
        if len(plain) != size:
            raise ValueError('NSO segment %d size mismatch' % i)
        if flags & (8 << i):
            expected = data[0xa0 + 32 * i:0xc0 + 32 * i]
            if hashlib.sha256(plain).digest() != expected:
                raise ValueError('NSO segment %d SHA-256 mismatch' % i)
        struct.pack_into('<I', output, 0x10 + 16 * i, len(output))
        struct.pack_into('<I', output, 0x60 + 4 * i, size)
        output.extend(plain)
    # Bit 6 is Switch 2 metadata, not a documented Switch 1 loader flag.
    # With every segment plain, only the three segment-hash flags remain.
    struct.pack_into('<I', output, 12, flags & 0x38)
    return bytes(output)


def prepared_path(path):
    """Cached, verified Switch 1 copy for sdftp; all other files keep their path."""
    path = Path(path)
    with path.open('rb') as f:
        header = f.read(0x100)
    if header[:4] != b'NSO0':
        return str(path)
    if len(header) < 0x100:
        raise ValueError('truncated NSO header')
    if not struct.unpack_from('<I', header, 12)[0] & 0x80:
        return str(path)
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    target = ROOT / 'build/prepared-exefs' / digest / path.name
    # Verify cached bytes too: an interrupted or manually modified cache is not shipped.
    result = normalize(data)
    if not target.exists() or target.read_bytes() != result:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(target.name + '.%d.tmp' % os.getpid())
        try:
            temporary.write_bytes(result)
            os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)
    return str(target)
