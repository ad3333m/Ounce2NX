#include "o2n/nvn_vmap.h"

#include <deko3d.h>

#include "o2n/nvn_abi.h"
#include "o2n/nvn_fmt.h"

/* GPU page kinds (libnx nvidia/types.h NvKind; the same values here so this
   file needs no libnx). */
#define KIND_PITCH 0x00u
#define KIND_Z16 0x01u
#define KIND_S8 0x2au
#define KIND_Z24S8 0x46u
#define KIND_ZF32 0x7bu
#define KIND_ZF32_X24S8 0xc3u
#define KIND_GENERIC_16BX2 0xfeu

/* One 64 KiB sparse tile is a row of 512-byte GOBs one block high: 2^tw
   GOBs wide and 2^th GOBs high, tw + th = 7, which gives the standard
   sparse shapes (256x256 texels at 1 byte per block, 256x128 at 2, 128x128
   at 4, 128x64 at 8, 64x64 at 16; block-compressed formats in blocks). A
   level is tiled while it holds at least one whole tile; the smaller ones
   are the mip tail. The automatic heights are the NVN layouts nxnative
   measured (56cb4558, docs/reference/rendering.md). Ported from
   kbdfh98uv/Ounce2NX-MKW (MIT), commit 21460eb. */
bool o2n_nvn_sparse_tiles(uint32_t flags, uint32_t target, uint32_t format, int32_t width,
                          int32_t height, int32_t levels, int32_t samples, const uint8_t *layout,
                          O2nNvnSparseTileLayout *out, uint32_t *tile_w, uint32_t *tile_h)
{
    *out = (O2nNvnSparseTileLayout){0};
    *tile_w = *tile_h = 0;
    if (!(flags & NVN_TEX_SPARSE) || (flags & (NVN_TEX_LINEAR | NVN_TEX_LINEAR_RENDER_TARGET)) ||
        width <= 0 || height <= 0 || levels > 16) {
        return false;
    }
    switch (target) {
    case NVN_TARGET_2D:
    case NVN_TARGET_2D_ARRAY:
    case NVN_TARGET_2D_MULTISAMPLE:
    case NVN_TARGET_2D_MULTISAMPLE_ARRAY:
    case NVN_TARGET_RECTANGLE:
    case NVN_TARGET_CUBEMAP:
    case NVN_TARGET_CUBEMAP_ARRAY:
        break;
    default:
        return false;
    }
    const O2nNvnFormat *f = o2n_nvn_format(format);
    uint32_t bw = 1, bh = 1;
    uint32_t bpb = f && f->image ? o2n_dk_format_block(f->image, &bw, &bh) : 0;
    if (!bpb || bpb > 16 || (bpb & (bpb - 1)) ||
        (samples > 1 && samples != 2 && samples != 4 && samples != 8)) {
        return false;
    }
    uint32_t th = layout ? layout[0] & 0xfu : bpb == 1 ? 5u : bpb <= 4 ? 4u : 3u;
    if (th > 5 || (layout && (layout[0] >> 4))) {
        return false;
    }
    uint32_t tw = 7 - th;
    if (layout && (layout[1] & 0xfu) && (layout[1] & 0xfu) != tw) {
        return false;
    }
    uint32_t sx = samples == 8 ? 4 : samples >= 2 ? 2 : 1;
    uint32_t sy = samples >= 4 ? 2 : 1;
    uint32_t cols = (64u << tw) / bpb, rows = 8u << th;
    out->width = (int32_t)(cols * bw / sx);
    out->height = (int32_t)(rows * bh / sy);
    out->depth = 1;
    int32_t count = levels > 0 ? levels : 1;
    for (int32_t level = 0; level < count; level++) {
        uint64_t w = (uint64_t)(uint32_t)width * sx >> level;
        uint64_t h = (uint64_t)(uint32_t)height * sy >> level;
        if ((w + bw - 1) / bw < cols || (h + bh - 1) / bh < rows) {
            break;
        }
        out->levels++;
    }
    *tile_w = tw;
    *tile_h = th;
    return true;
}

uint32_t o2n_vmap_check(int64_t voff, uint64_t size, uint64_t vsize, bool has_phys, int64_t poff,
                        uint64_t psize)
{
    if (voff < 0 || !size || (uint64_t)voff > vsize || size > vsize - (uint64_t)voff) {
        return O2N_VMAP_RANGE;
    }
    if (has_phys && (poff < 0 || (uint64_t)poff > psize || size > psize - (uint64_t)poff)) {
        return O2N_VMAP_RANGE;
    }
    if (((uint64_t)voff | size | (has_phys ? (uint64_t)poff : 0)) & (O2N_VMAP_PAGE - 1)) {
        return O2N_VMAP_ALIGN;
    }
    return O2N_VMAP_OK;
}

const char *o2n_vmap_why(uint32_t rc)
{
    switch (rc) {
    case O2N_VMAP_OK:
        return "ok";
    case O2N_VMAP_RANGE:
        return "outside the virtual or the physical pool, or empty";
    case O2N_VMAP_ALIGN:
        return "not whole 64 KiB pages (smaller pages are not mapped on the Switch 1 backend)";
    default:
        return "unknown";
    }
}

bool o2n_vmap_overlaps(const O2nVmapRun *r, uint64_t lo, uint64_t hi)
{
    return lo < hi && r->size && r->voff < hi && lo < r->voff + r->size;
}

uint32_t o2n_vmap_cut(const O2nVmapRun *r, uint64_t lo, uint64_t hi, O2nVmapRun out[2])
{
    if (!o2n_vmap_overlaps(r, lo, hi)) {
        out[0] = *r;
        return 1;
    }
    uint32_t n = 0;
    uint64_t end = r->voff + r->size;
    if (r->voff < lo) {
        out[n] = *r;
        out[n].size = lo - r->voff;
        n++;
    }
    if (end > hi) {
        out[n] = *r;
        out[n].voff = hi;
        out[n].poff = r->poff + (hi - r->voff);
        out[n].size = end - hi;
        n++;
    }
    return n;
}

uint32_t o2n_cpuaddr_in_pool(uint64_t a, uint64_t n, uint64_t cpu, uint64_t size, uint64_t *off)
{
    if (!cpu || !size || a < cpu || a - cpu >= size) {
        return O2N_CPUADDR_OUT;
    }
    *off = a - cpu;
    return (n ? n : 1) <= size - *off ? O2N_CPUADDR_IN : O2N_CPUADDR_CROSS;
}

uint64_t o2n_copy_extent(int32_t width, int32_t height, int32_t depth, uint32_t bw, uint32_t bh,
                         uint32_t bpb, int64_t row, int64_t image)
{
    if (width <= 0 || height <= 0 || !bpb || !bw || !bh) {
        return 0;
    }
    uint64_t line = ((uint64_t)width + bw - 1) / bw * bpb;
    uint64_t rows = ((uint64_t)height + bh - 1) / bh;
    uint64_t r = row > 0 ? (uint64_t)row : line;
    uint64_t im = image > 0 ? (uint64_t)image : r * rows;
    uint64_t d = depth > 0 ? (uint64_t)depth : 1;
    return (d - 1) * im + (rows - 1) * r + line;
}

/* The newer GPUs' page kinds (NVIDIA's Turing MMU header dev_mmu.h,
   NV_MMU_PTE_KIND_*), as the Switch 2 driver's storage classes carry them. */
#define NKIND_PITCH 0x00u
#define NKIND_Z16 0x01u
#define NKIND_S8 0x02u
#define NKIND_S8Z24 0x03u
#define NKIND_ZF32_X24S8 0x04u
#define NKIND_Z24S8 0x05u
#define NKIND_GENERIC 0x06u
#define NKIND_GENERIC_C 0x08u      /* compressible */
#define NKIND_GENERIC_C_NOPLC 0x09u /* compressible, post-L2 compression off */
#define NKIND_S8_C 0x0au
#define NKIND_Z16_C 0x0bu
#define NKIND_S8Z24_C 0x0cu
#define NKIND_ZF32_X24S8_C 0x0du
#define NKIND_Z24S8_C 0x0eu

static uint32_t dk_image(uint32_t nvn_format)
{
    const O2nNvnFormat *f = o2n_nvn_format(nvn_format);
    return f ? f->image : 0;
}

static bool linear(uint32_t tex_flags, uint32_t target)
{
    return target == NVN_TARGET_BUFFER || (tex_flags & (NVN_TEX_LINEAR | NVN_TEX_LINEAR_RENDER_TARGET));
}

uint32_t o2n_nvn_storage_class(uint32_t nvn_format, uint32_t tex_flags, uint32_t target)
{
    if (linear(tex_flags, target)) {
        return O2N_NVN_CLASS_DEFAULT;
    }
    switch (dk_image(nvn_format)) {
    case DkImageFormat_S8:
        return O2N_NVN_CLASS_DEFAULT | NKIND_S8;
    case DkImageFormat_Z16:
        return O2N_NVN_CLASS_DEFAULT | NKIND_Z16;
    case DkImageFormat_Z24X8:
    case DkImageFormat_Z24S8:
        return O2N_NVN_CLASS_DEFAULT | NKIND_Z24S8;
    case DkImageFormat_ZF32_X24S8:
        return O2N_NVN_CLASS_DEFAULT | NKIND_ZF32_X24S8;
    default: /* colour, and ZF32 (generic memory on the newer GPUs) */
        return O2N_NVN_CLASS_DEFAULT;
    }
}

uint32_t o2n_nvn_raw_storage_class(uint32_t nvn_format, uint32_t tex_flags)
{
    if (tex_flags & (NVN_TEX_LINEAR | NVN_TEX_LINEAR_RENDER_TARGET)) {
        return 1;
    }
    switch (nvn_format) {
    case 0x00: /* none */
        return 0;
    case 0x31: /* STENCIL8 */
    case 0x32: /* DEPTH16 */
        return 3;
    case 0x33: /* DEPTH24 */
    case 0x35: /* DEPTH24_STENCIL8 */
        return 4;
    case 0x36: /* DEPTH32F_STENCIL8 */
        return 5;
    default:
        return 2;
    }
}

uint32_t o2n_vmap_kind(int32_t storage_class, bool *known)
{
    uint32_t c = (uint32_t)storage_class;
    *known = (c & ~0x2ffu) == O2N_NVN_CLASS_DEFAULT;
    if (!*known) {
        return KIND_GENERIC_16BX2;
    }
    switch (c & 0xffu) {
    case NKIND_PITCH: /* the default kind (0x100 alone), or pitch: the same class */
    case NKIND_GENERIC:
    case NKIND_GENERIC_C:
    case NKIND_GENERIC_C_NOPLC:
        return KIND_GENERIC_16BX2;
    case NKIND_Z16:
    case NKIND_Z16_C:
        return KIND_Z16;
    case NKIND_S8:
    case NKIND_S8_C:
        return KIND_S8;
    case NKIND_S8Z24:
    case NKIND_S8Z24_C:
    case NKIND_Z24S8:
    case NKIND_Z24S8_C:
        return KIND_Z24S8; /* deko3d's kind for both 24-bit depth formats */
    case NKIND_ZF32_X24S8:
    case NKIND_ZF32_X24S8_C:
        return KIND_ZF32_X24S8;
    default:
        *known = false;
        return KIND_GENERIC_16BX2;
    }
}

uint32_t o2n_nvn_dk_kind(uint32_t nvn_format, uint32_t tex_flags, uint32_t target)
{
    if (linear(tex_flags, target)) {
        return KIND_PITCH;
    }
    switch (dk_image(nvn_format)) {
    case DkImageFormat_S8:
        return KIND_S8;
    case DkImageFormat_Z16:
        return KIND_Z16;
    case DkImageFormat_Z24X8:
    case DkImageFormat_Z24S8:
        return KIND_Z24S8;
    case DkImageFormat_ZF32:
        return KIND_ZF32;
    case DkImageFormat_ZF32_X24S8:
        return KIND_ZF32_X24S8;
    default:
        return KIND_GENERIC_16BX2;
    }
}

bool o2n_sparse_tile_row(const O2nNvnSparseTileLayout *t, uint32_t width, uint32_t height,
                         uint32_t level, uint64_t layer_size, uint32_t x, uint32_t y, uint32_t w,
                         uint32_t h, uint32_t row, uint64_t *off, uint64_t *size)
{
    const uint32_t tw = (uint32_t)t->width, th = (uint32_t)t->height;
    uint64_t base = 0;
    uint32_t cols = 0, rows = 0;
    if (!w || !h || (t->levels > 0 && (!tw || !th))) {
        return false;
    }
    for (uint32_t i = 0; i <= level && i < (uint32_t)t->levels; i++) {
        base += (uint64_t)cols * rows * O2N_VMAP_PAGE;
        cols = ((width >> i ? width >> i : 1) + tw - 1) / tw;
        rows = ((height >> i ? height >> i : 1) + th - 1) / th;
    }
    if (level >= (uint32_t)t->levels) {
        base += (uint64_t)cols * rows * O2N_VMAP_PAGE;
        *off = base;
        *size = base < layer_size ? layer_size - base : 0;
        return row == 0 && *size;
    }
    const uint32_t x0 = x / tw, ty = y / th + row;
    uint32_t x1 = (x + w - 1) / tw;
    x1 = x1 < cols ? x1 : cols - 1;
    if (x0 > x1 || ty >= rows || ty > (y + h - 1) / th) {
        return false;
    }
    *off = base + ((uint64_t)ty * cols + x0) * O2N_VMAP_PAGE;
    *size = (uint64_t)(x1 - x0 + 1) * O2N_VMAP_PAGE;
    return true;
}
