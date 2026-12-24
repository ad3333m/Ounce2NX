#pragma once

#include <deko3d.h>

/* Sparse texture layouts in deko3d 0.5.0 (third_party/deko3d/README.md).
   Ported from kbdfh98uv/Ounce2NX-MKW (MIT), commit 21460eb.

   Private flag shared by the pinned deko3d layout and TIC overrides. */
#define O2N_DK_SPARSE (1u << 30)

#ifdef __cplusplus
extern "C" {
#endif
void o2n_dk_sparse_layout(DkImageLayout *layout, uint32_t tile_width, uint32_t tiled_levels);
/* Drops the padding of a layerless sparse image's size; false if it has none. */
bool o2n_dk_sparse_trim(DkImageLayout *layout);
#ifdef __cplusplus
}
#endif
