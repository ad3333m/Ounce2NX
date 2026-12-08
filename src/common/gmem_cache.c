#include "o2n/gmem_cache.h"
#include "o2n/util.h"

O2nGmemSnapshot *o2n_gmem_cache_get(O2nGmemCache *cache, const void *data, uint32_t bytes,
                                   const O2nGmemCacheOps *ops, void *ctx)
{
    O2nGmemSnapshot **link = &cache->retired;
    while (*link) {
        O2nGmemSnapshot *old = *link;
        if (ops->done(ctx, old)) {
            *link = old->next;
            ops->destroy(ctx, old);
        } else {
            link = &old->next;
        }
    }
    if (cache->current && cache->current->bytes == bytes &&
        !o2n_memcmp(cache->current->data, data, bytes)) {
        return cache->current;
    }
    O2nGmemSnapshot *snapshot = ops->create(ctx, data, bytes);
    if (!snapshot) {
        return NULL;
    }
    snapshot->next = NULL;
    if (cache->current) {
        ops->retire(ctx, cache->current);
        cache->current->next = cache->retired;
        cache->retired = cache->current;
    }
    cache->current = snapshot;
    return snapshot;
}

void o2n_gmem_cache_drop(O2nGmemCache *cache, const O2nGmemCacheOps *ops, void *ctx)
{
    if (cache->current) {
        ops->destroy(ctx, cache->current);
        cache->current = NULL;
    }
    while (cache->retired) {
        O2nGmemSnapshot *next = cache->retired->next;
        ops->destroy(ctx, cache->retired);
        cache->retired = next;
    }
}
