#pragma once
#include <stdbool.h>
#include <stdint.h>

typedef struct O2nGmemSnapshot {
    const void *data; /* immutable table bytes; not the GPU write log */
    uint32_t bytes;
    struct O2nGmemSnapshot *next;
} O2nGmemSnapshot;

typedef struct {
    O2nGmemSnapshot *current, *retired;
} O2nGmemCache;

typedef struct {
    O2nGmemSnapshot *(*create)(void *ctx, const void *data, uint32_t bytes);
    /* Fence after every earlier command using the snapshot, on its own queue. */
    void (*retire)(void *ctx, O2nGmemSnapshot *snapshot);
    bool (*done)(void *ctx, O2nGmemSnapshot *snapshot);
    void (*destroy)(void *ctx, O2nGmemSnapshot *snapshot);
} O2nGmemCacheOps;

/* A failed allocation leaves the current table valid and unretired. */
O2nGmemSnapshot *o2n_gmem_cache_get(O2nGmemCache *cache, const void *data, uint32_t bytes,
                                   const O2nGmemCacheOps *ops, void *ctx);
/* Only after the owning queue is idle (including work using current). */
void o2n_gmem_cache_drop(O2nGmemCache *cache, const O2nGmemCacheOps *ops, void *ctx);
