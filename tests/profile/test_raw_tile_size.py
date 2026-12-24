"""Which uncompressed textures count as ground tiles (nvn.c raw_tile_size): the
sizes come from a Mario Kart World capture."""
from pathlib import Path
import re

SRC = (Path(__file__).resolve().parents[2] / "src/runtime/nvn.c").read_text(encoding="utf-8")
body = re.search(r"static bool raw_tile_size\(.*?\n}\n", SRC, re.S).group()
assert "in = w - 4;" in body and "return w == h && in >= 64 && !(in & (in - 1));" in body


def tile(w, h):
    n = w - 4
    return w == h and n >= 64 and not n & (n - 1)


assert all(tile(n, n) for n in (68, 260, 516))
for w, h in ((128, 128), (256, 256), (64, 64), (768, 432), (384, 216), (94, 94), (8, 8), (4, 4),
             (1, 1), (512, 512), (2048, 2048), (28, 16), (24, 636), (260, 68)):
    assert not tile(w, h), (w, h)
assert "raw_tile_size(t->width, t->height)" in SRC
print("OK")
