"""Compiler integration checks: global ops must survive and retain 64-bit addresses."""
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
UAM = Path(os.environ.get('O2N_TEST_UAM', ROOT / 'external/bin/o2n-uam'))


@unittest.skipUnless(UAM.is_file(), 'build the patched uam first')
class UamGlobal(unittest.TestCase):
    def compile(self, source, stage='comp'):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            glsl, tgsi, binary = directory / 'shader.glsl', directory / 'shader.tgsi', directory / 'shader.dksh'
            glsl.write_text(source)
            result = subprocess.run([str(UAM), '-s', stage, '-t', str(tgsi), '-o', str(binary), str(glsl)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertGreater(binary.stat().st_size, 0x100)
            return tgsi.read_text(), binary.read_bytes()

    def test_loads_stores_and_atomics_reach_global_memory(self):
        source = '''#version 450 core
layout(local_size_x=1) in;
layout(std430,binding=0) buffer Data { uvec2 address; uint result; uint value; } t;
void main() {
  uvec4 a=o2nGlobalLoad4(t.address);
  uvec3 b=o2nGlobalLoad3(t.address);
  uvec2 c=o2nGlobalLoad2(t.address);
  uint v=o2nGlobalLoad(t.address)+a.x+a.y+a.z+a.w+b.x+b.y+b.z+c.x+c.y;
  o2nGlobalStore(t.address,t.value);
  v+=o2nGlobalAtomicAdd(t.address,t.value);
  v+=o2nGlobalAtomicAnd(t.address,t.value);
  v+=o2nGlobalAtomicOr(t.address,t.value);
  v+=o2nGlobalAtomicXor(t.address,t.value);
  v+=o2nGlobalAtomicMinU(t.address,t.value);
  v+=o2nGlobalAtomicMaxU(t.address,t.value);
  v+=uint(o2nGlobalAtomicMinS(t.address,int(t.value)));
  v+=uint(o2nGlobalAtomicMaxS(t.address,int(t.value)));
  v+=o2nGlobalAtomicExchange(t.address,t.value);
  v+=o2nGlobalAtomicCompSwap(t.address,t.value,v);
  t.result=v;
}
'''
        tgsi, _ = self.compile(source)
        self.assertRegex(tgsi, r'DCL MEMORY\[\d+\], GLOBAL')
        for op in ['LOAD', 'STORE', 'ATOMUADD', 'ATOMAND', 'ATOMOR', 'ATOMXOR',
                   'ATOMUMIN', 'ATOMUMAX', 'ATOMIMIN', 'ATOMIMAX', 'ATOMXCHG', 'ATOMCAS']:
            lines = [line for line in tgsi.splitlines() if re.search(r'\b' + op + r'\b', line) and 'MEMORY[' in line]
            self.assertTrue(lines, (op, tgsi))
        self.assertRegex(tgsi, r'LOAD TEMP\[\d+\](?:\.xyzw)?, MEMORY\[')

    def test_graphics_stages_can_read_global_memory(self):
        for stage in ['vert', 'frag']:
            with self.subTest(stage=stage):
                output = 'gl_Position' if stage == 'vert' else 'color'
                prefix = '' if stage == 'vert' else 'layout(location=0) out vec4 color;\n'
                tgsi, _ = self.compile('''#version 450 core
layout(std430,binding=0) buffer Data { uvec2 address; } t;
''' + prefix + 'void main(){' + output + '=vec4(float(o2nGlobalLoad(t.address)));}', stage)
                self.assertRegex(tgsi, r'DCL MEMORY\[\d+\], GLOBAL')
                self.assertRegex(tgsi, r'LOAD .*MEMORY\[')

    def test_high_address_word_changes_machine_code(self):
        source = '''#version 450 core
layout(local_size_x=1) in;
layout(std430,binding=0) buffer Data { uint result; } t;
void main(){t.result=o2nGlobalLoad(uvec2(4096u,HIGH_WORD));}
'''
        first_tgsi, first = self.compile(source.replace('HIGH_WORD', '1u'))
        second_tgsi, second = self.compile(source.replace('HIGH_WORD', '2u'))
        self.assertRegex(first_tgsi, r'LOAD .*MEMORY\[')
        self.assertRegex(second_tgsi, r'LOAD .*MEMORY\[')
        self.assertNotEqual(first, second, 'high 32 bits were discarded by code generation')


if __name__ == '__main__':
    unittest.main()
