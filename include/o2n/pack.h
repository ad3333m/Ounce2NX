#pragma once
/*
 * Packed memory: chunks of the lazy heap kept compressed while the game
 * does not touch them.
 *
 * When the process runs short, a reclaim pass (src/runtime/reclaim.c) also
 * packs mapped 64 KiB chunks of the lazy heap outside every NVN pool: it
 * compresses a chunk (LZ4 block format) into the runtime's store while the
 * game runs, then, with the game paused, checks that the chunk is unchanged,
 * that no pool and no SVC in flight names it, marks it packed and unmaps it.
 * The store lives in the alias region below the side range, in 64 KiB pages
 * mapped as they are needed.
 *
 * A packed chunk reads its old bytes again whenever anyone needs it:
 *  - a thread touches it: the exception entry (commit_asm.s) sees the packed
 *    bit and calls o2n_pack_fault on its own stack;
 *  - an SVC is about to name it (o2n_commit_range), or the game makes an NVN
 *    pool over it (o2n_pack_restore_range);
 *  - a zero fill covers it whole: its data is dropped instead (it reads zero
 *    from then on, as the fill wants).
 * A restore maps the chunk, at once maps it away as a stack alias
 * (svcMapMemory: the chunk is then inaccessible, and another thread touching
 * it retries a permission fault until the alias is undone), writes the data
 * through the alias and unmaps the alias. Only between the map and the alias
 * (one SVC apart) could another thread read zeros there.
 *
 * Chunks that come back are left out of later passes for a while (30 s,
 * doubling, and for good after the fifth time).
 */
#include <stdbool.h>
#include <stdint.h>

/* One bit per lazy chunk: packed. NULL while packing is off; the exception
   entry reads this pointer. */
extern uint64_t *g_o2n_pack_bits;
/* One bit per chunk of the give-back's covered range (o2n/giveback.h): an
   own chunk packed (its give-back bit is set too). NULL until
   o2n_pack_own_init; the exception entry reads this pointer. */
extern uint64_t *g_o2n_pack_own_bits;

/* Sets packing up for the lazy heap (64 KiB chunks only), with its store
   reserved at [store, store + store_size). False if not. */
bool o2n_pack_init(uint64_t store, uint64_t store_size);
bool o2n_pack_on(void);
/* memory_pack = own: the lazy heap is never packed, only the memory the game
   maps itself (set before o2n_pack_init). o2n_pack_lazy_on: packing is on
   and covers the lazy heap. */
void o2n_pack_lazy_off(void);
bool o2n_pack_lazy_on(void);
/* Packs the memory the game maps itself too (after own-memory reclaims are
   on: the give-back covers it). True if on. */
bool o2n_pack_own_init(void);

/* The exception entry: restores the packed chunk at chunk. 0 when it reads
   its data again (or was restored meanwhile), not 0 if it could not be. */
uint32_t o2n_pack_fault(uint64_t chunk);
uint32_t o2n_pack_own_fault(uint64_t chunk);
/* Restores every packed chunk [addr, addr + size) touches. 0, or the first
   failure's result. Any thread. */
uint32_t o2n_pack_restore_range(uint64_t addr, uint64_t size);
/* Restores the packed chunk at chunk (o2n_commit_range's hook). */
uint32_t o2n_pack_restore_one(uint64_t chunk);
/* A zero fill covers the chunk at chunk whole: its packed data is dropped. */
void o2n_pack_discard(uint64_t chunk);
/* The game unmaps [addr, addr + size) of its own memory: the packed chunks
   it covers whole are dropped, those it covers in part restored. */
uint32_t o2n_pack_unmap_ahead(uint64_t addr, uint64_t size);

/* Reclaim pass helpers (supervisor thread). Reads the chunk at chunk; a
   chunk whose bytes stayed the same for O2N_PACK_COLD_SECONDS since an
   earlier read is compressed into the store. 1 with *hash set if it is
   ready to pack, 0 if not now, -1 if the store refused room (stop). */
#define O2N_PACK_COLD_SECONDS 5u
int o2n_pack_prepare(uint64_t chunk, uint64_t *hash);
/* With the game paused: if the chunk still hashes to hash, packs it (marks,
   unmaps). True if it is packed now. Otherwise its prepared data is freed. */
bool o2n_pack_commit(uint64_t chunk, uint64_t hash);
/* Frees a prepared chunk's data that was not committed. */
void o2n_pack_cancel(uint64_t chunk);
/* True if the chunk may be packed now (not packed, not backed off). */
bool o2n_pack_candidate(uint64_t chunk);
/* The service thread gives back shader code (o2n_gb_drop, o2n_commit_drop)
   while the game runs; a pack pause reads chunks that must not go away
   meanwhile (a fault then would wait for the exception slot a paused game
   thread may hold). So a drop runs between o2n_pack_drop_enter (false: a
   pack pause is on, drop nothing now) and o2n_pack_drop_leave, and a pack
   pause waits for drops under way (o2n_pack_pause_begin, false if they
   last) before it pauses the game. */
bool o2n_pack_drop_enter(void);
void o2n_pack_drop_leave(void);
bool o2n_pack_pause_begin(void);
void o2n_pack_pause_end(void);
/* The pack lock's state and the pausing and dropping counts (watchdog). */
void o2n_pack_locks(uint32_t *lock, uint32_t *pausing, uint32_t *droppers);

/* Diagnostics. */
void o2n_pack_log(bool final);
/* The crash log: what packing did to the chunk at addr (nothing outside the
   packable spaces). Safe in the exception handler: takes no lock. */
void o2n_pack_crash_note(const char *name, uint64_t addr);
/* One reclaim pass's packing stage (rate-limited). */
void o2n_pack_log_stage(uint64_t ns, uint64_t scanned, uint64_t read, uint32_t ready,
                        uint64_t packed_bytes, uint32_t pauses, bool store_full);
