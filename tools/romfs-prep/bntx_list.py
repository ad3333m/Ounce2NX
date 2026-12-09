#!/usr/bin/env python3
"""List the textures of a BNTX (NVN2 "Ounc" platform): one line each, then totals.
usage: bntx_list.py <zsdic> <file.bntx[.zs]> [--raw out.bntx]"""
import collections, importlib.util, os, struct, sys

spec = importlib.util.spec_from_file_location("zsread", os.path.join(os.path.dirname(os.path.abspath(__file__)), "zsread.py"))
zr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(zr)

FMT = {0x0b: "RGBA8", 0x0c: "BGRA8", 0x02: "R8", 0x09: "RG8", 0x07: "RGB565", 0x1a: "BC1", 0x1b: "BC2",
       0x1c: "BC3", 0x1d: "BC4", 0x1e: "BC5", 0x1f: "BC6H", 0x20: "BC7", 0x2d: "ASTC4x4"}
TYPE = {1: "unorm", 2: "snorm", 3: "uint", 4: "sint", 5: "float", 6: "srgb", 0xa: "uhalf"}


def cstr16(d, off):
    """BNTX string: u16 length then bytes."""
    n = struct.unpack_from("<H", d, off)[0]
    return d[off + 2:off + 2 + n].decode("utf-8", "replace")


def textures(d):
    assert d[:4] == b"BNTX", d[:4]
    count = struct.unpack_from("<I", d, 0x24)[0]
    info_arr = struct.unpack_from("<Q", d, 0x28)[0]
    out = []
    for i in range(count):
        o = struct.unpack_from("<Q", d, info_arr + 8 * i)[0]
        assert d[o:o + 4] == b"BRTI", (i, hex(o), d[o:o + 4])
        flags, dim, tile, swz, mips = struct.unpack_from("<BBHHH", d, o + 0x10)
        nsamp, fmt, acc, w, h, depth, layers, blk = struct.unpack_from("<IIIiiiii", d, o + 0x18)
        img, align, chsw, tdim = struct.unpack_from("<IIIB", d, o + 0x50)
        name_p, parent_p, mipoff_p = struct.unpack_from("<QQQ", d, o + 0x60)
        mipoffs = list(struct.unpack_from(f"<{mips}Q", d, mipoff_p)) if mips else []
        out.append(dict(i=i, at=o, name=cstr16(d, name_p), flags=flags, dim=dim, tile=tile, swizzle=swz,
                        mips=mips, fmt=fmt, w=w, h=h, depth=depth, layers=layers, blk=blk, size=img,
                        align=align, tdim=tdim, mipoffs=mipoffs, mipoff_p=mipoff_p))
    return out


def fmt_name(f):
    return f"{FMT.get(f >> 8, hex(f >> 8))}_{TYPE.get(f & 0xff, hex(f & 0xff))}"


def main():
    zr.load_dicts(sys.argv[1])
    raw = open(sys.argv[2], "rb").read()
    d = zr.unzs(raw) if sys.argv[2].endswith(".zs") else raw
    if "--raw" in sys.argv:
        open(sys.argv[sys.argv.index("--raw") + 1], "wb").write(d)
    print(f"plain {len(d)} bytes; header version {struct.unpack_from('<I', d, 8)[0]:#x}; "
          f"data block at {struct.unpack_from('<Q', d, 0x30)[0]:#x}")
    t = textures(d)
    by_fmt = collections.Counter()
    by_side = collections.Counter()
    mipped = 0
    for x in sorted(t, key=lambda x: -x["size"])[:40]:
        print(f"{x['size'] / 1048576:7.2f} MiB {x['w']:5d}x{x['h']:<5d} d{x['depth']} l{x['layers']} mips {x['mips']:2d} "
              f"{fmt_name(x['fmt']):12s} tile {x['tile']} blk {x['blk']} dim {x['dim']}/{x['tdim']} align {x['align']:#x}  {x['name']}")
    for x in t:
        by_fmt[fmt_name(x["fmt"])] += x["size"]
        side = max(x["w"], x["h"])
        by_side["<=256" if side <= 256 else "<=512" if side <= 512 else "<=1024" if side <= 1024 else "<=2048" if side <= 2048 else ">2048"] += x["size"]
        mipped += x["mips"] > 1
    print(f"\n{len(t)} textures, {sum(x['size'] for x in t) / 1048576:.1f} MiB of image data, {mipped} with mips")
    print("by format:", {k: f"{v / 1048576:.1f}" for k, v in by_fmt.most_common()})
    print("by largest side:", {k: f"{v / 1048576:.1f}" for k, v in by_side.items()})
    print("tiles:", collections.Counter(x["tile"] for x in t), "dims:", collections.Counter((x["dim"], x["tdim"]) for x in t),
          "layers:", collections.Counter(x["layers"] for x in t))


if __name__ == "__main__":
    main()
