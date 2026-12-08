#include "o2n/gmem.h"

bool o2n_gmem_add(O2nGmemMap *map, uint64_t guest, uint64_t size, uint64_t host)
{
    if (!size || guest + size < guest || host + size < host ||
        map->count > map->capacity || map->capacity >= O2N_GMEM_MAX_ENTRIES) {
        return false;
    }
    uint64_t end = guest + size;
    uint32_t first = 0;
    while (first < map->count && map->ranges[first].end <= guest) {
        first++;
    }
    uint32_t after = first;
    while (after < map->count && map->ranges[after].start < end) {
        after++;
    }
    O2nGmemRange replacement[3];
    uint32_t n = 0;
    if (first < after && map->ranges[first].start < guest) {
        replacement[n] = map->ranges[first];
        replacement[n++].end = guest;
    }
    replacement[n++] = (O2nGmemRange){guest, end, host};
    if (first < after && map->ranges[after - 1].end > end) {
        replacement[n] = map->ranges[after - 1];
        replacement[n].host += end - replacement[n].start;
        replacement[n++].start = end;
    }
    uint32_t compact = 0;
    for (uint32_t i = 0; i < n; i++) {
        O2nGmemRange r = replacement[i];
        if (compact && replacement[compact - 1].end == r.start &&
            replacement[compact - 1].host + (replacement[compact - 1].end - replacement[compact - 1].start) == r.host) {
            replacement[compact - 1].end = r.end;
        } else {
            replacement[compact++] = r;
        }
    }
    n = compact;
    if (first && map->ranges[first - 1].end == replacement[0].start &&
        map->ranges[first - 1].host + (map->ranges[first - 1].end - map->ranges[first - 1].start) == replacement[0].host) {
        first--;
        replacement[0].start = map->ranges[first].start;
        replacement[0].host = map->ranges[first].host;
    }
    if (after < map->count && replacement[n - 1].end == map->ranges[after].start &&
        replacement[n - 1].host + (replacement[n - 1].end - replacement[n - 1].start) == map->ranges[after].host) {
        replacement[n - 1].end = map->ranges[after++].end;
    }
    uint32_t count = map->count - (after - first) + n;
    if (count > map->capacity) {
        return false;
    }
    uint32_t dest = first + n;
    if (dest > after) {
        for (uint32_t i = map->count; i > after; i--) {
            map->ranges[dest + i - after - 1] = map->ranges[i - 1];
        }
    } else if (dest < after) {
        for (uint32_t i = after; i < map->count; i++) {
            map->ranges[dest + i - after] = map->ranges[i];
        }
    }
    for (uint32_t i = 0; i < n; i++) {
        map->ranges[first + i] = replacement[i];
    }
    /* Adjacent ranges with the same translation are one GPU-visible span. */
    uint32_t out = 0;
    for (uint32_t i = 0; i < count; i++) {
        O2nGmemRange r = map->ranges[i];
        if (out && map->ranges[out - 1].end == r.start &&
            map->ranges[out - 1].host + (map->ranges[out - 1].end - map->ranges[out - 1].start) == r.host) {
            map->ranges[out - 1].end = r.end;
        } else {
            map->ranges[out++] = r;
        }
    }
    map->count = out;
    return true;
}

size_t o2n_gmem_words(const O2nGmemMap *map)
{
    return ((size_t)map->count + 1) * O2N_GMEM_ENTRY_WORDS;
}

static void word64(uint32_t *out, uint64_t value)
{
    out[0] = (uint32_t)value;
    out[1] = (uint32_t)(value >> 32);
}

bool o2n_gmem_write(const O2nGmemMap *map, uint32_t *words, size_t capacity)
{
    size_t need = o2n_gmem_words(map);
    if (map->count >= O2N_GMEM_MAX_ENTRIES || capacity < need) {
        return false;
    }
    for (size_t i = 0; i < need; i++) {
        words[i] = 0;
    }
    words[7] = map->count + 1;
    for (uint32_t i = 0; i < map->count; i++) {
        const O2nGmemRange *r = &map->ranges[i];
        uint32_t *entry = words + (i + 1) * O2N_GMEM_ENTRY_WORDS;
        word64(entry, r->start);
        word64(entry + 2, r->end);
        word64(entry + 4, r->host - r->start);
        uint64_t chunk = (r->start >> O2N_GMEM_HINT_SHIFT) +
                         ((r->start & ((1ULL << O2N_GMEM_HINT_SHIFT) - 1)) != 0);
        uint64_t last = r->end >> O2N_GMEM_HINT_SHIFT;
        /* The 32-bit hint holds a 19-bit chunk tag and a 13-bit index. */
        if (last > (1u << 19)) {
            last = 1u << 19;
        }
        for (; chunk < last; chunk++) {
            uint32_t slot = (uint32_t)chunk & (O2N_GMEM_MAX_ENTRIES - 1);
            if (slot <= map->count) {
                words[slot * O2N_GMEM_ENTRY_WORDS + 6] = ((uint32_t)chunk << 13) | (i + 1);
            }
        }
    }
    return true;
}
