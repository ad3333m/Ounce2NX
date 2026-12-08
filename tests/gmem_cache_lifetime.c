#include "o2n/gmem_cache.h"
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct {
    O2nGmemSnapshot node;
    uint32_t data[16];
    unsigned id;
    bool retired, done;
    void *owner;
} FakeSnapshot;

typedef struct {
    unsigned allocated, freed, retired;
    bool fail, idle;
    unsigned free_ids[32];
    char events[256];
} FakeGpu;

static void event(FakeGpu *gpu,char what,unsigned id)
{
    size_t n=strlen(gpu->events);
    snprintf(gpu->events+n,sizeof(gpu->events)-n,"%c%u ",what,id);
}
static O2nGmemSnapshot *create(void *ctx,const void *data,uint32_t bytes)
{
    FakeGpu *gpu=ctx;
    if(gpu->fail)return NULL;
    FakeSnapshot *s=calloc(1,sizeof(*s));assert(s && bytes<=sizeof(s->data));
    memcpy(s->data,data,bytes);s->node.data=s->data;s->node.bytes=bytes;
    s->id=++gpu->allocated;s->owner=ctx;event(gpu,'c',s->id);
    return &s->node;
}
static void retire(void *ctx,O2nGmemSnapshot *node)
{
    FakeGpu *gpu=ctx;FakeSnapshot *s=(FakeSnapshot*)node;
    assert(s->owner==ctx && !s->retired);s->retired=true;
    gpu->retired++;event(gpu,'r',s->id);
}
static bool done(void *ctx,O2nGmemSnapshot *node)
{
    FakeSnapshot *s=(FakeSnapshot*)node;assert(s->owner==ctx && s->retired);
    return s->done;
}
static void destroy(void *ctx,O2nGmemSnapshot *node)
{
    FakeGpu *gpu=ctx;FakeSnapshot *s=(FakeSnapshot*)node;
    assert(s->owner==ctx);
    assert(gpu->idle || (s->retired && s->done)); /* never free an in-flight table */
    assert(s->id<32 && !gpu->free_ids[s->id]);gpu->free_ids[s->id]=1;
    gpu->freed++;event(gpu,'f',s->id);free(s);
}
static const O2nGmemCacheOps ops={create,retire,done,destroy};
static const uint32_t a[8]={1},b[8]={2},c[8]={3},d[8]={4};
static void lifetime(void)
{
    FakeGpu gpu={0};O2nGmemCache cache={0};
    O2nGmemSnapshot *first=o2n_gmem_cache_get(&cache,a,sizeof(a),&ops,&gpu);
    assert(first && gpu.allocated==1 && !gpu.retired);
    assert(o2n_gmem_cache_get(&cache,a,sizeof(a),&ops,&gpu)==first);
    assert(gpu.allocated==1 && gpu.freed==0);
    O2nGmemSnapshot *second=o2n_gmem_cache_get(&cache,b,sizeof(b),&ops,&gpu);
    assert(second && second!=first && gpu.retired==1 && gpu.freed==0);
    assert(!strcmp(gpu.events,"c1 c2 r1 "));
    assert(o2n_gmem_cache_get(&cache,b,sizeof(b),&ops,&gpu)==second && !gpu.freed);
    ((FakeSnapshot*)first)->done=true;
    assert(o2n_gmem_cache_get(&cache,b,sizeof(b),&ops,&gpu)==second);
    assert(gpu.freed==1 && gpu.free_ids[1]);
    gpu.fail=true;
    assert(!o2n_gmem_cache_get(&cache,c,sizeof(c),&ops,&gpu));
    assert(cache.current==second && !((FakeSnapshot*)second)->retired);
    assert(gpu.retired==1 && gpu.allocated==2);
    gpu.fail=false;
    O2nGmemSnapshot *third=o2n_gmem_cache_get(&cache,c,sizeof(c),&ops,&gpu);
    assert(third && gpu.retired==2 && gpu.freed==1);
    O2nGmemSnapshot *fourth=o2n_gmem_cache_get(&cache,d,sizeof(d),&ops,&gpu);
    assert(fourth && gpu.retired==3 && gpu.freed==1);
    ((FakeSnapshot*)third)->done=true;
    assert(o2n_gmem_cache_get(&cache,d,sizeof(d),&ops,&gpu)==fourth);
    assert(gpu.freed==2 && gpu.free_ids[3] && !gpu.free_ids[2]);
    gpu.idle=true;o2n_gmem_cache_drop(&cache,&ops,&gpu);
    assert(gpu.freed==gpu.allocated && !cache.current && !cache.retired);
}
static void independent_queues(void)
{
    FakeGpu first={0},second={0};O2nGmemCache one={0},two={0};
    O2nGmemSnapshot *x=o2n_gmem_cache_get(&one,a,sizeof(a),&ops,&first);
    O2nGmemSnapshot *y=o2n_gmem_cache_get(&two,a,sizeof(a),&ops,&second);
    assert(x!=y);
    assert(o2n_gmem_cache_get(&one,b,sizeof(b),&ops,&first));
    assert(!second.retired && two.current==y);
    ((FakeSnapshot*)x)->done=true;
    assert(o2n_gmem_cache_get(&one,b,sizeof(b),&ops,&first));
    assert(first.freed==1 && !second.freed);
    first.idle=second.idle=true;
    o2n_gmem_cache_drop(&one,&ops,&first);o2n_gmem_cache_drop(&two,&ops,&second);
    assert(first.allocated==first.freed && second.allocated==second.freed);
}
int main(void){lifetime();independent_queues();puts("Global-memory snapshots: fence lifetime, allocation failure and independent queues passed");return 0;}
