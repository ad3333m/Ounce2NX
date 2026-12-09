"""NVN2 mesh shaders on the Switch 1: a compute shader and a pass-through vertex shader.

The Switch 1's Maxwell has no mesh shaders. A mesh shader (NVN2 control section +0x56 = 7) is
translated as a compute shader with its stage memory in shared memory (the translator's
QueryAmpereStageMemory, as nxnative's dmsh_meshstage.py lays it out), and wrapped here: after
its body, the workgroup copies its vertices to a vertex buffer and its primitives' indices to an
index buffer. The runtime (src/runtime/nvn_dk.c, mesh draws) dispatches it, then draws the
indices with the pass-through vertex shader written here, which reads each index and then that
vertex's attributes, with the game's pixel shader.

Layout and control section fields are those of nxnative's dm/gfx/tools/dmsh_meshstage.py
(MIT, Copyright (c) 2026 seedds; see LICENSE-nxnative.txt here):
  control +0x56 stage (6 task, 7 mesh), +0x58 u16 threads, +0x5a u16 payload bytes, +0x5c u16
  non-skew (0xb8) ISBE bytes, +0x5e has a task, +0x5f vertices per primitive (0: 3), +0x60 u16
  most vertices, +0x62 u16 most primitives, +0x64 u32 the per-primitive SPH's offset in the code
  area when +0x68 bit 7.
  stage memory (all zero at the start): word 0 the workgroup's number; 0x10 the input (a task's
  payload); then the attributes, in blocks of 32 vertices (a component 0x80 bytes, a word per
  vertex), then blocks of 32 primitives; the primitive count in the top byte of the word at
  prim, index bytes from prim + 4.

Shaders with a task, per-primitive outputs or shared memory of their own are not taken yet
(mesh_info says why).

The runtime's side, mirrored in src/runtime/nvn_dk.c (MESH_*):
  compute bindings: storage buffer MESH_SB_PARAM {first workgroup, groups, index base}, then
  MESH_SB_VTX the vertex words, MESH_SB_IDX the index words; the dispatch's workgroup g writes
  vertex (g * max_v + v) at (g * max_v + v) * words, and its max_p * verts indices at
  g * max_p * verts, each g * max_v + the vertex's number (0xffffffff for a primitive the
  workgroup did not output: the vertex shader puts it outside the clip volume).
  vertex shader: the same two buffers at the same bindings; vertex i reads index i.
"""
import re
import struct

BLOCK = 32
INPUT = 0x10
C0_SSBO = {"ts": 0x670, "ms": 0x770}
STAGE_BANK = {"ts": 26, "ms": 26}  # c[25 + 1]: NVN2's second graphics stage (hull or mesh)
# Storage buffer bindings of the wrapper's own buffers (the translator numbers the game's from 0).
SB_PARAM, SB_VTX, SB_IDX = 13, 14, 15
SPH = 0x80


def stage_of(ctl):
    return {6: "ts", 7: "ms"}.get(ctl[0x56]) if len(ctl) > 0x56 else None


def sph_outputs(sph):
    """The components an SPH's OMAP enables, in the attribute area's order: ('psiz', 0) for the
    point size (byte 0x35 bit 3), (None, c) for the position's (byte 0x35 bits 4..7), then
    (n, c) for generic attribute n's (bytes 0x36 on, a nibble an attribute)."""
    out = ([("psiz", 0)] if sph[0x35] >> 3 & 1 else []) + [(None, c) for c in range(4) if sph[0x35] >> (4 + c) & 1]
    for n in range(32):
        out += [(n, c) for c in range(4) if sph[0x36 + n // 2] >> (4 * (n % 2) + c) & 1]
    return out


def blocks_of(n):
    return (max(n, 1) + BLOCK - 1) // BLOCK


def own_shared(code):
    """Whether the instructions use shared memory of their own (LDS, STS, ATOMS)."""
    return any(struct.unpack_from("<H", code, o)[0] & 0xfff in (0x984, 0x388, 0x988, 0x38c, 0x98c, 0xf8c)
               for o in range(SPH, len(code) - 15, 16))


def mesh_info(ctl, area):
    """The mesh shader's facts, or (None, why) when it is not taken."""
    if stage_of(ctl) != "ms":
        return None, "not a mesh shader"
    threads, payload, isbe = struct.unpack_from("<3H", ctl, 0x58)
    max_v, max_p = struct.unpack_from("<2H", ctl, 0x60)
    verts = ctl[0x5f] or 3
    ilen = struct.unpack_from("<I", ctl, 0x38)[0]
    at = struct.unpack_from("<I", ctl, 0x64)[0] if ctl[0x68] & 0x80 else 0
    i = {"threads": threads, "payload": payload, "isbe": isbe, "task": bool(ctl[0x5e]), "verts": verts,
         "max_v": max_v, "max_p": max_p, "vertex": sph_outputs(area[:SPH]),
         "primitive": sph_outputs(area[at:at + SPH]) if at else [],
         "primitive_system": (area[at + 0x34] | (area[at + 0x35] & 0xf) << 8) if at else 0,
         "ilen": ilen}
    if i["task"]:
        return i, "it has a task shader"
    if i["primitive"] or i["primitive_system"]:
        return i, "it has per-primitive outputs"
    if verts not in (1, 2, 3):
        return i, "%d vertices a primitive" % verts
    if threads == 0 or threads > 1024:
        return i, "%d threads" % threads
    if own_shared(area[:ilen]):
        return i, "it uses shared memory of its own"
    if not any(n is None for n, _ in i["vertex"]):
        return i, "its SPH enables no position"
    return i, None


def memory(i):
    """([workgroup, input, outputs, primitive bytes, AoS start, components, AoS bytes], shared memory bytes)."""
    out = INPUT + (i["payload"] + 15 & ~15)
    nv = len(i["vertex"])
    vb, pb = blocks_of(i["max_v"]), blocks_of(i["max_p"])
    soa = max(vb * nv, 1) * BLOCK * 4
    prim = out + soa + (i["isbe"] + 3 & ~3)
    size = prim + (4 + i["verts"] * pb * BLOCK + 3 & ~3)
    return [0, INPUT, out, prim, out + soa, nv, i["max_v"] * 4 * nv], size + 15 & ~15


def job(key, i, code_path, c1_path=None):
    """The translator job for the mesh shader's compute body (code_path: the code area's instructions after the SPH)."""
    lay, size = memory(i)
    j = {"key": key, "stage": "ms", "code": code_path, "local": [i["threads"], 1, 1], "shared": size,
         "lmem": 0, "stage_memory": lay, "c0_ssbo": C0_SSBO["ms"], "stage_bank": STAGE_BANK["ms"]}
    if c1_path:
        j["c1"] = c1_path
    return j


def words_of(i):
    """Words of one vertex in the vertex buffer: the SPH's components, in its order."""
    return len(i["vertex"])


_MAIN = re.compile(r"^void main\(\)\s*$", re.M)
_SHARED = re.compile(r"^shared uint shared_memory\[(\d+)\];\s*$", re.M)


def wrap_compute(glsl, i):
    """The translated body (a compute shader whose main is the mesh shader's) with the wrapper's main:
    the stage memory zeroed and the workgroup's number set, the body, then the vertices and indices
    copied out (module docstring)."""
    lay, size = memory(i)
    m = _SHARED.search(glsl)
    if not m:
        raise ValueError("no shared_memory array in the translated body")
    words = int(m[1])
    if words * 4 < size:
        raise ValueError("shared_memory holds %d words, the stage memory needs %d bytes" % (words, size))
    if len(_MAIN.findall(glsl)) != 1:
        raise ValueError("not one main() in the translated body")
    body = _MAIN.sub("void o2n_mesh_body()", glsl)
    nw, max_v, max_p, verts, threads = words_of(i), i["max_v"], i["max_p"], i["verts"], i["threads"]
    out, prim = lay[2] >> 2, lay[3]
    copies = "".join("            o2n_mv[o + %du] = shared_memory[b + %du];\n" % (k, k * BLOCK) for k in range(nw))
    return body + f"""
// Ounce2NX mesh wrapper (tools/shaders/o2n_mesh.py): {max_v} vertices of {nw} words, {max_p} primitives of {verts}.
layout (binding = {SB_PARAM}, std430) readonly buffer _o2n_mp {{ uint o2n_mp[]; }};
layout (binding = {SB_VTX}, std430) writeonly buffer _o2n_mv {{ uint o2n_mv[]; }};
layout (binding = {SB_IDX}, std430) writeonly buffer _o2n_mi {{ uint o2n_mi[]; }};

void main()
{{
    uint lid = gl_LocalInvocationID.x;
    for (uint i = lid; i < {words}u; i += {threads}u)
    {{
        shared_memory[i] = 0u;
    }}
    memoryBarrierShared();
    barrier();
    if (lid == 0u)
    {{
        shared_memory[0] = o2n_mp[0] + gl_WorkGroupID.x;
    }}
    memoryBarrierShared();
    barrier();
    o2n_mesh_body();
    memoryBarrierShared();
    barrier();
    uint g = gl_WorkGroupID.x;
    for (uint v = lid; v < {max_v}u; v += {threads}u)
    {{
        uint o = (g * {max_v}u + v) * {nw}u;
        uint b = {out}u + (v >> 5) * {nw * BLOCK}u + (v & 31u);
{copies}    }}
    uint np = min(shared_memory[{prim >> 2}] >> 24, {max_p}u);
    for (uint n = lid; n < {max_p * verts}u; n += {threads}u)
    {{
        uint idx = 0xffffffffu;
        if (n < np * {verts}u)
        {{
            uint at = {prim + 4}u + n;
            idx = g * {max_v}u + min((shared_memory[at >> 2] >> ((at & 3u) * 8u)) & 0xffu, {max_v - 1}u);
        }}
        o2n_mi[g * {max_p * verts}u + n] = idx;
    }}
}}
"""


def vertex_shader(i):
    """The pass-through vertex shader: vertex gl_VertexID's index, then that vertex's words."""
    nw = words_of(i)
    comps = i["vertex"]
    pos = ["uintBitsToFloat(o2n_mv[b + %du])" % comps.index((None, c)) if (None, c) in comps else ("1.0" if c == 3 else "0.0")
           for c in range(4)]
    attrs = sorted(set(n for n, _ in comps if isinstance(n, int)))
    decl = "".join("layout (location = %d) out vec4 o2n_a%d;\n" % (n, n) for n in attrs)
    sets = ""
    for n in attrs:
        v = ["uintBitsToFloat(o2n_mv[b + %du])" % comps.index((n, c)) if (n, c) in comps else ("1.0" if c == 3 else "0.0")
             for c in range(4)]
        sets += "    o2n_a%d = vec4(%s);\n" % (n, ", ".join(v))
    psiz = ("    gl_PointSize = uintBitsToFloat(o2n_mv[b + %du]);\n" % comps.index(("psiz", 0))) if ("psiz", 0) in comps else ""
    return f"""#version 450 core
// Ounce2NX mesh pass-through vertex shader (tools/shaders/o2n_mesh.py): {nw} words a vertex.
layout (binding = {SB_VTX}, std430) readonly buffer _o2n_mv {{ uint o2n_mv[]; }};
layout (binding = {SB_IDX}, std430) readonly buffer _o2n_mi {{ uint o2n_mi[]; }};
{decl}
void main()
{{
    uint i = o2n_mi[gl_VertexID];
    if (i == 0xffffffffu)
    {{
        // a primitive the workgroup did not output: outside the clip volume (a triangle of it has no area)
        gl_Position = vec4(2.0, 2.0, 0.0, 1.0);
        return;
    }}
    uint b = i * {nw}u;
    gl_Position = vec4({", ".join(pos)});
{psiz}{sets}}}
"""


def vs_key(key):
    """The pack key of a mesh shader's pass-through vertex shader (src/runtime/nvn_dk.c MESH_VS_KEY)."""
    return "%016x" % (int(key, 16) ^ MESH_VS_XOR)


MESH_VS_XOR = 0x6f326e6d65736876  # "o2nmeshv"
