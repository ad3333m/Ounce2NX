"""The table of storage converted from the Switch 2 tiling (nvn.c g_raw_init).

Built from nvn.c's own source: early textures must stay in the table while a
long Mario Kart World run's worth of others is noted (one that is lost has its
data exchanged back when the game makes the texture again)."""
from pathlib import Path
import os
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
NVN = (ROOT / "src/runtime/nvn.c").read_text(encoding="utf-8")


def cut(start, end):
    a = NVN.index(start)
    return NVN[a:NVN.index(end, a) + len(end)]


SRC = "\n".join([
    "#include <assert.h>\n#include <stdbool.h>\n#include <stdint.h>\n#include <stdio.h>\n"
    "#include <stdlib.h>\n#include <string.h>",
    "static uint64_t g_raw_init_lost;",
    cut("#define RAW_PROBES 2u", "} RawMark;"),
    cut("#define RAW_INIT_MAX", "static uint32_t g_raw_init_stamp;"),
    cut("static uint32_t raw_init_slot(", "\n}\n"),
    cut("static void raw_init_note(", "\n}\n"),
    r"""
static bool held(uint64_t cpu)
{
    for (uint32_t k = 0; k < RAW_INIT_WAYS; k++) {
        if (g_raw_init[raw_init_slot(cpu, k)].cpu == cpu) {
            return true;
        }
    }
    return false;
}
int main(void)
{
    /* 61064 inits converted in a run of four races; the first 28125 are the
       ones the game loads by its title screen. */
    enum { ALL = 61064, FIRST = 28125 };
    static uint64_t at[ALL];
    const RawMark m = {.sig = 1};
    uint64_t a = 0x2189cd2000ull;
    uint32_t lost_title = 0, lost_end = 0;
    srand(1);
    for (uint32_t i = 0; i < ALL; i++) {
        at[i] = a;
        a += 512u * (1u + (uint32_t)rand() % 64u);
        raw_init_note(at[i], 512, 0, &m, false);
        for (uint32_t k = 0; i == FIRST - 1 && k < FIRST; k++) {
            lost_title += !held(at[k]);
        }
    }
    for (uint32_t k = 0; k < FIRST; k++) {
        lost_end += !held(at[k]);
    }
    printf("of the first %d: %u lost at the title screen, %u at the end\n", FIRST, lost_title,
           lost_end);
    fflush(stdout);
    assert(!g_raw_init_lost && !lost_title && !lost_end);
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
