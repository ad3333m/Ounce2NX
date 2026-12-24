#pragma once
/*
 * memory_game_budget_mib (game.ini; arthur-moebios/Ounce2NX f19bcd7): how much
 * free memory the game is told of, once it maps memory itself.
 *
 * Games may keep resources they no longer use until little memory is free, and
 * the runtime tells them a Switch 2's totals. With a budget, the free memory
 * told is at most what the budget leaves over what the game maps itself.
 * Nothing is refused: above the budget the answer is 0 free, and maps go on as
 * before. Below half the budget the answers stay as they are: the game sizes
 * its heaps from them first (Mario Kart World maps 295 MiB while it starts).
 */
#include <stdint.h>

/* The used memory to answer, for a total and the used memory without a budget,
   with own bytes mapped by the game itself. budget 0: no budget. */
static inline uint64_t o2n_budget_used(uint64_t total, uint64_t used, uint64_t own,
                                       uint64_t budget)
{
    if (!budget || own < budget / 2 || used >= total) {
        return used;
    }
    const uint64_t left = budget > own ? budget - own : 0;
    return total - used > left ? total - left : used;
}
