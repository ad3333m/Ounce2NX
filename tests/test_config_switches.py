"""Read the engine switches' game.ini keys (o2n/config.h) with the runtime's own parser, under sanitizers."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which('cc'), 'host C compiler required')
class ConfigSwitches(unittest.TestCase):
    def test_defaults_values_and_bad_lines(self):
        with tempfile.TemporaryDirectory() as directory:
            binary=Path(directory)/'config_switches'
            # config.c and what it links to (patch and peek lines, upscalers, bisect keys, the log).
            sources=['config','util','pgate','upscale','bisect','patch','peek','log']
            subprocess.run(['cc','-O1','-g','-fsanitize=address,undefined','-fno-omit-frame-pointer',
                            '-I',str(ROOT/'include'),str(ROOT/'tests/config_switches.c')]+
                           [str(ROOT/'src/common'/(s+'.c')) for s in sources]+['-o',str(binary)],check=True)
            result=subprocess.run([str(binary),directory],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertIn('config switches passed',result.stdout)


if __name__=='__main__':unittest.main()
