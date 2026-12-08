/*
 * GPU cost of the commands a game's draws are made of, measured once in the
 * NVN boot self-test on the runtime's deko3d device (service thread):
 *
 *  - batches of BENCH_DRAWS draws into a small offscreen target, each batch
 *    with one kind of command before every draw (index buffer bind, uniform
 *    buffer bind, push constants, texture bind, shader bind, vertex layout
 *    bind, rasterizer, colour and depth state), draws of 402 vertices (about
 *    a gameplay draw) with and without a uniform buffer bind, and the
 *    runtime's usual sequence for an indexed draw, and a pixel shader
 *    switch before every draw;
 *  - single draws of BENCH_VERTS vertices: zero-area triangles (culled),
 *    two-pixel triangles, the same indexed; a vertex shader of 1 input and
 *    no outputs (a shadow map's), with 1 or 3 attributes enabled; 3 inputs
 *    from 176-byte vertices with 3 or 11 attributes enabled (does the GPU
 *    fetch attributes the shader does not read?); 11 inputs and 1 or 8
 *    outputs (about a G-buffer shader's interface), and 8 outputs of which
 *    the pixel shader reads 1;
 *  - the same 1-input draw through a pass-through geometry shader as the
 *    offline translator writes it, to 1 viewport and to 4 (a shadow map's
 *    cascades; each the whole target, scissored to a quarter), and to 4
 *    with the viewport mask written by the vertex shader and no geometry
 *    shader; after the timing, the pixels drawn in each quarter show
 *    whether both ways reached all 4 viewports.
 *
 *  - a clustered lighting shader's light loop reading its index list and the
 *    lights' data as texel buffers, and as 2D rows of 16384 texels of a
 *    pitch-linear image over the same memory (fetch_bench).
 *
 * Each batch runs between full barriers and two GPU timestamps, twice; the
 * second run counts. The cost of a draw is the batch's time less the empty
 * batch's, divided by the draws. One log line per batch, with the raw
 * ticks. Ticks are converted at 614.4 a microsecond, the rate the frame
 * pacing report measures against the CPU clock. The GPU clock is whatever
 * the system set at boot, so compare batches with each other.
 */
#include <switch.h>

#include <deko3d.h>
#include <stddef.h>
#include <string.h>

#include "nvn_priv.h"
#include "o2n/log.h"

#include "benchconst_fsh_dksh.h"
#include "benchfetchbuf_csh_dksh.h"
#include "benchfetchrow_csh_dksh.h"
#include "benchfat1_vsh_dksh.h"
#include "benchfat8_fsh_dksh.h"
#include "benchfat8_vsh_dksh.h"
#include "benchgs1_gsh_dksh.h"
#include "benchgs4_gsh_dksh.h"
#include "benchmask4_vsh_dksh.h"
#include "benchpos_vsh_dksh.h"
#include "selftest_fsh_dksh.h"
#include "selftest_vsh_dksh.h"

#define BENCH_DRAWS 1000u
#define BENCH_VERTS 30000u /* a multiple of 3 */
#define BENCH_GAME_VERTS 402u
#define BENCH_CMD_SIZE (1u << 20)
#define BENCH_RT 64u
#define BENCH_WAIT_NS 2000000000ll

typedef struct {
    float pos[4], colour[4], tex[4];
} Vertex;
typedef struct {
    float a[11][4];
} FatVertex;

/* Data block. Vertex arrays start at whole vertices (firstVertex = offset /
   stride). */
#define BENCH_UBO_A 0x0u
#define BENCH_UBO_B 0x100u
#define BENCH_IDX16 0x200u
#define BENCH_TRI (24u * sizeof(Vertex))
#define BENCH_DEGEN (100u * sizeof(Vertex))
#define BENCH_SPREAD ((200u + BENCH_VERTS) * sizeof(Vertex))
#define BENCH_IDX32 0x2c2000u
#define BENCH_FAT (0x300000u / sizeof(FatVertex) * sizeof(FatVertex) + sizeof(FatVertex))
#define BENCH_DATA_SIZE 0x900000u
#define BENCH_PROBE (BENCH_DATA_SIZE - BENCH_RT * BENCH_RT * 4u) /* the target read back */
_Static_assert(BENCH_TRI >= BENCH_IDX16 + 6 && BENCH_TRI + 3 * sizeof(Vertex) <= BENCH_DEGEN &&
                   BENCH_DEGEN + BENCH_VERTS * sizeof(Vertex) <= BENCH_SPREAD &&
                   BENCH_SPREAD + BENCH_VERTS * sizeof(Vertex) <= BENCH_IDX32 &&
                   BENCH_IDX32 + BENCH_VERTS * 4u <= BENCH_FAT &&
                   BENCH_FAT + BENCH_VERTS * sizeof(FatVertex) <= BENCH_PROBE,
               "bench data layout");

enum {
    B_EMPTY,
    B_DRAW,
    B_DRAW_IDX,
    B_UBO,
    B_PUSH,
    B_TEX,
    B_SHADERS,
    B_PS_SWITCH,
    B_VTX,
    B_STATE,
    B_DRAW_402,
    B_UBO_402,
    B_GAME_402,
    B_VERTS_CULLED, /* the first single-draw batch */
    B_VERTS,
    B_VERTS_INDEXED,
    B_VERTS_POS1,
    B_VERTS_POS3,
    B_VERTS_STRIDE,
    B_VERTS_EN11,
    B_VERTS_FAT1,
    B_VERTS_FAT8,
    B_VERTS_FAT8_R1,
    B_VERTS_GS1,
    B_VERTS_GS4,
    B_VERTS_MASK4,
    B_COUNT
};

enum {
    SH_VSH,
    SH_FSH,
    SH_FAT1_VSH,
    SH_FAT8_VSH,
    SH_FAT8_FSH,
    SH_POS_VSH,
    SH_CONST_FSH,
    SH_GS1_GSH,
    SH_GS4_GSH,
    SH_MASK4_VSH,
    SH_COUNT
};
enum { L_THIN3, L_THIN1, L_FAT3, L_FAT11 }; /* vertex layouts: attributes, stride */
enum { V_TRI, V_DEGEN, V_SPREAD, V_FAT };   /* where a batch's vertices start */

typedef struct {
    const char *name;
    uint8_t vs, fs, layout, verts;
    uint8_t gs;  /* geometry shader + 1, 0 none */
    uint8_t vp4; /* 4 viewports: the whole target, scissored to a quarter each */
} Batch;

static const Batch k_batch[B_COUNT] = {
    [B_EMPTY] = {"empty batch", SH_VSH, SH_FSH, L_THIN3, V_TRI},
    [B_DRAW] = {"3-vertex draw", SH_VSH, SH_FSH, L_THIN3, V_TRI},
    [B_DRAW_IDX] = {"index buffer bind + indexed 3-vertex draw", SH_VSH, SH_FSH, L_THIN3, V_TRI},
    [B_UBO] = {"uniform buffer bind + 3-vertex draw", SH_VSH, SH_FSH, L_THIN3, V_TRI},
    [B_PUSH] = {"push constants + 3-vertex draw", SH_VSH, SH_FSH, L_THIN3, V_TRI},
    [B_TEX] = {"texture bind + 3-vertex draw", SH_VSH, SH_FSH, L_THIN3, V_TRI},
    [B_SHADERS] = {"shader bind + 3-vertex draw", SH_VSH, SH_FSH, L_THIN3, V_TRI},
    [B_PS_SWITCH] = {"other pixel shader + 3-vertex draw", SH_VSH, SH_FSH, L_THIN3, V_TRI},
    [B_VTX] = {"vertex buffer and layout bind + 3-vertex draw", SH_VSH, SH_FSH, L_THIN3, V_TRI},
    [B_STATE] = {"rasterizer, colour and depth state bind + 3-vertex draw", SH_VSH, SH_FSH,
                 L_THIN3, V_TRI},
    [B_DRAW_402] = {"402-vertex draw", SH_VSH, SH_FSH, L_THIN3, V_SPREAD},
    [B_UBO_402] = {"uniform buffer bind + 402-vertex draw", SH_VSH, SH_FSH, L_THIN3, V_SPREAD},
    [B_GAME_402] = {"index buffer bind + uniform buffer bind + push constants + indexed "
                    "402-vertex draw",
                    SH_VSH, SH_FSH, L_THIN3, V_SPREAD},
    [B_VERTS_CULLED] = {"zero-area triangles, 3 inputs", SH_VSH, SH_FSH, L_THIN3, V_DEGEN},
    [B_VERTS] = {"two-pixel triangles, 3 inputs, 2 outputs", SH_VSH, SH_FSH, L_THIN3, V_SPREAD},
    [B_VERTS_INDEXED] = {"indexed two-pixel triangles, 3 inputs, 2 outputs", SH_VSH, SH_FSH,
                         L_THIN3, V_SPREAD},
    [B_VERTS_POS1] = {"two-pixel triangles, 1 input, no outputs", SH_POS_VSH, SH_CONST_FSH,
                      L_THIN1, V_SPREAD},
    [B_VERTS_POS3] = {"two-pixel triangles, 1 input, no outputs, 3 attributes enabled",
                      SH_POS_VSH, SH_CONST_FSH, L_THIN3, V_SPREAD},
    [B_VERTS_STRIDE] = {"two-pixel triangles, 3 inputs of 176-byte vertices, 2 outputs", SH_VSH,
                        SH_FSH, L_FAT3, V_FAT},
    [B_VERTS_EN11] = {"two-pixel triangles, 3 inputs of 176-byte vertices, 11 attributes "
                      "enabled",
                      SH_VSH, SH_FSH, L_FAT11, V_FAT},
    [B_VERTS_FAT1] = {"two-pixel triangles, 11 inputs, 1 output", SH_FAT1_VSH, SH_FSH, L_FAT11,
                      V_FAT},
    [B_VERTS_FAT8] = {"two-pixel triangles, 11 inputs, 8 outputs", SH_FAT8_VSH, SH_FAT8_FSH,
                      L_FAT11, V_FAT},
    [B_VERTS_FAT8_R1] = {"two-pixel triangles, 11 inputs, 8 outputs, 1 read", SH_FAT8_VSH,
                         SH_FSH, L_FAT11, V_FAT},
    [B_VERTS_GS1] = {"two-pixel triangles, 1 input, pass-through geometry shader, 1 viewport",
                     SH_POS_VSH, SH_CONST_FSH, L_THIN1, V_SPREAD, SH_GS1_GSH + 1, 0},
    [B_VERTS_GS4] = {"two-pixel triangles, 1 input, pass-through geometry shader, 4 viewports",
                     SH_POS_VSH, SH_CONST_FSH, L_THIN1, V_SPREAD, SH_GS4_GSH + 1, 1},
    [B_VERTS_MASK4] = {"two-pixel triangles, 1 input, viewport mask from the vertex shader, "
                       "4 viewports",
                       SH_MASK4_VSH, SH_CONST_FSH, L_THIN1, V_SPREAD, 0, 1},
};


typedef struct {
    DkMemBlock code, data, ts, img, cmd;
    DkQueue q;
    DkCmdBuf cb;
} Res;

typedef struct {
    DkCmdBuf cb;
    DkGpuAddr data, ts;
    DkImageView *view;
    const DkShader *sh[SH_COUNT];
    DkVtxAttribState thin_attr[3], fat_attr[11];
    DkVtxBufferState thin_buf, fat_buf;
    DkRasterizerState rs;
    DkColorState cs;
    DkColorWriteState cws;
    DkDepthStencilState ds;
} Bench;

static uint32_t up(uint32_t v, uint32_t a)
{
    return (v + a - 1) & ~(a - 1);
}

static void release(Res *r)
{
    if (r->q) {
        dkQueueDestroy(r->q);
    }
    if (r->cb) {
        dkCmdBufDestroy(r->cb);
    }
    DkMemBlock *mb[5] = {&r->cmd, &r->img, &r->ts, &r->data, &r->code};
    for (unsigned i = 0; i < 5; i++) {
        if (*mb[i]) {
            dkMemBlockDestroy(*mb[i]);
        }
    }
}

static void set_vertex(Vertex *v, float x, float y)
{
    *v = (Vertex){{x, y, 0.5f, 1.0f}, {1.0f, 1.0f, 1.0f, 1.0f}, {0.0f, 0.0f, 0.0f, 0.0f}};
}

/* The batch's shaders (a stage of the mask without one is unbound). */
static void bench_shaders(const Bench *b, const Batch *k)
{
    const DkShader *sh[3] = {b->sh[k->vs], b->sh[k->fs], k->gs ? b->sh[k->gs - 1] : NULL};
    dkCmdBufBindShaders(b->cb, DkStageFlag_GraphicsMask, sh, k->gs ? 3 : 2);
}

/* The batch's vertex layout: attributes enabled and stride. */
static void bench_layout(const Bench *b, const Batch *k)
{
    bool fat = k->layout == L_FAT3 || k->layout == L_FAT11;
    uint32_t n = k->layout == L_THIN1 ? 1u : k->layout == L_FAT11 ? 11u : 3u;
    dkCmdBufBindVtxAttribState(b->cb, fat ? b->fat_attr : b->thin_attr, n);
    dkCmdBufBindVtxBufferState(b->cb, fat ? &b->fat_buf : &b->thin_buf, 1);
}

/* Binds the target and every state the batch's draws need. */
static void bench_state(const Bench *b, unsigned t)
{
    DkCmdBuf cb = b->cb;
    dkCmdBufBindRenderTarget(cb, b->view, NULL);
    /* 4 viewports: each the whole target, scissored to a quarter of it, so
       a triangle is drawn only by the viewport of its quarter (the others
       set it up and cut it away). */
    const DkViewport vp = {0.0f, 0.0f, (float)BENCH_RT, (float)BENCH_RT, 0.0f, 1.0f};
    const DkViewport vps[4] = {vp, vp, vp, vp};
    const uint32_t h = BENCH_RT / 2u;
    const DkScissor sc[4] = {{0, 0, h, h}, {h, 0, h, h}, {0, h, h, h}, {h, h, h, h}};
    const DkScissor full = {0, 0, BENCH_RT, BENCH_RT};
    if (k_batch[t].vp4) {
        dkCmdBufSetViewports(cb, 0, vps, 4);
        dkCmdBufSetScissors(cb, 0, sc, 4);
    } else {
        dkCmdBufSetViewports(cb, 0, &vp, 1);
        dkCmdBufSetScissors(cb, 0, &full, 1);
    }
    dkCmdBufBindRasterizerState(cb, &b->rs);
    dkCmdBufBindColorState(cb, &b->cs);
    dkCmdBufBindColorWriteState(cb, &b->cws);
    dkCmdBufBindDepthStencilState(cb, &b->ds);
    dkCmdBufBindUniformBuffer(cb, DkStage_Vertex, 0, b->data + BENCH_UBO_A,
                              DK_UNIFORM_BUF_ALIGNMENT);
    dkCmdBufBindVtxBuffer(cb, 0, b->data, BENCH_DATA_SIZE);
    bench_layout(b, &k_batch[t]);
    bench_shaders(b, &k_batch[t]);
}

static void bench_body(const Bench *b, unsigned t)
{
    DkCmdBuf cb = b->cb;
    const Batch *k = &k_batch[t];
    const uint32_t tri = BENCH_TRI / sizeof(Vertex), spread = BENCH_SPREAD / sizeof(Vertex);
    const uint32_t first_v = k->verts == V_DEGEN    ? BENCH_DEGEN / sizeof(Vertex)
                             : k->verts == V_SPREAD ? spread
                             : k->verts == V_FAT    ? BENCH_FAT / sizeof(FatVertex)
                                                    : tri;
    if (t == B_EMPTY) {
        return;
    }
    if (t == B_VERTS_INDEXED) {
        dkCmdBufBindIdxBuffer(cb, DkIdxFormat_Uint32, b->data + BENCH_IDX32);
        dkCmdBufDrawIndexed(cb, DkPrimitive_Triangles, BENCH_VERTS, 1, 0, (int32_t)spread, 0);
        return;
    }
    if (t >= B_VERTS_CULLED) {
        dkCmdBufDraw(cb, DkPrimitive_Triangles, BENCH_VERTS, 1, first_v, 0);
        return;
    }
    for (uint32_t i = 0; i < BENCH_DRAWS; i++) {
        /* 402-vertex draws: 134 two-pixel triangles, a different stretch of
           the spread array each time. */
        uint32_t first = (i * BENCH_GAME_VERTS) % (BENCH_VERTS - BENCH_GAME_VERTS);
        first -= first % 3u;
        if (t == B_UBO || t == B_UBO_402 || t == B_GAME_402) {
            dkCmdBufBindUniformBuffer(cb, DkStage_Vertex, 0,
                                      b->data + ((i & 1) ? BENCH_UBO_B : BENCH_UBO_A),
                                      DK_UNIFORM_BUF_ALIGNMENT);
        }
        if (t == B_PUSH || t == B_GAME_402) {
            /* Past the transform the shader reads. */
            dkCmdBufPushConstants(cb, b->data + ((i & 1) ? BENCH_UBO_B : BENCH_UBO_A),
                                  DK_UNIFORM_BUF_ALIGNMENT, 0x80, 4, &i);
        }
        switch (t) {
        case B_TEX: {
            DkResHandle h = dkMakeTextureHandle(i & 1, 0);
            dkCmdBufBindTextures(cb, DkStage_Fragment, 0, &h, 1);
            break;
        }
        case B_SHADERS:
            bench_shaders(b, k);
            break;
        case B_PS_SWITCH: {
            /* The fragment stage alone, the other shader each draw. */
            const DkShader *fs = b->sh[(i & 1) ? SH_CONST_FSH : SH_FSH];
            dkCmdBufBindShaders(cb, DkStageFlag_Fragment, &fs, 1);
            break;
        }
        case B_VTX:
            dkCmdBufBindVtxBuffer(cb, 0, b->data, BENCH_DATA_SIZE);
            bench_layout(b, k);
            break;
        case B_STATE:
            dkCmdBufBindRasterizerState(cb, &b->rs);
            dkCmdBufBindColorState(cb, &b->cs);
            dkCmdBufBindColorWriteState(cb, &b->cws);
            dkCmdBufBindDepthStencilState(cb, &b->ds);
            break;
        default:
            break;
        }
        switch (t) {
        case B_DRAW_IDX:
            dkCmdBufBindIdxBuffer(cb, DkIdxFormat_Uint16, b->data + BENCH_IDX16);
            dkCmdBufDrawIndexed(cb, DkPrimitive_Triangles, 3, 1, 0, (int32_t)tri, 0);
            break;
        case B_DRAW_402:
        case B_UBO_402:
            dkCmdBufDraw(cb, DkPrimitive_Triangles, BENCH_GAME_VERTS, 1, spread + first, 0);
            break;
        case B_GAME_402:
            dkCmdBufBindIdxBuffer(cb, DkIdxFormat_Uint32, b->data + BENCH_IDX32);
            dkCmdBufDrawIndexed(cb, DkPrimitive_Triangles, BENCH_GAME_VERTS, 1, first,
                                (int32_t)spread, 0);
            break;
        default:
            dkCmdBufDraw(cb, DkPrimitive_Triangles, 3, 1, tri, 0);
            break;
        }
    }
}

/* Ticks to nanoseconds at 614.4 ticks per microsecond. */
static uint64_t ticks_ns(uint64_t ticks)
{
    return ticks * 625u / 384u;
}

/* Fills the data block: two copies of the transform, a two-pixel triangle
   at the target's centre (it covers pixel centres), BENCH_VERTS vertices at
   one point (zero-area triangles), BENCH_VERTS vertices as two-pixel
   triangles over the target, their indices, and the same triangles as
   11-attribute vertices. */
static void fill(uint8_t *p)
{
    const float transform[4] = {1.0f, 1.0f, 0.0f, 0.0f};
    memcpy(p + BENCH_UBO_A, transform, sizeof(transform));
    memcpy(p + BENCH_UBO_B, transform, sizeof(transform));
    const uint16_t idx3[3] = {0, 1, 2};
    memcpy(p + BENCH_IDX16, idx3, sizeof(idx3));
    const float px = 2.0f / (float)BENCH_RT, sz = 2.0f * px;
    Vertex *v = (Vertex *)(p + BENCH_TRI);
    set_vertex(&v[0], 0.0f, 0.0f);
    set_vertex(&v[1], sz, 0.0f);
    set_vertex(&v[2], 0.0f, sz);
    v = (Vertex *)(p + BENCH_DEGEN);
    for (uint32_t i = 0; i < BENCH_VERTS; i++) {
        set_vertex(&v[i], 0.25f, 0.25f);
    }
    v = (Vertex *)(p + BENCH_SPREAD);
    uint32_t *idx = (uint32_t *)(p + BENCH_IDX32);
    FatVertex *f = (FatVertex *)(p + BENCH_FAT);
    for (uint32_t i = 0; i < BENCH_VERTS; i += 3) {
        uint32_t k = i / 3, cols = BENCH_RT / 2 - 1;
        float x = -1.0f + sz * (float)(1 + k % cols);
        float y = -1.0f + sz * (float)(1 + (k / cols) % cols);
        set_vertex(&v[i], x, y);
        set_vertex(&v[i + 1], x + sz, y);
        set_vertex(&v[i + 2], x, y + sz);
        for (uint32_t j = 0; j < 3; j++) {
            idx[i + j] = i + j;
            for (uint32_t a = 0; a < 11; a++) {
                for (uint32_t c = 0; c < 4; c++) {
                    f[i + j].a[a][c] = a ? 0.05f : v[i + j].pos[c];
                }
            }
        }
    }
}

/* --- texel fetches -------------------------------------------------------------
 *
 * Shaders translated before texel buffer fetches read texel buffers longer
 * than 16384 texels as 2D rows of a pitch-linear image ((i & 0x3FFF,
 * i >> 14), TLDS); now they read them as texel buffers (TLD). The same light
 * loop both ways over the same memory (benchfetch*_csh.glsl): FB_N entries of
 * a 32-bit index list, FB_N texels of RGBA32F light data (two a light), 64
 * entries a lane. Lanes of a group read the same entries (a tile's light
 * list, as a lighting pass does) or entries FB_SPREAD apart. Each dispatch is
 * timed between full barriers, twice, the second time counting; the outputs of
 * the two ways must be equal (the values are exact in single precision). */

#define FB_N 65536u
#define FB_ROW 16384u
#define FB_GROUPS 1024u
#define FB_OUT (FB_GROUPS * 64u * 16u)
#define FB_SPREAD 977
#define FB_CMD_SIZE 0x10000u
/* Data block: list, lights, descriptors, parameters, timestamps, commands,
   the four outputs. The image block: list at 0, lights at FB_LIGHTS. */
#define FB_LIGHTS (FB_N * 4u)
#define FB_DESC (FB_LIGHTS + FB_N * 16u)
#define FB_SAMP (FB_DESC + 0x100u)
#define FB_PARAMS (FB_SAMP + 0x100u)
#define FB_TS (FB_PARAMS + 0x200u)
#define FB_CMD (FB_TS + 0x1000u)
#define FB_OUTS (FB_CMD + FB_CMD_SIZE)
#define FB_DATA_SIZE (FB_OUTS + 4u * FB_OUT)

static void fetch_bench(DkDevice dev)
{
    static const struct {
        const uint8_t *data;
        uint32_t size;
    } mods[2] = {{benchfetchbuf_csh_dksh, benchfetchbuf_csh_dksh_size},
                 {benchfetchrow_csh_dksh, benchfetchrow_csh_dksh_size}};
    uint32_t ctl[2], csz[2], off[2], total = 0;
    for (unsigned i = 0; i < 2; i++) {
        uint32_t h[4] = {0};
        if (mods[i].size >= sizeof(h)) {
            memcpy(h, mods[i].data, sizeof(h));
        }
        if (h[0] != 0x48534B44u || (uint64_t)h[2] + h[3] > mods[i].size || !h[3]) {
            O2N_ERR("gfx bench: built-in fetch shader %u is not a DKSH module", i);
            return;
        }
        ctl[i] = h[2];
        csz[i] = h[3];
        off[i] = total;
        total = up(total + h[3], DK_SHADER_CODE_ALIGNMENT);
    }
    DkMemBlock code = NULL, data = NULL, img = NULL;
    DkQueue q = NULL;
    DkCmdBuf cb = NULL;
    DkMemBlockMaker mm;
    dkMemBlockMakerDefaults(&mm, dev, up(total + DK_SHADER_CODE_UNUSABLE_SIZE, DK_MEMBLOCK_ALIGNMENT));
    mm.flags = DkMemBlockFlags_CpuUncached | DkMemBlockFlags_GpuCached | DkMemBlockFlags_Code;
    code = o2n_nvn_memblock(&mm);
    dkMemBlockMakerDefaults(&mm, dev, up(FB_DATA_SIZE, DK_MEMBLOCK_ALIGNMENT));
    data = code ? o2n_nvn_memblock(&mm) : NULL;
    dkMemBlockMakerDefaults(&mm, dev, up(FB_DESC, DK_MEMBLOCK_ALIGNMENT));
    mm.flags = DkMemBlockFlags_GpuCached | DkMemBlockFlags_Image;
    img = data ? o2n_nvn_memblock(&mm) : NULL;
    uint32_t e0 = o2n_nvn_dk_errors();
    DkShader sh[2];
    bool ok = img != NULL;
    for (unsigned i = 0; ok && i < 2; i++) {
        memcpy((uint8_t *)dkMemBlockGetCpuAddr(code) + off[i], mods[i].data + ctl[i], csz[i]);
        DkShaderMaker sm;
        dkShaderMakerDefaults(&sm, code, off[i]);
        sm.control = mods[i].data;
        dkShaderInitialize(&sh[i], &sm);
        ok = o2n_nvn_dk_errors() == e0 && dkShaderIsValid(&sh[i]);
    }
    if (ok) {
        DkQueueMaker qm;
        dkQueueMakerDefaults(&qm, dev);
        qm.flags = DkQueueFlags_Compute | DkQueueFlags_MediumPrio;
        q = dkQueueCreate(&qm);
        DkCmdBufMaker cbm;
        dkCmdBufMakerDefaults(&cbm, dev);
        cb = q ? dkCmdBufCreate(&cbm) : NULL;
        ok = cb && o2n_nvn_dk_errors() == e0;
    }
    if (!ok) {
        O2N_ERR("gfx bench: texel fetches: setup failed");
        goto out;
    }

    uint8_t *d = dkMemBlockGetCpuAddr(data);
    uint32_t *list = (uint32_t *)d;
    float *lights = (float *)(d + FB_LIGHTS);
    uint32_t x = 12345u;
    for (uint32_t i = 0; i < FB_N; i++) {
        x = x * 1103515245u + 12345u;
        list[i] = (x >> 8) % (FB_N / 2u);
        for (uint32_t c = 0; c < 4; c++) {
            lights[i * 4u + c] = (float)((i * (7u + 6u * c)) & 255u) / 256.0f;
        }
    }
    memset(d + FB_TS, 0, 0x1000u);
    const int32_t spread[2] = {0, FB_SPREAD};
    memcpy(d + FB_PARAMS, &spread[0], 4);
    memcpy(d + FB_PARAMS + 0x100u, &spread[1], 4);

    /* Views: [0] list and [1] lights as texel buffers, [2] and [3] as rows. */
    DkImage im[4];
    for (unsigned v = 0; v < 4; v++) {
        bool rows = v >= 2, li = v & 1u;
        DkImageLayoutMaker lm;
        dkImageLayoutMakerDefaults(&lm, dev);
        lm.format = li ? DkImageFormat_RGBA32_Float : DkImageFormat_R32_Uint;
        if (rows) {
            lm.type = DkImageType_2D;
            lm.flags = DkImageFlags_PitchLinear;
            lm.dimensions[0] = FB_ROW;
            lm.dimensions[1] = FB_N / FB_ROW;
            lm.pitchStride = FB_ROW * (li ? 16u : 4u);
        } else {
            lm.type = DkImageType_Buffer;
            lm.dimensions[0] = FB_N;
        }
        DkImageLayout l;
        dkImageLayoutInitialize(&l, &lm);
        dkImageInitialize(&im[v], &l, img, li ? FB_LIGHTS : 0);
        DkImageView view;
        dkImageViewDefaults(&view, &im[v]);
        dkImageDescriptorInitialize((DkImageDescriptor *)(d + FB_DESC) + v, &view, false, false);
    }
    DkSampler smp;
    dkSamplerDefaults(&smp);
    dkSamplerDescriptorInitialize((DkSamplerDescriptor *)(d + FB_SAMP), &smp);

    DkGpuAddr g = dkMemBlockGetGpuAddr(data);
    for (unsigned pass = 0; pass < 2 && ok; pass++) {
        dkCmdBufClear(cb);
        dkCmdBufAddMemory(cb, data, FB_CMD, FB_CMD_SIZE);
        dkCmdBufCopyBuffer(cb, g, dkMemBlockGetGpuAddr(img), FB_DESC);
        dkCmdBufBarrier(cb, DkBarrier_Full, DkInvalidateFlags_Image | DkInvalidateFlags_L2Cache);
        dkCmdBufBindImageDescriptorSet(cb, g + FB_DESC, 4);
        dkCmdBufBindSamplerDescriptorSet(cb, g + FB_SAMP, 1);
        for (unsigned k = 0; k < 4; k++) { /* k & 1: rows; k >> 1: spread */
            unsigned rows = k & 1u, sp = k >> 1;
            const DkShader *p = &sh[rows];
            dkCmdBufBindShaders(cb, DkStageFlag_Compute, &p, 1);
            DkResHandle t[2] = {dkMakeTextureHandle(rows * 2u, 0), dkMakeTextureHandle(rows * 2u + 1u, 0)};
            dkCmdBufBindTextures(cb, DkStage_Compute, 0, t, 2);
            dkCmdBufBindUniformBuffer(cb, DkStage_Compute, 0, g + FB_PARAMS + sp * 0x100u, 0x100);
            dkCmdBufBindStorageBuffer(cb, DkStage_Compute, 0, g + FB_OUTS + k * FB_OUT, FB_OUT);
            dkCmdBufBarrier(cb, DkBarrier_Full, 0);
            dkCmdBufReportCounter(cb, DkCounter_Timestamp, g + FB_TS + k * 32u);
            dkCmdBufDispatchCompute(cb, FB_GROUPS, 1, 1);
            dkCmdBufBarrier(cb, DkBarrier_Full, 0);
            dkCmdBufReportCounter(cb, DkCounter_Timestamp, g + FB_TS + k * 32u + 16u);
        }
        dkCmdBufBarrier(cb, DkBarrier_Full, DkInvalidateFlags_L2Cache);
        dkQueueSubmitCommands(q, dkCmdBufFinishList(cb));
        DkFence done;
        dkQueueSignalFence(q, &done, true);
        dkQueueFlush(q);
        DkResult wr = dkFenceWait(&done, BENCH_WAIT_NS);
        if (wr != DkResult_Success || o2n_nvn_dk_errors() != e0) {
            O2N_ERR("gfx bench: texel fetches: the GPU work did not finish (wait %d, deko3d "
                    "errors %u)",
                    wr, o2n_nvn_dk_errors() - e0);
            return; /* the queue may still run: its memory is not freed */
        }
    }
    const volatile uint64_t *rep = (const volatile uint64_t *)(d + FB_TS);
    for (unsigned sp = 0; sp < 2; sp++) {
        uint64_t ns[2];
        bool have = true;
        for (unsigned rows = 0; rows < 2; rows++) {
            unsigned k = sp * 2u + rows;
            uint64_t a = rep[k * 4u + 1u], e = rep[k * 4u + 3u];
            have = have && a && e > a;
            ns[rows] = have ? ticks_ns(e - a) : 0;
        }
        bool same = !memcmp(d + FB_OUTS + sp * 2u * FB_OUT, d + FB_OUTS + (sp * 2u + 1u) * FB_OUT,
                            FB_OUT);
        if (!have) {
            O2N_INFO("gfx bench: texel fetches, %s: not measured",
                     sp ? "lanes spread" : "lanes on the same entries");
            continue;
        }
        O2N_INFO("gfx bench: texel fetches, %s (%u groups of 64 lanes, 192 fetches a lane): "
                 "texel buffer %lu us, 2D rows %lu us (%lu%%); results %s",
                 sp ? "lanes spread over the list" : "lanes on the same entries", FB_GROUPS,
                 (unsigned long)(ns[0] / 1000u), (unsigned long)(ns[1] / 1000u),
                 (unsigned long)(ns[1] ? ns[0] * 100u / ns[1] : 0), same ? "equal" : "DIFFER");
    }
out:
    if (q) {
        dkQueueDestroy(q);
    }
    if (cb) {
        dkCmdBufDestroy(cb);
    }
    DkMemBlock *mb[3] = {&img, &data, &code};
    for (unsigned i = 0; i < 3; i++) {
        if (*mb[i]) {
            dkMemBlockDestroy(*mb[i]);
        }
    }
}

/* Draws batch t once into the cleared target and counts the pixels drawn in
   each quarter (viewport). */
static bool probe_one(const Bench *b, const Res *r, const DkImageView *view, unsigned t,
                      uint32_t e0, uint32_t n[4])
{
    DkCmdBuf cb = r->cb;
    dkCmdBufClear(cb);
    dkCmdBufAddMemory(cb, r->cmd, 0, BENCH_CMD_SIZE);
    bench_state(b, B_EMPTY); /* a clear keeps to scissor 0: the whole target */
    dkCmdBufClearColorFloat(cb, 0, DkColorMask_RGBA, 0.0f, 0.0f, 0.0f, 0.0f);
    bench_state(b, t);
    bench_body(b, t);
    dkCmdBufBarrier(cb, DkBarrier_Full, DkInvalidateFlags_Image | DkInvalidateFlags_L2Cache);
    const DkImageRect rect = {0, 0, 0, BENCH_RT, BENCH_RT, 1};
    const DkCopyBuf dst = {b->data + BENCH_PROBE, 0, 0};
    dkCmdBufCopyImageToBuffer(cb, view, &rect, &dst, 0);
    dkCmdBufBarrier(cb, DkBarrier_Full, DkInvalidateFlags_L2Cache);
    dkQueueSubmitCommands(r->q, dkCmdBufFinishList(cb));
    DkFence done;
    dkQueueSignalFence(r->q, &done, true);
    dkQueueFlush(r->q);
    if (dkFenceWait(&done, BENCH_WAIT_NS) != DkResult_Success || o2n_nvn_dk_errors() != e0) {
        return false;
    }
    const uint32_t *px = (const uint32_t *)((const uint8_t *)dkMemBlockGetCpuAddr(r->data) +
                                            BENCH_PROBE);
    memset(n, 0, 4 * sizeof(*n));
    for (uint32_t y = 0; y < BENCH_RT; y++) {
        for (uint32_t x = 0; x < BENCH_RT; x++) {
            n[(y >= BENCH_RT / 2u) * 2u + (x >= BENCH_RT / 2u)] += px[y * BENCH_RT + x] != 0;
        }
    }
    return true;
}

/* Which of the 4 viewports the two 4-viewport batches reached (a vertex
   shader's viewport mask is unverified on the console). False when the GPU
   work did not finish. */
static bool viewport_probe(const Bench *b, const Res *r, const DkImageView *view, uint32_t e0)
{
    static const unsigned which[2] = {B_VERTS_GS4, B_VERTS_MASK4};
    for (unsigned i = 0; i < 2; i++) {
        uint32_t n[4];
        if (!probe_one(b, r, view, which[i], e0, n)) {
            O2N_ERR("gfx bench: viewport probe (%s): the GPU work did not finish",
                    k_batch[which[i]].name);
            return false;
        }
        unsigned reached = (n[0] > 0) + (n[1] > 0) + (n[2] > 0) + (n[3] > 0);
        O2N_INFO("gfx bench: %s: drew into %u of the 4 viewports (pixels %u %u %u %u of %u "
                 "each)",
                 k_batch[which[i]].name, reached, n[0], n[1], n[2], n[3],
                 BENCH_RT * BENCH_RT / 4u);
    }
    return true;
}

void o2n_nvn_bench(DkDevice dev)
{
    u64 t0 = armGetSystemTick();
    Res r = {0};
    static const struct {
        const uint8_t *data;
        uint32_t size;
    } mods[SH_COUNT] = {
        [SH_VSH] = {selftest_vsh_dksh, selftest_vsh_dksh_size},
        [SH_FSH] = {selftest_fsh_dksh, selftest_fsh_dksh_size},
        [SH_FAT1_VSH] = {benchfat1_vsh_dksh, benchfat1_vsh_dksh_size},
        [SH_FAT8_VSH] = {benchfat8_vsh_dksh, benchfat8_vsh_dksh_size},
        [SH_FAT8_FSH] = {benchfat8_fsh_dksh, benchfat8_fsh_dksh_size},
        [SH_POS_VSH] = {benchpos_vsh_dksh, benchpos_vsh_dksh_size},
        [SH_CONST_FSH] = {benchconst_fsh_dksh, benchconst_fsh_dksh_size},
        [SH_GS1_GSH] = {benchgs1_gsh_dksh, benchgs1_gsh_dksh_size},
        [SH_GS4_GSH] = {benchgs4_gsh_dksh, benchgs4_gsh_dksh_size},
        [SH_MASK4_VSH] = {benchmask4_vsh_dksh, benchmask4_vsh_dksh_size},
    };
    /* DKSH: a 24-byte header (magic, header size, control size, code size,
       ...); the control section first, the code after it. */
    uint32_t ctl[SH_COUNT], csz[SH_COUNT], off[SH_COUNT], total = 0;
    for (unsigned i = 0; i < SH_COUNT; i++) {
        uint32_t h[4];
        if (mods[i].size < sizeof(h)) {
            O2N_ERR("gfx bench: built-in shader %u is too short", i);
            return;
        }
        memcpy(h, mods[i].data, sizeof(h));
        if (h[0] != 0x48534B44u || (uint64_t)h[2] + h[3] > mods[i].size || !h[3]) {
            O2N_ERR("gfx bench: built-in shader %u is not a DKSH module", i);
            return;
        }
        ctl[i] = h[2];
        csz[i] = h[3];
        off[i] = total;
        total = up(total + h[3], DK_SHADER_CODE_ALIGNMENT);
    }

    DkMemBlockMaker mm;
    dkMemBlockMakerDefaults(&mm, dev, up(total + DK_SHADER_CODE_UNUSABLE_SIZE, DK_MEMBLOCK_ALIGNMENT));
    mm.flags = DkMemBlockFlags_CpuUncached | DkMemBlockFlags_GpuCached | DkMemBlockFlags_Code;
    r.code = o2n_nvn_memblock(&mm);
    dkMemBlockMakerDefaults(&mm, dev, BENCH_DATA_SIZE);
    r.data = r.code ? o2n_nvn_memblock(&mm) : NULL;
    dkMemBlockMakerDefaults(&mm, dev, DK_MEMBLOCK_ALIGNMENT);
    r.ts = r.data ? o2n_nvn_memblock(&mm) : NULL;
    dkMemBlockMakerDefaults(&mm, dev, BENCH_CMD_SIZE);
    r.cmd = r.ts ? o2n_nvn_memblock(&mm) : NULL;
    DkImageLayoutMaker lm;
    dkImageLayoutMakerDefaults(&lm, dev);
    lm.flags = DkImageFlags_UsageRender;
    lm.format = DkImageFormat_RGBA8_Unorm;
    lm.dimensions[0] = BENCH_RT;
    lm.dimensions[1] = BENCH_RT;
    DkImageLayout layout;
    dkImageLayoutInitialize(&layout, &lm);
    dkMemBlockMakerDefaults(&mm, dev,
                            up(up((uint32_t)dkImageLayoutGetSize(&layout),
                                  dkImageLayoutGetAlignment(&layout)),
                               DK_MEMBLOCK_ALIGNMENT));
    mm.flags = DkMemBlockFlags_GpuCached | DkMemBlockFlags_Image;
    r.img = r.cmd ? o2n_nvn_memblock(&mm) : NULL;
    if (!r.img) {
        O2N_ERR("gfx bench: memory blocks (data 0x%x, commands 0x%x): failed", BENCH_DATA_SIZE,
                BENCH_CMD_SIZE);
        release(&r);
        return;
    }

    uint8_t *code = dkMemBlockGetCpuAddr(r.code);
    DkShader sh[SH_COUNT];
    uint32_t e0 = o2n_nvn_dk_errors();
    for (unsigned i = 0; i < SH_COUNT; i++) {
        memcpy(code + off[i], mods[i].data + ctl[i], csz[i]);
        DkShaderMaker sm;
        dkShaderMakerDefaults(&sm, r.code, off[i]);
        sm.control = mods[i].data;
        dkShaderInitialize(&sh[i], &sm);
        if (o2n_nvn_dk_errors() != e0 || !dkShaderIsValid(&sh[i])) {
            O2N_ERR("gfx bench: deko3d refused built-in shader %u", i);
            release(&r);
            return;
        }
    }

    DkQueueMaker qm;
    dkQueueMakerDefaults(&qm, dev);
    qm.flags = DkQueueFlags_Graphics | DkQueueFlags_MediumPrio;
    r.q = dkQueueCreate(&qm);
    DkCmdBufMaker cbm;
    dkCmdBufMakerDefaults(&cbm, dev);
    r.cb = r.q ? dkCmdBufCreate(&cbm) : NULL;
    if (!r.cb || o2n_nvn_dk_errors() != e0) {
        O2N_ERR("gfx bench: queue or command buffer: failed");
        release(&r);
        return;
    }

    DkImage image;
    dkImageInitialize(&image, &layout, r.img, 0);
    DkImageView view;
    dkImageViewDefaults(&view, &image);
    fill(dkMemBlockGetCpuAddr(r.data));
    volatile uint64_t *rep = dkMemBlockGetCpuAddr(r.ts);
    for (unsigned i = 0; i < DK_MEMBLOCK_ALIGNMENT / 8u; i++) {
        rep[i] = 0;
    }

    static Bench b; /* about 1 KiB: off the service thread's stack */
    memset(&b, 0, sizeof(b));
    b.cb = r.cb;
    b.data = dkMemBlockGetGpuAddr(r.data);
    b.ts = dkMemBlockGetGpuAddr(r.ts);
    b.view = &view;
    for (unsigned i = 0; i < SH_COUNT; i++) {
        b.sh[i] = &sh[i];
    }
    for (uint32_t a = 0; a < 3; a++) {
        b.thin_attr[a] = (DkVtxAttribState){.bufferId = 0, .isFixed = 0, .offset = a * 16u,
                                            .size = DkVtxAttribSize_4x32,
                                            .type = DkVtxAttribType_Float, .isBgra = 0};
    }
    for (uint32_t a = 0; a < 11; a++) {
        b.fat_attr[a] = (DkVtxAttribState){.bufferId = 0, .isFixed = 0, .offset = a * 16u,
                                           .size = DkVtxAttribSize_4x32,
                                           .type = DkVtxAttribType_Float, .isBgra = 0};
    }
    b.thin_buf = (DkVtxBufferState){sizeof(Vertex), 0};
    b.fat_buf = (DkVtxBufferState){sizeof(FatVertex), 0};
    dkRasterizerStateDefaults(&b.rs);
    b.rs.cullMode = DkFace_None;
    dkColorStateDefaults(&b.cs);
    dkColorWriteStateDefaults(&b.cws);
    dkDepthStencilStateDefaults(&b.ds);
    b.ds.depthTestEnable = false;
    b.ds.depthWriteEnable = false;

    for (unsigned pass = 0; pass < 2; pass++) {
        for (unsigned t = 0; t < B_COUNT; t++) {
            dkCmdBufClear(r.cb);
            dkCmdBufAddMemory(r.cb, r.cmd, 0, BENCH_CMD_SIZE);
            bench_state(&b, t);
            dkCmdBufBarrier(r.cb, DkBarrier_Full, 0);
            dkCmdBufReportCounter(r.cb, DkCounter_Timestamp, b.ts + t * 32u);
            bench_body(&b, t);
            dkCmdBufBarrier(r.cb, DkBarrier_Full, 0);
            dkCmdBufReportCounter(r.cb, DkCounter_Timestamp, b.ts + t * 32u + 16u);
            dkQueueSubmitCommands(r.q, dkCmdBufFinishList(r.cb));
            DkFence done;
            dkQueueSignalFence(r.q, &done, true);
            dkQueueFlush(r.q);
            DkResult wr = dkFenceWait(&done, BENCH_WAIT_NS);
            if (wr != DkResult_Success || o2n_nvn_dk_errors() != e0) {
                O2N_ERR("gfx bench: %s: the GPU work did not finish (wait %d, deko3d errors %u)",
                        k_batch[t].name, wr, o2n_nvn_dk_errors() - e0);
                /* The queue may still run: its memory is not freed. */
                return;
            }
        }
    }

    uint64_t span[B_COUNT];
    bool have[B_COUNT];
    for (unsigned t = 0; t < B_COUNT; t++) {
        uint64_t a = rep[t * 4u + 1u], e = rep[t * 4u + 3u];
        have[t] = a && e > a;
        span[t] = have[t] ? e - a : 0;
    }
    O2N_INFO("gfx bench: %u draws a batch into a %ux%u target, single draws of %u vertices; "
             "%s %lu ticks",
             BENCH_DRAWS, BENCH_RT, BENCH_RT, BENCH_VERTS, k_batch[B_EMPTY].name,
             (unsigned long)span[B_EMPTY]);
    for (unsigned t = B_DRAW; t < B_COUNT; t++) {
        if (!have[t] || !have[B_EMPTY]) {
            O2N_INFO("gfx bench: %s: not measured (timestamps 0x%lx, 0x%lx)", k_batch[t].name,
                     (unsigned long)rep[t * 4u + 1u], (unsigned long)rep[t * 4u + 3u]);
            continue;
        }
        uint64_t d = span[t] > span[B_EMPTY] ? span[t] - span[B_EMPTY] : 0;
        if (t < B_VERTS_CULLED) {
            O2N_INFO("gfx bench: %s: %lu ns a draw (%lu ticks)", k_batch[t].name,
                     (unsigned long)(ticks_ns(d) / BENCH_DRAWS), (unsigned long)span[t]);
        } else {
            O2N_INFO("gfx bench: %s: %lu ps a vertex (%lu ticks)", k_batch[t].name,
                     (unsigned long)(ticks_ns(d * 1000u) / BENCH_VERTS), (unsigned long)span[t]);
        }
    }
    if (!viewport_probe(&b, &r, &view, e0)) {
        return; /* the queue may still run: its memory is not freed */
    }
    release(&r);
    fetch_bench(dev);
    O2N_INFO("gfx bench: done in %lu ms",
             (unsigned long)(armTicksToNs(armGetSystemTick() - t0) / 1000000ULL));
}

#include "upscale_vsh_dksh.h"

/* drawfix 8192 (nvn_dk.c): the upscaler's full-screen triangle (no inputs)
   and the bench's constant-colour pixel shader, loaded once on device dev:
   known-good shaders for a game draw under test. */
bool o2n_nvn_debug_shaders(DkDevice dev, const DkShader **vs, const DkShader **fs)
{
    static DkShader sh[2];
    static int state; /* 0 not tried, 1 loaded, 2 failed */
    if (state == 0) {
        state = 2;
        static const struct {
            const uint8_t *data;
            uint32_t size;
        } mods[2] = {{upscale_vsh_dksh, upscale_vsh_dksh_size},
                     {benchconst_fsh_dksh, benchconst_fsh_dksh_size}};
        uint32_t ctl[2], csz[2], off[2], total = 0;
        for (unsigned i = 0; i < 2; i++) {
            uint32_t h[4] = {0};
            memcpy(h, mods[i].data, sizeof(h));
            if (h[0] != 0x48534B44u || (uint64_t)h[2] + h[3] > mods[i].size || !h[3]) {
                O2N_ERR("drawfix: built-in shader %u is not a DKSH module", i);
                return false;
            }
            ctl[i] = h[2];
            csz[i] = h[3];
            off[i] = total;
            total = up(total + h[3], DK_SHADER_CODE_ALIGNMENT);
        }
        DkMemBlockMaker mm;
        dkMemBlockMakerDefaults(&mm, dev,
                                up(total + DK_SHADER_CODE_UNUSABLE_SIZE, DK_MEMBLOCK_ALIGNMENT));
        mm.flags = DkMemBlockFlags_CpuUncached | DkMemBlockFlags_GpuCached | DkMemBlockFlags_Code;
        DkMemBlock code = o2n_nvn_memblock(&mm);
        if (!code) {
            O2N_ERR("drawfix: no code memory for the built-in shaders");
            return false;
        }
        uint32_t e0 = o2n_nvn_dk_errors();
        for (unsigned i = 0; i < 2; i++) {
            memcpy((uint8_t *)dkMemBlockGetCpuAddr(code) + off[i], mods[i].data + ctl[i], csz[i]);
            DkShaderMaker sm;
            dkShaderMakerDefaults(&sm, code, off[i]);
            sm.control = mods[i].data;
            dkShaderInitialize(&sh[i], &sm);
            if (o2n_nvn_dk_errors() != e0 || !dkShaderIsValid(&sh[i])) {
                O2N_ERR("drawfix: built-in shader %u refused", i);
                return false;
            }
        }
        state = 1;
        O2N_INFO("drawfix: built-in shaders loaded (code block at GPU 0x%lx)",
                 (unsigned long)dkMemBlockGetGpuAddr(code));
    }
    if (state != 1) {
        return false;
    }
    *vs = &sh[0];
    *fs = &sh[1];
    return true;
}
