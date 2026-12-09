#!/usr/bin/env python3
"""fres_droplod.py: the most detailed level (mesh 0) of each shape of a FRES v10 model, made the
same as level 1, and the vertices and indices only level 0 used taken out of the file.

The mesh list keeps its length (the game may expect as many levels as before): mesh 0 takes
mesh 1's index range, counts, first vertex and submeshes, and its own bounding boxes become a
copy of mesh 1's. Level 0's index range and its vertices (the first vertices of the shape's
vertex buffer, before mesh 1's) are then not used by anything; the GPU data (relocation sections
1 and 2, one memory pool) is laid out again without them, every offset into it updated, and the
sections after it (the runtime objects and the relocation table) moved down.

Anything that does not fit what was seen in this game's models is left as it is (per shape, or
the whole file). A file comes out checked: every kept mesh's indices and vertices byte-equal to
the original's.

  fres_droplod.py <in.bfres> <out.bfres>       one file
  python3 -c 'import fres_droplod; fres_droplod.drop(data)' -> (new bytes or None, stats)"""
import struct
import sys

ALIGN = 0x100   # GPU data inside the pool (what the files use)
FALIGN = 0x1000  # the pool's end (file alignment 2^12)
IDX_SIZE = {0: 1, 1: 2, 2: 4}


def al(x, a):
    return (x + a - 1) & ~(a - 1)


class Skip(Exception):
    pass


def drop(data, K=1):
    """K: how many of the most detailed levels go (each shape: as many as it can, at most K, at
    least one level kept); levels 0..k-1 become copies of level k."""
    d = bytearray(data)
    st = {"shapes": 0, "dropped": 0, "skipped": {}, "before": len(d), "after": len(d)}

    def skip(why):
        st["skipped"][why] = st["skipped"].get(why, 0) + 1

    U32 = lambda a: struct.unpack_from("<I", d, a)[0]
    U16 = lambda a: struct.unpack_from("<H", d, a)[0]
    Q = lambda a: struct.unpack_from("<Q", d, a)[0]
    if d[:8] != b"FRES    " or U32(8) >> 16 != 10:
        return None, dict(st, why="not FRES v10")
    rlt = U32(0x18)
    if d[rlt:rlt + 4] != b"_RLT" or U32(0x1C) != len(d):
        return None, dict(st, why="no RLT / size")
    nsec = U32(rlt + 8)
    if nsec != 6:
        return None, dict(st, why="sections %d" % nsec)
    secs = [list(struct.unpack_from("<QIIII", d, rlt + 0x10 + k * 0x18)) for k in range(nsec)]
    # [ptr, pos, size, first entry, entry count]
    P, s1, s2 = secs[1][1], secs[1][2], secs[2][2]
    if secs[2][1] != P + s1 or secs[3][1] != P + s1 + s2 or secs[3][2] or secs[4][1] != secs[3][1] \
            or secs[5][1] != secs[4][1] + secs[4][2] or secs[5][2] or secs[5][1] != rlt:
        return None, dict(st, why="section layout")
    if s1 + s2 == 0:
        return None, dict(st, why="no GPU data")
    pool_end = P + s1 + s2
    mpi = Q(0xB0)  # memory pool info: u32 flags, u32 size, u64 -> data
    if U32(mpi + 4) != s1 + s2 or Q(mpi + 8) != P:
        return None, dict(st, why="pool info")
    nmodels = U16(0xDC)
    m0 = Q(0x28)

    # Every mesh and vertex buffer of the file (all must be found to lay the pool out again).
    fvtx_users = {}
    shapes = []
    vbufs = {}
    for mi in range(nmodels):
        m = m0 + mi * 0x78
        if d[m:m + 4] != b"FMDL":
            return None, dict(st, why="FMDL")
        va, nv = Q(m + 0x20), U16(m + 0x68)
        sa, ns = Q(m + 0x28), U16(m + 0x6A)
        for k in range(nv):
            v = va + k * 0x58
            if d[v:v + 4] != b"FVTX":
                return None, dict(st, why="FVTX")
            base, na, nb = struct.unpack_from("<IBB", d, v + 0x48)
            if nb != 1:
                return None, dict(st, why="vertex buffers per FVTX %d" % nb)
            cnt = U32(v + 0x50)
            size = U32(Q(v + 0x30))
            stride = U32(Q(v + 0x38))
            if stride * cnt != size or base < s1 or base + size > s1 + s2:
                return None, dict(st, why="vertex buffer sizes")
            vbufs[v] = [base, size, stride, cnt, 0]  # last: vertices dropped from the front
        for k in range(ns):
            s = sa + k * 0x60
            if d[s:s + 4] != b"FSHP":
                return None, dict(st, why="FSHP")
            v = Q(s + 0x10)
            fvtx_users[v] = fvtx_users.get(v, 0) + 1
            shapes.append(s)
    meshes = []  # (mesh addr, fvtx)
    for s in shapes:
        ma, nm, v = Q(s + 0x18), d[s + 0x5B], Q(s + 0x10)
        for k in range(nm):
            me = ma + k * 0x38
            ioff, prim, fmt, cnt = struct.unpack_from("<IIII", d, me + 0x20)
            if fmt not in IDX_SIZE or ioff + cnt * IDX_SIZE[fmt] > s1:
                return None, dict(st, why="index range")
            meshes.append((me, v))

    def indices(me):
        ioff, prim, fmt, cnt = struct.unpack_from("<IIII", d, me + 0x20)
        f = {0: "B", 1: "H", 2: "I"}[fmt]
        return struct.unpack_from("<%d%s" % (cnt, f), d, P + ioff)

    # Levels 0..k-1 made the same as level k, shape by shape.
    lev0_idx = []  # index ranges of the levels made over
    st["levels"] = {}
    for s in shapes:
        st["shapes"] += 1
        ma, nm, v = Q(s + 0x18), d[s + 0x5B], Q(s + 0x10)
        if nm < 2:
            skip("one level")
            continue
        if Q(s + 0x28) or Q(s + 0x30):
            skip("key shapes")
            continue
        if fvtx_users[v] != 1:
            skip("shared vertex buffer")
            continue
        fvs = [U32(ma + k * 0x38 + 0x30) for k in range(nm)]
        subs = [U16(ma + k * 0x38 + 0x34) for k in range(nm)]
        if fvs[0] != 0 or vbufs[v][4]:
            skip("first vertices")
            continue
        ok = True
        for k in range(1, nm):
            ik = indices(ma + k * 0x38)
            if ik and max(ik) + fvs[k] >= vbufs[v][3]:
                ok = False
        if not ok:
            skip("indices not relative to the first vertex")
            continue
        why = None
        for kk in range(min(K, nm - 1), 0, -1):
            fvk = min(fvs[kk:])
            if fvk == 0 or any(fvs[j] >= fvk for j in range(kk)):
                why = "first vertices"
                continue
            if any((lambda ij: ij and max(ij) + fvs[j] >= fvk)(indices(ma + j * 0x38)) for j in range(kk)):
                why = "level 0 reaches past its vertices"
                continue
            if any(subs[kk] > subs[j] for j in range(kk)):
                why = "level 1 has more submeshes"
                continue
            break
        else:
            skip(why)
            continue
        k = kk
        # Bounding boxes: per mesh [submeshes..., whole], 24 bytes each; k copies of level k's
        # right before its own (the levels made over had at least as many).
        bb = Q(s + 0x38)
        nk = subs[k] + 1
        startk = bb + 24 * sum(subs[j] + 1 for j in range(k))
        boxk = bytes(d[startk:startk + 24 * nk])
        for j in range(k):
            a = startk - 24 * nk * (k - j)
            d[a:a + 24 * nk] = boxk
        struct.pack_into("<Q", d, s + 0x38, startk - 24 * nk * k)
        mek = ma + k * 0x38
        for j in range(k):
            mej = ma + j * 0x38
            oj, _p, fj, cj = struct.unpack_from("<IIII", d, mej + 0x20)
            lev0_idx.append((oj, oj + cj * IDX_SIZE[fj]))
            # Mesh j: mesh k's submeshes, index range, counts, first vertex; its own buffer
            # object (+0x10) and size record (+0x18), the record given mesh k's contents.
            struct.pack_into("<Q", d, mej, Q(mek))
            d[Q(mej + 0x18):Q(mej + 0x18) + 16] = d[Q(mek + 0x18):Q(mek + 0x18) + 16]
            d[mej + 0x20:mej + 0x38] = d[mek + 0x20:mek + 0x38]
        vbufs[v][4] = min(fvs[k:])
        st["dropped"] += 1
        st["levels"][k] = st["levels"].get(k, 0) + 1

    if not st["dropped"]:
        return None, dict(st, why="nothing to drop")

    # The pool again: every index range a mesh uses and every vertex buffer (its front dropped).
    blobs = {}  # old pool offset -> (old size, kind, key)
    for me, v in meshes:
        ioff, prim, fmt, cnt = struct.unpack_from("<IIII", d, me + 0x20)
        sz = cnt * IDX_SIZE[fmt]
        if ioff in blobs and blobs[ioff][0] != sz:
            return None, dict(st, why="index ranges overlap")
        blobs[ioff] = (sz, "i", None)
    for v, (base, size, stride, cnt, cut) in vbufs.items():
        blobs[base + cut * stride] = (size - cut * stride, "v", v)
    order = sorted(blobs)
    for a, b in zip(order, order[1:]):
        if a + blobs[a][0] > b:
            return None, dict(st, why="data overlaps")
    # Bytes no mesh uses must be level 0's or zero padding.
    cover = [(o, o + blobs[o][0]) for o in order]
    cover += [(base, base + cut * stride) for base, size, stride, cnt, cut in vbufs.values() if cut]
    cover += lev0_idx
    cover.sort()
    pool = bytes(data[P:P + s1 + s2])
    at = stray = 0
    for a, b in cover + [(s1 + s2, s1 + s2)]:
        if a > at and any(pool[at:a]):
            stray += sum(1 for x in pool[at:a] if x)
        at = max(at, b)
    if stray:
        return None, dict(st, why="data no mesh or buffer names (%d bytes)" % stray)

    new = bytearray()
    where = {}
    # indices first (section 1), then vertices (section 2), each in its old order
    for o in order:
        if blobs[o][1] == "i":
            new += b"\0" * (al(len(new), ALIGN) - len(new))
            where[o] = len(new)
            new += d[P + o:P + o + blobs[o][0]]
    ns1 = al(len(new), ALIGN)
    new += b"\0" * (ns1 - len(new))
    for o in order:
        if blobs[o][1] == "v":
            new += b"\0" * (al(len(new), ALIGN) - len(new))
            where[o] = len(new)
            new += d[P + o:P + o + blobs[o][0]]
    npool = al(len(new), FALIGN)
    new += b"\0" * (npool - len(new))
    ns2 = npool - ns1

    # Offsets into the pool.
    for me, v in meshes:
        ioff = U32(me + 0x20)
        struct.pack_into("<I", d, me + 0x20, where[ioff])
    for v, (base, size, stride, cnt, cut) in vbufs.items():
        struct.pack_into("<I", d, v + 0x48, where[base + cut * stride])
        if cut:
            struct.pack_into("<I", d, v + 0x50, cnt - cut)
            struct.pack_into("<I", d, Q(v + 0x30), size - cut * stride)
    for s in shapes:
        v = Q(s + 0x10)
        cut = vbufs[v][4]
        if cut:
            ma, nm = Q(s + 0x18), d[s + 0x5B]
            for k in range(nm):
                a = ma + k * 0x38 + 0x30
                struct.pack_into("<I", d, a, U32(a) - cut)
    struct.pack_into("<I", d, mpi + 4, npool)

    # Pointers into what follows the pool move with it.
    delta = (P + npool) - pool_end
    ents = rlt + 0x10 + nsec * 0x18
    nent = sum(s[4] for s in secs)
    for e in range(nent):
        pos, nst, noff, stride = struct.unpack_from("<IHBB", d, ents + e * 8)
        for a in range(nst):
            for b in range(noff):
                # struct step: the pointers, then `stride` qwords skipped
                p = pos + a * (noff + stride) * 8 + b * 8
                val = Q(p)
                if val >= pool_end:
                    struct.pack_into("<Q", d, p, val + delta)
    head = d[:P]
    tail = d[pool_end:]
    out = head + new + tail
    nrlt = rlt + delta
    struct.pack_into("<I", out, 0x18, nrlt)
    struct.pack_into("<I", out, 0x1C, len(out))
    struct.pack_into("<I", out, nrlt + 4, nrlt)
    sec_new = [(0, secs[0][2]), (P, ns1), (P + ns1, ns2), (P + npool, 0), (P + npool, secs[4][2]),
               (P + npool + secs[4][2], 0)]
    for k, (pos, size) in enumerate(sec_new):
        struct.pack_into("<II", out, nrlt + 0x10 + k * 0x18 + 8, pos, size)
    if P + npool + secs[4][2] != nrlt:
        return None, dict(st, why="tail")
    try:
        check(bytes(data), bytes(out))
    except (AssertionError, KeyError, struct.error, IndexError, StopIteration) as e:
        return None, dict(st, why="check failed: %r" % e)
    st["after"] = len(out)
    return bytes(out), st


def drop_safe(data, K=1):
    try:
        return drop(data, K)
    except (KeyError, struct.error, IndexError, ValueError, StopIteration) as e:
        return None, {"why": "not understood: %s" % e, "before": len(data), "after": len(data)}


def meshes_of(d):
    U32 = lambda a: struct.unpack_from("<I", d, a)[0]
    Q = lambda a: struct.unpack_from("<Q", d, a)[0]
    rlt = U32(0x18)
    P = struct.unpack_from("<I", d, rlt + 0x10 + 0x18 + 8)[0]
    out = []
    m0 = Q(0x28)
    for mi in range(struct.unpack_from("<H", d, 0xDC)[0]):
        m = m0 + mi * 0x78
        sa, ns = Q(m + 0x28), struct.unpack_from("<H", d, m + 0x6A)[0]
        for k in range(ns):
            s = sa + k * 0x60
            v = Q(s + 0x10)
            base, stride, cnt = U32(v + 0x48), U32(Q(v + 0x38)), U32(v + 0x50)
            ma, nm = Q(s + 0x18), d[s + 0x5B]
            bb = Q(s + 0x38)
            lv = []
            for j in range(nm):
                me = ma + j * 0x38
                ioff, prim, fmt, n = struct.unpack_from("<IIII", d, me + 0x20)
                fv, nsub = U32(me + 0x30), struct.unpack_from("<H", d, me + 0x34)[0]
                isz = IDX_SIZE[fmt]
                idx = d[P + ioff:P + ioff + n * isz]
                vals = struct.unpack_from("<%d%s" % (n, {1: "B", 2: "H", 4: "I"}[isz]), d, P + ioff)
                hi = max(vals) if vals else 0
                verts = d[P + base + fv * stride:P + base + (fv + hi + 1) * stride] if vals else b""
                subm = d[Q(me):Q(me) + 8 * nsub]
                lv.append((idx, verts, subm, prim, fmt, nsub))
            boxes = []
            o = bb
            for j in range(nm):
                nsub = lv[j][5]
                boxes.append(d[o:o + 24 * (nsub + 1)])
                o += 24 * (nsub + 1)
            out.append((lv, boxes))
    return out


def check(a, b):
    """Every level of every shape in b draws what a level of a drew: levels 0..k-1 what level k
    drew (k: the first level of a that b's level 0 equals), the others themselves."""
    A, B = meshes_of(a), meshes_of(b)
    assert len(A) == len(B), "shape count"
    for (la, ba), (lb, bbx) in zip(A, B):
        assert len(la) == len(lb), "level count"
        k = 0
        if la[0][:5] != lb[0][:5] or ba[0] != bbx[0]:
            k = next(j for j in range(1, len(la)) if la[j][:5] == lb[0][:5] and ba[j] == bbx[0])
        for j in range(len(lb)):
            src = k if j < k else j
            assert lb[j][:5] == la[src][:5], "level %d data" % j
            assert bbx[j] == ba[src], "level %d boxes" % j


if __name__ == "__main__":
    src = open(sys.argv[1], "rb").read()
    out, st = drop_safe(src)
    print(st)
    if out is not None:
        open(sys.argv[2], "wb").write(out)
        print("%d -> %d bytes (%.1f%% less)" % (len(src), len(out), 100.0 * (len(src) - len(out)) / len(src)))
