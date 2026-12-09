#!/usr/bin/env python3
"""diet_codec.py: pixel codecs of the texture diet.

Decoders: BC4/BC5 here; BC1/BC3/BC6H/BC7 through Mesa (gldec.py); ASTC through astcenc.
Encoders: BC4/BC5 (8-value mode, min/max endpoints); BC7 mode 6 (one subset, 7-bit endpoints
with a p-bit, 4-bit indices); BC6H unsigned mode 11 (one subset, 10-bit endpoints, 4-bit indices);
ASTC through astcenc. The one-subset encoders fit a line through each block's pixels (principal
axis), which suits what they are used for here: images at half size or less.
"""
import os
import struct
import subprocess

import numpy as np

W4 = np.array([0, 4, 9, 13, 17, 21, 26, 30, 34, 38, 43, 47, 51, 55, 60, 64], dtype=np.int64)


def to_blocks(img):
    """(h, w, c) -> (blocks_y, blocks_x, 16, c), edge padded to whole 4x4 blocks."""
    h, w, c = img.shape
    H, W = -(-h // 4) * 4, -(-w // 4) * 4
    if (H, W) != (h, w):
        img = np.pad(img, ((0, H - h), (0, W - w), (0, 0)), mode="edge")
    return img.reshape(H // 4, 4, W // 4, 4, c).transpose(0, 2, 1, 3, 4).reshape(H // 4, W // 4, 16, c)


def from_blocks(blk, w, h):
    """(blocks_y, blocks_x, 16, c) -> (h, w, c)."""
    by, bx, _, c = blk.shape
    return blk.reshape(by, bx, 4, 4, c).transpose(0, 2, 1, 3, 4).reshape(by * 4, bx * 4, c)[:h, :w]


# --- BC4 / BC5 ---------------------------------------------------------------------------

def bc4_decode_blocks(b):
    """(n, 8) uint8 -> (n, 16) uint8."""
    b = b.astype(np.int32)
    r0, r1 = b[:, 0], b[:, 1]
    bits = np.zeros(len(b), dtype=np.uint64)
    for k in range(6):
        bits |= b[:, 2 + k].astype(np.uint64) << np.uint64(8 * k)
    idx = np.stack([(bits >> np.uint64(3 * i)) & np.uint64(7) for i in range(16)], 1).astype(np.int32)
    p = np.zeros((len(b), 8), dtype=np.int32)
    big = r0 > r1
    p[:, 0], p[:, 1] = r0, r1
    for k in range(1, 7):
        p[big, k + 1] = ((7 - k) * r0[big] + k * r1[big] + 3) // 7
    for k in range(1, 5):
        p[~big, k + 1] = ((5 - k) * r0[~big] + k * r1[~big] + 2) // 5
    p[~big, 6], p[~big, 7] = 0, 255
    return np.take_along_axis(p, idx, 1).astype(np.uint8)


def bc4_encode_blocks(v):
    """(n, 16) uint8 -> (n, 8) uint8."""
    blk = v.astype(np.int32)
    mx, mn = blk.max(1), blk.min(1)
    span = np.maximum(mx - mn, 1)
    t = np.rint((mx[:, None] - blk) * 7 / span[:, None]).astype(np.int64)
    idx = np.where(t == 0, 0, np.where(t == 7, 1, t + 1))
    idx[mx == mn] = 0
    bits = np.zeros(len(blk), dtype=np.uint64)
    for i in range(16):
        bits |= idx[:, i].astype(np.uint64) << np.uint64(3 * i)
    out = np.zeros((len(blk), 8), dtype=np.uint8)
    out[:, 0], out[:, 1] = mx, mn
    for k in range(6):
        out[:, 2 + k] = ((bits >> np.uint64(8 * k)) & np.uint64(0xFF)).astype(np.uint8)
    return out


def _chunked(fn, a, width, step=1 << 17):
    """fn over the rows of a in pieces (the block codecs take many times their input in memory)."""
    out = np.empty((len(a), width), dtype=np.uint8)
    for s in range(0, len(a), step):
        out[s:s + step] = fn(a[s:s + step])
    return out


def bc4_decode(data, w, h):
    by, bx = -(-h // 4), -(-w // 4)
    v = _chunked(bc4_decode_blocks, np.frombuffer(data, dtype=np.uint8).reshape(-1, 8), 16)
    return from_blocks(v.reshape(by, bx, 16, 1), w, h)


def bc4_encode(img):
    b = to_blocks(img)
    return _chunked(bc4_encode_blocks, b.reshape(-1, 16), 8).tobytes()


def bc5_decode(data, w, h):
    by, bx = -(-h // 4), -(-w // 4)
    d = np.frombuffer(data, dtype=np.uint8).reshape(-1, 16)
    v = np.stack([_chunked(bc4_decode_blocks, d[:, :8], 16), _chunked(bc4_decode_blocks, d[:, 8:], 16)], 2)
    return from_blocks(v.reshape(by, bx, 16, 2), w, h)


def bc5_encode(img):
    b = to_blocks(img).reshape(-1, 16, 2)
    return np.concatenate([_chunked(bc4_encode_blocks, b[:, :, 0], 8),
                           _chunked(bc4_encode_blocks, b[:, :, 1], 8)], 1).tobytes()


# --- one-subset line fit -------------------------------------------------------------------

def _axis(x):
    """x (n, 16, c) float -> mean (n, c), unit principal axis (n, c)."""
    mean = x.mean(1)
    d = x - mean[:, None, :]
    cov = np.einsum("npi,npj->nij", d, d)
    v = x.max(1) - x.min(1) + 1e-3
    for _ in range(8):
        v = np.einsum("nij,nj->ni", cov, v)
        n = np.linalg.norm(v, axis=1, keepdims=True)
        v = v / np.maximum(n, 1e-20)
    flat = np.linalg.norm(v, axis=1) < 0.5
    if flat.any():
        v[flat] = 1.0 / np.sqrt(x.shape[2])
    return mean, d, v


def _indices(x, e0, e1):
    """Nearest of the 16 line positions for each pixel: x (n, 16, c), e0/e1 (n, c) -> (n, 16)."""
    dv = (e1 - e0).astype(np.float64)
    den = (dv * dv).sum(1)
    t = np.einsum("npc,nc->np", x - e0[:, None, :], dv) / np.maximum(den, 1e-9)[:, None]
    t = np.clip(t, 0, 1) * 64
    mid = (W4[1:] + W4[:-1]) / 2.0
    return np.searchsorted(mid, t.reshape(-1)).reshape(t.shape).astype(np.int64)


def _pack_idx(hi, idx):
    """Index bits of a one-subset 4-bit block into the high word: bit 1 on (3 bits, then 4 each)."""
    hi |= idx[:, 0].astype(np.uint64) << np.uint64(1)
    for i in range(1, 16):
        hi |= idx[:, i].astype(np.uint64) << np.uint64(4 * i)
    return hi


# --- BC7 mode 6 ----------------------------------------------------------------------------

def bc7_encode(img, chunk=1 << 16):
    """(h, w, 4) uint8 -> BC7 blocks (mode 6)."""
    b = to_blocks(img).reshape(-1, 16, 4)
    out = np.empty((len(b), 2), dtype="<u8")
    for s in range(0, len(b), chunk):
        x = b[s:s + chunk].astype(np.float64)
        mean, d, ax = _axis(x)
        t = np.einsum("npc,nc->np", d, ax)
        e = np.stack([mean + t.min(1)[:, None] * ax, mean + t.max(1)[:, None] * ax], 1)   # (n, 2, 4)
        e = np.clip(e, 0, 255)
        best = None
        for p in (0, 1):
            q = np.clip(np.rint((e - p) / 2), 0, 127)
            err = ((q * 2 + p - e) ** 2).sum(2)
            if best is None:
                best, bq, bp = err, q, np.zeros(err.shape, dtype=np.int64)
            else:
                take = err < best
                bq = np.where(take[:, :, None], q, bq)
                bp = np.where(take, p, bp)
        q = bq.astype(np.int64)
        val = q * 2 + bp[:, :, None]
        idx = _indices(x, val[:, 0].astype(np.float64), val[:, 1].astype(np.float64))
        sw = idx[:, 0] >= 8
        idx[sw] = 15 - idx[sw]
        q[sw] = q[sw][:, ::-1]
        bp[sw] = bp[sw][:, ::-1]
        lo = np.full(len(x), 0x40, dtype=np.uint64)
        sh = 7
        for c in range(4):
            for k in range(2):
                lo |= q[:, k, c].astype(np.uint64) << np.uint64(sh)
                sh += 7
        lo |= bp[:, 0].astype(np.uint64) << np.uint64(63)
        hi = bp[:, 1].astype(np.uint64)
        out[s:s + chunk, 0] = lo
        out[s:s + chunk, 1] = _pack_idx(hi, idx)
    return out.tobytes()


# --- BC6H unsigned, mode 11 ----------------------------------------------------------------

def bc6h_encode(img, chunk=1 << 16):
    """(h, w, 3) float32 (>= 0) -> BC6H unsigned blocks (mode 11)."""
    f = np.nan_to_num(img.astype(np.float32), nan=0.0, posinf=65504.0, neginf=0.0)
    f = np.clip(f, 0, 65504.0)
    hb = f.astype(np.float16).view(np.uint16).astype(np.float64)       # half bits, monotonic for >= 0
    b = to_blocks(hb * (64.0 / 31.0)).reshape(-1, 16, 3)               # the decoder's 16-bit scale
    out = np.empty((len(b), 2), dtype="<u8")
    for s in range(0, len(b), chunk):
        x = b[s:s + chunk]
        mean, d, ax = _axis(x)
        t = np.einsum("npc,nc->np", d, ax)
        e = np.stack([mean + t.min(1)[:, None] * ax, mean + t.max(1)[:, None] * ax], 1)   # (n, 2, 3)
        q = np.clip(np.rint((e - 32) / 64), 0, 1023).astype(np.int64)
        val = np.where(q == 0, 0, np.where(q == 1023, 65535, q * 64 + 32)).astype(np.float64)
        idx = _indices(x, val[:, 0], val[:, 1])
        sw = idx[:, 0] >= 8
        idx[sw] = 15 - idx[sw]
        q[sw] = q[sw][:, ::-1]
        lo = np.full(len(x), 0x03, dtype=np.uint64)
        sh = 5
        for k in range(2):
            for c in range(3):
                if sh + 10 <= 64:
                    lo |= q[:, k, c].astype(np.uint64) << np.uint64(sh)
                else:
                    lo |= (q[:, k, c].astype(np.uint64) & np.uint64(0x1FF)) << np.uint64(sh)
                sh += 10
        hi = (q[:, 1, 2].astype(np.uint64) >> np.uint64(9))
        out[s:s + chunk, 0] = lo
        out[s:s + chunk, 1] = _pack_idx(hi, idx)
    return out.tobytes()


# --- ASTC through astcenc ------------------------------------------------------------------

def _ktx_write(path, rgba, srgb):
    h, w, _ = rgba.shape
    head = b"\xabKTX 11\xbb\r\n\x1a\n" + struct.pack(
        "<13I", 0x04030201, 0x1401, 1, 0x1908, 0x8C43 if srgb else 0x8058, 0x1908, w, h, 0, 0, 1, 1, 0)
    with open(path, "wb") as f:
        f.write(head + struct.pack("<I", w * h * 4) + rgba.astype(np.uint8).tobytes())


def _ktx_read(path):
    d = open(path, "rb").read()
    v = struct.unpack_from("<13I", d, 12)
    gtype, fmt, w, h, kv = v[1], v[3], v[6], v[7], v[12]
    assert gtype == 0x1401, hex(gtype)
    comp = {0x1908: 4, 0x1907: 3, 0x8227: 2, 0x1903: 1}[fmt]
    o = 64 + kv
    n = struct.unpack_from("<I", d, o)[0]
    a = np.frombuffer(d, dtype=np.uint8, count=n, offset=o + 4).reshape(h, w, comp)
    if comp < 4:
        full = np.full((h, w, 4), 255, dtype=np.uint8)
        full[:, :, :comp] = a
        a = full
    return a


def astc_decode(data, w, h, bw, bh, srgb, tmp):
    src, dst = os.path.join(tmp, "in.astc"), os.path.join(tmp, "out.ktx")
    with open(src, "wb") as f:
        f.write(b"\x13\xab\xa1\x5c" + bytes([bw, bh, 1]) + w.to_bytes(3, "little") + h.to_bytes(3, "little")
                + (1).to_bytes(3, "little") + bytes(data))
    subprocess.run(["astcenc", "-ds" if srgb else "-dl", src, dst, "-silent", "-j", "1"], check=True)
    return _ktx_read(dst)


def astc_encode(rgba, bw, bh, srgb, tmp, quality="-medium"):
    src, dst = os.path.join(tmp, "in.ktx"), os.path.join(tmp, "out.astc")
    _ktx_write(src, rgba, srgb)
    subprocess.run(["astcenc", "-cs" if srgb else "-cl", src, dst, "%dx%d" % (bw, bh), quality, "-silent",
                    "-j", "1"], check=True)
    d = open(dst, "rb").read()
    w, h = int.from_bytes(d[7:10], "little"), int.from_bytes(d[10:13], "little")
    assert (w, h) == (rgba.shape[1], rgba.shape[0]), ((w, h), rgba.shape)
    return d[16:]


# --- halving -------------------------------------------------------------------------------

_S2L = np.where(np.arange(256) / 255.0 <= 0.04045, np.arange(256) / 255.0 / 12.92,
                ((np.arange(256) / 255.0 + 0.055) / 1.055) ** 2.4)


def _l2s(x):
    x = np.clip(x, 0, 1)
    return np.where(x <= 0.0031308, x * 12.92, 1.055 * np.power(x, 1 / 2.4) - 0.055)


def _q(x):
    h, w = x.shape[:2]
    H, W = h + (h & 1), w + (w & 1)
    if (H, W) != (h, w):
        x = np.pad(x, ((0, H - h), (0, W - w)) + ((0, 0),) * (x.ndim - 2), mode="edge")
    return x.reshape(H // 2, 2, W // 2, 2, *x.shape[2:]).mean((1, 3))


def half(img):
    """(h, w, c) float -> (ceil(h/2), ceil(w/2), c): mean of each 2x2."""
    return _q(img)


def half_u8(img):
    h, w = img.shape[:2]
    H, W = h + (h & 1), w + (w & 1)
    if (H, W) != (h, w):
        img = np.pad(img, ((0, H - h), (0, W - w)) + ((0, 0),) * (img.ndim - 2), mode="edge")
    x = img.astype(np.uint16)
    s = x[0::2, 0::2] + x[0::2, 1::2] + x[1::2, 0::2] + x[1::2, 1::2]
    return ((s + 2) >> 2).astype(np.uint8)


def half_srgb_rgba(img):
    """(h, w, 4) uint8 sRGB with alpha: mean in linear light, colour weighted by alpha."""
    a = img[:, :, 3].astype(np.float64) / 255.0
    c = _S2L[img[:, :, :3]]
    sa = _q(a)
    sca = _q(c * a[:, :, None])
    sc = _q(c)
    col = np.where(sa[:, :, None] > 1e-6, sca / np.maximum(sa, 1e-6)[:, :, None], sc)
    out = np.empty(sa.shape + (4,), dtype=np.uint8)
    out[:, :, :3] = np.rint(_l2s(col) * 255)
    out[:, :, 3] = np.rint(sa * 255)
    return out
