"""Level copies between block-compressed textures of two sizes (o2n/levelshift.h)."""
from pathlib import Path
import os
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SRC = r"""
#include <assert.h>
#include "o2n/levelshift.h"
int main(void)
{
    uint32_t n = 0;
    /* Mario Kart World: a 256 placeholder into its 8192 ground sheet. */
    assert(o2n_level_shift(256, 256, 9, 8192, 8192, 12, 0, &n) == O2N_LS_SHIFT && n == 5);
    assert(o2n_level_shift(256, 256, 9, 8192, 8192, 12, 6, &n) == O2N_LS_SHIFT);
    /* past the sheet's last level: left out, not put over level 7 and 8 */
    assert(o2n_level_shift(256, 256, 9, 8192, 8192, 12, 7, &n) == O2N_LS_DROP);
    assert(o2n_level_shift(256, 256, 9, 8192, 8192, 12, 8, &n) == O2N_LS_DROP);
    /* a level the source does not have; one size; a first level with no place */
    assert(o2n_level_shift(256, 256, 3, 8192, 8192, 12, 3, &n) == O2N_LS_DROP);
    assert(o2n_level_shift(8192, 8192, 12, 8192, 8192, 12, 7, &n) == O2N_LS_ASIS);
    assert(o2n_level_shift(256, 256, 1, 8192, 8192, 1, 0, &n) == O2N_LS_ASIS);
    return 0;
}
"""
with tempfile.TemporaryDirectory() as d:
    c = Path(d) / "t.c"
    c.write_text(SRC)
    subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-Wall", "-Wextra", "-Werror",
                    f"-I{ROOT / 'include'}", str(c), "-o", str(Path(d) / "t")], check=True)
    subprocess.run([str(Path(d) / "t")], check=True)
print("OK")
