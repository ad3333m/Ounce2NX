"""The order of a ground tile's picture told by its contents (nvn.c raw_tile_order):
a smooth picture reads as the X1's order, exchanged as the Switch 2's, flat as neither."""
from pathlib import Path
import os
import subprocess
import tempfile

NVN = (Path(__file__).resolve().parents[2] / "src/runtime/nvn.c").read_text(encoding="utf-8")
a = NVN.index("static int raw_tile_order(")
SRC = "#include <assert.h>\n#include <stdint.h>\n#include <string.h>\n" + NVN[a:NVN.index("\n}\n", a) + 3] + r"""
int main(void)
{
    static uint8_t t[0x25200], tmp[32];
    assert(raw_tile_order(t, sizeof(t)) == 0);
    for (uint32_t i = 0; i < sizeof(t); i += 2) {
        uint32_t u = i / 128, b = i % 128;
        uint32_t x = (b & 14) / 2 + (b & 32 ? 8 : 0) + u % 16 * 16;
        uint32_t y = (b & 16 ? 1 : 0) + (b & 64 ? 2 : 0) + u / 16 * 4;
        uint16_t v = (uint16_t)(x * 9 + y * 5 + x * y / 7);
        memcpy(t + i, &v, 2);
    }
    assert(raw_tile_order(t, sizeof(t)) == -1);
    for (uint32_t i = 0; i < sizeof(t); i += 128) {
        memcpy(tmp, t + i + 32, 32);
        memcpy(t + i + 32, t + i + 64, 32);
        memcpy(t + i + 64, tmp, 32);
    }
    assert(raw_tile_order(t, sizeof(t)) == 1);
    return 0;
}
"""
with tempfile.TemporaryDirectory() as d:
    c = Path(d) / "t.c"
    c.write_text(SRC, encoding="utf-8")
    subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-Wall", "-Wextra", "-Werror",
                    str(c), "-o", str(Path(d) / "t")], check=True)
    subprocess.run([str(Path(d) / "t")], check=True)
print("OK")
