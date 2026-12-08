"""Execute the backend-independent GPU table lifetime code under sanitizers."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which('cc'), 'host C compiler required')
class GmemLifetime(unittest.TestCase):
    def test_fences_allocation_failures_and_independent_queues(self):
        with tempfile.TemporaryDirectory() as directory:
            binary=Path(directory)/'gmem-lifetime'
            subprocess.run(['cc','-O1','-g','-fsanitize=address,undefined','-fno-omit-frame-pointer',
                            '-I',str(ROOT/'include'),str(ROOT/'tests/gmem_cache_lifetime.c'),
                            str(ROOT/'src/common/gmem_cache.c'),str(ROOT/'src/common/util.c'),
                            '-o',str(binary)],check=True)
            result=subprocess.run([str(binary)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertIn('independent queues passed',result.stdout)


if __name__=='__main__':unittest.main()
