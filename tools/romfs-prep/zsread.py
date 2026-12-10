#!/usr/bin/env python3
"""Read the game's data files: .zs (zstd, with the game's ZsDic dictionaries),
SARC (.pack, .sarc) and BYML (.byml, .bgyml). Uses the system libzstd.

usage: zsread.py <zsdic.pack.zs> <file> [--raw out]   prints BYML as JSON, SARC as a listing
"""
import ctypes, json, os, struct, sys

Z = ctypes.CDLL("libzstd.so.1")
Z.ZSTD_getFrameContentSize.restype = ctypes.c_ulonglong
Z.ZSTD_getFrameContentSize.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
Z.ZSTD_getDictID_fromFrame.restype = ctypes.c_uint
Z.ZSTD_getDictID_fromFrame.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
Z.ZSTD_getDictID_fromDict.restype = ctypes.c_uint
Z.ZSTD_getDictID_fromDict.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
Z.ZSTD_createDCtx.restype = ctypes.c_void_p
Z.ZSTD_decompress_usingDict.restype = ctypes.c_size_t
Z.ZSTD_decompress_usingDict.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t,
                                        ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t]
Z.ZSTD_isError.argtypes = [ctypes.c_size_t]
Z.ZSTD_getErrorName.restype = ctypes.c_char_p
Z.ZSTD_getErrorName.argtypes = [ctypes.c_size_t]
_dctx = Z.ZSTD_createDCtx()
DICTS = {}


def unzs(data, cap=None):
    n = Z.ZSTD_getFrameContentSize(data, len(data))
    if n >= 2**63:
        n = cap or len(data) * 32
    did = Z.ZSTD_getDictID_fromFrame(data, len(data))
    d = DICTS.get(did, b"") if did else b""
    if did and not d:
        raise ValueError(f"dictionary {did} missing")
    out = ctypes.create_string_buffer(n)
    r = Z.ZSTD_decompress_usingDict(_dctx, out, n, data, len(data), d, len(d))
    if Z.ZSTD_isError(r):
        raise ValueError(Z.ZSTD_getErrorName(r).decode())
    return out.raw[:r]


def sarc(b):
    assert b[:4] == b"SARC", b[:4]
    data_off = struct.unpack_from("<I", b, 0x0C)[0]
    assert b[0x14:0x18] == b"SFAT"
    n = struct.unpack_from("<H", b, 0x1A)[0]
    sfnt = 0x20 + n * 16
    names = sfnt + 8
    out = []
    for i in range(n):
        _h, attr, s, e = struct.unpack_from("<IIII", b, 0x20 + i * 16)
        no = names + (attr & 0xFFFF) * 4
        name = b[no:b.index(b"\0", no)].decode()
        out.append((name, b[data_off + s:data_off + e]))
    return out


def load_dicts(path):
    # A game without Pack/ZsDic.pack.zs (Donkey Kong Bananza) compresses without
    # dictionaries: its frames name none, and unzs needs none.
    if not os.path.isfile(path):
        return
    for name, d in sarc(unzs(open(path, "rb").read())):
        DICTS[Z.ZSTD_getDictID_fromDict(d, len(d))] = d


def byml(b):
    assert b[:2] == b"YB", b[:2]
    ver, kt, st, root = struct.unpack_from("<HIII", b, 2)

    def strtab(off):
        if not off:
            return []
        n = struct.unpack_from("<I", b, off)[0] >> 8
        offs = struct.unpack_from(f"<{n + 1}I", b, off + 4)
        return [b[off + offs[i]:b.index(b"\0", off + offs[i])].decode("utf-8", "replace") for i in range(n)]

    keys, strs = strtab(kt), strtab(st)

    def val(t, v):
        if t == 0xA0:
            return strs[v]
        if t == 0xD0:
            return bool(v)
        if t == 0xD1:
            return struct.unpack("<i", struct.pack("<I", v))[0]
        if t == 0xD2:
            return round(struct.unpack("<f", struct.pack("<I", v))[0], 6)
        if t == 0xD3:
            return v
        if t == 0xD4:
            return struct.unpack_from("<q", b, v)[0]
        if t == 0xD5:
            return struct.unpack_from("<Q", b, v)[0]
        if t == 0xD6:
            return struct.unpack_from("<d", b, v)[0]
        if t == 0xFF:
            return None
        if t == 0xA1:
            n = struct.unpack_from("<I", b, v)[0]
            return {"_bin": b[v + 4:v + 4 + n].hex()}
        if t in (0xC0, 0xC1, 0x20, 0x21):
            return node(v)
        return {"_type": hex(t), "_val": v}

    def node(off):
        t = b[off]
        n = struct.unpack_from("<I", b, off)[0] >> 8
        if t == 0xC0:
            types = b[off + 4:off + 4 + n]
            vo = off + 4 + ((n + 3) & ~3)
            return [val(types[i], struct.unpack_from("<I", b, vo + 4 * i)[0]) for i in range(n)]
        if t in (0x20, 0x21) and n:
            # v7 hash map: n entries (u32 key hash, u32 value) [+ u32 remap for 0x21], then n types
            es = 8 if t == 0x20 else 12
            types = b[off + 4 + es * n:off + 4 + es * n + n]
            return {f"#{struct.unpack_from('<I', b, off + 4 + es * i)[0]:08x}":
                    val(types[i], struct.unpack_from("<I", b, off + 8 + es * i)[0]) for i in range(n)}
        if t == 0xC1:
            r = {}
            for i in range(n):
                e = off + 4 + 8 * i
                k = struct.unpack_from("<I", b, e)[0] & 0xFFFFFF
                et = b[e + 3]
                r[keys[k]] = val(et, struct.unpack_from("<I", b, e + 4)[0])
            return r
        return {"_node": hex(t), "_count": n}

    return node(root) if root else None


def main():
    load_dicts(sys.argv[1])
    raw = open(sys.argv[2], "rb").read()
    if sys.argv[2].endswith(".zs"):
        raw = unzs(raw)
    if "--raw" in sys.argv:
        open(sys.argv[sys.argv.index("--raw") + 1], "wb").write(raw)
    if raw[:4] == b"SARC":
        for name, d in sarc(raw):
            print(f"{len(d):10d}  {name}  {d[:4]!r}")
    elif raw[:2] == b"YB":
        print(json.dumps(byml(raw), indent=1, ensure_ascii=False))
    else:
        print(f"{len(raw)} bytes, magic {raw[:8]!r}")


if __name__ == "__main__":
    main()
