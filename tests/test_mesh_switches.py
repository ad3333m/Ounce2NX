"""The mesh wrappers' parts for gpu_mesh_task_args and gpu_mesh_indexed (tools/shaders/o2n_mesh.py)."""
from pathlib import Path
import re
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools/shaders'))
import o2n_mesh as om  # noqa: E402

# A translated body as the translator writes one: one local size, one shared_memory array, one main.
BODY='''#version 450
layout (local_size_x = 32, local_size_y = 1, local_size_z = 1) in;
shared uint shared_memory[%d];
void main()
{
    do
    {
        shared_memory[1] = shared_memory[1] + 1u;
    } while (shared_memory[1] < 4u);
}
'''


def task_info(payload=64, threads=32):
    return {'threads':threads,'payload':payload,'ilen':0,'lmem':0}


def mesh_info(verts=3, task=False):
    return {'threads':32,'payload':16 if task else 0,'isbe':0,'task':task,'verts':verts,'max_v':64,'max_p':126,
            'vertex':[(None,0),(None,1),(None,2),(None,3),(1,0),(1,1)],'primitive':[],'primitive_system':0,
            'ilen':0,'lmem':0}


def body_for(size):
    return BODY%((size+3)//4)


class TaskArgs(unittest.TestCase):
    def setUp(self):
        i=task_info()
        self.glsl=om.wrap_task(body_for(om.task_memory(i)[1]),i)

    def test_binds_the_mesh_parameters_at_their_own_binding(self):
        self.assertIn('layout (binding = %d, std430) buffer _o2n_ta'%om.SB_TARGS,self.glsl)
        # Not one the wrapper's other buffers or the game's (below SB_TPAY) use.
        self.assertNotIn(om.SB_TARGS,(om.SB_PARAM,om.SB_VTX,om.SB_IDX))
        self.assertGreaterEqual(om.SB_TARGS,om.SB_TPAY)

    def test_only_with_task_parameter_1_and_by_the_last_workgroup(self):
        at=self.glsl.index('o2n_tp[1] != 0u && lid == 0u')
        tail=self.glsl[at:]
        self.assertIn('atomicAdd(o2n_tp[7], 1u) + 1u == max(o2n_tp[4], 1u)',tail)
        self.assertLess(tail.index('memoryBarrierBuffer()'),tail.index('atomicAdd(o2n_tp[7]'))

    def test_writes_what_meshfix_writes(self):
        meshfix=(ROOT/'src/runtime/shaders/meshfix_csh.glsl').read_text()
        fix={int(k):v.strip() for k,v in re.findall(r'par\[(\d+)\] = ([^;]+);',meshfix)}
        ours={int(k):v.strip() for k,v in re.findall(r'o2n_ta\[(\d+)\] = ([^;]+);',self.glsl)}
        self.assertEqual(set(fix),set(ours)-{12})
        self.assertEqual(ours[12],'0u')  # an indexed indirect draw's first instance
        for k in (5,6,9,10,11):
            self.assertEqual(ours[k],fix[k])
        self.assertEqual(ours[4],'max(m, 1u)')
        self.assertEqual(ours[8],'m * o2n_ta[1]')

    def test_every_workgroup_reaches_the_count(self):
        # No return before the count: a workgroup that launches nothing still counts as finished.
        main=self.glsl[self.glsl.index('void main()'):]
        self.assertNotIn('return;',main[:main.index('o2n_tp[1] != 0u')])


class Indexed(unittest.TestCase):
    def wrapped(self,verts):
        i=mesh_info(verts)
        return om.wrap_compute(body_for(om.memory(i)[1]),i)

    def test_unused_triangles_have_no_area_only_when_asked(self):
        g=self.wrapped(3)
        self.assertIn('uint unused = (o2n_mp[7] & 1u) != 0u ? g * 64u : 0xffffffffu;',g)
        self.assertIn('uint idx = unused;',g)

    def test_points_and_lines_keep_the_old_marker(self):
        for verts in (1,2):
            g=self.wrapped(verts)
            self.assertIn('uint unused = 0xffffffffu;',g)
            self.assertNotIn('o2n_mp[7]',g)

    def test_indexed_vertex_shader_reads_its_own_vertex(self):
        i=mesh_info(3)
        vs=om.vertex_shader(i,indexed=True)
        self.assertIn('uint b = uint(gl_VertexID) * 6u;',vs)
        self.assertNotIn('o2n_mi',vs)
        plain=om.vertex_shader(i)
        self.assertIn('o2n_mi[gl_VertexID]',plain)
        with self.assertRaises(ValueError):
            om.vertex_shader(mesh_info(2),indexed=True)

    def test_keys_match_the_runtime(self):
        header=(ROOT/'include/o2n/nvn_pack.h').read_text()
        xor=int(re.search(r'O2N_PACK_MESH_VSI_XOR (0x[0-9a-f]+)ull',header)[1],16)
        self.assertEqual(xor,om.MESH_VSI_XOR)
        self.assertEqual(om.vsi_key('0123456789abcdef'),'%016x'%(0x0123456789abcdef^xor))
        self.assertNotEqual(om.vsi_key('0123456789abcdef'),om.vs_key('0123456789abcdef'))


if __name__=='__main__':unittest.main()
