/* The game.ini keys of the engine switches (o2n/config.h), read by
 * o2n_game_info_load: their defaults, good values and the bad lines the boot
 * refuses. Built on the host with src/common/config.c (tests/test_config_switches.py). */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "o2n/config.h"

static int g_fail;

#define CHECK(c)                                                                                   \
    do {                                                                                           \
        if (!(c)) {                                                                                \
            printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #c);                                    \
            g_fail++;                                                                              \
        }                                                                                          \
    } while (0)

static O2nGameInfo *load(const char *dir, const char *text)
{
    char path[512];
    snprintf(path, sizeof(path), "%s/game.ini", dir);
    FILE *f = fopen(path, "w");
    if (!f) {
        printf("cannot write %s\n", path);
        exit(2);
    }
    fputs(text, f);
    /* Last, so the bad lines keep their numbers: a game.ini needs its title. */
    fputs("title_id = 0x01003b3f305ea000\n", f);
    fclose(f);
    O2nGameInfo *gi = calloc(1, sizeof(*gi));
    if (!gi || !o2n_game_info_load(gi, path)) {
        printf("o2n_game_info_load failed for:\n%s", text);
        exit(2);
    }
    return gi;
}

int main(int argc, char **argv)
{
    const char *dir = argc > 1 ? argv[1] : ".";

    O2nGameInfo *gi = load(dir, "title_id = 0x01003b3f305ea000\n");
    CHECK(!gi->trails_off && !gi->backoff_ms && !gi->headroom_set && !gi->small_headroom_set);
    CHECK(!gi->pool_share_kib && !gi->reserve_mib && !gi->mesh_task_args && !gi->mesh_indexed);
    CHECK(!gi->mesh_cull);
    CHECK(!gi->buffer_headroom_mib && !gi->buffer_headroom_bad_line);
    CHECK(!gi->trails_bad_line && !gi->backoff_bad_line && !gi->headroom_bad_line);
    CHECK(!gi->pool_share_bad_line && !gi->reserve_bad_line && !gi->mesh_bad_line);
    CHECK(gi->compute_wait == O2N_COMPUTE_WAIT_OFF && !gi->compute_wait_bad_line);
    CHECK(!gi->cond_wait && !gi->cond_wait_bad_line);
    free(gi);

    gi = load(dir, "gpu_compute_wait = on\n");
    CHECK(gi->compute_wait == O2N_COMPUTE_WAIT_ON && !gi->compute_wait_bad_line);
    free(gi);
    gi = load(dir, "gpu_compute_wait = on\n"
                   "gpu_compute_wait = alternate\n");
    CHECK(gi->compute_wait == O2N_COMPUTE_WAIT_ALTERNATE && !gi->compute_wait_bad_line);
    free(gi);
    gi = load(dir, "gpu_compute_wait = draws\n");
    CHECK(gi->compute_wait == O2N_COMPUTE_WAIT_DRAWS && !gi->compute_wait_bad_line);
    free(gi);
    gi = load(dir, "gpu_compute_wait = on\n"
                   "gpu_compute_wait = always\n"); /* line 2 */
    CHECK(gi->compute_wait == O2N_COMPUTE_WAIT_ON && gi->compute_wait_bad_line == 2);
    free(gi);

    gi = load(dir, "gpu_cond_wait = on\n");
    CHECK(gi->cond_wait == 1 && !gi->cond_wait_bad_line);
    free(gi);
    gi = load(dir, "gpu_cond_wait = on\n"
                   "gpu_cond_wait = off\n");
    CHECK(gi->cond_wait == 0 && !gi->cond_wait_bad_line);
    free(gi);
    gi = load(dir, "gpu_cond_wait = needed\n");
    CHECK(gi->cond_wait == O2N_COND_WAIT_NEEDED && !gi->cond_wait_bad_line);
    free(gi);
    gi = load(dir, "gpu_cond_wait = stores\n");
    CHECK(gi->cond_wait == O2N_COND_WAIT_STORES && !gi->cond_wait_bad_line);
    free(gi);
    gi = load(dir, "gpu_copy_sync = on\n");
    CHECK(gi->copy_sync == 1 && !gi->copy_sync_bad_line);
    free(gi);
    gi = load(dir, "gpu_copy_sync = on\n"
                   "gpu_copy_sync = fence\n"); /* line 2 */
    CHECK(gi->copy_sync == 1 && gi->copy_sync_bad_line == 2);
    free(gi);
    gi = load(dir, "gpu_depth_equal = lequal\n");
    CHECK(gi->depth_equal == 1 && !gi->depth_equal_bad_line);
    free(gi);
    gi = load(dir, "gpu_depth_equal = lequal\n"
                   "gpu_depth_equal = less\n"); /* line 2 */
    CHECK(gi->depth_equal == 1 && gi->depth_equal_bad_line == 2);
    free(gi);
    gi = load(dir, "gpu_cond_wait = on\n"
                   "gpu_cond_wait = wait\n"); /* line 2 */
    CHECK(gi->cond_wait == 1 && gi->cond_wait_bad_line == 2);
    free(gi);

    gi = load(dir, "title_id = 0x01003b3f305ea000\n"
                   "gpu_trails = off\n"
                   "memory_backoff_ms = 2000\n"
                   "gpu_map_headroom_mib = 96\n"
                   "gpu_map_small_headroom_mib = 16\n"
                   "gpu_pool_share_kib = 512\n"
                   "memory_reserve_mib = 64\n"
                   "gpu_mesh_task_args = on\n"
                   "gpu_mesh_indexed = on\n"
                   "gpu_mesh_cull = on\n");
    CHECK(gi->mesh_cull == 1);
    CHECK(gi->trails_off == 1);
    CHECK(gi->backoff_ms == 2000);
    CHECK(gi->headroom_set && gi->headroom_mib == 96);
    CHECK(gi->small_headroom_set && gi->small_headroom_mib == 16);
    CHECK(gi->pool_share_kib == 512);
    CHECK(gi->reserve_mib == 64);
    CHECK(gi->mesh_task_args == 1 && gi->mesh_indexed == 1);
    CHECK(!gi->trails_bad_line && !gi->backoff_bad_line && !gi->headroom_bad_line);
    CHECK(!gi->pool_share_bad_line && !gi->reserve_bad_line && !gi->mesh_bad_line);
    free(gi);

    /* The ends of each range, and a later line winning. */
    gi = load(dir, "gpu_pool_share_kib = 128\n"
                   "gpu_pool_share_kib = 4096\n"
                   "memory_reserve_mib = 256\n"
                   "gpu_mesh_indexed = on\n"
                   "gpu_mesh_indexed = off\n"
                   "gpu_trails = on\n");
    CHECK(gi->pool_share_kib == 4096 && gi->reserve_mib == 256);
    CHECK(gi->mesh_indexed == 0 && gi->trails_off == 0);
    CHECK(!gi->pool_share_bad_line && !gi->reserve_bad_line && !gi->mesh_bad_line);
    free(gi);

    gi = load(dir, "gpu_trails = mesh\n");
    CHECK(gi->trails_off == 2 && !gi->trails_bad_line);
    free(gi);

    gi = load(dir, "gpu_mesh_cull = on\n"
                   "gpu_mesh_cull = drop\n"); /* line 2 */
    CHECK(gi->mesh_cull == 1 && gi->mesh_bad_line == 2);
    free(gi);

    gi = load(dir, "gpu_map_buffer_headroom_mib = 32\n");
    CHECK(gi->buffer_headroom_mib == 32 && !gi->buffer_headroom_bad_line);
    CHECK(!gi->headroom_set && !gi->small_headroom_set);
    free(gi);
    gi = load(dir, "gpu_map_buffer_headroom_mib = 1024\n"
                   "gpu_map_buffer_headroom_mib = 0\n");
    CHECK(gi->buffer_headroom_mib == 0 && !gi->buffer_headroom_bad_line);
    free(gi);
    gi = load(dir, "gpu_map_buffer_headroom_mib = 16\n"
                   "gpu_map_buffer_headroom_mib = 1025\n"  /* line 2 */
                   "gpu_map_buffer_headroom_mib = lots\n"); /* line 3 */
    CHECK(gi->buffer_headroom_mib == 16 && gi->buffer_headroom_bad_line == 2);
    free(gi);

    /* Bad lines: the first one of each key is kept, the value left alone. */
    gi = load(dir, "gpu_pool_share_kib = 64\n"        /* line 1: under 128 */
                   "gpu_pool_share_kib = 1000\n"      /* line 2: not a power of two */
                   "memory_reserve_mib = 257\n"       /* line 3 */
                   "gpu_mesh_task_args = yes\n"       /* line 4 */
                   "gpu_mesh_indexed = 1\n"           /* line 5: the first bad mesh line is 4 */
                   "gpu_trails = maybe\n"             /* line 6 */
                   "memory_backoff_ms = 60001\n"      /* line 7 */
                   "gpu_map_headroom_mib = 1025\n");  /* line 8 */
    CHECK(gi->pool_share_bad_line == 1 && gi->pool_share_kib == 0);
    CHECK(gi->reserve_bad_line == 3 && gi->reserve_mib == 0);
    CHECK(gi->mesh_bad_line == 4 && !gi->mesh_task_args && !gi->mesh_indexed);
    CHECK(gi->trails_bad_line == 6 && gi->backoff_bad_line == 7 && gi->headroom_bad_line == 8);
    CHECK(!gi->headroom_set);
    free(gi);

    gi = load(dir, "gpu_pool_share_kib = 8192\n");
    CHECK(gi->pool_share_bad_line == 1);
    free(gi);
    gi = load(dir, "gpu_pool_share_kib = 0\n");
    CHECK(gi->pool_share_bad_line == 0 && gi->pool_share_kib == 0);
    free(gi);

    if (g_fail) {
        printf("config switches: %d checks failed\n", g_fail);
        return 1;
    }
    printf("config switches passed\n");
    fflush(stdout);
    return 0;
}
