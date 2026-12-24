"""The GPU macro of MultiDraw*IndirectCount (include/o2n/drawcount.h), run in a
small model of the 3D engine's macro processor against deko3d's one-draw rule.
"""
import os
from pathlib import Path
import random
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
FIRST, COUNT, BASEV, BASEI, VIDBASE = 0x5F7, 0x5F8, 0x50D, 0x50E, 0x446
CB_OFF, BEGIN, END = 0x8E3, 0x586, 0x585


def block(prim, records):
    code = """#include <stdio.h>
#include <stdlib.h>
#include "o2n/drawcount.h"
int main(int c, char **v) {
    uint32_t w[O2N_DRAW_COUNT_BLOCK_WORDS];
    (void)c;
    o2n_draw_count_block(w, (uint32_t)atoi(v[1]), (uint32_t)atoi(v[2]), 0x512345600ull, 0x700);
    for (uint32_t i = 0; i < O2N_DRAW_COUNT_BLOCK_WORDS; i++) printf("%u ", w[i]);
}
"""
    with tempfile.TemporaryDirectory() as tmp:
        src, exe = Path(tmp) / "b.c", Path(tmp) / "b"
        src.write_text(code)
        subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-Wall", "-Wextra", "-Werror",
                        f"-I{ROOT / 'include'}", str(src), "-o", str(exe)], check=True)
        out = subprocess.run([str(exe), str(prim), str(records)], check=True, capture_output=True)
    return [int(x) for x in out.stdout.split()]


def run_macro(code, regs, params):
    """The methods the macro sends: (method, value)."""
    r, out, at, pi = [0] * 8, [], [0, 0], 1
    r[1] = params[0]
    pc, after, last = 0, None, False

    def fetch():
        nonlocal pi
        pi += 1
        return params[pi - 1]

    def send(v):
        out.append((at[0], v & 0xFFFFFFFF))
        at[0] += at[1]

    def addr(v):
        at[:] = [v & 0xFFF, v >> 12 & 0x3F]

    while True:
        w = code[pc]
        op, res, dst, a, b = w & 7, w >> 4 & 7, w >> 8 & 7, w >> 11 & 7, w >> 14 & 7
        imm = (w >> 14) - (1 << 18 if w >> 31 else 0)
        target = None
        if op == 7:
            assert after is None, "a branch in a delay slot"
            if (r[a] != 0) == bool(w >> 4 & 1):
                target = pc + imm
        else:
            if op == 0:
                assert w >> 17 & 31 == 0
                v = r[a] + r[b]
            elif op == 1:
                v = r[a] + imm
            elif op == 2:
                mask, to = (1 << (w >> 22 & 31)) - 1, w >> 27 & 31
                v = r[a] & ~(mask << to) | (r[b] >> (w >> 17 & 31) & mask) << to
            else:
                assert op == 5
                v = regs[r[a] + imm]
            v &= 0xFFFFFFFF
            if res == 0:
                v = fetch()
            elif res == 2:
                addr(v)
            elif res == 4:
                send(v)
            elif res == 7:
                addr(v)
                send(v >> 12 & 0x3F)
            else:
                assert res == 1
            if dst:
                r[dst] = v
        if last:
            assert pi == len(params), "parameters left"
            return out
        last = op != 7 and bool(w >> 7 & 1)
        pc, after = (after if after is not None else pc + 1), target


def draws(sent):
    """The state at each VertexEndGl, and the four words at the end."""
    st, cb, off, res = {}, [None, None], 0, []
    for m, v in sent:
        if m == CB_OFF:
            off = v
        elif m == CB_OFF + 1:
            cb[(off - 0x640) // 4] = v
            off += 4
        elif m == CB_OFF + 2:
            cb[(off - 0x640) // 4] = v
            off += 4
        else:
            st[m] = v
        if m == END:
            res.append(tuple(st[k] for k in (FIRST, COUNT, BASEV, BASEI, VIDBASE, BEGIN)) +
                       tuple(cb))
    return res, (st[BASEV], st[VIDBASE], *cb)


def out_of_range(c, i, f, v, b):
    v -= 1 << 32 if v >> 31 else 0
    return c >> 24 or i >> 16 or f >> 27 or b >> 20 or not -(1 << 26) <= v < 1 << 26


class DrawCountMacro(unittest.TestCase):
    def test_draws(self):
        prim, rnd = 4, random.Random(1)
        w = block(prim, 1024)
        n = (w[0] >> 16 & 0x1FFF) - 1
        code, tail = w[2:2 + n], w[2 + n:]
        self.assertEqual(w[:2], [0xA0000045 | n + 1 << 16, 0x100])
        self.assertEqual(tail, [0xA0020047, 0x7F, 0x100, 0x20020D16, prim, prim | 1 << 26,
                                0x200308E0, 0x700, 5, 0x12345600, 0xB4020EFE, 1024])
        regs = {0xD16: tail[4], 0xD17: tail[5]}
        for _ in range(2000):
            recs = [[rnd.randrange(1, 3000), rnd.choice((0, 1, 1, 2, 3)), rnd.randrange(900),
                     rnd.choice((0, 7, 0xFFFFFFF0, 0xFC000000, 0x3FFFFFF)), rnd.choice((0, 0, 100))]
                    for _ in range(rnd.choice((1, 2, 3, 19, 76)))]
            for r in recs:
                if rnd.random() < 0.2:
                    k = rnd.randrange(5)
                    r[k] = rnd.choice(((1 << 24, 1 << 31), (1 << 16, 0x3F800000), (1 << 27, 1 << 31),
                                       (1 << 26, 0xFBFFFFFF, 1 << 31), (1 << 20, 1 << 31))[k])
            count = rnd.choice((0, 1, len(recs) // 2, len(recs), len(recs) + 5, 0x3F800000))
            want = []
            for c, i, f, v, b in recs[:count]:
                if not out_of_range(c, i, f, v, b):
                    want += [(f, c, v, b, v, regs[0xD17 if k else 0xD16], v, b) for k in range(i)]
            got, end = draws(run_macro(code, regs, [len(recs), count] + sum(recs, [])))
            self.assertEqual(got, want)
            self.assertEqual(end[:2], (0, 0))
            self.assertEqual([x for x in end[2:] if x], [])

    def test_base_instance_block(self):
        """An indirect draw's arguments behind the block: the base instance lands on 0x644."""
        code = """#include <stdio.h>
#include "o2n/drawcount.h"
int main(void) {
    for (uint32_t n = 4; n < 6; n++) {
        uint32_t w[O2N_BASE_INSTANCE_BLOCK_WORDS];
        o2n_base_instance_block(w, 0x512345600ull, 0x700, 0x644, n);
        for (uint32_t i = 0; i < O2N_BASE_INSTANCE_BLOCK_WORDS; i++) printf("%u ", w[i]);
        puts("");
    }
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            src, exe = Path(tmp) / "b.c", Path(tmp) / "b"
            src.write_text(code)
            subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-Wall", "-Wextra", "-Werror",
                            f"-I{ROOT / 'include'}", str(src), "-o", str(exe)], check=True)
            out = subprocess.run([str(exe)], check=True, capture_output=True).stdout.split(b"\n")
        for n, line in ((4, out[0]), (5, out[1])):
            words, regs, cb, i = [int(x) for x in line.split()] + list(range(100, 100 + n)), {}, {}, 0
            while i < len(words):
                h = words[i]
                mode, num, m = h >> 29, h >> 16 & 0x1FFF, h & 0x1FFF
                i += 1
                if mode == 4:
                    continue
                for k in range(num):
                    if m == CB_OFF + 1:
                        cb[regs[CB_OFF]] = words[i]
                        regs[CB_OFF] += 4
                    else:
                        regs[m + k] = words[i]
                    i += 1
            self.assertEqual(i, len(words))
            self.assertEqual([regs[k] for k in (0x8E0, 0x8E1, 0x8E2)], [0x700, 5, 0x12345600])
            self.assertEqual(cb[0x644], 100 + n - 1)
            self.assertEqual(max(cb), 0x644)


if __name__ == "__main__":
    unittest.main()
