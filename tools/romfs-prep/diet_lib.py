#!/usr/bin/env python3
"""diet_lib.py: BNTX (NVN2) texture storage layout, tiling and the pixel codecs of the texture diet.

Storage, as the game's files show (diet_check.py verifies it on every texture):
  - a texture's data is layers one after another, each the whole mip chain;
  - every level is block-linear on its own: 64-byte x 8-row GOBs in blocks of 2^blk GOBs, the
    level's size gx * by * 2^blk * 512 bytes; the Switch 2 exchanges the 32-byte chunks at +32
    and +64 of every 128 bytes (src/runtime/nvn.c raw_swap);
  - blk of a level: the texture's own (BRTI +0x34, low nibble), lowered while half of the block
    still covers the level's rows (deko3d adjustTileSize).
"""
import numpy as np

# format code (BRTI format >> 8): (name, block w, block h, bytes per block)
FORMATS = {
    0x02: ("R8", 1, 1, 1), 0x07: ("RGB565", 1, 1, 2), 0x09: ("RG8", 1, 1, 2), 0x0a: ("R16", 1, 1, 2),
    0x0b: ("RGBA8", 1, 1, 4), 0x0c: ("BGRA8", 1, 1, 4),
    0x1a: ("BC1", 4, 4, 8), 0x1b: ("BC2", 4, 4, 16), 0x1c: ("BC3", 4, 4, 16), 0x1d: ("BC4", 4, 4, 8),
    0x1e: ("BC5", 4, 4, 16), 0x1f: ("BC6H", 4, 4, 16), 0x20: ("BC7", 4, 4, 16),
    0x2d: ("ASTC4x4", 4, 4, 16), 0x2e: ("ASTC5x4", 5, 4, 16), 0x2f: ("ASTC5x5", 5, 5, 16),
    0x30: ("ASTC6x5", 6, 5, 16), 0x31: ("ASTC6x6", 6, 6, 16), 0x32: ("ASTC8x5", 8, 5, 16),
    0x33: ("ASTC8x6", 8, 6, 16), 0x34: ("ASTC8x8", 8, 8, 16), 0x35: ("ASTC10x5", 10, 5, 16),
    0x36: ("ASTC10x6", 10, 6, 16), 0x37: ("ASTC10x8", 10, 8, 16), 0x38: ("ASTC10x10", 10, 10, 16),
    0x39: ("ASTC12x10", 12, 10, 16), 0x3a: ("ASTC12x12", 12, 12, 16),
}
TYPES = {1: "unorm", 2: "snorm", 3: "uint", 4: "sint", 5: "float", 6: "srgb", 0xa: "uhalf"}


def fmt_name(f):
    e = FORMATS.get(f >> 8)
    return "%s_%s" % (e[0] if e else hex(f >> 8), TYPES.get(f & 0xff, hex(f & 0xff)))


def level_dim(x, k):
    return max(1, x >> k)


def level_blk(blk, rows):
    while blk and (8 << (blk - 1)) >= rows:
        blk -= 1
    return blk


def first_blk(rows):
    """The block height the game's files give a first level when it is above one GOB (all 8248 of
    them): the smallest block with rows <= 10.5 x its GOBs."""
    for k in range(5):
        if rows / 8 <= 1.3125 * (1 << k):
            return k
    return 4


def tiled_size(row_bytes, rows, blk):
    bh = 1 << blk
    return -(-row_bytes // 64) * -(-rows // (8 * bh)) * bh * 512


def chain(fmt, w, h, mips, blk, first=0):
    """Levels first..mips-1 of a texture: list of dicts (w, h, row_bytes, rows, blk, off, size) with
    offsets from the start of level `first`, and the chain's size."""
    _, bw, bh, bpb = FORMATS[fmt >> 8]
    out = []
    off = 0
    for k in range(first, mips):
        lw, lh = level_dim(w, k), level_dim(h, k)
        rows = -(-lh // bh)
        rb = -(-lw // bw) * bpb
        lb = level_blk(blk, rows)
        size = tiled_size(rb, rows, lb)
        out.append(dict(w=lw, h=lh, row_bytes=rb, rows=rows, blk=lb, off=off, size=size))
        off += size
    return out, off


# --- block-linear ------------------------------------------------------------------------

_idx_cache = {}


def unit_index(row_bytes, rows, blk):
    """For the linear image as (padded rows, gx*4 units of 16 bytes): each unit's index in the
    tiled storage, in 16-byte units."""
    key = (row_bytes, rows, blk)
    if key in _idx_cache:
        return _idx_cache[key]
    bh = 1 << blk
    gx = -(-row_bytes // 64)
    by = -(-rows // (8 * bh))
    y = np.arange(by * bh * 8, dtype=np.int64)[:, None]
    u = np.arange(gx * 4, dtype=np.int64)[None, :]
    idx = ((y // (8 * bh)) * (gx * bh * 32) + (u // 4) * (bh * 32) + ((y % (8 * bh)) // 8) * 32
           + ((u % 4) // 2) * 16 + ((y % 8) // 2) * 4 + (u % 2) * 2 + (y % 2))
    if len(_idx_cache) > 8:
        _idx_cache.clear()
    _idx_cache[key] = idx
    return idx


def s2_swap(buf):
    a = np.frombuffer(buf, dtype=np.uint8).reshape(-1, 4, 32).copy()
    a[:, [1, 2]] = a[:, [2, 1]]
    return a.reshape(-1)


def untile(data, row_bytes, rows, blk):
    """Switch 2 tiled bytes -> linear (rows, row_bytes) uint8."""
    t = s2_swap(data).reshape(-1, 16)
    idx = unit_index(row_bytes, rows, blk)
    lin = t[idx].reshape(idx.shape[0], -1)
    return np.ascontiguousarray(lin[:rows, :row_bytes])


def tile(lin, blk):
    """linear (rows, row_bytes) uint8 -> Switch 2 tiled bytes."""
    rows, row_bytes = lin.shape
    idx = unit_index(row_bytes, rows, blk)
    full = np.zeros((idx.shape[0], idx.shape[1] * 16), dtype=np.uint8)
    full[:rows, :row_bytes] = lin
    t = np.zeros((tiled_size(row_bytes, rows, blk) // 16, 16), dtype=np.uint8)
    t[idx.reshape(-1)] = full.reshape(-1, 16)
    return s2_swap(t.tobytes()).tobytes()
