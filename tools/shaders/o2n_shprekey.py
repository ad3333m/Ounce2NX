"""Keys the shaders of a game's BNSH files ahead of the game: shaders.prekey.

usage: o2n_shprekey.py <romfs dir> <out file> [file ...]

Reads the given files of the dump (default: every file under <romfs dir>/
Shader), after zstd decompression with the game's dictionaries (<romfs dir>/
Pack/ZsDic.pack.zs), and writes <out file>: put it in the game's folder on
the SD card as shaders.prekey, next to shaders.pack.

Why: a game that loads a BNSH file makes an NVN memory pool over the file's
code, in place, and keeps every shader's code in memory although the runtime
never runs it (it runs the pack's translations). The runtime gives a shader's
code back once the game has set that shader (src/runtime/nvn.c shader_key),
64 KiB at a time, and only where every shader of those 64 KiB was set: with
thousands of shaders set of tens of thousands, most of the code stays. With
this table the runtime knows every shader of the pool when the pool is made:
it keeps their constants, notes their keys and gives all the code back
(src/runtime/nvn_dk.c prekey_pool).

The layout read here, per BNSH file (o2n_shextract.py bnsh_shaders reads the
stage records the same way):
  +0x18  u32 offset of the relocation table '_RLT': +0x08 u32 section count,
         +0x10 sections of 0x18 bytes each (+0x08 u32 position, +0x0c u32
         size). Section 4 is the memory pool: the game makes it over
         [position, position + size) of the file as loaded.
  stage records: control section and code area; the code lies in section 4.

The table (include/o2n/nvn_pack.h O2nPrekey*), little endian:
  header   'O2NPREK1', u32 pools, u32 entries
  pools    u64 size, u64 tail, u64 print[2], u32 first, u32 n: the FNV-1a 64
           of 0x1000 bytes at pool offsets 0 and tail (the page of the last
           code byte) tell the runtime that a pool of that size holds these
           shaders
  entries  u64 key, u64 head, u32 offset in the pool, u32 code length,
           u32 offset of the constants in the code, u32 0; sorted by offset
           within a pool. head is the FNV-1a 64 of the control section's
           first 0x48 bytes with +0x30..+0x34 as zeros: the runtime looks a
           shader up by its code address, length and head.

The output is game data: keep it outside the tree.
"""
import collections
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import o2n_shextract as ex  # noqa: E402

MAGIC = b"O2NPREK1"
PRINT = 0x1000
POOL_SECTION = 4
UNIT = 0x100  # the runtime gives code back in 256-byte units


def fnv1a(b):
    h = 0xCBF29CE484222325
    for x in b:
        h = ((h ^ x) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h


def bnsh_pool(d, base, skipped):
    """The memory pool of the BNSH at base -> (file offset, size), or None."""
    if d[base + 0x60:base + 0x64] != b"grsc" or base + 0x88 > len(d):
        skipped["BNSH magic without a grsc block"] += 1
        return None
    rlt = base + struct.unpack_from("<I", d, base + 0x18)[0]
    if d[rlt:rlt + 4] != b"_RLT":
        skipped["BNSH without a relocation table"] += 1
        return None
    nsec = struct.unpack_from("<I", d, rlt + 8)[0]
    if nsec <= POOL_SECTION:
        skipped["BNSH without a memory pool section"] += 1
        return None
    pos, size = struct.unpack_from("<II", d, rlt + 0x10 + 0x18 * POOL_SECTION + 8)
    if not size or (pos & 0xFFF) or (size & 0xFFF) or base + pos + size > len(d):
        skipped["BNSH with a memory pool section that is not whole pages"] += 1
        return None
    return base + pos, size


def bnsh_entries(d, base, lo, size, skipped):
    """Every (code, control head) of the BNSH whose code lies in its pool:
    {(pool offset, code length, head): (key, constants offset)}."""
    out = {}

    def q(at):
        return struct.unpack_from("<Q", d, at)[0] if 0 <= at <= len(d) - 8 else None

    nvar = struct.unpack_from("<I", d, base + 0x7C)[0]
    pvar = q(base + 0x80)
    if pvar is None or nvar > 1 << 20:
        skipped["BNSH with a damaged variation table"] += 1
        return out
    keys = {}
    for v in range(nvar):
        prog = q(base + pvar + 0x40 * v + 0x10)
        if not prog:
            continue
        # the task and mesh stage pointers too (7, 8): without them their code went with
        # the pool's pixel shaders' 64 KiB chunks and their programs went unkeyed (OoT run29)
        for si in [*range(len(ex.STAGES)), *(p for p, _ in ex.MESH_PTRS)]:
            sc = q(base + prog + 8 + 8 * si)
            if not sc or base + sc + 0x20 > len(d):
                continue
            pctl, pcode, ncode, nctl = struct.unpack_from("<QQII", d, base + sc + 8)
            a, b = base + pctl, base + pcode
            if a + ex.KEY_CTL > len(d) or nctl < ex.KEY_CTL:
                skipped["stage with a short control section"] += 1
                continue
            ctl = d[a:a + ex.KEY_CTL]
            magic, version = struct.unpack_from("<II", ctl, 0)
            c1a, n = struct.unpack_from("<II", ctl, 0x40)
            if ctl[:4] != ex.CTL_MAGIC or version != ex.NVN2_VERSION:
                skipped["stage whose control section is not NVN2's"] += 1
                continue
            if n != ncode or not ncode or ncode >= 1 << 24:
                skipped["stage whose code length differs from its control section's"] += 1
                continue
            if b < lo or b + ncode > lo + size:
                skipped["stage with code outside the memory pool"] += 1
                continue
            if (b - lo) % UNIT:
                skipped["stage with code off a 256-byte boundary"] += 1
                continue
            head = bytes(ctl[:0x30]) + b"\0\0\0\0" + bytes(ctl[0x34:])
            ident = (b - lo, ncode, head)
            if ident in out:
                continue
            ck = (b, ncode, head)
            if ck not in keys:
                keys[ck] = int(ex.shader_key(d[a:a + nctl], d[b:b + ncode]), 16)
            out[ident] = (keys[ck], min(c1a, ncode))
    return out


def scan(d, label, pools, skipped, notes):
    at = d.find(ex.BNSH_MAGIC)
    while at >= 0:
        pool = bnsh_pool(d, at, skipped)
        if pool:
            lo, size = pool
            ents = bnsh_entries(d, at, lo, size, skipped)
            if ents:
                top = max(off + n for off, n, _ in ents)
                tail = (top - 1) & ~(PRINT - 1)
                ident = (size, tail, fnv1a(d[lo:lo + PRINT]), fnv1a(d[lo + tail:lo + tail + PRINT]))
                code = sum(n for _, n in {(off, n) for off, n, _ in ents})
                old = pools.get(ident)
                if old is None:
                    pools[ident] = ents
                    notes.append("%s#BNSH@%#x: pool of %#x bytes, %d shaders, %d KiB of code"
                                 % (label, at, size, len(ents), code >> 10))
                elif old is not False and old != ents:
                    pools[ident] = False  # the same prints, other shaders: neither is told apart
                    skipped["pools with the same size and prints but other shaders"] += 1
        at = d.find(ex.BNSH_MAGIC, at + 8)


def main():
    args = sys.argv[1:]
    if len(args) < 2 or args[0].startswith("-"):
        sys.exit(__doc__.split("\n\n")[1])
    romfs, out = args[0], args[1]
    files = args[2:]
    if not files:
        top = os.path.join(romfs, "Shader")
        files = sorted(os.path.join(dp, f) for dp, _, fs in os.walk(top) for f in fs)
    if not files:
        sys.exit("no files to read: %s has no Shader folder" % romfs)
    ex.load_zstd_dictionaries(romfs)
    pools = {}
    skipped = collections.Counter()
    notes = []
    for path in files:
        with open(path, "rb") as f:
            d = f.read()
        if d[:4] == ex.ZSTD_MAGIC:
            d = ex.zstd_decompress(d)
            if d is None:
                sys.exit("%s is zstd data: this needs Python's zstd module" % path)
        scan(d, os.path.relpath(path, romfs), pools, skipped, notes)
    kept = sorted((ident, ents) for ident, ents in pools.items() if ents)
    recs, rows = [], []
    for (size, tail, p0, p1), ents in kept:
        first = len(rows)
        for (off, ncode, head), (key, c1a) in sorted(ents.items()):
            rows.append(struct.pack("<QQIIII", key, fnv1a(head), off, ncode, c1a, 0))
        recs.append(struct.pack("<QQQQII", size, tail, p0, p1, first, len(rows) - first))
    with open(out, "wb") as f:
        f.write(MAGIC + struct.pack("<II", len(recs), len(rows)))
        f.write(b"".join(recs))
        f.write(b"".join(rows))
    for n in notes:
        print(n)
    for what, n in sorted(skipped.items()):
        print("skipped: %d %s" % (n, what))
    print("%s: %d pools, %d shaders, %d bytes" % (out, len(recs), len(rows), os.path.getsize(out)))


if __name__ == "__main__":
    main()
