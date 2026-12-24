"""memory_game_budget_mib's sums (include/o2n/membudget.h)."""
from pathlib import Path
import os
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SRC = r"""
#include <assert.h>
#include "o2n/membudget.h"
#define M (1ull << 20)
int main(void)
{
    const uint64_t t = 9933 * M, u = 5000 * M, b = 896 * M;
    assert(o2n_budget_used(t, u, 900 * M, 0) == u);     /* no budget */
    assert(o2n_budget_used(t, u, 295 * M, b) == u);     /* still starting */
    assert(t - o2n_budget_used(t, u, 768 * M, b) == 128 * M);
    assert(o2n_budget_used(t, u, 896 * M, b) == t);     /* none free */
    assert(o2n_budget_used(t, u, 940 * M, b) == t);     /* never past the total */
    assert(o2n_budget_used(t, t - M, 600 * M, b) == t - M); /* less is free already */
    return 0;
}
"""
with tempfile.TemporaryDirectory() as d:
    c = Path(d) / "t.c"
    c.write_text(SRC, encoding="utf-8")
    subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-Wall", "-Wextra", "-Werror",
                    "-I", str(ROOT / "include"), str(c), "-o", str(Path(d) / "t")], check=True)
    subprocess.run([str(Path(d) / "t")], check=True)
print("OK")
