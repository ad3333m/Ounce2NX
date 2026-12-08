"""The raw table and write log must reach the runtime's reserved bindings."""
import sys
from pathlib import Path
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools/host'))
import o2n_shpack as pack


class GmemBindings(unittest.TestCase):
    def test_table_and_write_log_survive_packing_for_every_stage(self):
        for stage in ['vs','hs','ds','gs','ps','cs']:
            with self.subTest(stage=stage):
                pairs,dropped=pack.storage(stage,[{'binding':3,'cb_slot':255,'cb_offset':0},
                                                   {'binding':4,'cb_slot':255,'cb_offset':1}])
                self.assertEqual(pairs,[(3,0x80),(4,0x81)])
                self.assertEqual(dropped,0)

    def test_out_of_range_raw_binding_fails_instead_of_becoming_unbound(self):
        with self.assertRaisesRegex(ValueError,'storage-buffer limit'):
            pack.storage('vs',[{'binding':16,'cb_slot':255,'cb_offset':0}])

    def test_standard_graphics_and_compute_bindings_keep_their_mapping(self):
        self.assertEqual(pack.storage('vs',[{'binding':0,'cb_slot':0,'cb_offset':68}]),([(0,0)],0))
        self.assertEqual(pack.storage('cs',[{'binding':2,'cb_slot':0,'cb_offset':132}]),([(2,0x40)],0))


if __name__=='__main__':unittest.main()
