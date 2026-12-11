#version 460
// gpu_mesh_cull (src/runtime/nvn_dk.c mesh_cull): after a mesh shader's
// workgroups wrote their vertices and indices (tools/shaders/o2n_mesh.py), a
// primitive with a vertex at an all-zero or not finite position is dropped
// before the draw: its indices become those of a primitive the workgroup did
// not output. The stage memory a mesh workgroup writes its vertices to starts
// zeroed, so an all-zero position is a vertex the workgroup did not write;
// the Switch 1 draws a triangle with such a vertex as a sliver from the
// screen's centre (EVT152: Zelda's ground cover, some of them NaN-coloured,
// which its bloom turned into white streaks).
//
// One workgroup a mesh workgroup (the mesh dispatch's own count). Parameters
// (words): 0 vertices a workgroup, 1 words a vertex, 2 the position's first
// word, 3 primitives a workgroup, 4 vertices a primitive, 5 what a dropped
// primitive's indices become (0xffffffff: the pass-through vertex shader's
// "not output"; otherwise the workgroup's vertex 0, a primitive of no area,
// for gpu_mesh_indexed's index buffer), 6 the mesh shader's counter slot.
// Counters (4 words a slot, in memory the GPU does not cache): word 1 counts
// primitives dropped for an all-zero vertex, word 2 those dropped for a
// vertex not finite. Only a thread that dropped one adds to them: EVT153 also
// counted every primitive checked, one atomic a thread on the same uncached
// word, some 16000 a frame, and its frames took 80 ms where EVT150's took 48.
layout(local_size_x = 32) in;
layout(binding = 0, std430) readonly buffer Cp { uint cp[]; };
layout(binding = 1, std430) readonly buffer Vtx { uint vtx[]; };
layout(binding = 2, std430) buffer Idx { uint idx[]; };
layout(binding = 3, std430) buffer Cnt { uint cnt[]; };

void main()
{
    uint mv = cp[0];
    uint nw = cp[1];
    uint pos = cp[2];
    uint mp = cp[3];
    uint vp = cp[4];
    uint gone = cp[5];
    uint slot = cp[6] * 4u;
    uint g = gl_WorkGroupID.x;
    uint zero = 0u;
    uint nonfinite = 0u;
    for (uint p = gl_LocalInvocationID.x; p < mp; p += 32u)
    {
        uint at = (g * mp + p) * vp;
        uint i0 = idx[at];
        if (i0 == 0xffffffffu)
        {
            continue;
        }
        bool same = vp > 1u;
        bool z = false;
        bool nf = false;
        for (uint k = 0u; k < vp; k++)
        {
            uint i = idx[at + k];
            same = same && i == i0;
            uint b = i * nw + pos;
            uvec4 w = uvec4(vtx[b], vtx[b + 1u], vtx[b + 2u], vtx[b + 3u]);
            z = z || ((w.x | w.y | w.z | w.w) & 0x7fffffffu) == 0u;
            nf = nf || any(equal(w & uvec4(0x7f800000u), uvec4(0x7f800000u)));
        }
        if (same || !(z || nf))
        {
            continue; // kept, or gpu_mesh_indexed's primitive the workgroup did not output
        }
        uint d = gone == 0xffffffffu ? gone : g * mv;
        for (uint k = 0u; k < vp; k++)
        {
            idx[at + k] = d;
        }
        if (nf)
        {
            nonfinite++;
        }
        else
        {
            zero++;
        }
    }
    if (zero != 0u)
    {
        atomicAdd(cnt[slot + 1u], zero);
    }
    if (nonfinite != 0u)
    {
        atomicAdd(cnt[slot + 2u], nonfinite);
    }
}
