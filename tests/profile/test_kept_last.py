"""The order in which a reclaim pass gives memory back (src/runtime/reclaim.c
pass): data finalized pools left goes last once the game made a pool over it
again, and only for a failed map that found under 1 MiB elsewhere."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]

STUBS = r"""
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
typedef uint64_t u64;
#define MIB (1ull << 20)
#define CHECK(x) do { if (!(x)) return __LINE__; } while (0)
#define PASS_SLOW_MS 20u
#define PASS_SLOW_LINES 128u
#define RECLAIM_MAX_PASS (512 * MIB)
#define RECLAIM_RESOURCE_SPARE 0
enum { RECLAIM_LIGHT_PAUSE_NS, RECLAIM_BG_PAUSE_NS, RECLAIM_PAUSE_NS, RECLAIM_LIGHT_GAP_NS,
       RECLAIM_BG_GAP_NS, RECLAIM_GAP_NS };
#define O2N_INFO_LONG(...) told(__VA_ARGS__)
static void told(const char *f, ...) { (void)f; }
static bool g_ready = true, g_own_on = true, hit;
static bool g_mark_pass;
static uint32_t g_busy, g_nruns;
static uint64_t g_run_bytes;
static const char *g_o2n_reclaim_step;
static struct { bool enabled; } g_o2n_commit = {true};
static struct { bool ignore_hold; uint64_t zram_gap_ns; } g_pace;
static struct { uint32_t n; } g_o2n_gb_keep = {1};
static struct { uint64_t chunks, queries; } g_scan;
static struct { uint64_t light_passes, urgent_passes, waited_passes, yielded, zr_rounds,
                zr_work_ns, passes, bytes, last_bytes; } g_stat;
static uint64_t zram_gives, kept_has;
static char order[16];
static void note(char c) { order[strlen(order)] = c; }
static u64 armGetSystemTick(void) { return 1; }
static u64 armTicksToNs(u64 t) { return t; }
static void mark(bool *d, const char *w) { (void)d; (void)w; }
static void prescan(uint64_t w) { (void)w; }
static void prescan_low(uint64_t w) { (void)w; }
static void o2n_nvn_kept_flush_ask(void) {}
static uint64_t resource_left(void) { return 1; }
static bool oom_hurry(bool b) { (void)b; return false; }
static void o2n_commit_oom_freed(void *c) { (void)c; }
static void svcSleepThread(uint64_t n) { (void)n; }
static bool o2n_nvn_kept_hit(void) { return hit; }
static bool o2n_zram_on(void) { return true; }
static void zram_pass(uint64_t w, uint64_t *g, uint64_t p, uint64_t gap, bool b, bool f)
{ (void)w; (void)p; (void)gap; (void)b; (void)f; note('z'); *g += zram_gives; }
static bool batch(uint32_t *next, uint64_t want, uint64_t *got, uint64_t p, int kept, int *more)
{
    (void)next; (void)p;
    note((char)('0' + kept));
    while (kept_has && *got < want) { kept_has -= MIB; *got += MIB; }
    *more = 0;
    return true;
}
"""

MAIN = r"""
static uint64_t run(bool background, bool failed, bool h, uint64_t z)
{
    memset(order, 0, sizeof(order));
    hit = h; zram_gives = z; kept_has = 46 * MIB; g_pace.ignore_hold = true;
    return pass(512 * MIB, background, false, failed, "test");
}
int main(void)
{
    /* The game never came back to it: before RAM compression, as before. */
    CHECK(run(true, false, false, 0) == 46 * MIB && !strcmp(order, "1z"));
    /* It did: a background pass neither gives it back nor pauses for it. */
    CHECK(run(true, false, true, 0) == 0 && !strcmp(order, "z"));
    /* A failed map that compression helped keeps it. */
    CHECK(run(false, true, true, 18 * MIB) == 18 * MIB && kept_has == 46 * MIB);
    /* Nothing else found: at most 16 MiB of it, after compression. */
    CHECK(run(false, true, true, 0) == 16 * MIB && !strcmp(order, "z2"));
    return 0;
}
"""


class KeptLast(unittest.TestCase):
    def test_order(self):
        src = (ROOT / "src/runtime/reclaim.c").read_text()
        body = src[src.index("static uint64_t ms_between"):src.index("void o2n_reclaim_tick(void)")]
        with tempfile.TemporaryDirectory() as d:
            c, exe = Path(d) / "t.c", Path(d) / "t.exe"
            c.write_text(STUBS + body + MAIN)
            subprocess.run([os.environ.get("CC", "gcc"), "-std=gnu11", "-Wall", "-Werror",
                            str(c), "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True, timeout=20)


if __name__ == "__main__":
    unittest.main()
