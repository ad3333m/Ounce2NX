/* The command block and GPU macro of MultiDraw*IndirectCount (nvn_dk.c,
   gpu_draw_count): the GPU's macro engine reads the draw count, not the CPU.

   Parameters of the macro: the record count, the draw count, then 5 words a
   record (index count, instances, first index, base vertex, base instance).
   The first `count` records are drawn as deko3d 0.5.0's DrawIndexed macro
   does (its draw.mme), the rest are read and dropped. A record far out of
   range (left over in memory) is left out too, as on the CPU path: 2^24
   indices, 2^16 instances, first index 2^27, base instance 2^20 or more, a
   base vertex outside +-2^26.

   deko3d's own macros take instruction RAM 0..0xb4 and start slots 0..13.
   This one goes in at 0x100 and slot 0x7f with every call (a new channel
   needs no set-up). MmeScratch[14] and [15] (methods 0xd16, 0xd17), which
   deko3d does not use, hold VertexBeginGl for the first instance and for the
   later ones. tests/profile/test_draw_count_macro.py runs it. */
#pragma once
#include <stdint.h>

#define O2N_DRAW_COUNT_MAX 1024u /* records; 2 + 5 * n must fit a 13-bit count */

static const uint32_t k_o2n_draw_count_macro[] = {
    /* 0: r2 = records left, r5 = draws left */
    0x00000a11, 0x00000501,
    /* 2: r6 count, r7 instances, r1 first, r3 base vertex, r4 base instance */
    0x00000601, 0x00000701, 0x00000101, 0x00000301, 0x00000401,
    /* 7: no draws or no instances left: to 41 */
    0x0008a807, 0xffffd211, 0x00083807, 0xffffed11,
    /* 11: DrawElementsFirst; the range checks: to 41 */
    0x017dc021, 0x00000840, 0x01764112, 0x2a318912, 0x6c21c912, 0x00064817, 0x03290112,
    0x0005c817, 0x01b4c112, 0x00004911, 0x01424112, 0x0004c817,
    /* 23: DrawBaseVertex, DrawBaseInstance, VertexIdBase */
    0x05434021, 0x00001840, 0x00002040, 0x01118021, 0x00001840,
    /* 28: constant bank 0's base vertex (0x640) and instance (0x644) */
    0x0638c021, 0x01900041, 0x00001840, 0x00002040,
    /* 32: one VertexBeginGl, DrawElementsCount, VertexEndGl an instance */
    0x03458115, 0x01618021, 0x00000840, 0x017e0021, 0x00003040, 0x01614071, 0xffffff11,
    0xfffeb817, 0x0345c115,
    /* 41: the next record; at the end all four back to 0 */
    0xfff65017, 0x0638c021, 0x01900041, 0x00000040, 0x00000040, 0x014340f1, 0x01118071};

#define O2N_DRAW_COUNT_MACRO_WORDS \
    ((uint32_t)(sizeof(k_o2n_draw_count_macro) / sizeof(k_o2n_draw_count_macro[0])))
#define O2N_DRAW_COUNT_BLOCK_WORDS (O2N_DRAW_COUNT_MACRO_WORDS + 14u)

/* The command words before the count and the records, which the GPU reads
   from their own buffers right after them (O2N_DRAW_COUNT_BLOCK_WORDS). */
static inline void o2n_draw_count_block(uint32_t *w, uint32_t prim, uint32_t records,
                                        uint64_t bank, uint32_t bank_size)
{
    const uint32_t n = O2N_DRAW_COUNT_MACRO_WORDS;
    *w++ = 0xA0000045u | (n + 1u) << 16; /* the macro at instruction RAM 0x100 */
    *w++ = 0x100;
    for (uint32_t i = 0; i < n; i++) {
        *w++ = k_o2n_draw_count_macro[i];
    }
    *w++ = 0xA0020047u; /* start slot 0x7f */
    *w++ = 0x7F;
    *w++ = 0x100;
    *w++ = 0x20020D16u; /* MmeScratch[14], [15] */
    *w++ = prim;
    *w++ = prim | 1u << 26;                              /* InstanceNext */
    *w++ = 0x200308E0u; /* ConstbufSelector: bank 0 of the vertex stage. The game's shaders
                           read the base instance there (0x644), none deko3d's own words */
    *w++ = bank_size;
    *w++ = (uint32_t)(bank >> 32);
    *w++ = (uint32_t)bank;
    *w++ = 0xA0000EFEu | (2u + 5u * records) << 16;      /* call slot 0x7f */
    *w = records;
}

/* The command words before an indirect draw's arguments (n words, the base
   instance last), sent right after them as a constant update of bank that
   ends at offset at (as dkCmdBufPushConstants does it). */
#define O2N_BASE_INSTANCE_BLOCK_WORDS 7u
static inline void o2n_base_instance_block(uint32_t *w, uint64_t bank, uint32_t bank_size,
                                           uint32_t at, uint32_t n)
{
    *w++ = 0x200408E0u; /* ConstbufSelector size, address; LoadConstbufOffset */
    *w++ = bank_size;
    *w++ = (uint32_t)(bank >> 32);
    *w++ = (uint32_t)bank;
    *w++ = at - 4u * (n - 1u);
    *w++ = 0x80000000u | 0x68Bu; /* PipeNop */
    *w = 0x600008E4u | n << 16; /* LoadConstbufData */
}
