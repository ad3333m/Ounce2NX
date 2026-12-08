#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define O2N_GMEM_MAX_ENTRIES 8192u
#define O2N_GMEM_ENTRY_WORDS 8u
#define O2N_GMEM_HINT_SHIFT 21u

typedef struct {
    uint64_t start, end, host;
} O2nGmemRange;

typedef struct {
    O2nGmemRange *ranges;
    uint32_t count, capacity;
} O2nGmemMap;

/* An added mapping replaces overlaps, retaining the unaffected portions.
 * Guest and host intervals must not wrap. On failure the map is unchanged. */
bool o2n_gmem_add(O2nGmemMap *map, uint64_t guest, uint64_t size, uint64_t host);

/* Compact shader ABI: entry 0 is empty, word 7 of entry 0 is the number of
 * entries including it. Each other row is {start,end,host-start,hint,0} in
 * 32-bit words, low halves first. Hints never reference a partial chunk. */
size_t o2n_gmem_words(const O2nGmemMap *map);
bool o2n_gmem_write(const O2nGmemMap *map, uint32_t *words, size_t capacity);
