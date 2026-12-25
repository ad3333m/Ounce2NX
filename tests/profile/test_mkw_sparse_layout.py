"""NVN sparse tile layouts, deko3d's sparse mip and layer arithmetic, and the
virtual pool's image ranges and shared nvmap handles.

Adapted from kbdfh98uv/Ounce2NX-MKW (MIT): tests/profile/test_mkw_sparse_layout.py
at commits 21460eb, 23f9700 and 8ffeb98. The Mario Kart World 1.0.0 cases
are the textures and query of its console log (virtual pools 527 and 528).
"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
DEKO = ROOT / "third_party/deko3d"


def between(source, start, end):
    beginning = source.index(start)
    return source[beginning:source.index(end, beginning)]


def run_case(directory, name, compiler, default, standard, *flags):
    exe = directory / "test"
    subprocess.run(
        [os.environ.get(compiler, default), f"-std={standard}", "-Wall", "-Wextra",
         "-Werror", *flags, f"-I{ROOT / 'include'}", str(directory / name), "-o", str(exe)],
        check=True,
    )
    subprocess.run([str(exe)], check=True)


class SparseLayout(unittest.TestCase):
    def test_copy_tile_rows(self):
        """Mario Kart World's ground: 8192x8192 in 512x512 tiles, 12 levels,
        layers of 0x1560000 bytes (levels 0-2 are 0x1500000, 3-4 0x50000)."""
        guest = r"""
#include <assert.h>
#include <string.h>
#include "o2n/nvn_vmap.h"
int main(void)
{
    O2nNvnSparseTileLayout t = {.levels = 5, .width = 512, .height = 512, .depth = 1};
    const uint64_t L = 0x1560000;
    uint64_t o, s;
#define ROW(lv, x, y, w, h, r) o2n_sparse_tile_row(&t, 8192, 8192, lv, L, x, y, w, h, r, &o, &s)
    assert(ROW(0, 0, 0, 8192, 8192, 15) && o == 0xF00000 && s == 0x100000);
    assert(!ROW(0, 0, 0, 8192, 8192, 16));
    assert(ROW(0, 512, 1024, 512, 512, 0) && o == 0x210000 && s == 0x10000);
    assert(!ROW(0, 512, 1024, 512, 512, 1));
    assert(ROW(0, 500, 500, 24, 24, 1) && o == 0x100000 && s == 0x20000);
    assert(ROW(3, 0, 0, 1024, 1024, 0) && o == 0x1500000 && s == 0x20000);
    assert(ROW(4, 0, 0, 512, 512, 0) && o == 0x1540000 && s == 0x10000);
    assert(ROW(5, 0, 0, 256, 256, 0) && o == 0x1550000 && s == 0x10000);
    assert(!ROW(5, 0, 0, 256, 256, 1) && !ROW(0, 0, 0, 0, 4, 0));
    /* The last level shares the small levels' page (nvn_dk.c copy_pages). */
    assert(ROW(11, 0, 0, 1, 1, 0) && o == 0x1550000 && s == 0x10000);
    /* BakeEmpty_BakeBounceLit's block: 0, 0, 0, 1; nothing past n. */
    uint8_t b[33];
    static const uint8_t k[16] = {0xfc, 0xfd, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, [14] = 0xff, 0xff};
    uint64_t a[5] = {[4] = 7};
    o2n_astc_black(a, 32);
    memcpy(b, a, 32);
    assert(!memcmp(b, k, 16) && !memcmp(b + 16, k, 16) && a[4] == 7);
    return 0;
}
"""
        common = (ROOT / "src/common/nvn_vmap.c").read_text()
        rows = common[common.index("bool o2n_sparse_tile_row("):]
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "t.c").write_text(guest.replace("int main", rows + "\nint main"))
            run_case(d, "t.c", "CC", "cc", "c11")

    def test_guest_queries(self):
        common = (ROOT / "src/common/nvn_vmap.c").read_text()
        state = (ROOT / "src/common/nvn_state.c").read_text()
        guest = r'''
#include <assert.h>
#include <string.h>
#include "o2n/nvn_fmt.h"
#include "o2n/nvn_vmap.h"

#define ONCE(...) ((void)0)
#define O2N_INFO(...) ((void)0)
#define o2n_memcpy memcpy

/* Formats 1..5 stand for deko3d formats 1..5: 4 bytes, BC6H-like (16 bytes
   per 4x4 block), ASTC 6x6-like (16 bytes), 2 bytes, Z16 (2 bytes). */
const O2nNvnFormat *o2n_nvn_format(uint32_t n) {
    static const O2nNvnFormat formats[] = {{.image = 1}, {.image = 2}, {.image = 3}, {.image = 4},
                                           {.image = 5}};
    return n >= 1 && n <= 5 ? &formats[n - 1] : NULL;
}

uint32_t o2n_dk_format_block(uint32_t f, uint32_t *w, uint32_t *h) {
    *w = *h = f == 2 ? 4 : f == 3 ? 6 : 1;
    return f == 1 ? 4 : f == 4 || f == 5 ? 2 : 16;
}
''' + between(common, "bool o2n_nvn_sparse_tiles(", "uint32_t o2n_vmap_check(") + between(
            state, "static void sparse_layout(", "static int nvnTextureGetDepth("
        ) + r'''
int main(void) {
    NvnTexBuilder b = {
        .flags = NVN_TEX_SPARSE, .target = NVN_TARGET_2D_ARRAY, .format = 2,
        .width = 8192, .height = 8192, .depth = 68, .levels = 14,
    };
    struct { uint32_t before; O2nNvnSparseTileLayout tile; uint32_t after; } result;
    memset(&result, 0xff, sizeof(result));
    nvnTextureBuilderGetSparseTileLayout(&b, &result.tile);
    const O2nNvnSparseTileLayout bc6h = {6, 256, 256, 1, {0}};
    assert(!memcmp(&result.tile, &bc6h, sizeof(bc6h)));
    assert(result.before == UINT32_MAX && result.after == UINT32_MAX);

    NvnTex tex = {
        .flags = b.flags, .target = b.target, .format = b.format,
        .width = b.width, .height = b.height, .depth = b.depth, .levels = b.levels,
    };
    nvnTextureGetSparseTileLayout(&tex, &result.tile);
    assert(!memcmp(&result.tile, &bc6h, sizeof(bc6h)));

    b.format = 3;
    b.width = b.height = 1024;
    nvnTextureBuilderGetSparseTileLayout(&b, &result.tile);
    assert(result.tile.levels == 2 && result.tile.width == 384 &&
           result.tile.height == 384 && result.tile.depth == 1);
    b.width = b.height = 128;
    nvnTextureBuilderGetSparseTileLayout(&b, &result.tile);
    assert(result.tile.levels == 0 && result.tile.width == 384);
    b.flags |= NVN_TEX_LINEAR;
    nvnTextureBuilderGetSparseTileLayout(&b, &result.tile);
    assert(!result.tile.levels && !result.tile.width);

    /* Not sparse: no tiles, as before. */
    b.flags = 0;
    b.width = b.height = 1024;
    nvnTextureBuilderGetSparseTileLayout(&b, &result.tile);
    assert(!result.tile.levels && !result.tile.width && !result.tile.depth);

    /* 3D and buffer textures have no sparse layout here. */
    b.flags = NVN_TEX_SPARSE;
    b.target = NVN_TARGET_3D;
    nvnTextureBuilderGetSparseTileLayout(&b, &result.tile);
    assert(!result.tile.levels && !result.tile.width);

    b.target = NVN_TARGET_2D_MULTISAMPLE;
    b.format = 4;
    b.width = 128;
    b.height = 64;
    b.levels = 1;
    b.samples = 4;
    nvnTextureBuilderGetSparseTileLayout(&b, &result.tile);
    assert(result.tile.levels == 1 && result.tile.width == 128 && result.tile.height == 64);

    b.has_layout = 1;
    b.layout[0] = 3;
    b.layout[1] = 5; /* in conflict with the 64 KiB tile */
    nvnTextureBuilderGetSparseTileLayout(&b, &result.tile);
    assert(!result.tile.width);

    /* Mario Kart World 1.0.0 (console log): its sparse depth arrays in
       virtual pools 527 and 528, format 0x32 (Z16), flags 0x28, target 4.
       Z16 tiles are 256x128; the levels at least that big are tiled. */
    NvnTexBuilder z = {
        .flags = 0x28, .target = NVN_TARGET_2D_ARRAY, .format = 5,
        .width = 512, .height = 512, .depth = 101, .levels = 4,
    };
    uint32_t tw, th;
    assert(o2n_nvn_sparse_tiles(z.flags, z.target, z.format, z.width, z.height, z.levels,
                                z.samples, NULL, &result.tile, &tw, &th));
    assert(result.tile.levels == 2 && result.tile.width == 256 && result.tile.height == 128 &&
           result.tile.depth == 1 && tw == 3 && th == 4);
    z.width = z.height = 256;
    z.depth = 401;
    z.levels = 3;
    nvnTextureBuilderGetSparseTileLayout(&z, &result.tile);
    assert(result.tile.levels == 1 && result.tile.width == 256 && result.tile.height == 128);
    /* Every level the game reads a per-level tile table for exists: its
       first level needs at least one tiled level (main+0x5b57a4). */
    z.width = z.height = 3072;
    z.levels = 2;
    z.format = 1;
    nvnTextureBuilderGetSparseTileLayout(&z, &result.tile);
    assert(result.tile.levels == 2 && result.tile.width == 128 && result.tile.height == 128);
    return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "guest.c").write_text(guest)
            run_case(d, "guest.c", "CC", "cc", "c11")

    def test_maxwell_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            out = d / "dk.cpp"
            subprocess.run(
                ["patch", "--fuzz=0", "-s", "-o", str(out),
                 str(DEKO / "source/dk_image.cpp"),
                 str(DEKO / "o2n-deko3d-sparse-layout.patch")],
                check=True,
            )
            source = out.read_text()
            layout = r'''
#include <cassert>
#include <cstdint>
using u64 = uint64_t;
#define O2N_DK_SPARSE (1u << 30)
struct DkImageLayout {
    uint32_t m_flags{}, m_dimensions[3]{};
    unsigned m_bytesPerBlock{}, m_bytesPerBlockLog2{}, m_blockW{}, m_blockH{};
    unsigned m_tileW{}, m_tileH{}, m_tileD{}, m_dimsPerLayer{2};
    unsigned m_samplesX{1}, m_samplesY{1}, m_stride{}, m_hasLayers{}, m_mipLevels{};
    uint64_t m_layerSize{}, m_storageSize{}, m_alignment{};
    uint64_t calcLevelOffset(unsigned level) const;
};
''' + between(source, "\tconstexpr uint8_t adjustTileSize(", "\tconstexpr uint64_t alignLayerSize(")
            layout += between(
                source, "uint64_t DkImageLayout::calcLevelOffset(", "void ImageInfo::fromImageView("
            ) + between(source, 'extern "C" void o2n_dk_sparse_layout(', "uint64_t dkImageLayoutGetSize(")
            layout += r'''
int main() {
    DkImageLayout texture;
    texture.m_dimensions[0] = texture.m_dimensions[1] = 1024;
    texture.m_dimensions[2] = 3;
    texture.m_hasLayers = 1;
    texture.m_mipLevels = 3;
    texture.m_bytesPerBlock = 16;
    texture.m_bytesPerBlockLog2 = 4;
    texture.m_blockW = texture.m_blockH = 6;
    texture.m_tileH = 3;
    o2n_dk_sparse_layout(&texture, 4, 2);
    assert(texture.calcLevelOffset(1) == 0x90000);
    assert(texture.calcLevelOffset(2) == 0xd0000);
    assert(texture.calcLevelOffset(3) == 0xdb000);
    assert(texture.m_layerSize == 0xe0000 && texture.m_storageSize == 0x2a0000);
    assert(texture.m_alignment == 0x10000);

    texture.m_dimensions[0] = texture.m_dimensions[1] = 8192;
    texture.m_dimensions[2] = 68;
    texture.m_blockW = texture.m_blockH = 4;
    texture.m_mipLevels = 14;
    o2n_dk_sparse_layout(&texture, 4, 6);
    assert(texture.m_storageSize > (1ull << 32));
    assert(texture.m_storageSize == texture.m_layerSize * 68);

    /* Mario Kart World 1.0.0's Z16 array (pool 527): 512x512, 4 levels,
       101 layers, tiles of 2^3 x 2^4 GOBs (256x128 texels), 2 tiled levels.
       Level 0 is 2x4 tiles, level 1 1x2; each tile 64 KiB, so the tiled
       levels start on tiles and a game's tile at (x, y) of a level is one
       64 KiB page of the image. */
    DkImageLayout z;
    z.m_dimensions[0] = z.m_dimensions[1] = 512;
    z.m_dimensions[2] = 101;
    z.m_hasLayers = 1;
    z.m_mipLevels = 4;
    z.m_bytesPerBlock = 2;
    z.m_bytesPerBlockLog2 = 1;
    z.m_blockW = z.m_blockH = 1;
    z.m_tileH = 4;
    o2n_dk_sparse_layout(&z, 3, 2);
    assert(z.calcLevelOffset(1) == 8 * 0x10000);
    assert(z.calcLevelOffset(2) == 10 * 0x10000);
    assert(z.m_layerSize % 0x10000 == 0 && z.m_layerSize >= 11 * 0x10000);
    assert(z.m_storageSize == z.m_layerSize * 101 && z.m_alignment == 0x10000);
}
'''
            (d / "layout.cpp").write_text(layout)
            run_case(d, "layout.cpp", "CXX", "c++", "c++17")

    def test_virtual_image_ranges_keep_kinds_and_roll_back(self):
        vpool = (ROOT / "src/runtime/nvn_vpool.c").read_text()
        code = r'''
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include "o2n/nvn_vmap.h"
static void o2n_nvn_vpool_pitch(uint32_t slot) { (void)slot; }
typedef uint32_t Result;
typedef uint64_t iova_t;
typedef uint32_t NvKind;
enum { NvKind_Generic_16BX2 = 0xfe, NvKind_Z16 = 1, NvKind_S8Z24 = 0x11,
       NvKind_S8 = 0x2a, NvKind_Z24S8 = 0x46, NvKind_ZF32 = 0x7b,
       NvKind_ZF32_X24S8 = 0xc3, KIND_PITCH = 0, KIND_GENERIC = 0xfe };
#define R_FAILED(rc) ((rc) != 0)
#define R_SUCCEEDED(rc) ((rc) == 0)
#define ONCE(...) ((void)0)
#define O2N_ERR(...) ((void)0)
#define O2N_INFO(...) ((void)0)
static const Result k_fail = 7;
static int address_space;
static void *g_as = &address_space;
typedef struct { uint32_t flags; uint64_t gpu; } NvnPoolHost;
static bool o2n_nvn_pool_gpu_uncached(uint32_t flags) { return flags & 0x10; }
static bool affordable = true;
static bool sparse_affordable(uint32_t slot, uint64_t span, const char *what, uint32_t kind) {
    (void)slot; (void)span; (void)what; (void)kind;
    return affordable;
}
''' + between(vpool, "static const NvKind k_image_kind", "static NvAddressSpace *g_as;").replace(
            "NvMap map;", "uint32_t map;"
        ) + r'''
static uint64_t next_base = 0x50000000, fail_map;
static uint64_t unmapped[4], freed;
static unsigned maps, modifications, unmaps, plain;
static NvKind last_kind;

static uint32_t nvMapGetHandle(const uint32_t *map) { return *map; }
static Result nvAddressSpaceMapFixed(void *as, uint32_t handle, bool cached, NvKind kind,
                                     uint64_t gpu) {
    assert(as == g_as && handle && cached && kind == KIND_GENERIC);
    maps++;
    return gpu == fail_map ? 17 : 0;
}
static Result nvAddressSpaceModify(void *as, uint64_t gpu, uint64_t off, uint64_t size, NvKind kind) {
    assert(as == g_as && gpu && !off && size == O2N_VMAP_PAGE);
    modifications++;
    last_kind = kind;
    return 0;
}
static void unmap_at(uint64_t gpu) { assert(unmaps < 4); unmapped[unmaps++] = gpu; }
static Result nvAddressSpaceAlloc(void *as, bool sparse, uint64_t size, iova_t *out) {
    assert(as == g_as && size == 0x40000);
    plain += !sparse;
    *out = next_base;
    next_base += 0x40000;
    return 0;
}
static Result nvAddressSpaceFree(void *as, uint64_t addr, uint64_t size) {
    assert(as == g_as && size == 0x40000);
    freed = addr;
    return 0;
}
''' + between(vpool, "static Result xmap_run(", "static bool run_room(") + between(
            vpool, "static bool xrange(", "/* deko3d makes an image"
        ) + r'''
int main(void) {
    VpMap maps_owned[2] = {{.map = 7}, {.map = 9}};
    VpRun runs[2] = {
        {.r = {.voff = 0, .size = O2N_VMAP_PAGE}, .map = &maps_owned[0]},
        {.r = {.voff = O2N_VMAP_PAGE, .size = O2N_VMAP_PAGE}, .map = &maps_owned[1]},
    };
    struct NvnVPool vp = {.span = 0x40000, .sparse = true, .run = runs};
    NvnPoolHost pool = {.gpu = 0x40000000};
    /* Images made before any page is mapped get their ranges at once (a
       sparse texture before its tiles). */
    uint64_t generic = tex_gpu(1, &pool, &vp, 0, KIND_GENERIC);
    uint64_t depth16 = tex_gpu(1, &pool, &vp, 0, NvKind_Z16);
    assert(generic == 0x50000000 && depth16 == 0x50040000 && !maps && !modifications);
    assert(tex_gpu(1, &pool, &vp, O2N_VMAP_PAGE, KIND_PITCH) == 0x40010000);
    assert(!tex_gpu(1, &pool, &vp, 0, 0x33)); /* no such image kind */

    /* A run mapped later gets every range's kind. */
    vp.n = 2;
    assert(!xmap_run(1, &pool, &vp, &runs[0], 0));
    assert(!xmap_run(1, &pool, &vp, &runs[0], 1));
    assert(maps == 2 && modifications == 1 && last_kind == NvKind_Z16);
    assert(runs[0].xmap[0] && runs[0].xmap[1]);
    assert(tex_gpu(1, &pool, &vp, 0, NvKind_Z16) == depth16 && maps == 2);

    /* A new range maps the runs there; a failure takes it all back. */
    fail_map = next_base + O2N_VMAP_PAGE;
    assert(!tex_gpu(1, &pool, &vp, 0, NvKind_Z24S8));
    assert(unmaps == 1 && unmapped[0] == 0x50080000 && freed == unmapped[0]);
    assert(runs[0].xmap[0] && runs[0].xmap[1] && !runs[0].xmap[4] && !vp.xgpu[4]);

    fail_map = 0;
    assert(tex_gpu(1, &pool, &vp, 0, NvKind_Z24S8) == 0x500c0000);
    assert(last_kind == NvKind_Z24S8 && runs[0].xmap[4] && runs[1].xmap[4]);
    assert(tex_gpu(1, &pool, &vp, 0, NvKind_Z16) == depth16);
    assert(!plain);

    /* The GPU driver short of memory: the range is plain. */
    affordable = false;
    assert(tex_gpu(1, &pool, &vp, 0, NvKind_ZF32) == 0x50100000 && plain == 1);
    return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "aliases.c").write_text(code)
            run_case(d, "aliases.c", "CC", "cc", "c11", "-Wno-unused-parameter")

    def test_exact_physical_handle_lifetime(self):
        vpool = (ROOT / "src/runtime/nvn_vpool.c").read_text()
        code = r'''
#include <assert.h>
#include <stdint.h>
#include <stdlib.h>
#include "o2n/nvn_vmap.h"
typedef uint32_t Result;
typedef uint32_t u32;
typedef uint32_t NvMap;
#define R_FAILED(rc) ((rc) != 0)
#define MAKERESULT(m, d) ((m) | (d) << 9)
#define Module_Libnx 345
#define LibnxError_OutOfMemory 2
#define NvKind_Pitch 0
static unsigned creates, closes;
static Result fail;
static Result nvMapCreate(NvMap *m, void *cpu, u32 size, u32 align, int kind, bool cached) {
    (void)cpu; (void)size; (void)align; (void)kind; (void)cached;
    if (fail) return fail;
    *m = ++creates;
    return 0;
}
static void nvMapClose(NvMap *m) { assert(*m); closes++; *m = 0; }
''' + between(vpool, "typedef struct VpMap {", "typedef struct {\n    O2nVmapRun r;") + between(
            vpool, "static VpMap *g_vp_maps;", "/* A sparse range costs"
        ) + r'''
int main(void) {
    /* Pool 529 + 0x10000 mapped into many tiles (the 1.0.0 log): one handle. */
    O2nVmapRun a = {.pslot = 529, .poff = 0x10000, .size = 0x10000};
    O2nVmapRun b = a;
    b.voff = 0x400000;
    VpMap *x, *y, *z, *w;
    assert(!vp_map_acquire(&a, NULL, false, &x));
    assert(!vp_map_acquire(&b, NULL, false, &y));
    assert(x == y && x->refs == 2 && creates == 1 && g_vp_map_reused == 1);
    b.poff += 0x10000;
    assert(!vp_map_acquire(&b, NULL, false, &z));
    assert(z != x && creates == 2);
    b = a; b.pslot++;
    assert(!vp_map_acquire(&b, NULL, false, &w));
    assert(w != x && creates == 3 && g_vp_map_live == 3);
    vp_map_release(x);
    assert(!closes && y->refs == 1);
    vp_map_release(y);
    vp_map_release(z);
    vp_map_release(w);
    assert(closes == 3 && !g_vp_map_live && !g_vp_maps);
    fail = 0x235c;
    assert(vp_map_acquire(&a, NULL, false, &x) == fail && !x && !g_vp_maps);
    return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "handles.c").write_text(code)
            run_case(d, "handles.c", "CC", "cc", "c11")

    def test_sparse_ranges_only_while_the_driver_affords_them(self):
        vpool = (ROOT / "src/runtime/nvn_vpool.c").read_text()
        code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#define O2N_ERR(...) ((void)0)
static uint32_t free_bytes, status_rc;
static uint32_t o2n_nv_status(uint32_t sizes[4], uint32_t *err) {
    sizes[0] = free_bytes; sizes[1] = sizes[2] = sizes[3] = 0; *err = 0;
    return status_rc;
}
''' + between(vpool, "#define SPARSE_KIB_PER_MIB", "/* --- deko3d's address space") + r'''
int main(void) {
    /* 24 MiB left: 1 GiB costs 1 MiB, with 4 MiB kept. */
    free_bytes = 24u << 20;
    assert(sparse_affordable(1, 1ull << 30, "own", 0));
    assert(sparse_affordable(1, 20ull << 30, "own", 0));    /* 20 + 4 <= 24 */
    assert(!sparse_affordable(1, 21ull << 30, "image", 1)); /* 21 + 4 > 24 */
    free_bytes = 4u << 20;
    assert(!sparse_affordable(1, 1ull << 20, "own", 0));
    status_rc = 1; /* not known: sparse, as before */
    assert(sparse_affordable(1, 64ull << 30, "own", 0));
    return 0;
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "afford.c").write_text(code)
            run_case(d, "afford.c", "CC", "cc", "c11", "-Wno-unused-parameter")


if __name__ == "__main__":
    unittest.main()
