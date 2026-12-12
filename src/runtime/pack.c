/* Packed memory: see o2n/pack.h.

   o2n_pack_fault and o2n_pack_own_fault run in the exception entry, on its
   own stack, while the faulting thread may hold any lock of the runtime's
   but this file's: so this file uses general registers only (the entry
   saves no SIMD state), copies by hand (no libc), and logs nothing from the
   restore paths. */
#pragma GCC target("general-regs-only")
#pragma GCC optimize("no-tree-loop-distribute-patterns")

#include <switch.h>

#include <stdlib.h>

#include "o2n/commit.h"
#include "o2n/commit_boot.h"
#include "o2n/gate.h"
#include "o2n/giveback.h"
#include "o2n/log.h"
#include "o2n/pack.h"
#include "o2n/reclaim.h"

#define CHUNK 0x10000u
#define UNIT 512u
#define UPP (CHUNK / UNIT) /* units a store page */
#define MAX_PACKED (48u * 1024u) /* kept packed only below this */
#define BACKOFF_GIVE_UP 5
#define REJECT_SECONDS 300u

uint64_t *g_o2n_pack_bits;
uint64_t *g_o2n_pack_own_bits;
/* The exception entry's stack for o2n_pack_fault (the kernel lets one
   thread at a time into a user exception). */
uint8_t g_o2n_pack_stack[16384] __attribute__((aligned(16)));

/* What a chunk's packing keeps: its store blob, how often it came back, when
   it may be packed again and what an earlier read found. */
typedef struct {
    uint32_t ref;    /* store unit + 1, or 0 */
    uint16_t len;    /* compressed bytes */
    uint8_t backn;   /* times it came back */
    uint8_t packn;   /* times it was packed (crash notes) */
    uint32_t until;  /* not packed again before this (seconds) */
    uint32_t seen_s; /* since when seen holds (seconds), 0 never read */
    uint64_t seen;   /* the hash an earlier read found */
    uint32_t packed_s; /* when it was last packed (seconds), 0 never */
    uint32_t back_s;   /* when it last came back or was dropped (seconds), 0 never */
} Slot;

static uint32_t g_lock;
static uint64_t g_nchunks;
static Slot *g_lslot; /* the lazy heap's chunks */
/* The game's own memory (o2n/giveback.h covered range): slots in segments
   of OSEG chunks, made by the supervisor as it first reads a segment.
   Segments of 64 MiB (32 KiB of slots each), not 1 GiB (512 KiB each): the
   game's maps are spread over its 55 GiB range, and 1 GiB segments could
   take 27 MiB of the 80 MiB runtime heap (OoT run28: the heap grew from 57
   to 72 MiB as own packing began; EVT135 crashed with the heap full). The
   covered range stays OSEG_MAX << OSEG_SHIFT chunks (64 GiB). */
#define OSEG_SHIFT 10u
#define OSEG (1u << OSEG_SHIFT)
#define OSEG_MAX 1024u
static Slot *g_oseg[OSEG_MAX];
static uint64_t g_obase, g_onchunks;
static uint32_t g_osegs;
static bool g_own;
static uint64_t g_store, g_npages;
static uint64_t (*g_pbits)[2];
static uint8_t *g_pused;
static uint8_t *g_pmapped;
static uint64_t g_tmp; /* a stack-region alias for restores */
static bool g_on;

static struct {
    uint64_t packed_now, own_now, units_now, pages_now, packs, faults, ranges, discards, cancels,
        rejects, changed, unmap_failed, restore_failed, alias_failed, page_failed, raw, comp,
        gave_up, unreadable, not_plain, noted, young, stages, own_packs, own_back, alias_moves,
        held_ticks;
} g_st;

static uint8_t g_scratch[MAX_PACKED + 1024];
/* The chunk as prepare read it: a chunk marked mapped can still be out of
   reach (the source of the game's svcMapMemory, a thread stack: run 30 read
   one and crashed), so it is copied by the safe reader and packed from the
   copy. */
static uint8_t g_copy[CHUNK] __attribute__((aligned(64)));
static uint32_t g_ht[4096];

/* A waiter sleeps for real after a few yields: svcSleepThread(0) yields to
   threads of the same priority only, so a higher-priority waiter on the
   holder's core would never let it finish (runs 35 and 36 froze for good
   once restores took the alias and held the lock longer). */
static inline void lock(void)
{
    for (uint32_t i = 0; __atomic_exchange_n(&g_lock, 1, __ATOMIC_ACQUIRE); i++) {
        svcSleepThread(i < 4 ? 0 : 50000);
    }
}

static inline bool trylock(void)
{
    return !__atomic_exchange_n(&g_lock, 1, __ATOMIC_ACQUIRE);
}

static inline void unlock(void)
{
    __atomic_store_n(&g_lock, 0, __ATOMIC_RELEASE);
}

static inline uint32_t now_s(void)
{
    return (uint32_t)(armGetSystemTick() / 19200000ull);
}

static inline bool bit_get(const uint64_t *b, uint64_t i)
{
    return (__atomic_load_n(&b[i / 64], __ATOMIC_ACQUIRE) >> (i % 64)) & 1;
}

static inline void bit_set1(uint64_t *b, uint64_t i)
{
    __atomic_fetch_or(&b[i / 64], 1ull << (i % 64), __ATOMIC_ACQ_REL);
}

static inline void bit_clr(uint64_t *b, uint64_t i)
{
    __atomic_fetch_and(&b[i / 64], ~(1ull << (i % 64)), __ATOMIC_ACQ_REL);
}

static inline uint64_t chunk_idx(uint64_t chunk)
{
    return (chunk - g_o2n_commit.base) >> 16;
}

bool o2n_pack_on(void)
{
    return g_on;
}

static bool g_lazy_off;

void o2n_pack_lazy_off(void)
{
    g_lazy_off = true;
}

bool o2n_pack_lazy_on(void)
{
    return g_on && !g_lazy_off;
}

/* ---- the store: 64 KiB pages of 512-byte units, a blob in one page */

static bool run_find(uint64_t p, uint32_t k, uint32_t *at)
{
    uint32_t n = 0;
    for (uint32_t u = 0; u < UPP; u++) {
        if ((g_pbits[p][u / 64] >> (u % 64)) & 1) {
            n = 0;
            continue;
        }
        if (++n == k) {
            *at = u + 1 - k;
            return true;
        }
    }
    return false;
}

/* Locked. Returns a unit + 1, or 0. */
static uint32_t units_alloc(uint32_t k)
{
    for (int pass = 0; pass < 2; pass++) {
        for (uint64_t p = 0; p < g_npages; p++) {
            if ((pass == 0) != (g_pmapped[p] != 0) || UPP - g_pused[p] < k) {
                continue;
            }
            uint32_t at;
            if (!run_find(p, k, &at)) {
                continue;
            }
            if (!g_pmapped[p]) {
                if (o2n_commit_svc_map(g_store + p * CHUNK, CHUNK)) {
                    g_st.page_failed++;
                    return 0;
                }
                g_pmapped[p] = 1;
                g_st.pages_now++;
            }
            for (uint32_t u = at; u < at + k; u++) {
                g_pbits[p][u / 64] |= 1ull << (u % 64);
            }
            g_pused[p] = (uint8_t)(g_pused[p] + k);
            g_st.units_now += k;
            return (uint32_t)(p * UPP + at + 1);
        }
    }
    return 0;
}

/* Locked. */
static void units_free(uint32_t ref, uint32_t bytes)
{
    uint32_t k = (bytes + UNIT - 1) / UNIT;
    uint64_t p = (ref - 1) / UPP;
    uint32_t at = (ref - 1) % UPP;
    for (uint32_t u = at; u < at + k; u++) {
        g_pbits[p][u / 64] &= ~(1ull << (u % 64));
    }
    g_pused[p] = (uint8_t)(g_pused[p] - k);
    g_st.units_now -= k;
    if (!g_pused[p] && g_pmapped[p]) {
        if (!o2n_commit_svc_unmap(g_store + p * CHUNK, CHUNK)) {
            g_pmapped[p] = 0;
            g_st.pages_now--;
        }
    }
}

static inline const uint8_t *blob(uint32_t ref)
{
    return (const uint8_t *)(uintptr_t)(g_store + (uint64_t)(ref - 1) * UNIT);
}

/* ---- LZ4 block format */

static inline uint32_t rd32(const uint8_t *p)
{
    return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

static uint32_t emit_len(uint8_t *d, uint32_t o, uint32_t cap, uint32_t v)
{
    while (v >= 255) {
        if (o >= cap) {
            return UINT32_MAX;
        }
        d[o++] = 255;
        v -= 255;
    }
    if (o >= cap) {
        return UINT32_MAX;
    }
    d[o++] = (uint8_t)v;
    return o;
}

/* Greedy LZ4: the packed size, or 0 if it does not fit cap. */
static uint32_t lz_enc(const uint8_t *s, uint32_t n, uint8_t *d, uint32_t cap)
{
    for (uint32_t i = 0; i < 4096; i++) {
        g_ht[i] = 0;
    }
    uint32_t i = 0, anchor = 0, o = 0;
    while (i + 12 <= n) {
        uint32_t v = rd32(s + i);
        uint32_t h = (v * 2654435761u) >> 20;
        uint32_t c = g_ht[h];
        g_ht[h] = i + 1;
        if (c && i - (c - 1) <= 65535 && rd32(s + c - 1) == v) {
            uint32_t m = c - 1, len = 4;
            while (i + len < n - 5 && s[m + len] == s[i + len]) {
                len++;
            }
            uint32_t lit = i - anchor, ml = len - 4;
            if (o + 1 + lit + 8 > cap) {
                return 0;
            }
            uint32_t tok = o++;
            d[tok] = (uint8_t)((lit >= 15 ? 15 : lit) << 4 | (ml >= 15 ? 15 : ml));
            if (lit >= 15 && (o = emit_len(d, o, cap, lit - 15)) == UINT32_MAX) {
                return 0;
            }
            if (o + lit + 2 > cap) {
                return 0;
            }
            for (uint32_t k = 0; k < lit; k++) {
                d[o++] = s[anchor + k];
            }
            uint32_t off = i - m;
            d[o++] = (uint8_t)off;
            d[o++] = (uint8_t)(off >> 8);
            if (ml >= 15 && (o = emit_len(d, o, cap, ml - 15)) == UINT32_MAX) {
                return 0;
            }
            i += len;
            anchor = i;
            continue;
        }
        i++;
    }
    uint32_t lit = n - anchor;
    if (o + 1 + lit + lit / 255 + 1 > cap) {
        return 0;
    }
    d[o++] = (uint8_t)((lit >= 15 ? 15 : lit) << 4);
    if (lit >= 15 && (o = emit_len(d, o, cap, lit - 15)) == UINT32_MAX) {
        return 0;
    }
    for (uint32_t k = 0; k < lit; k++) {
        d[o++] = s[anchor + k];
    }
    return o;
}

static int32_t lz_dec(const uint8_t *s, uint32_t n, uint8_t *d, uint32_t cap)
{
    uint32_t i = 0, o = 0;
    while (i < n) {
        uint32_t t = s[i++];
        uint32_t lit = t >> 4;
        if (lit == 15) {
            uint32_t b;
            do {
                if (i >= n) {
                    return -1;
                }
                b = s[i++];
                lit += b;
            } while (b == 255);
        }
        if (i + lit > n || o + lit > cap) {
            return -1;
        }
        for (uint32_t k = 0; k < lit; k++) {
            d[o++] = s[i++];
        }
        if (i >= n) {
            break;
        }
        if (i + 2 > n) {
            return -1;
        }
        uint32_t off = (uint32_t)s[i] | (uint32_t)s[i + 1] << 8;
        i += 2;
        uint32_t ml = (t & 15) + 4;
        if ((t & 15) == 15) {
            uint32_t b;
            do {
                if (i >= n) {
                    return -1;
                }
                b = s[i++];
                ml += b;
            } while (b == 255);
        }
        if (!off || off > o || o + ml > cap) {
            return -1;
        }
        const uint8_t *m = d + o - off;
        if (off >= 8) {
            uint32_t k = 0;
            for (; k + 8 <= ml; k += 8) {
                uint64_t w;
                __builtin_memcpy(&w, m + k, 8);
                __builtin_memcpy(d + o + k, &w, 8);
            }
            for (; k < ml; k++) {
                d[o + k] = m[k];
            }
        } else {
            for (uint32_t k = 0; k < ml; k++) {
                d[o + k] = m[k];
            }
        }
        o += ml;
    }
    return (int32_t)o;
}

static uint64_t hash64k(const void *p)
{
    const uint64_t *w = (const uint64_t *)p;
    uint64_t h = 0x9e3779b97f4a7c15ull;
    for (uint32_t i = 0; i < CHUNK / 8; i++) {
        h = (h ^ w[i]) * 0x100000001b3ull;
        h ^= h >> 29;
    }
    return h;
}

/* ---- chunks and spaces */

/* The slot of the chunk at chunk (64 KiB aligned) and its packed bitmap and
   index; NULL if neither space covers it (or its own segment is not made
   and make is false). */
typedef struct {
    Slot *s;
    uint64_t *bits;
    uint64_t idx;
    bool own;
} Where;

static bool where(uint64_t chunk, bool make, Where *w)
{
    const O2nCommit *c = &g_o2n_commit;
    if (chunk >= c->base && ((chunk - c->base) >> 16) < g_nchunks) {
        w->idx = (chunk - c->base) >> 16;
        w->s = &g_lslot[w->idx];
        w->bits = g_o2n_pack_bits;
        w->own = false;
        return true;
    }
    if (!g_own || chunk < g_obase || ((chunk - g_obase) >> 16) >= g_onchunks) {
        return false;
    }
    uint64_t idx = (chunk - g_obase) >> 16;
    uint64_t seg = idx >> OSEG_SHIFT;
    Slot *s = __atomic_load_n(&g_oseg[seg], __ATOMIC_ACQUIRE);
    if (!s) {
        if (!make || g_osegs >= OSEG_MAX) {
            return false;
        }
        s = calloc(OSEG, sizeof(Slot));
        if (!s) {
            return false;
        }
        g_osegs++;
        __atomic_store_n(&g_oseg[seg], s, __ATOMIC_RELEASE);
    }
    w->idx = idx;
    w->s = &s[idx & (OSEG - 1)];
    w->bits = g_o2n_pack_own_bits;
    w->own = true;
    return true;
}

/* The give-back's bit of an own chunk: set (given back now) or cleared,
   with its byte counts. True if it changed. */
static bool gb_mark(uint64_t idx, bool set)
{
    O2nGiveback *g = &g_o2n_gb;
    uint64_t bit = 1ull << (idx % 64);
    if (set) {
        uint64_t old = __atomic_fetch_or(&g->bits[idx / 64], bit, __ATOMIC_ACQ_REL);
        if (old & bit) {
            return false;
        }
        uint64_t out = __atomic_add_fetch(&g->out, CHUNK, __ATOMIC_RELAXED);
        __atomic_add_fetch(&g->given, CHUNK, __ATOMIC_RELAXED);
        uint64_t peak = __atomic_load_n(&g->peak, __ATOMIC_RELAXED);
        while (out > peak && !__atomic_compare_exchange_n(&g->peak, &peak, out, true,
                                                          __ATOMIC_RELAXED, __ATOMIC_RELAXED)) {
        }
        return true;
    }
    uint64_t old = __atomic_fetch_and(&g->bits[idx / 64], ~bit, __ATOMIC_ACQ_REL);
    if (!(old & bit)) {
        return false;
    }
    uint64_t out = __atomic_load_n(&g->out, __ATOMIC_RELAXED);
    while (!__atomic_compare_exchange_n(&g->out, &out, out >= CHUNK ? out - CHUNK : 0, true,
                                        __ATOMIC_RELAXED, __ATOMIC_RELAXED)) {
    }
    __atomic_add_fetch(&g->taken, CHUNK, __ATOMIC_RELAXED);
    return true;
}

/* ---- set-up */

bool o2n_pack_init(uint64_t store, uint64_t store_size)
{
    const O2nCommit *c = &g_o2n_commit;
    if (c->shift != 16 || !store || store_size < CHUNK) {
        O2N_INFO("memory packing: off (%s)",
                 c->shift != 16 ? "lazy chunks are not 64 KiB" : "no store range");
        return false;
    }
    g_nchunks = c->cap >> 16;
    g_npages = store_size / CHUNK;
    uint64_t words = (g_nchunks + 63) / 64;
    uint64_t *bits = calloc(words, 8);
    g_lslot = calloc(g_nchunks, sizeof(Slot));
    g_pbits = calloc(g_npages, 16);
    g_pused = calloc(g_npages, 1);
    g_pmapped = calloc(g_npages, 1);
    if (!bits || !g_lslot || !g_pbits || !g_pused || !g_pmapped) {
        O2N_ERR("memory packing: off (no memory for its tables)");
        return false;
    }
    g_store = store;
    virtmemLock();
    void *t = virtmemFindStack(CHUNK, 0x4000);
    if (t && virtmemAddReservation(t, CHUNK)) {
        g_tmp = (uint64_t)(uintptr_t)t;
    }
    virtmemUnlock();
    __atomic_store_n(&g_o2n_pack_bits, bits, __ATOMIC_RELEASE);
    g_on = true;
    O2N_INFO("memory packing: on; store 0x%lx+%lu MiB, restore alias 0x%lx; mapped 64 KiB "
             "chunks of the lazy heap outside the NVN pools are kept LZ4-packed while unused, "
             "when the process runs short",
             (unsigned long)store, (unsigned long)(store_size >> 20), (unsigned long)g_tmp);
    if (g_lazy_off) {
        O2N_INFO("memory packing: the lazy heap is left out (memory_pack = own): only the "
                 "memory the game maps itself is packed");
    }
    return true;
}

bool o2n_pack_own_init(void)
{
    const O2nGiveback *g = &g_o2n_gb;
    if (!g_on || g_own || !g->bits || !g->size) {
        return g_own;
    }
    g_obase = g->base;
    g_onchunks = g->size >> 16;
    if (((g_onchunks + OSEG - 1) >> OSEG_SHIFT) > OSEG_MAX) {
        g_onchunks = (uint64_t)OSEG_MAX << OSEG_SHIFT;
    }
    /* Bits for the whole covered range: the exception entry indexes them
       by the give-back's chunk index. */
    uint64_t *bits = calloc(((g->size >> 16) + 63) / 64, 8);
    if (!bits) {
        O2N_ERR("memory packing: the game's own memory is not packed (no memory for its bits)");
        return false;
    }
    __atomic_store_n(&g_o2n_pack_own_bits, bits, __ATOMIC_RELEASE);
    g_own = true;
    O2N_INFO("memory packing: the memory the game maps itself is packed too (0x%lx+%lu MiB "
             "covered)",
             (unsigned long)g_obase, (unsigned long)((g_onchunks << 16) >> 20));
    return true;
}

/* ---- packing (supervisor) */

bool o2n_pack_candidate(uint64_t chunk)
{
    Where w;
    if (!g_on || !where(chunk, true, &w) || (!w.own && g_lazy_off) || bit_get(w.bits, w.idx) ||
        w.s->ref) {
        return false;
    }
    return w.s->backn < BACKOFF_GIVE_UP && now_s() >= w.s->until;
}

static bool plain_chunk(uint64_t chunk)
{
    MemoryInfo mi;
    u32 pi;
    return R_SUCCEEDED(svcQueryMemory(&mi, &pi, chunk)) && mi.type == 0x05 &&
           mi.perm == Perm_Rw && mi.attr == 0 && mi.addr <= chunk &&
           chunk + CHUNK <= mi.addr + mi.size;
}

int o2n_pack_prepare(uint64_t chunk, uint64_t *hash)
{
    Where w;
    if (!where(chunk, true, &w)) {
        return 0;
    }
    Slot *s = w.s;
    /* Plain read-write memory only, checked first: a fault in the safe
       reader would wait for the user exception slot, which a game thread
       waiting there for memory holds (the exception entry). */
    if (!plain_chunk(chunk)) {
        s->until = now_s() + 30u;
        g_st.unreadable++;
        return 0;
    }
    /* The bytes may change while they are copied: the commit hashes the
       chunk again with the game paused, and packs it only if it matches
       the copy. */
    if (o2n_safe_copy(g_copy, (const void *)(uintptr_t)chunk, CHUNK)) {
        s->until = now_s() + REJECT_SECONDS;
        g_st.unreadable++;
        return 0;
    }
    uint64_t h = hash64k(g_copy);
    /* Cold: the same bytes as a read at least O2N_PACK_COLD_SECONDS ago
       (a chunk the game writes is left alone; one it restores starts over). */
    uint32_t t = now_s();
    if (!s->seen_s || s->seen != h) {
        s->seen = h;
        s->seen_s = t ? t : 1;
        g_st.noted++;
        return 0;
    }
    if (t - s->seen_s < O2N_PACK_COLD_SECONDS) {
        g_st.young++;
        return 0;
    }
    uint32_t n = lz_enc(g_copy, CHUNK, g_scratch, MAX_PACKED);
    if (!n) {
        s->until = t + REJECT_SECONDS;
        g_st.rejects++;
        return 0;
    }
    lock();
    uint32_t ref = units_alloc((n + UNIT - 1) / UNIT);
    if (ref) {
        uint8_t *dst = (uint8_t *)(uintptr_t)(g_store + (uint64_t)(ref - 1) * UNIT);
        for (uint32_t k = 0; k < n; k++) {
            dst[k] = g_scratch[k];
        }
        s->ref = ref;
        s->len = (uint16_t)n;
    }
    unlock();
    *hash = h;
    return ref ? 1 : -1;
}

void o2n_pack_cancel(uint64_t chunk)
{
    Where w;
    if (!where(chunk, false, &w)) {
        return;
    }
    lock();
    if (w.s->ref && !bit_get(w.bits, w.idx)) {
        units_free(w.s->ref, w.s->len);
        w.s->ref = 0;
        g_st.cancels++;
    }
    unlock();
}

bool o2n_pack_commit(uint64_t chunk, uint64_t hash)
{
    O2nCommit *c = &g_o2n_commit;
    Where w;
    if (!where(chunk, false, &w) || !w.s->ref) {
        return false;
    }
    Slot *s = w.s;
    if (w.own ? o2n_gb_is_out(&g_o2n_gb, chunk)
              : !o2n_commit_mapped(c, chunk) || o2n_commit_has_holes(c, chunk)) {
        return false;
    }
    /* Read with the game paused: a fault now would wait for the user
       exception slot a paused game thread may hold, so the chunk must be
       plain read-write memory (the svcMapMemory source of a thread stack is
       not). */
    if (!plain_chunk(chunk)) {
        g_st.not_plain++;
        s->until = now_s() + REJECT_SECONDS;
        return false;
    }
    if (hash64k((const void *)(uintptr_t)chunk) != hash) {
        g_st.changed++;
        s->until = now_s() + 30u;
        return false;
    }
    if (!trylock()) {
        return false;
    }
    /* Marked before the unmap: a touch after it finds the packed bit. */
    bit_set1(w.bits, w.idx);
    if (w.own) {
        gb_mark(w.idx, true);
    } else {
        bit_clr(c->bitmap, w.idx);
    }
    if (o2n_commit_svc_unmap(chunk, CHUNK)) {
        if (w.own) {
            gb_mark(w.idx, false);
        } else {
            bit_set1(c->bitmap, w.idx);
        }
        bit_clr(w.bits, w.idx);
        g_st.unmap_failed++;
        s->until = now_s() + REJECT_SECONDS;
        unlock();
        return false;
    }
    if (w.own) {
        g_st.own_now++;
        g_st.own_packs++;
    } else {
        __atomic_fetch_sub(&c->chunks, 1, __ATOMIC_RELAXED);
    }
    g_st.packed_now++;
    g_st.packs++;
    s->packn = (uint8_t)(s->packn < 255 ? s->packn + 1 : 255);
    s->packed_s = now_s() | 1;
    g_st.raw += CHUNK;
    g_st.comp += s->len;
    unlock();
    return true;
}

/* ---- restoring (any thread, the exception entry included) */

/* The game's other threads are paused from the map of a chunk to its alias:
   between those two SVCs the chunk is mapped with zeros, and a thread that
   reads or writes it then (no fault: it is mapped) would see zeros or lose
   its write under the restored data (runs 34 and 37 crashed on null
   pointers soon after own memory came back). Under the pack lock: one
   restore at a time. */
static uint32_t g_ph[O2N_GATE_MAX_THREADS];
static bool g_pp[O2N_GATE_MAX_THREADS];
static uint32_t g_npp;

static void others_pause(void)
{
    u64 self = 0;
    svcGetThreadId(&self, CUR_THREAD_HANDLE);
    g_npp = o2n_gate_threads(g_ph, O2N_GATE_MAX_THREADS);
    for (uint32_t i = 0; i < g_npp; i++) {
        u64 tid = 0;
        g_pp[i] = !(R_SUCCEEDED(svcGetThreadId(&tid, g_ph[i])) && tid == self) &&
                  R_SUCCEEDED(svcSetThreadActivity(g_ph[i], ThreadActivity_Paused));
    }
}

static void others_resume(void)
{
    for (uint32_t i = 0; i < g_npp; i++) {
        if (g_pp[i]) {
            svcSetThreadActivity(g_ph[i], ThreadActivity_Runnable);
        }
    }
    g_npp = 0;
}

/* A free 64 KiB in the stack region for the restore alias, as the kernel
   sees it now (QueryMemory only: safe in the exception entry). The game
   places its own stack aliases there without the runtime's reservations
   (run 34: every restore found the first spot taken), so a taken spot moves
   the alias. 0 if none. */
static uint64_t alias_find(void)
{
    u64 base = 0, size = 0;
    if (R_FAILED(svcGetInfo(&base, InfoType_StackRegionAddress, CUR_PROCESS_HANDLE, 0)) ||
        R_FAILED(svcGetInfo(&size, InfoType_StackRegionSize, CUR_PROCESS_HANDLE, 0)) ||
        size < 2 * CHUNK) {
        return 0;
    }
    uint64_t end = base + size;
    /* From the top down in steps, so the game's allocations (from wherever
       it starts) and this one rarely meet. */
    for (uint64_t probe = end; probe > base;) {
        MemoryInfo mi;
        u32 pi;
        if (R_FAILED(svcQueryMemory(&mi, &pi, probe - 1))) {
            return 0;
        }
        uint64_t lo = mi.addr > base ? mi.addr : base;
        uint64_t hi = mi.addr + mi.size < end ? mi.addr + mi.size : end;
        if (mi.type == 0 /* Free */ && hi - lo >= 2 * CHUNK) {
            return (hi - CHUNK) & ~(uint64_t)(CHUNK - 1);
        }
        if (mi.addr <= base) {
            break;
        }
        probe = mi.addr;
    }
    return 0;
}

static uint32_t restore(uint64_t chunk, bool fault)
{
    O2nCommit *c = &g_o2n_commit;
    Where w;
    if (!where(chunk, false, &w)) {
        return 0;
    }
    Slot *s = w.s;
    uint32_t rc = 0;
    bool paused = false;
    for (uint32_t tries = 0;; tries++) {
        lock();
        if (!bit_get(w.bits, w.idx)) {
            unlock();
            return 0;
        }
        /* Not while a reclaim pass has the game paused (its resume would
           undo ours, ours its): the pass lock, then the game's threads. */
        o2n_pause_lock();
        u64 t0 = armGetSystemTick();
        others_pause();
        rc = o2n_commit_svc_map(chunk, CHUNK);
        if (!rc) {
            paused = true;
            g_st.held_ticks += armGetSystemTick() - t0;
            break;
        }
        others_resume();
        o2n_pause_unlock();
        unlock();
        if (!o2n_commit_rc_waits(rc) || tries >= O2N_COMMIT_OOM_TRIES) {
            g_st.restore_failed++;
            return rc;
        }
        __atomic_store_n(&c->oom_want, 1, __ATOMIC_RELEASE);
        __atomic_fetch_add(&c->oom_waits, 1, __ATOMIC_RELAXED);
        svcSleepThread(O2N_COMMIT_OOM_WAIT_NS);
    }
    uint8_t *dst = (uint8_t *)(uintptr_t)chunk;
    bool alias = false;
    for (int t = 0; t < 2 && !alias; t++) {
        if (t) {
            uint64_t n = alias_find();
            if (!n) {
                break;
            }
            g_tmp = n;
            g_st.alias_moves++;
        }
        if (g_tmp && R_SUCCEEDED(svcMapMemory((void *)(uintptr_t)g_tmp,
                                              (void *)(uintptr_t)chunk, CHUNK))) {
            dst = (uint8_t *)(uintptr_t)g_tmp;
            alias = true;
        }
    }
    /* With the alias the chunk is out of reach (a touch faults and waits
       for this restore): the game runs on. Without it, it stays paused
       until the data is in. */
    if (alias && paused) {
        others_resume();
        o2n_pause_unlock();
        paused = false;
    }
    if (!alias) {
        g_st.alias_failed++;
    }
    int32_t got = lz_dec(blob(s->ref), s->len, dst, CHUNK);
    if (alias) {
        svcUnmapMemory((void *)(uintptr_t)g_tmp, (void *)(uintptr_t)chunk, CHUNK);
    }
    if (paused) {
        others_resume();
        o2n_pause_unlock();
    }
    if (got != (int32_t)CHUNK) {
        g_st.restore_failed++;
    }
    units_free(s->ref, s->len);
    s->ref = 0;
    s->seen_s = 0;
    s->back_s = now_s() | 1;
    /* Mapped before no longer packed: a zero fill (o2n_commit_zero_fill)
       that reads neither bit would skip a chunk that is about to hold data. */
    if (w.own) {
        gb_mark(w.idx, false);
        g_st.own_now--;
        g_st.own_back++;
    } else {
        o2n_commit_mark(c, w.idx);
    }
    bit_clr(w.bits, w.idx);
    g_st.packed_now--;
    if (fault) {
        g_st.faults++;
    } else {
        g_st.ranges++;
    }
    uint32_t n = s->backn < 255 ? ++s->backn : 255;
    if (n >= BACKOFF_GIVE_UP) {
        g_st.gave_up++;
    }
    s->until = now_s() + (30u << (n < 4 ? n - 1 : 3));
    unlock();
    return got == (int32_t)CHUNK ? 0 : 0xffffu;
}

/* The SDK's preemption-free sections: a thread with a nonzero disable count
   (svc::ThreadLocalRegion at TLS + 0x100) that an interrupt reaches is
   pinned, and a pinned thread may call almost no SVC (the kernel takes any
   other as an undefined one and the process dies: runs 39 and 40, at
   GetThreadId in a restore from a fault in such a section). Around a
   restore the count is 0, so no interrupt pins the thread; the game's count
   comes back after. A thread pinned already (the entry sends those through
   o2n_unpin_tramp first, so only one pinned since) is resumed without the
   restore: it faults again and is let go there. Letting it go here would
   take its ReturnFromException away (run 43). */
extern uint64_t g_o2n_unpin_count;
static uint32_t g_pinned_retry;

static uint32_t restore_safe(uint64_t chunk, bool fault)
{
    volatile uint16_t *t = (volatile uint16_t *)((uint8_t *)armGetTls() + 0x100);
    uint16_t saved = t[0];
    t[0] = 0;
    if (t[1]) {
        t[0] = saved;
        g_pinned_retry++;
        return 0;
    }
    uint32_t rc = restore(chunk & ~(uint64_t)(CHUNK - 1), fault);
    t[0] = saved;
    return rc;
}

uint32_t o2n_pack_fault(uint64_t chunk)
{
    return restore_safe(chunk, true);
}

uint32_t o2n_pack_own_fault(uint64_t chunk)
{
    return restore_safe(chunk, true);
}

uint32_t o2n_pack_restore_one(uint64_t chunk)
{
    return restore_safe(chunk, false);
}

/* Calls fn for every packed chunk [addr, addr + size) touches (whole: the
   chunks it covers whole only), in either space. */
static uint32_t each_packed(uint64_t addr, uint64_t size, bool whole,
                            uint32_t (*fn)(uint64_t chunk))
{
    if (!g_on || !size) {
        return 0;
    }
    uint64_t end = addr + size < addr ? UINT64_MAX : addr + size;
    uint64_t lo = whole ? (addr + CHUNK - 1) & ~(uint64_t)(CHUNK - 1)
                        : addr & ~(uint64_t)(CHUNK - 1);
    uint64_t hi = whole ? end & ~(uint64_t)(CHUNK - 1) : end;
    const O2nCommit *c = &g_o2n_commit;
    /* The two spaces' bounds, so a large range costs no slot lookups outside
       them. */
    uint64_t sp[2][2] = {{c->base, c->base + (g_nchunks << 16)},
                         {g_obase, g_own ? g_obase + (g_onchunks << 16) : g_obase}};
    for (int k = 0; k < 2; k++) {
        uint64_t a = lo > sp[k][0] ? lo : sp[k][0];
        uint64_t b = hi < sp[k][1] ? hi : sp[k][1];
        uint64_t *bits = k ? g_o2n_pack_own_bits : g_o2n_pack_bits;
        if (!bits) {
            continue;
        }
        for (; a < b; a += CHUNK) {
            uint64_t idx = (a - sp[k][0]) >> 16;
            if (bit_get(bits, idx)) {
                uint32_t rc = fn(a);
                if (rc) {
                    return rc;
                }
            }
        }
    }
    return 0;
}

uint32_t o2n_pack_restore_range(uint64_t addr, uint64_t size)
{
    return each_packed(addr, size, false, o2n_pack_restore_one);
}

static uint32_t discard_one(uint64_t chunk)
{
    Where w;
    if (!where(chunk, false, &w)) {
        return 0;
    }
    lock();
    if (bit_get(w.bits, w.idx)) {
        units_free(w.s->ref, w.s->len);
        w.s->ref = 0;
        w.s->seen_s = 0;
        w.s->back_s = now_s() | 1;
        bit_clr(w.bits, w.idx);
        g_st.packed_now--;
        if (w.own) {
            g_st.own_now--;
        }
        g_st.discards++;
    }
    unlock();
    return 0;
}

/* The crash log's note on a register that points into a packable space:
   what packing did to its chunk. No lock (the crashed thread may hold it):
   the fields are read as they are. */
void o2n_pack_crash_note(const char *name, uint64_t addr)
{
    Where w;
    if (!g_on || !where(addr & ~(uint64_t)(CHUNK - 1), false, &w)) {
        return;
    }
    const Slot *s = w.s;
    uint32_t now = now_s();
    bool packed = bit_get(w.bits, w.idx);
    if (!packed && !s->packn) {
        O2N_ERR("  pack: %s 0x%lx (%s chunk) was never packed", name, (unsigned long)addr,
                w.own ? "own" : "lazy");
        return;
    }
    O2N_ERR("  pack: %s 0x%lx (%s chunk 0x%lx): %s; packed %u times, last %ld s ago; came back "
            "%u times, last %ld s ago; read for packing %ld s ago (now %u s)",
            name, (unsigned long)addr, w.own ? "own" : "lazy",
            (unsigned long)(addr & ~(uint64_t)(CHUNK - 1)), packed ? "PACKED NOW" : "mapped",
            s->packn, s->packed_s ? (long)(now - s->packed_s) : -1L, s->backn,
            s->back_s ? (long)(now - s->back_s) : -1L, s->seen_s ? (long)(now - s->seen_s) : -1L,
            now);
}

static uint64_t g_drop_zf;

void o2n_pack_discard(uint64_t chunk)
{
    if (g_on) {
        g_drop_zf++;
        (void)discard_one(chunk & ~(uint64_t)(CHUNK - 1));
    }
}

uint32_t o2n_pack_unmap_ahead(uint64_t addr, uint64_t size)
{
    if (!g_own || !size) {
        return 0;
    }
    /* The chunks it covers whole lose their data with the unmap; the edges
       it covers in part keep the rest, so they come back first. */
    (void)each_packed(addr, size, true, discard_one);
    uint64_t end = addr + size;
    uint32_t rc = 0;
    if (addr & (CHUNK - 1)) {
        rc = o2n_pack_restore_range(addr, 1);
    }
    if (!rc && (end & (CHUNK - 1))) {
        rc = o2n_pack_restore_range(end - 1, 1);
    }
    return rc;
}

void o2n_pack_log(bool final)
{
    if (!g_on || (!g_st.packs && !final)) {
        return;
    }
    O2N_INFO("memory packing: %lu MiB packed now (%lu MiB of it the game's own memory) in %lu "
             "MiB of store (%lu packs in all, %lu of the game's own memory; packed to %lu%%); "
             "came back: %lu by touch, %lu for an SVC or a pool (%lu of the game's own); %lu "
             "dropped; %lu left for good; %u own segments",
             (unsigned long)((g_st.packed_now * CHUNK) >> 20),
             (unsigned long)((g_st.own_now * CHUNK) >> 20),
             (unsigned long)((g_st.pages_now * CHUNK) >> 20), (unsigned long)g_st.packs,
             (unsigned long)g_st.own_packs,
             (unsigned long)(g_st.raw ? g_st.comp * 100 / g_st.raw : 0),
             (unsigned long)g_st.faults, (unsigned long)g_st.ranges,
             (unsigned long)g_st.own_back, (unsigned long)g_st.discards,
             (unsigned long)g_st.gave_up, g_osegs);
    O2N_INFO("memory packing:   %lu not worth it or changing, %lu changed before the pause, %lu "
             "cancelled, %lu unmaps refused, %lu restores failed, %lu without the alias (moved "
             "%lu times, now 0x%lx), %lu store pages refused; %lu unreadable, %lu no plain "
             "memory at the pause",
             (unsigned long)g_st.rejects, (unsigned long)g_st.changed,
             (unsigned long)g_st.cancels, (unsigned long)g_st.unmap_failed,
             (unsigned long)g_st.restore_failed, (unsigned long)g_st.alias_failed,
             (unsigned long)g_st.alias_moves, (unsigned long)g_tmp,
             (unsigned long)g_st.page_failed, (unsigned long)g_st.unreadable,
             (unsigned long)g_st.not_plain);
    O2N_INFO("memory packing:   restores kept the game paused %lu ms in all; %u restores put "
             "off for a pinned thread, %lu pinned threads let go at the entry; %lu dropped by "
             "zero fills, %lu by unmaps",
             (unsigned long)(armTicksToNs(g_st.held_ticks) / 1000000ull), (unsigned)g_pinned_retry,
             (unsigned long)__atomic_load_n(&g_o2n_unpin_count, __ATOMIC_RELAXED),
             (unsigned long)g_drop_zf, (unsigned long)(g_st.discards - g_drop_zf));
}

void o2n_pack_log_stage(uint64_t ns, uint64_t scanned, uint64_t read, uint32_t ready,
                        uint64_t packed_bytes, uint32_t pauses, bool store_full)
{
    uint64_t k = ++g_st.stages;
    if (k > 40 && k % 25) {
        return;
    }
    O2N_INFO("memory packing: stage %lu: %lu ms, %lu chunks passed, %lu read, %u ready, %lu MiB "
             "packed in %u pauses%s; now %lu MiB packed (%lu own) in %lu MiB of store; in all "
             "%lu first reads or changed, %lu not cold yet, %lu not worth it, %lu changed "
             "before the pause, %lu unreadable, %lu came back (%lu by touch)",
             (unsigned long)k, (unsigned long)(ns / 1000000ull), (unsigned long)scanned,
             (unsigned long)read, ready, (unsigned long)(packed_bytes >> 20), pauses,
             store_full ? " (the store refused room)" : "",
             (unsigned long)((g_st.packed_now * CHUNK) >> 20),
             (unsigned long)((g_st.own_now * CHUNK) >> 20),
             (unsigned long)((g_st.pages_now * CHUNK) >> 20), (unsigned long)g_st.noted,
             (unsigned long)g_st.young, (unsigned long)g_st.rejects,
             (unsigned long)g_st.changed, (unsigned long)g_st.unreadable,
             (unsigned long)(g_st.faults + g_st.ranges), (unsigned long)g_st.faults);
}

/* ---- drops against pack pauses (seq_cst: each side sets its flag, then
   reads the other's) */

static uint32_t g_pausing, g_droppers;

bool o2n_pack_drop_enter(void)
{
    __atomic_add_fetch(&g_droppers, 1, __ATOMIC_SEQ_CST);
    if (__atomic_load_n(&g_pausing, __ATOMIC_SEQ_CST)) {
        __atomic_sub_fetch(&g_droppers, 1, __ATOMIC_SEQ_CST);
        return false;
    }
    return true;
}

void o2n_pack_drop_leave(void)
{
    __atomic_sub_fetch(&g_droppers, 1, __ATOMIC_SEQ_CST);
}

bool o2n_pack_pause_begin(void)
{
    __atomic_store_n(&g_pausing, 1, __ATOMIC_SEQ_CST);
    for (uint32_t i = 0; __atomic_load_n(&g_droppers, __ATOMIC_SEQ_CST); i++) {
        if (i >= 200) { /* 20 ms */
            __atomic_store_n(&g_pausing, 0, __ATOMIC_SEQ_CST);
            return false;
        }
        svcSleepThread(100000);
    }
    return true;
}

void o2n_pack_locks(uint32_t *lock, uint32_t *pausing, uint32_t *droppers)
{
    *lock = __atomic_load_n(&g_lock, __ATOMIC_ACQUIRE);
    *pausing = __atomic_load_n(&g_pausing, __ATOMIC_ACQUIRE);
    *droppers = __atomic_load_n(&g_droppers, __ATOMIC_ACQUIRE);
}

void o2n_pack_pause_end(void)
{
    __atomic_store_n(&g_pausing, 0, __ATOMIC_SEQ_CST);
}
