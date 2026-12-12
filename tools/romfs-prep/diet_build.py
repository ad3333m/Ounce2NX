#!/usr/bin/env python3
"""diet_build.py <src dir> <out dir> [-j N] [--only REGEX] [--plain] [--zsdic FILE]: the texture
diet. <src> is a dump's romfs folder; the zstd dictionaries come from its Pack/ZsDic.pack.zs
unless --zsdic names another file. o2n_romfs_prep.py runs this as its 'textures' step.

Every BNTX under <src> whose textures are larger than a Switch 1 title at 720p needs gets a
smaller copy under <out> (same relative path, compressed as the original). Files the rules leave
alone are not written. <out>/manifest.tsv lists every texture and what was done.

Rules (decide()):
  - a texture with mip levels loses its largest levels: one when its longer side is 512 or more,
    and more until the side is at most 1024. Its other levels are the game's own bytes, untouched.
  - a texture without mip levels (baked light, scene maps, UI) is decoded, averaged 2x2 and
    encoded again: once when its longer side is 512 or more (UI: 256), and more until the side is
    at most 2048.
  - data textures are left alone: vertex animation (names ending _V??), float and integer
    formats, cube maps, and formats this tool cannot encode.
"""
import collections
import ctypes
import multiprocessing
import os
import re
import struct
import sys
import tempfile
import traceback

os.environ.setdefault("LP_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import numpy as np  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bntx_list as bl  # noqa: E402
import diet_codec as dc  # noqa: E402
import diet_lib as dl  # noqa: E402

zr = bl.zr
Z = zr.Z
MIP_CAP, FLAT_CAP, UI_CAP = 1024, 2048, 2048
# UI textures with mip levels have their own cap, so a smaller mip_cap leaves the menus sharp.
UI_MIP_CAP = 1024
VAT = re.compile(r"_V[a-z]{2}$")
RESAMPLE = {"BC4", "BC5", "BC6H", "BC7", "R8", "RG8", "R16", "RGBA8", "BGRA8"}
_dec = None


def decoder():
    global _dec
    if _dec is None:
        import gldec
        _dec = gldec.Decoder()
    return _dec


def decide(t, top):
    """(halvings, method, why) for one texture."""
    f, typ = t["fmt"] >> 8, t["fmt"] & 0xFF
    if f not in dl.FORMATS:
        return 0, "keep", "format"
    name = dl.FORMATS[f][0]
    side = max(t["w"], t["h"])
    if VAT.search(t["name"]):
        return 0, "keep", "vertex animation data"
    if typ in (3, 4, 5) or t["depth"] > 1 or t["tdim"] not in (1, 5):
        return 0, "keep", "data format or shape"
    if t["mips"] > 1:
        cap = UI_MIP_CAP if top == "UI" else MIP_CAP
        k = 0
        while (side >> k) > cap and k < t["mips"] - 1:
            k += 1
        if k == 0 and side >= 512:
            k = 1
        return (k, "mip", "") if k else (0, "keep", "small")
    ui = top == "UI"
    k = 0
    while -(-side // (1 << k)) > (UI_CAP if ui else FLAT_CAP):
        k += 1
    if k == 0 and side >= (256 if ui else 512):
        k = 1
    if not k:
        return 0, "keep", "small"
    if name not in RESAMPLE and not name.startswith("ASTC"):
        return 0, "keep", "no encoder for " + name
    if name in ("BC6H",) and typ != 0xA:
        return 0, "keep", "signed BC6H"
    if typ == 2:
        return 0, "keep", "snorm"
    return k, "resample", ""


def resample_layer(lin, t, k, tmp):
    """One layer's level 0 (linear block rows) -> (new block rows as (rows, row_bytes) uint8, w, h)."""
    f, typ = t["fmt"] >> 8, t["fmt"] & 0xFF
    name, bw, bh, bpb = dl.FORMATS[f]
    w, h = t["w"], t["h"]
    srgb = typ == 6
    raw = lin.tobytes()
    if name == "BC4":
        img = dc.bc4_decode(raw, w, h)
    elif name == "BC5":
        img = dc.bc5_decode(raw, w, h)
    elif name == "BC7":
        img = decoder().decode(raw, w, h, "bc7")
    elif name == "BC6H":
        img = decoder().decode(raw, w, h, "bc6h").astype(np.float64)
    elif name.startswith("ASTC"):
        img = dc.astc_decode(raw, w, h, bw, bh, srgb, tmp)
    elif name == "R16":
        img = lin.view("<u2").reshape(h, w, 1)
    else:  # R8, RG8, RGBA8, BGRA8
        img = lin.reshape(h, w, bpb)
    for _ in range(k):
        if name == "BC6H":
            img = dc.half(img)
        elif name == "R16":
            img = np.rint(dc.half(img.astype(np.float64))).astype("<u2")
        elif srgb and img.shape[2] == 4:
            img = dc.half_srgb_rgba(img)
        else:
            img = dc.half_u8(img)
    nh, nw = img.shape[:2]
    if name == "BC4":
        out = dc.bc4_encode(img)
    elif name == "BC5":
        out = dc.bc5_encode(img)
    elif name == "BC7":
        out = dc.bc7_encode(img)
    elif name == "BC6H":
        out = dc.bc6h_encode(img.astype(np.float32))
    elif name.startswith("ASTC"):
        out = dc.astc_encode(img, bw, bh, srgb, tmp)
    else:
        out = np.ascontiguousarray(img).tobytes()
    rows = -(-nh // bh)
    return np.frombuffer(out, dtype=np.uint8).reshape(rows, -1), nw, nh


def shrink(src, t, k, method, tmp):
    """New data and fields of one texture: (bytes, w, h, mips, blk, level offsets of a layer)."""
    blk = t["blk"] & 15
    lv, total = dl.chain(t["fmt"], t["w"], t["h"], t["mips"], blk)
    base = t["mipoffs"][0]
    assert total * t["layers"] == t["size"], "layout"
    if method == "mip":
        keep = lv[k:]
        first = keep[0]["off"]
        out = bytearray()
        for layer in range(t["layers"]):
            a = base + layer * total + first
            out += src[a:a + total - first]
        nw, nh = dl.level_dim(t["w"], k), dl.level_dim(t["h"], k)
        nblk = keep[0]["blk"]
        nl, ntotal = dl.chain(t["fmt"], nw, nh, t["mips"] - k, nblk)
        assert ntotal == total - first, "the levels left are not a chain of their own"
        assert [x["size"] for x in nl] == [x["size"] for x in keep] and [x["blk"] for x in nl] == [x["blk"] for x in keep]
        return bytes(out), nw, nh, t["mips"] - k, nblk, [x["off"] for x in nl]
    L = lv[0]
    out = bytearray()
    nw = nh = nblk = None
    for layer in range(t["layers"]):
        a = base + layer * total
        lin = dl.untile(src[a:a + L["size"]], L["row_bytes"], L["rows"], L["blk"])
        new, nw, nh = resample_layer(lin, t, k, tmp)
        # one GOB stays one GOB; else the height the game's files give a first level of this size
        nblk = dl.first_blk(new.shape[0]) if blk else 0
        out += dl.tile(np.ascontiguousarray(new), nblk)
    nl, ntotal = dl.chain(t["fmt"], nw, nh, 1, nblk)
    assert ntotal * t["layers"] == len(out), (ntotal, t["layers"], len(out))
    return bytes(out), nw, nh, 1, nblk, [0]


def rebuild(src, ts, new):
    """The file with each texture's new data (new[i] or None to keep it)."""
    d = bytearray(src)
    data_off = struct.unpack_from("<Q", d, 0x30)[0]
    start = data_off + 0x10
    order = sorted(range(len(ts)), key=lambda i: ts[i]["mipoffs"][0])
    assert ts[order[0]]["mipoffs"][0] == start, "the first texture is not at the data block's start"
    old_rlt = struct.unpack_from("<I", d, 0x18)[0]
    at = start
    blob = bytearray()
    for i in order:
        t = ts[i]
        if new[i] is None:
            data, w, h, mips, blk = src[t["mipoffs"][0]:t["mipoffs"][0] + t["size"]], t["w"], t["h"], t["mips"], t["blk"]
            offs = [o - t["mipoffs"][0] for o in t["mipoffs"]]
        else:
            data, w, h, mips, blk, offs = new[i]
        a = -(-at // t["align"]) * t["align"]
        blob += bytes(a - at)
        at = a
        o = t["at"]
        struct.pack_into("<H", d, o + 0x16, mips)
        struct.pack_into("<ii", d, o + 0x24, w, h)
        struct.pack_into("<i", d, o + 0x34, blk)
        struct.pack_into("<I", d, o + 0x50, len(data))
        for n in range(t["mips"]):
            struct.pack_into("<Q", d, t["mipoff_p"] + 8 * n, at + offs[min(n, len(offs) - 1)])
        blob += data
        at += len(data)
    end = -(-at // 0x1000) * 0x1000
    blob += bytes(end - at)
    rlt = bytearray(d[old_rlt:])
    head = d[:start]
    struct.pack_into("<I", head, data_off + 8, end - data_off)       # BRTD block size
    struct.pack_into("<I", head, 0x18, end)                            # relocation table
    struct.pack_into("<I", head, 0x1C, end + len(rlt))                 # file size
    assert rlt[:4] == b"_RLT" and struct.unpack_from("<I", rlt, 4)[0] == old_rlt
    nsec = struct.unpack_from("<I", rlt, 8)[0]
    hit = 0
    for i in range(nsec):
        _base, pos, _size = struct.unpack_from("<QII", rlt, 0x10 + 0x18 * i)
        if pos == data_off:
            struct.pack_into("<I", rlt, 0x10 + 0x18 * i + 0xC, end - data_off)
            hit += 1
    assert hit == 1, "relocation table: %d sections over the texture data" % hit
    struct.pack_into("<I", rlt, 4, end)
    return bytes(head) + bytes(blob) + bytes(rlt)


def verify(out, ts, new):
    """The rebuilt file read again: fields, layout and (for kept and mip-cut textures) bytes."""
    ts2 = bl.textures(out)
    assert len(ts2) == len(ts)
    assert struct.unpack_from("<I", out, 0x1C)[0] == len(out)
    rlt = struct.unpack_from("<I", out, 0x18)[0]
    assert out[rlt:rlt + 4] == b"_RLT"
    for t, t2, n in zip(ts, ts2, new):
        lv, total = dl.chain(t2["fmt"], t2["w"], t2["h"], t2["mips"], t2["blk"] & 15)
        assert total * t2["layers"] == t2["size"], "new layout"
        assert [o - t2["mipoffs"][0] for o in t2["mipoffs"]] == [x["off"] for x in lv], "new level offsets"
        assert t2["mipoffs"][0] % t2["align"] == 0 and t2["mipoffs"][0] + t2["size"] <= rlt
        assert (t2["name"], t2["fmt"], t2["layers"], t2["align"]) == (t["name"], t["fmt"], t["layers"], t["align"])


# --- zstd as the old file -------------------------------------------------------------------

Z.ZSTD_createCCtx.restype = ctypes.c_void_p
Z.ZSTD_CCtx_reset.argtypes = [ctypes.c_void_p, ctypes.c_int]
Z.ZSTD_CCtx_setParameter.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
Z.ZSTD_CCtx_setParameter.restype = ctypes.c_size_t
Z.ZSTD_CCtx_loadDictionary.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t]
Z.ZSTD_CCtx_loadDictionary.restype = ctypes.c_size_t
Z.ZSTD_compress2.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t]
Z.ZSTD_compress2.restype = ctypes.c_size_t
Z.ZSTD_compressBound.restype = ctypes.c_size_t
Z.ZSTD_compressBound.argtypes = [ctypes.c_size_t]
_cctx = None


def zs_header(d):
    assert struct.unpack_from("<I", d, 0)[0] == 0xFD2FB528, d[:4].hex()
    fhd = d[4]
    single, chk, did_flag = (fhd >> 5) & 1, (fhd >> 2) & 1, fhd & 3
    p = 5
    win = None
    if not single:
        win = d[p]
        p += 1
    dsz = [0, 1, 2, 4][did_flag]
    did = int.from_bytes(d[p:p + dsz], "little")
    fcs = [1 if single else 0, 2, 4, 8][fhd >> 6]
    return dict(single=single, chk=chk, win=win, did=did, fcs=fcs)


def zs_like(old, plain, level):
    """plain compressed in the old file's style: its dictionary, its window at most, a content size,
    no checksum."""
    global _cctx
    f = zs_header(old)
    if _cctx is None:
        _cctx = Z.ZSTD_createCCtx()
    c = _cctx

    def ok(r):
        if Z.ZSTD_isError(r):
            raise ValueError(Z.ZSTD_getErrorName(r).decode())
        return r

    ok(Z.ZSTD_CCtx_reset(c, 3))
    ok(Z.ZSTD_CCtx_setParameter(c, 100, level))
    if f["win"] is not None:
        wlog = 10 + (f["win"] >> 3)
        ok(Z.ZSTD_CCtx_setParameter(c, 101, min(wlog, 27)))
    ok(Z.ZSTD_CCtx_setParameter(c, 201, 0))
    ok(Z.ZSTD_CCtx_setParameter(c, 200, 1))
    ok(Z.ZSTD_CCtx_setParameter(c, 202, 1))
    if f["did"]:
        dic = zr.DICTS[f["did"]]
        ok(Z.ZSTD_CCtx_loadDictionary(c, dic, len(dic)))
    cap = Z.ZSTD_compressBound(len(plain))
    buf = ctypes.create_string_buffer(cap)
    r = ok(Z.ZSTD_compress2(c, buf, cap, plain, len(plain)))
    out = buf.raw[:r]
    g = zs_header(out)
    assert g["did"] == f["did"] and not g["chk"] and g["fcs"], (f, g)
    assert zr.unzs(out) == plain, "the compressed file does not read back"
    return out, f, g


# --- driver ---------------------------------------------------------------------------------

SRC = OUT = None
PLAIN = False
LEVEL = 15


def zsdic_of(src):
    """The zstd dictionaries of a dump's romfs folder."""
    return os.path.join(src, "Pack", "ZsDic.pack.zs")


def init(src, out, plain, level, zsdic=None, caps=None):
    global SRC, OUT, PLAIN, LEVEL, MIP_CAP, FLAT_CAP, UI_CAP, UI_MIP_CAP
    SRC, OUT, PLAIN, LEVEL = src, out, plain, level
    if caps:
        # the parent's caps: a forkserver or spawned worker imported this module afresh
        MIP_CAP, FLAT_CAP, UI_CAP, UI_MIP_CAP = caps
    if not zr.DICTS:
        zr.load_dicts(zsdic or zsdic_of(src))


def one(rel):
    try:
        raw = open(os.path.join(SRC, rel), "rb").read()
        zs = rel.endswith(".zs")
        src = zr.unzs(raw) if zs else raw
        ts = bl.textures(src)
        top = rel.split("/")[0]
        new, rows = [], []
        with tempfile.TemporaryDirectory() as tmp:
            for t in ts:
                k, method, why = decide(t, top)
                n = shrink(src, t, k, method, tmp) if k else None
                new.append(n)
                rows.append((t["name"], dl.fmt_name(t["fmt"]), t["w"], t["h"], t["layers"], t["mips"], t["size"],
                             method, k, why, n[1] if n else t["w"], n[2] if n else t["h"], n[3] if n else t["mips"],
                             len(n[0]) if n else t["size"]))
        if all(n is None for n in new):
            return rel, len(raw), len(raw), len(src), len(src), rows, None
        out = rebuild(src, ts, new)
        verify(out, ts, new)
        dst = os.path.join(OUT, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if zs:
            comp, _f, _g = zs_like(raw, out, LEVEL)
        else:
            comp = out
        with open(dst + ".part", "wb") as f:
            f.write(comp)
        os.replace(dst + ".part", dst)
        if PLAIN:
            with open(dst + ".plain", "wb") as f:
                f.write(out)
        return rel, len(raw), len(comp), len(src), len(out), rows, None
    except Exception:  # noqa: BLE001
        return rel, 0, 0, 0, 0, [], traceback.format_exc()


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)

    def opt(name, default=None):
        if name in args:
            i = args.index(name)
            v = args[i + 1]
            del args[i:i + 2]
            return v
        return default

    j = int(opt("-j", "18"))
    only = opt("--only")
    level = int(opt("--level", "15"))
    zsdic = opt("--zsdic")
    plain = "--plain" in args
    if plain:
        args.remove("--plain")
    src, out = args
    files = []
    for dp, _, fs in os.walk(src):
        for f in fs:
            if f.endswith(".bntx.zs") or f.endswith(".bntx"):
                rel = os.path.relpath(os.path.join(dp, f), src)
                if not only or re.search(only, rel):
                    files.append(rel)
    # a fixed mixed order: the large files spread over the run instead of meeting in memory
    import hashlib
    files.sort(key=lambda r: hashlib.md5(r.encode()).digest())
    os.makedirs(out, exist_ok=True)
    man = open(os.path.join(out, "manifest.tsv"), "a" if only else "w")
    tot = collections.Counter()
    errs = []
    M = 1048576
    caps = (MIP_CAP, FLAT_CAP, UI_CAP, UI_MIP_CAP)
    with multiprocessing.Pool(j, init, (src, out, plain, level, zsdic, caps)) as pool:
        for n, (rel, st0, st1, p0, p1, rows, err) in enumerate(pool.imap_unordered(one, files, chunksize=4), 1):
            if err:
                errs.append((rel, err))
                print("ERROR %s\n%s" % (rel, err), flush=True)
                continue
            tot["stored0"] += st0; tot["stored1"] += st1; tot["plain0"] += p0; tot["plain1"] += p1
            tot["files"] += 1
            tot["changed"] += st0 != st1 or p0 != p1
            for r in rows:
                man.write("\t".join(str(x) for x in (rel, st0, st1, p0, p1) + r) + "\n")
                tot[r[7]] += 1
            if n % 500 == 0 or n == len(files):
                print("%6d/%d files; plain %.0f -> %.0f MiB, stored %.0f -> %.0f MiB; %d errors" % (
                    n, len(files), tot["plain0"] / M, tot["plain1"] / M, tot["stored0"] / M, tot["stored1"] / M,
                    len(errs)), flush=True)
    man.close()
    print("done: %d files (%d changed), textures: %d mip cut, %d resampled, %d kept; %d errors" % (
        tot["files"], tot["changed"], tot["mip"], tot["resample"], tot["keep"], len(errs)))
    for rel, err in errs[:10]:
        print(rel, err.strip().splitlines()[-1])
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
