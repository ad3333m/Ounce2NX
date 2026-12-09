"""Range normalization and compact GPU lookup ABI, checked against an address oracle."""
import ctypes as c
from pathlib import Path
import random
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Range(c.Structure):
    _fields_ = [('start', c.c_uint64), ('end', c.c_uint64), ('host', c.c_uint64)]


class Map(c.Structure):
    _fields_ = [('ranges', c.POINTER(Range)), ('count', c.c_uint32), ('capacity', c.c_uint32)]


class List(c.Structure):
    _fields_ = [('items', c.POINTER(Range)), ('n', c.c_uint32), ('cap', c.c_uint32)]


@unittest.skipUnless(shutil.which('cc'), 'host C compiler required')
class GmemMap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        library = Path(cls.temp.name) / 'gmem.so'
        subprocess.run(['cc', '-O2', '-shared', '-fPIC', '-I', str(ROOT / 'include'),
                        str(ROOT / 'src/common/gmem.c'), '-o', str(library)], check=True)
        cls.lib = c.CDLL(str(library))
        cls.lib.o2n_gmem_add.argtypes = [c.POINTER(Map), c.c_uint64, c.c_uint64, c.c_uint64]
        cls.lib.o2n_gmem_add.restype = c.c_bool
        cls.lib.o2n_gmem_words.argtypes = [c.POINTER(Map)]
        cls.lib.o2n_gmem_words.restype = c.c_size_t
        cls.lib.o2n_gmem_write.argtypes = [c.POINTER(Map), c.POINTER(c.c_uint32), c.c_size_t]
        cls.lib.o2n_gmem_write.restype = c.c_bool
        cls.lib.o2n_gmem_list_add.argtypes = [c.POINTER(List), c.c_uint64, c.c_uint64, c.c_uint64]
        cls.lib.o2n_gmem_list_add.restype = c.c_bool
        cls.lib.o2n_gmem_build_scratch.argtypes = [c.c_uint32]
        cls.lib.o2n_gmem_build_scratch.restype = c.c_size_t
        cls.lib.o2n_gmem_build.argtypes = [c.POINTER(Map), c.POINTER(List), c.c_void_p,
                                           c.POINTER(c.c_uint32)]
        cls.lib.o2n_gmem_build.restype = c.c_bool

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        self.ranges = (Range * 128)()
        self.map = Map(self.ranges, 0, 128)

    def add(self, start, size, host):
        return self.lib.o2n_gmem_add(c.byref(self.map), start, size, host)

    def table(self):
        n = self.lib.o2n_gmem_words(c.byref(self.map))
        out = (c.c_uint32 * n)()
        self.assertTrue(self.lib.o2n_gmem_write(c.byref(self.map), out, n))
        return list(out)

    def lookup(self, words, address):
        # Mirrors the shader's compact-table search, with checked reads:
        # an out-of-bounds candidate must use the empty row before reading.
        def word64(index):
            return words[index] | words[index + 1] << 32
        last, index = words[7] - 1, 0
        step = 4096
        while step:
            candidate = index + step
            valid = candidate <= last
            safe = candidate if valid else 0
            if valid and word64(safe * 8) <= address:
                index = candidate
            step >>= 1
        start, end, delta = (word64(index * 8 + i) for i in [0, 2, 4])
        return (address + delta) & ((1 << 64) - 1) if start <= address < end else None

    def test_overlaps_keep_both_unaffected_sides(self):
        self.assertTrue(self.add(100, 100, 1000))
        self.assertTrue(self.add(120, 20, 9000))
        self.assertEqual([(r.start, r.end, r.host) for r in self.ranges[:self.map.count]],
                         [(100, 120, 1000), (120, 140, 9000), (140, 200, 1040)])
        words = self.table()
        for address, target in [(99,None),(100,1000),(119,1019),(120,9000),(139,9019),(140,1040),(199,1099),(200,None)]:
            self.assertEqual(self.lookup(words,address),target)

    def test_adjacent_ranges_merge_even_at_capacity(self):
        self.map.capacity = 1
        self.assertTrue(self.add(100, 100, 1000))
        self.assertTrue(self.add(200, 100, 1100))
        self.assertEqual(self.map.count, 1)
        self.assertEqual(self.lookup(self.table(),299),1199)

    def test_capacity_failure_is_atomic(self):
        self.map.capacity = 1
        self.assertTrue(self.add(100,100,1000))
        before = bytes(self.ranges)
        self.assertFalse(self.add(120,20,9000))
        self.assertEqual(bytes(self.ranges),before)
        self.assertEqual(self.map.count,1)

    def test_empty_and_high_addresses_with_negative_delta(self):
        words = self.table()
        self.assertEqual(len(words),8)
        self.assertEqual(words[7],1)
        self.assertIsNone(self.lookup(words,123))
        start = (1 << 40) + (1 << 32) - 16
        self.assertTrue(self.add(start,64,0x1000))
        words = self.table()
        for offset in range(64):
            self.assertEqual(self.lookup(words,start+offset),0x1000+offset)

    def test_wraparound_is_rejected(self):
        self.assertFalse(self.add((1<<64)-8,16,0))
        self.assertFalse(self.add(0,16,(1<<64)-8))
        self.assertFalse(self.add(0,0,0))
        self.assertEqual(self.map.count,0)

    def test_short_output_is_unchanged(self):
        self.assertTrue(self.add(100,10,1000))
        out = (c.c_uint32 * 16)(*([0xdeadbeef]*16))
        self.assertFalse(self.lib.o2n_gmem_write(c.byref(self.map),out,15))
        self.assertEqual(list(out),[0xdeadbeef]*16)

    def test_hint_collisions_and_partial_chunks(self):
        chunk = 1 << 21
        self.assertTrue(self.add(chunk,chunk,100*chunk))
        self.assertTrue(self.add(8193*chunk,chunk,200*chunk))
        words = self.table()
        hint = words[8+6]
        self.assertEqual(hint>>13,8193)
        self.assertEqual(hint&8191,2)
        self.assertEqual(self.lookup(words,chunk+16),100*chunk+16)
        self.assertEqual(self.lookup(words,8193*chunk+16),200*chunk+16)
        self.assertTrue(self.add(4*chunk+4,128,300*chunk))
        words = self.table()
        for slot in range(self.map.count+1):
            hint=words[slot*8+6]
            if hint:
                tag,index=hint>>13,hint&8191
                r=self.ranges[index-1]
                self.assertLessEqual(r.start,tag*chunk)
                self.assertGreaterEqual(r.end,(tag+1)*chunk)

    def test_random_insertions_match_byte_address_oracle(self):
        rng = random.Random(20261207)
        expected = {}
        for iteration in range(1000):
            start=rng.randrange(512);size=rng.randrange(1,100);host=rng.randrange(1<<32,1<<40)
            if self.add(start,size,host):
                for address in range(start,start+size):expected[address]=host+address-start
            words=self.table()
            for address in range(612):
                self.assertEqual(self.lookup(words,address),expected.get(address),(iteration,address))
            for left,right in zip(self.ranges[:self.map.count],self.ranges[1:self.map.count]):
                self.assertLessEqual(left.end,right.start)

    def build(self, pieces, capacity):
        lst = List()
        for start, size, host in pieces:
            if not self.lib.o2n_gmem_list_add(c.byref(lst), start, size, host):
                return None
        out = (Range * max(capacity, 1))()
        m = Map(out, 0, capacity)
        scratch = c.create_string_buffer(max(1, self.lib.o2n_gmem_build_scratch(lst.n)))
        needed = c.c_uint32()
        ok = self.lib.o2n_gmem_build(c.byref(m), c.byref(lst), scratch, c.byref(needed))
        return ok, needed.value, [(r.start, r.end, r.host) for r in out[:m.count]]

    def test_build_matches_one_by_one(self):
        rng = random.Random(20261208)
        for trial in range(400):
            n = rng.randrange(0, 60)
            span = rng.choice([200, 2000, 1 << 40])
            pieces = []
            for _ in range(n):
                start = rng.randrange(span)
                size = rng.randrange(1, 120) if span < 10000 else rng.randrange(1, 1 << 30)
                # contiguous hosts sometimes, so merges happen
                host = start + rng.choice([0, 0, 1 << 33, rng.randrange(1 << 40)])
                pieces.append((start, size, host))
            ref = (Range * 128)()
            m = Map(ref, 0, 127)
            for p in pieces:
                self.assertTrue(self.lib.o2n_gmem_add(c.byref(m), *p))
            want = [(r.start, r.end, r.host) for r in ref[:m.count]]
            ok, needed, got = self.build(pieces, 127)
            self.assertTrue(ok, trial)
            self.assertEqual(needed, len(want), trial)
            self.assertEqual(got, want, trial)

    def test_build_over_capacity_counts_what_it_needs(self):
        pieces = [(i * 100, 10, i * 100) for i in range(50)]
        ok, needed, got = self.build(pieces, 20)
        self.assertFalse(ok)
        self.assertEqual(needed, 50)
        self.assertEqual(got, [])
        ok, needed, got = self.build(pieces, 50)
        self.assertTrue(ok)
        self.assertEqual(len(got), 50)

    def test_build_rejects_like_add(self):
        lst = List()
        self.assertFalse(self.lib.o2n_gmem_list_add(c.byref(lst), 5, 0, 0))
        self.assertFalse(self.lib.o2n_gmem_list_add(c.byref(lst), (1 << 64) - 8, 16, 0))
        self.assertEqual(lst.n, 0)
        ok, needed, got = self.build([], 10)
        self.assertTrue(ok)
        self.assertEqual((needed, got), (0, []))


if __name__ == '__main__':
    unittest.main()
