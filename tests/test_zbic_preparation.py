"""NSO normalization invariants using synthetic modules only."""
import hashlib
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools/host'))
import o2n_zbic as zbic


class PreparationTests(unittest.TestCase):
    def module(self):
        data = bytearray(0x104)
        data[:4] = b'NSO0'
        data[0x100:0x104] = b'app\0'
        data[0x40:0x60] = bytes(range(32))
        struct.pack_into('<I', data, 12, 0xff)
        struct.pack_into('<II', data, 0x1c, 0x100, 0)  # module name offset
        struct.pack_into('<I', data, 0x2c, 4)           # module name size
        contents = [b'text' * 4, b'rodata' * 4, b'data' * 4]
        for i, plain in enumerate(contents):
            frame = b'ZBIC' + plain
            struct.pack_into('<III', data, 0x10 + 16 * i, len(data), i * 0x1000, len(plain))
            struct.pack_into('<I', data, 0x60 + 4 * i, len(frame))
            data[0xa0 + 32 * i:0xc0 + 32 * i] = hashlib.sha256(plain).digest()
            data.extend(frame)
        return bytes(data), contents

    @patch.object(zbic, 'decompress', side_effect=lambda data, size: data[4:])
    def test_plain_copy_preserves_identity_metadata_and_segment_hashes(self, decode):
        original, contents = self.module()
        result = zbic.normalize(original)
        self.assertEqual(struct.unpack_from('<I', result, 12)[0], 0x38)
        self.assertEqual(result[0x40:0x60], original[0x40:0x60])
        self.assertEqual(result[0xa0:0x100], original[0xa0:0x100])
        self.assertEqual(result[0x100:0x104], b'app\0')
        for i, plain in enumerate(contents):
            offset, memory, size = struct.unpack_from('<III', result, 0x10 + 16 * i)
            self.assertEqual(result[offset:offset + size], plain)
            self.assertEqual(memory, i * 0x1000)
            self.assertEqual(struct.unpack_from('<I', result, 0x60 + 4 * i)[0], size)
        self.assertEqual(decode.call_count, 3)
        self.assertEqual(zbic.normalize(result), result)

    @patch.object(zbic, 'decompress', return_value=b'bad!')
    def test_wrong_decoded_size_is_rejected(self, decode):
        original, _ = self.module()
        with self.assertRaisesRegex(ValueError, 'size mismatch'):
            zbic.normalize(original)

    @patch.object(zbic, 'decompress', side_effect=lambda data, size: b'x' * size)
    def test_wrong_decoded_hash_is_rejected(self, decode):
        original, _ = self.module()
        with self.assertRaisesRegex(ValueError, 'SHA-256 mismatch'):
            zbic.normalize(original)

    def test_segment_past_file_is_rejected_before_decoding(self):
        original, _ = self.module()
        data = bytearray(original)
        struct.pack_into('<I', data, 0x60, len(data))
        with self.assertRaisesRegex(ValueError, 'past the file'):
            zbic.normalize(data)

    def test_non_nso_is_returned_unchanged(self):
        self.assertEqual(zbic.normalize(b'META' + bytes(128)), b'META' + bytes(128))

    def test_truncated_nso_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'truncated'):
            zbic.normalize(b'NSO0')

    def test_unknown_flags_are_not_silently_dropped(self):
        original, _ = self.module()
        data = bytearray(original)
        struct.pack_into('<I', data, 12, 0x1ff)
        with self.assertRaisesRegex(ValueError, 'unknown NSO flags'):
            zbic.normalize(data)

    def test_decoder_rejects_wrong_signature(self):
        with self.assertRaisesRegex(ValueError, 'signature'):
            zbic.decompress(b'not-ZBIC', 32)


if __name__ == '__main__':
    unittest.main()
