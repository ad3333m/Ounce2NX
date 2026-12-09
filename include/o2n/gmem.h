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

/* The pieces of a table, in the order they are added (later ones win where
 * they overlap, as with o2n_gmem_add). The buffer grows as needed. */
typedef struct {
    O2nGmemRange *items;
    uint32_t n, cap;
} O2nGmemList;

/* false, with the list unchanged, for an empty or wrapping piece (as
 * o2n_gmem_add) or when the buffer cannot grow. */
bool o2n_gmem_list_add(O2nGmemList *list, uint64_t guest, uint64_t size, uint64_t host);

/* The map of a whole list at once: the same ranges as o2n_gmem_add for each
 * piece in order on an empty map, in O(n log n) instead of O(n^2). scratch
 * holds o2n_gmem_build_scratch(n) bytes. *needed: the number of ranges the
 * list makes, also when it is more than the map's capacity (then false). */
size_t o2n_gmem_build_scratch(uint32_t n);
bool o2n_gmem_build(O2nGmemMap *map, const O2nGmemList *list, void *scratch, uint32_t *needed);

/* Compact shader ABI: entry 0 is empty, word 7 of entry 0 is the number of
 * entries including it. Each other row is {start,end,host-start,hint,0} in
 * 32-bit words, low halves first. Hints never reference a partial chunk. */
size_t o2n_gmem_words(const O2nGmemMap *map);
bool o2n_gmem_write(const O2nGmemMap *map, uint32_t *words, size_t capacity);
