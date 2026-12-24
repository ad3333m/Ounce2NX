"""A ground tile made where a candidate nothing converted lies (nvn.c raw_add).

Built from nvn.c's own source: the new tile must be converted (raw_init runs
for it), and only then: not over one converted at its init that still holds,
nor over one a flush converted part of. A finalized pool leaves nothing."""
from pathlib import Path
import os
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
NVN = (ROOT / "src/runtime/nvn.c").read_text(encoding="utf-8")


def cut(start, end="\n}\n"):
    a = NVN.index(start)
    return NVN[a:NVN.index(end, a) + len(end)]


SRC = "\n".join([
    r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#define NVN_TARGET_BUFFER 9
#define NVN_POOL_MAGIC 7u
#define NVN_POOL_CPU_NO_ACCESS 1u
#define NVN_TEX_LINEAR 1u
#define NVN_TEX_LINEAR_RENDER_TARGET 2u
#define NVN_TEX_COMPRESSIBLE 4u
#define NVN_TEX_DISPLAY 8u
#define NVN_MAX_POOLS 64u
#define RAW_MAX 4096u
typedef int O2nSpin;
#define O2N_SPIN_INIT 0
#define o2n_spin_lock(l) (void)(l)
#define o2n_spin_unlock(l) (void)(l)
typedef struct { uint32_t magic, slot, flags; uint8_t *mem; } NvnPool;
typedef struct { const NvnPool *pool; int64_t off; uint64_t storage_size, gpu;
                 uint32_t slot, flags; int target; } NvnTex;
typedef struct { uint8_t raw; } NvnTexHost;
static NvnTexHost g_h[16384];
static NvnTexHost *nvn_tex_host(uint32_t s) { return &g_h[s]; }
""",
    cut("#define RAW_PROBES 2u", "} RawMark;"),
    cut("typedef struct {\n    uint32_t slot, pool_slot;", "} RawTex;"),
    cut("static RawTex g_raw[RAW_MAX];", "static uint16_t g_raw_in_pool[NVN_MAX_POOLS + 1];"),
    "static uint64_t g_raw_made, g_raw_full, g_raw_alias, g_raw_taken, g_raw_taken_idle,"
    " g_raw_pool_gone;",
    cut("static uint32_t raw_pool_ix("),
    cut("static void raw_remove("),
    "static bool g_holds;\nstatic bool raw_intact(const NvnPool *p, const RawTex *o)\n"
    "{ (void)p; (void)o; return g_holds; }",
    cut("static bool raw_add(const NvnTex *t"),
    cut("static void raw_pool_gone(uint32_t pool_slot)"),
    r"""
int main(void)
{
    static uint8_t mem[4096];
    NvnPool p = {NVN_POOL_MAGIC, 3, 0, mem};
    NvnTex a = {&p, 512, 1024, 0, 1, 0, 0}, b = a;
    b.slot = 2;
    assert(raw_add(&a, false, 0));
    assert(!raw_add(&b, false, 0));                     /* not converted at init: a's alias */
    assert(raw_add(&b, true, 0) && g_raw_taken_idle == 1); /* a converted nothing */
    assert(g_raw_n == 1 && g_raw[0].slot == 2 && !g_h[1].raw && g_h[2].raw);
    g_raw[0].at_init = true;                            /* b converted, as raw_init does */
    g_raw[0].lo = g_raw[0].off;
    g_raw[0].hi = g_raw[0].end;
    g_holds = true;
    assert(!raw_add(&a, true, 0));                      /* b's data still there */
    g_holds = false;
    assert(raw_add(&a, true, 0) && g_raw_taken_idle == 1); /* new data over b's */
    g_raw[0].hi = g_raw[0].off + 128;                   /* a flush converted part of a */
    g_raw[0].lo = g_raw[0].off;
    assert(!raw_add(&b, true, 0));
    raw_pool_gone(4);
    assert(g_raw_n == 1);
    raw_pool_gone(3);
    assert(!g_raw_n && !g_raw_in_pool[3] && g_raw_pool_gone == 1);
    return 0;
}
"""])
with tempfile.TemporaryDirectory() as d:
    c = Path(d) / "t.c"
    c.write_text(SRC, encoding="utf-8")
    subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-Wall", "-Wextra", "-Werror",
                    str(c), "-o", str(Path(d) / "t")], check=True)
    subprocess.run([str(Path(d) / "t")], check=True)
print("OK")
