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

Shaders with per-primitive outputs or shared memory of their own are not taken yet (mesh_info
says why).

The runtime's side, mirrored in src/runtime/nvn_dk.c (MESH_*):
  compute bindings: storage buffer MESH_SB_PARAM {first workgroup, groups, index base}, then
  MESH_SB_VTX the vertex words, MESH_SB_IDX the index words; the dispatch's workgroup g writes
  vertex (g * max_v + v) at (g * max_v + v) * words, and its max_p * verts indices at
  g * max_p * verts, each g * max_v + the vertex's number (0xffffffff for a primitive the
  workgroup did not output: the vertex shader puts it outside the clip volume).
  vertex shader: the same two buffers at the same bindings; vertex i reads index i.

Task shaders (+0x56 = 6; NVN2 BNSH programs hold them at stage pointer 7, the mesh shader at 8)
run first, as compute shaders of their own (wrap_task). A task's output area is its payload
(+0x5a bytes, the mesh shader's +0x5a too): a 16-byte header whose word at +4 is the number of
mesh workgroups it launches, then the data the mesh shader reads (it reads the same bytes as its
input, at INPUT; the header's word at +0 is its own number among the task's mesh workgroups). Each task workgroup t copies its payload to SB_PARAM's neighbour MESH_SB_VTX
(payload words a task apart: parameter 15), reserves its mesh workgroups with an atomic add to
parameter 12 and writes {t, k} for each, k its number among them, to MESH_SB_IDX. A mesh shader
with a task (+0x5e) reads them back (bindings SB_TPAY, SB_TMAP): its workgroup's {t, k}, then
t's payload into its input, k as its workgroup number. Task parameters: 0 first task workgroup,
2 most tasks, 3 the tasks of the draw (past the first), 12 mesh workgroups reserved (from 0),
13 zero, 14 most mesh workgroups, 15 payload words a task; words 12 and 13 are the mesh dispatch's
{count, first} (src/runtime/shaders/meshfix_csh.glsl). Mesh parameters, besides those above:
13 payload words a task, 14 tasks.

gpu_mesh_task_args (src/runtime/nvn_dk.c): with task parameter 1 set, the task wrapper also counts
its finished workgroups in task parameter 7 (from 0) against task parameter 4 (the workgroups
dispatched), and the last one writes what meshfix_csh.glsl would into the mesh parameter block,
bound at SB_TARGS: the runtime then runs no meshfix between the task and mesh dispatches.

gpu_mesh_indexed: with mesh parameter 7 bit 0 set, a mesh shader of 3 vertices a primitive writes
an unused primitive's indices as its workgroup's vertex 0 (a triangle of no area) instead of
0xffffffff, so the index words can be drawn as an index buffer with vertex_shader(i, indexed=True)
(o2n_meshbuild.py --indexed-vs; pack key vsi_key).
"""
import re
import struct

BLOCK = 32
INPUT = 0x10
C0_SSBO = {"ts": 0x670, "ms": 0x770}
STAGE_BANK = {"ts": 26, "ms": 26}  # c[25 + 1]: NVN2's second graphics stage (hull or mesh)
# Storage buffer bindings of the wrapper's own buffers (the translator numbers the game's from 0).
SB_PARAM, SB_VTX, SB_IDX = 13, 14, 15
SB_TPAY, SB_TMAP = 11, 12  # a task-fed mesh shader's: the tasks' payloads, each workgroup's {task, number}
SB_TARGS = 12  # a task shader's: the mesh parameter block, for gpu_mesh_task_args
TASK_COUNT_AT = 4  # the payload header word that holds the mesh workgroups a task launches
TASK_MAX_LAUNCH = 1024  # more from one task are taken as this many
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


def sph_lmem(sph):
    """Local memory per thread in bytes from an SPH (words 1 and 2, 24 bits each). The translator
    takes a compute shader's from the job ("lmem"), not from the SPH, and gives 16 bytes without it:
    13 of Ocarina of Time's mesh shaders use 64 to 9264."""
    w1, w2 = struct.unpack_from("<II", sph, 4)
    return (w1 & 0xffffff) | (w2 & 0xffffff) << 24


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
         "ilen": ilen, "lmem": sph_lmem(area[:SPH])}
    if i["task"] and i["payload"] < 16:
        return i, "a task's payload of %d bytes" % i["payload"]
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


def task_info(ctl, area):
    """A task shader's facts, or (None, why) when it is not taken. Its stage memory: the workgroup's
    number at 0, no input, then its output area from INPUT: the payload (+0x5a bytes, its header's
    word at +4 the mesh workgroups it launches), then 16 bytes for the 0x88 store (a mesh shader's
    primitive count; none seen in a task) and the wrapper's own word."""
    if stage_of(ctl) != "ts":
        return None, "not a task shader"
    threads, payload = struct.unpack_from("<2H", ctl, 0x58)
    ilen = struct.unpack_from("<I", ctl, 0x38)[0]
    i = {"threads": threads, "payload": payload, "ilen": ilen, "lmem": sph_lmem(area[:SPH])}
    if threads == 0 or threads > 1024:
        return i, "%d threads" % threads
    if payload < 16 or payload & 3:
        return i, "a payload of %d bytes" % payload
    if own_shared(area[:ilen]):
        return i, "it uses shared memory of its own"
    return i, None


def task_memory(i):
    """([workgroup, input, outputs, count word], shared memory bytes) of a task shader."""
    out = INPUT
    count = out + (i["payload"] + 15 & ~15)
    return [0, INPUT, out, count], count + 16


def wrap_task(glsl, i):
    """The translated task shader with the wrapper's main (module docstring): its workgroup's number
    set, the body, then its payload and launched mesh workgroups written out."""
    lay, size = task_memory(i)
    m = _SHARED.search(glsl)
    if not m:
        raise ValueError("no shared_memory array in the translated body")
    words = int(m[1])
    if words * 4 < size:
        raise ValueError("shared_memory holds %d words, the stage memory needs %d bytes" % (words, size))
    if len(_MAIN.findall(glsl)) != 1:
        raise ValueError("not one main() in the translated body")
    body = bound_loops(compact_raw(_MAIN.sub("void o2n_task_body()", glsl)))
    threads, pw = i["threads"], i["payload"] // 4
    out, base_at = lay[2] >> 2, (lay[3] >> 2) + 2
    return body + f"""
// Ounce2NX task wrapper (tools/shaders/o2n_mesh.py): a payload of {pw} words.
layout (binding = {SB_PARAM}, std430) buffer _o2n_tp {{ uint o2n_tp[]; }};
layout (binding = {SB_VTX}, std430) writeonly buffer _o2n_tpay {{ uint o2n_tpay[]; }};
layout (binding = {SB_IDX}, std430) writeonly buffer _o2n_tmap {{ uint o2n_tmap[]; }};
layout (binding = {SB_TARGS}, std430) buffer _o2n_ta {{ uint o2n_ta[]; }};

void main()
{{
    uint lid = gl_LocalInvocationID.x;
    uint t = gl_WorkGroupID.x;
    // A dispatch of no tasks runs one workgroup (meshfix_csh.glsl): it launches nothing.
    bool live = t < min(o2n_tp[3], o2n_tp[2]);
    for (uint i = lid; i < {words}u; i += {threads}u)
    {{
        shared_memory[i] = 0u;
    }}
    memoryBarrierShared();
    barrier();
    if (lid == 0u)
    {{
        shared_memory[0] = o2n_tp[0] + t;
    }}
    memoryBarrierShared();
    barrier();
    if (live)
    {{
        o2n_task_body();
    }}
    memoryBarrierShared();
    barrier();
    uint n = live ? min(shared_memory[{out + TASK_COUNT_AT // 4}], {TASK_MAX_LAUNCH}u) : 0u;
    if (lid == 0u)
    {{
        shared_memory[{base_at}] = n != 0u ? atomicAdd(o2n_tp[12], n) : 0u;
    }}
    memoryBarrierShared();
    barrier();
    if (n != 0u)
    {{
        uint base = shared_memory[{base_at}];
        uint stride = o2n_tp[15];
        for (uint w = lid; w < {pw}u; w += {threads}u)
        {{
            o2n_tpay[t * stride + w] = shared_memory[{out}u + w];
        }}
        uint cap = o2n_tp[14];
        for (uint k = lid; k < n; k += {threads}u)
        {{
            if (base + k < cap)
            {{
                o2n_tmap[2u * (base + k)] = t;
                o2n_tmap[2u * (base + k) + 1u] = k;
            }}
        }}
    }}
    // gpu_mesh_task_args: the last workgroup to finish writes the mesh dispatch's and draw's
    // arguments (meshfix_csh.glsl's). Its reservation came before its count (the barrier).
    if (o2n_tp[1] != 0u && lid == 0u)
    {{
        memoryBarrierBuffer();
        if (atomicAdd(o2n_tp[7], 1u) + 1u == max(o2n_tp[4], 1u))
        {{
            uint count = atomicAdd(o2n_tp[12], 0u);
            uint m = min(count, o2n_ta[2]);
            o2n_ta[0] = o2n_tp[13];
            o2n_ta[3] = count;
            o2n_ta[4] = max(m, 1u);
            o2n_ta[5] = 1u;
            o2n_ta[6] = 1u;
            o2n_ta[8] = m * o2n_ta[1];
            o2n_ta[9] = 1u;
            o2n_ta[10] = 0u;
            o2n_ta[11] = 0u;
            o2n_ta[12] = 0u;
            memoryBarrierBuffer();
        }}
    }}
}}
"""


def task_job(key, i, code_path, c1_path=None):
    """The translator job for a task shader's compute body."""
    lay, size = task_memory(i)
    j = {"key": key, "stage": "ts", "code": code_path, "local": [i["threads"], 1, 1], "shared": size,
         "lmem": i["lmem"], "stage_memory": lay, "c0_ssbo": C0_SSBO["ts"], "stage_bank": STAGE_BANK["ts"]}
    if c1_path:
        j["c1"] = c1_path
    return j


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
         "lmem": i["lmem"], "stage_memory": lay, "c0_ssbo": C0_SSBO["ms"], "stage_bank": STAGE_BANK["ms"]}
    if c1_path:
        j["c1"] = c1_path
    return j


def words_of(i):
    """Words of one vertex in the vertex buffer: the SPH's components, in its order."""
    return len(i["vertex"])


_MAIN = re.compile(r"^void main\(\)\s*$", re.M)
_SHARED = re.compile(r"^shared uint shared_memory\[(\d+)\];\s*$", re.M)
_LOCAL_SIZE = re.compile(r"^layout \(local_size_x = .*\) in;\s*$", re.M)
_DO_WHILE_END = re.compile(r"^(\s*)while \((.*)\);\s*$", re.M)
# The most loop iterations one invocation of a wrapped body runs, all its loops together. The
# translator writes every loop as do { } while (cond); the task shaders' longest walk a grid of at
# most 4096 cells (a 64 KiB uniform buffer of vec4s), the mesh shaders' are the 8-bit shared store's
# compare-and-swap retries. A loop bound read from memory that holds something else (a wrong
# binding, data not written yet) then ends there instead of running on and stopping the GPU (EVT97:
# the first task-fed mesh draw stopped it, no channel error, the command ring full behind it).
LOOP_MAX = 1 << 16


# The translator's raw global memory helpers (GlobalToStorage.TryGenerateRawStorageOp) end their
# search of the raw table with 13 unrolled steps of 8 statements, 0x1000 down to 1. The GLSL
# compiler inlines a helper at each of its calls: Ocarina of Time's mesh shader 3439aaa0 calls them
# 118 times and compiled to 542 KB (the largest, 267 calls, near 1 MB), against 13 to 30 KB for
# mesh shaders without them. EVT156 timed its mesh dispatches at about 3 ms each, three draws a
# frame. compact_raw_search writes each such search as a loop from the largest power of two at or
# below the table's last entry: the same entry (the last whose start is at or below the address),
# a trip count the compiler cannot know, so the loop is not unrolled again.
_RS_HEAD = re.compile(r"^(\s*)(temp_\d+) = 0 \+ 0x1000;$")
_RS_STEP = re.compile(
    r"^\s*(?P<c>temp_\d+) = (?P<prev>temp_\d+|0) \+ (?P<step>0x[0-9A-Fa-f]+|\d+);\n"
    r"\s*(?P<v>temp_\d+) = uint\((?P=c)\) <= (?P<tl>temp_\d+);\n"
    r"\s*(?P<e>temp_\d+) = \((?P=v) \? (?P=c) : 0\) \* 8;\n"
    r"\s*(?P<d>temp_\d+) = uintBitsToFloat\((?P<buf>\w+)\.data\[(?P=e) \+ 1\]\);\n"
    r"\s*(?P<lt>temp_\d+) = floatBitsToUint\((?P=d)\) < uint\((?P<ah>\w+)\);\n"
    r"\s*(?P<eq>temp_\d+) = floatBitsToInt\((?P=d)\) == (?P=ah);\n"
    r"\s*(?P<le>temp_\d+) = (?P=buf)\.data\[(?P=e) \+ 0\] <= uint\((?P<al>\w+)\);\n"
    r"\s*(?P<r>temp_\d+) = (?P=v) && \((?P=lt) \|\| (?P=eq) && (?P=le)\) \? (?P=c) : (?P=prev);$")
RS_STEPS = 13


def compact_raw_search(glsl):
    """(glsl, searches rewritten, searches seen): each unrolled raw table search (_RS_*) as a loop."""
    lines = glsl.split("\n")
    out, done, seen, i = [], 0, 0, 0
    while i < len(lines):
        h = _RS_HEAD.match(lines[i])
        if not h:
            out.append(lines[i])
            i += 1
            continue
        seen += 1
        prev, tl, buf, ah, al, ok = "0", None, None, None, None, True
        for s in range(RS_STEPS):
            m = _RS_STEP.match("\n".join(lines[i + 8 * s:i + 8 * s + 8]))
            if (not m or m["prev"] != prev or int(m["step"], 0) != 1 << (RS_STEPS - 1 - s) or
                    (tl and (m["tl"], m["buf"], m["ah"], m["al"]) != (tl, buf, ah, al))):
                ok = False
                break
            tl, buf, ah, al, prev = m["tl"], m["buf"], m["ah"], m["al"], m["r"]
        if not ok:
            out.append(lines[i])
            i += 1
            continue
        ind = h[1]
        out += [ind + "{",
                ind + "    // Ounce2NX (o2n_mesh.py compact_raw_search): the raw table search as a loop",
                ind + "    int o2n_rs_i = 0;",
                ind + "    uint o2n_rs_s = %s != 0u ? (1u << uint(findMSB(%s))) : 0u;" % (tl, tl),
                ind + "    for (; o2n_rs_s != 0u; o2n_rs_s >>= 1u)",
                ind + "    {",
                ind + "        int o2n_rs_c = o2n_rs_i + int(o2n_rs_s);",
                ind + "        bool o2n_rs_v = uint(o2n_rs_c) <= %s;" % tl,
                ind + "        int o2n_rs_e = (o2n_rs_v ? o2n_rs_c : 0) * 8;",
                ind + "        uint o2n_rs_h = %s.data[o2n_rs_e + 1];" % buf,
                ind + "        bool o2n_rs_b = o2n_rs_h < uint(%s) || o2n_rs_h == uint(%s) && %s.data[o2n_rs_e + 0] <= uint(%s);"
                % (ah, ah, buf, al),
                ind + "        o2n_rs_i = o2n_rs_v && o2n_rs_b ? o2n_rs_c : o2n_rs_i;",
                ind + "    }",
                ind + "    %s = o2n_rs_i;" % prev,
                ind + "}"]
        done += 1
        i += 8 * RS_STEPS
    return "\n".join(out), done, seen


# The same helpers first check the entry they chose last (gmem_last_N), whose 4 bounds words they
# read back from the table, then read its 2 delta words: two table reads in a row, each a trip to
# memory, before the load itself. cache_raw_entry keeps the chosen entry's 6 words in variables of
# the invocation, filled where the helper stores gmem_last_N, so the common case reads no table
# word. The table does not change during a draw or dispatch (the host binds one), so the words are
# the table's. The count word moves into the branch that searches, the only part that reads it.
_RC_LAST = re.compile(r"^    (temp_\d+) = uintBitsToFloat\((gmem_last_(\d+))\);$")
_RC_GLOBAL = re.compile(r"^uint gmem_last_(\d+) = uint\(0\);$")
_RC_WORDS = ("s0", "s1", "e0", "e1", "d0", "d1")


def _rc_helper(body):
    """The lines of one raw helper (between its braces) with the entry kept in variables, or None."""
    li = [i for i, l in enumerate(body) if _RC_LAST.match(l)]
    if len(li) != 1:
        return None
    a = li[0]
    t_last, n = _RC_LAST.match(body[a])[1], _RC_LAST.match(body[a])[3]
    m = re.match(r"^    (temp_\d+) = floatBitsToInt\(%s\) \* 8;$" % t_last, body[a + 1])
    if not m:
        return None
    t_ent = m[1]
    m = re.search(r"(\w+)\.data\[%s \+ 1\]" % t_ent, body[a + 2])
    if not m:
        return None
    tab = m[1]
    var = {k: "o2n_rl%s_%s" % (n, w) for k, w in enumerate(_RC_WORDS)}
    # the slow branch: the first "if (!((" after the prologue, to its closing brace
    s = next((i for i in range(a, len(body)) if body[i].startswith("    if (!((")), None)
    if s is None or body[s + 1] != "    {":
        return None
    e = next((i for i in range(s + 2, len(body)) if body[i] == "    }"), None)
    if e is None:
        return None
    out = list(body)
    # the prologue's 4 bounds words
    used = 0
    for i in range(a + 2, s + 1):
        for k in range(4):
            x = "%s.data[%s + %d]" % (tab, t_ent, k)
            used += out[i].count(x)
            out[i] = out[i].replace(x, var[k])
    if used != 4 or any(re.search(r"\b%s\b" % t_ent, out[i]) for i in range(a + 2, len(out))):
        return None
    # the store of the chosen entry: refill the variables
    st = [i for i in range(s, e) if re.match(r"^        gmem_last_%s = uint\((temp_\d+)\);$" % n, out[i])]
    if len(st) != 1:
        return None
    t_sel = re.match(r"^        gmem_last_%s = uint\((temp_\d+)\);$" % n, out[st[0]])[1]
    refill = ["        %s = %s.data[%s * 8 + %d];" % (var[k], tab, t_sel, k) for k in range(6)]
    # the later reads of the chosen entry: from the variables
    for i in range(st[0] + 1, len(out)):
        m = re.match(r"^\s*(temp_\d+) = %s \* 8;$" % t_sel, out[i])
        if not m:
            continue
        for j in range(i + 1, len(out)):
            for k in range(6):
                out[j] = out[j].replace("%s.data[%s + %d]" % (tab, m[1], k), var[k])
    if any(re.search(r"%s\.data\[temp_\d+ \+ [45]\]" % tab, l) for l in out):
        return None
    out[st[0] + 1:st[0] + 1] = refill
    # the count word and its two clamps, read only by the hint and the search: into the slow branch
    c = [i for i in range(a) if re.match(r"^    temp_\d+ = uintBitsToFloat\(%s\.data\[0 \+ 7\]\);$" % tab, out[i])]
    if len(c) == 1 and c[0] + 3 == a:
        names = [re.match(r"^    (temp_\d+) = ", out[c[0] + k])[1] for k in range(3)]
        tail = out[e + 7:]  # e moved down by the 6 refill lines; after the slow branch
        if not any(re.search(r"\b%s\b" % t, l) for t in names for l in tail):
            moved = ["    " + l for l in out[c[0]:c[0] + 3]]
            del out[c[0]:c[0] + 3]
            s -= 3
            out[s + 2:s + 2] = moved
    return out, n


def cache_raw_entry(glsl):
    """(glsl, helpers rewritten, helpers seen): each raw helper (LoadMultiRaw*) with its last entry
    kept in variables (_RC_*); the shader unchanged if any helper does not have the expected form."""
    lines = glsl.split("\n")
    out, ns, done, seen, i = [], set(), 0, 0, 0
    while i < len(lines):
        if re.match(r"^int LoadMultiRaw\w*\(int a0, int a1\)$", lines[i]) and i + 1 < len(lines) and lines[i + 1] == "{":
            j = lines.index("}", i + 2)
            seen += 1
            r = _rc_helper(lines[i + 2:j])
            if r is None:
                return glsl, 0, seen
            out += lines[i:i + 2] + r[0] + ["}"]
            ns.add(r[1])
            done += 1
            i = j + 1
            continue
        out.append(lines[i])
        i += 1
    if not done:
        return glsl, 0, seen
    res = []
    for l in out:
        res.append(l)
        m = _RC_GLOBAL.match(l)
        if m and m[1] in ns:
            res.append("uint " + ", ".join("o2n_rl%s_%s = 0u" % (m[1], w) for w in _RC_WORDS) + ";")
            ns.discard(m[1])
    if ns:
        return glsl, 0, seen
    return "\n".join(res), done, seen


def compact_raw(glsl):
    """The translated body with its raw helpers compacted (compact_raw_search, cache_raw_entry)."""
    return cache_raw_entry(compact_raw_search(glsl)[0])[0]


def bound_loops(glsl):
    """The translated body with every do-while loop bounded by LOOP_MAX iterations in all."""
    if len(_LOCAL_SIZE.findall(glsl)) != 1:
        raise ValueError("not one local_size layout in the translated body")
    glsl = _LOCAL_SIZE.sub(lambda m: m[0].rstrip() + "\n\nuint o2n_iters = 0u;", glsl)
    return _DO_WHILE_END.sub(lambda m: "%swhile ((%s) && ++o2n_iters < %du);" % (m[1], m[2], LOOP_MAX), glsl)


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
    body = bound_loops(compact_raw(_MAIN.sub("void o2n_mesh_body()", glsl)))
    nw, max_v, max_p, verts, threads = words_of(i), i["max_v"], i["max_p"], i["verts"], i["threads"]
    out, prim = lay[2] >> 2, lay[3]
    copies = "".join("            o2n_mv[o + %du] = shared_memory[b + %du];\n" % (k, k * BLOCK) for k in range(nw))
    if i["task"]:
        # Its task's payload into the input, its number among the task's mesh workgroups as its own.
        pw = i["payload"] // 4
        decl = (f"layout (binding = {SB_TPAY}, std430) readonly buffer _o2n_tpay {{ uint o2n_tpay[]; }};\n"
                f"layout (binding = {SB_TMAP}, std430) readonly buffer _o2n_tmap {{ uint o2n_tmap[]; }};\n")
        start = f"""    uint gi = o2n_mp[0] + gl_WorkGroupID.x;
    uint tt = 0u;
    uint kk = 0u;
    if (gi < min(o2n_mp[3], o2n_mp[2]))
    {{
        tt = min(o2n_tmap[2u * gi], max(o2n_mp[14], 1u) - 1u);
        kk = o2n_tmap[2u * gi + 1u];
    }}
    uint stride = o2n_mp[13];
    uint pw = min({pw}u, stride);
    for (uint w = lid; w < pw; w += {threads}u)
    {{
        // The header's word at +0 is the workgroup's number among its task's (a task writes +4,
        // the count, and its data from +0x10; all 360 of Ocarina of Time's task-fed mesh shaders
        // read +0, none their stage memory's word 0).
        shared_memory[{INPUT >> 2}u + w] = w == 0u ? kk : o2n_tpay[tt * stride + w];
    }}
    if (lid == 0u)
    {{
        shared_memory[0] = kk;
    }}
"""
    else:
        decl = ""
        start = """    if (lid == 0u)
    {
        shared_memory[0] = o2n_mp[0] + gl_WorkGroupID.x;
    }
"""
    return body + f"""
// Ounce2NX mesh wrapper (tools/shaders/o2n_mesh.py): {max_v} vertices of {nw} words, {max_p} primitives of {verts}{", fed by a task" if i["task"] else ""}.
layout (binding = {SB_PARAM}, std430) readonly buffer _o2n_mp {{ uint o2n_mp[]; }};
layout (binding = {SB_VTX}, std430) writeonly buffer _o2n_mv {{ uint o2n_mv[]; }};
layout (binding = {SB_IDX}, std430) writeonly buffer _o2n_mi {{ uint o2n_mi[]; }};
{decl}
void main()
{{
    uint lid = gl_LocalInvocationID.x;
    for (uint i = lid; i < {words}u; i += {threads}u)
    {{
        shared_memory[i] = 0u;
    }}
    memoryBarrierShared();
    barrier();
{start}    memoryBarrierShared();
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
    // gpu_mesh_indexed (module docstring): an unused triangle as one of no area.
    uint unused = {"(o2n_mp[7] & 1u) != 0u ? g * %du : " % max_v if verts == 3 else ""}0xffffffffu;
    for (uint n = lid; n < {max_p * verts}u; n += {threads}u)
    {{
        uint idx = unused;
        if (n < np * {verts}u)
        {{
            uint at = {prim + 4}u + n;
            idx = g * {max_v}u + min((shared_memory[at >> 2] >> ((at & 3u) * 8u)) & 0xffu, {max_v - 1}u);
        }}
        o2n_mi[g * {max_p * verts}u + n] = idx;
    }}
}}
"""


def vertex_shader(i, indexed=False):
    """The pass-through vertex shader: vertex gl_VertexID's index, then that vertex's words. Indexed
    (gpu_mesh_indexed, 3 vertices a primitive only): the draw's index buffer is the index words, so
    vertex gl_VertexID's words directly; the GPU's vertex cache then runs it once a vertex, not once
    an index."""
    if indexed and i["verts"] != 3:
        raise ValueError("an indexed pass-through vertex shader takes 3 vertices a primitive")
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
    if indexed:
        return f"""#version 450 core
// Ounce2NX mesh pass-through vertex shader, indexed (tools/shaders/o2n_mesh.py): {nw} words a vertex.
layout (binding = {SB_VTX}, std430) readonly buffer _o2n_mv {{ uint o2n_mv[]; }};
{decl}
void main()
{{
    uint b = uint(gl_VertexID) * {nw}u;
    gl_Position = vec4({", ".join(pos)});
{psiz}{sets}}}
"""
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


def vsi_key(key):
    """The pack key of a mesh shader's indexed pass-through vertex shader (include/o2n/nvn_pack.h
    O2N_PACK_MESH_VSI_XOR)."""
    return "%016x" % (int(key, 16) ^ MESH_VSI_XOR)


MESH_VSI_XOR = 0x6f326e6d65736869  # "o2nmeshi"
