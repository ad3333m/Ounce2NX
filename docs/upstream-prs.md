# Pull requests for upstream (traumzip/Ounce2NX)

This fork has grown large: about 170 commits over upstream's v0.1.5 (256 changed files), most of them made while
getting Zelda: Ocarina of Time to run. This page splits what could go back into small pull
requests, the way upstream's maintainer asked for them (issue #39, 2026-12-16):

- One fix or one switch per PR, each making sense on its own.
- Runtime fixes and switches are welcome, each in its own PR. A runtime change must help every
  game and make none of the others worse.
- Zelda stays in this fork (discussion #163, December 2026): only changes the whole project can
  use go up.
- Each PR targets the latest release (now v0.1.6.3).
- Each PR is tested on a console with Pokopia or Mario Tennis Fever, and says what it fixes and
  how it was tested.

The fork's commits mix several changes each, so a PR is a new branch from the release with the
one change ported onto it, not a cherry-pick. Nothing here includes game data.

## How a PR is made

1. Branch `pr/<name>` from the latest release tag.
2. Port the one change, with its host test from `tests/` when it has one.
3. Build the runtime, pack Pokopia or Mario Tennis Fever with it, and play a stretch on the
   console: boot, menus, a match or a walk, then the log. Compare with the release's runtime.
4. Open the PR with: what it fixes (the log line or symptom), what it changes, how it was tested
   (game, console, docked or battery, minutes, what was compared).

## The queue

47 PRs are open (2026-12-22). Every PR is a branch `pr/<name>` on this fork, made from a release
and brought up to date by merging the newer one (no force-push). On v0.1.6.3: #115, #117 to #123,
#126, #128, #129, #131, #156 and #157; the others are on v0.1.6.1. None has run on a console as a
port yet; each says so and gives the fork's Zelda evidence. Stacked PRs say so in their text.

Many of the switches add their key at the same place in the same files, so once one is merged
others need the new `main` merged into them.

### Runtime fixes, on for every game

| PR | What |
|---|---|
| [#90](https://github.com/traumzip/Ounce2NX/pull/90) | Misaligned atomics emulated |
| [#87](https://github.com/traumzip/Ounce2NX/pull/87) | Status lines without locks |
| [#115](https://github.com/traumzip/Ounce2NX/pull/115) | Display HDR/VRR queries answered fully |
| [#116](https://github.com/traumzip/Ounce2NX/pull/116) | hid command 220 answered locally (the ocarina) |
| [#118](https://github.com/traumzip/Ounce2NX/pull/118) | Switch 2-only services answered NotRegistered at once |
| [#119](https://github.com/traumzip/Ounce2NX/pull/119) | Texel writes on the texel queue |
| [#120](https://github.com/traumzip/Ounce2NX/pull/120) | Every game queue checked for a channel error |
| [#121](https://github.com/traumzip/Ounce2NX/pull/121) | Stop retrying a refused submission on a failed channel |
| [#122](https://github.com/traumzip/Ounce2NX/pull/122) | Crash report from inside an SDK section |
| [#123](https://github.com/traumzip/Ounce2NX/pull/123) | x0's vtable in the crash log |
| [#126](https://github.com/traumzip/Ounce2NX/pull/126) | Descriptors of a finalized pool point at the placeholder |
| [#127](https://github.com/traumzip/Ounce2NX/pull/127) | Kept compute constant slots age out |
| [#128](https://github.com/traumzip/Ounce2NX/pull/128) | Texture slots from a bitmap |
| [#129](https://github.com/traumzip/Ounce2NX/pull/129) | GPU span index grows past 4096 |
| [#131](https://github.com/traumzip/Ounce2NX/pull/131) | Heap falls back to the GPU arena; table blocks from it first (has #130) |

### Switches, off unless a profile sets them

| PR | What |
|---|---|
| [#79](https://github.com/traumzip/Ounce2NX/pull/79) | `caller_priority`: **merged** (in v0.1.6) |
| [#81](https://github.com/traumzip/Ounce2NX/pull/81) | `tex_bind_convert` (WhiteCoreWebUI) |
| [#82](https://github.com/traumzip/Ounce2NX/pull/82) | `gpu_compute_wait` |
| [#83](https://github.com/traumzip/Ounce2NX/pull/83) | `gpu_draw_timing` |
| [#84](https://github.com/traumzip/Ounce2NX/pull/84) | `gpu_queue_times` |
| [#86](https://github.com/traumzip/Ounce2NX/pull/86) | `gpu_copy_barrier`, `gpu_copy_sync` |
| [#88](https://github.com/traumzip/Ounce2NX/pull/88) | `gpu_channel_entries`, `gpu_queue_memory` |
| [#89](https://github.com/traumzip/Ounce2NX/pull/89) | ring spill |
| [#98](https://github.com/traumzip/Ounce2NX/pull/98) | `temporary_storage` |
| [#99](https://github.com/traumzip/Ounce2NX/pull/99) | `memory_game_budget_mib` |
| [#101](https://github.com/traumzip/Ounce2NX/pull/101) | `memory_hide_runtime` (WhiteCoreWebUI's idea) |
| [#102](https://github.com/traumzip/Ounce2NX/pull/102) | `gpu_pool_parts` |
| [#103](https://github.com/traumzip/Ounce2NX/pull/103) | `gpu_map_buffer_headroom_mib` |
| [#104](https://github.com/traumzip/Ounce2NX/pull/104) | `gpu_data_invalidate` |
| [#105](https://github.com/traumzip/Ounce2NX/pull/105) | `gpu_readback_cached` |
| [#106](https://github.com/traumzip/Ounce2NX/pull/106) | `gpu_clear_known`, `gpu_render_condition = draws`, `gpu_cond_wait` (has #92) |
| [#117](https://github.com/traumzip/Ounce2NX/pull/117) | `bsd_share_sessions`: bsd:s and bsd:u clones share one session (console fatal) |
| [#124](https://github.com/traumzip/Ounce2NX/pull/124) | `gpu_event_equal_wait` |
| [#134](https://github.com/traumzip/Ounce2NX/pull/134) | `gpu_event_wake` |
| [#135](https://github.com/traumzip/Ounce2NX/pull/135) | `reclaim_section_wait` |
| [#138](https://github.com/traumzip/Ounce2NX/pull/138) | `texture_own_blocks` |
| [#139](https://github.com/traumzip/Ounce2NX/pull/139) | `gpu_map_vpool_headroom_mib` |
| [#140](https://github.com/traumzip/Ounce2NX/pull/140) | `cpu_boost_mode` |
| [#141](https://github.com/traumzip/Ounce2NX/pull/141) | `shader_dumps` |
| [#142](https://github.com/traumzip/Ounce2NX/pull/142) | `ipc_trace = all` logs RomFS reads |
| [#183](https://github.com/traumzip/Ounce2NX/pull/183) | `runtime_threads = lean`: no optional helper threads (Zelda uses 93 of 96) |

This fork's `main` still shares the bsd sessions always. When #117's version comes in, the Zelda
profile needs `bsd_share_sessions = on`, or the console fatal can come back.

### Host tools

| PR | What |
|---|---|
| [#153](https://github.com/traumzip/Ounce2NX/pull/153) | `shader_gfx_scratch_max`, `shader_maxregs` profile lines, `--gfx-scratch-max` (has #152) |
| [#154](https://github.com/traumzip/Ounce2NX/pull/154) | zstd dictionaries |
| [#156](https://github.com/traumzip/Ounce2NX/pull/156) | HMMA helper as a loop |
| [#157](https://github.com/traumzip/Ounce2NX/pull/157) | register texture offsets in GLSL |
| [#158](https://github.com/traumzip/Ounce2NX/pull/158) | uam: bound image atomics (Bananza has the bug too) |

### Docs

| PR | What |
|---|---|
| [#143](https://github.com/traumzip/Ounce2NX/pull/143) | game pages |
| [#144](https://github.com/traumzip/Ounce2NX/pull/144) | engine switches page |

## Closed in December 2026, kept in the fork

Their branches `pr/<name>` are still here, so each can be opened again.

### Zelda work

| PR | What |
|---|---|
| [#159](https://github.com/traumzip/Ounce2NX/pull/159) | `games/zelda-oot`, the Zelda profile |
| [#96](https://github.com/traumzip/Ounce2NX/pull/96) | cube faces |
| [#97](https://github.com/traumzip/Ounce2NX/pull/97) | `gpu_probe_every` (on #96) |
| [#100](https://github.com/traumzip/Ounce2NX/pull/100) | `memory_used_trim_mib` |
| [#107](https://github.com/traumzip/Ounce2NX/pull/107) | `gpu_flow_half` (+ `_shaders`) |
| [#108](https://github.com/traumzip/Ounce2NX/pull/108) | `gpu_light_cap` (+ `_offset`) |
| [#109](https://github.com/traumzip/Ounce2NX/pull/109) | `gpu_fog_grid` (+ layout keys) |
| [#160](https://github.com/traumzip/Ounce2NX/pull/160) | `gpu_upscale_standin` (Zelda's neural upscaler) |
| [#161](https://github.com/traumzip/Ounce2NX/pull/161) | RomFS steps: texture and model cuts from the dump |
| [#162](https://github.com/traumzip/Ounce2NX/pull/162) | RomFS image served as it is |

The fork hard-codes the Zelda data of `gpu_flow_half`, `gpu_light_cap` and `gpu_fog_grid`; those
PRs move it to game.ini keys, which the Zelda profile sets.

Mesh shaders, stacked in order; no game upstream supports is known to need them:

| PR | What |
|---|---|
| [#110](https://github.com/traumzip/Ounce2NX/pull/110) | 0/4 emit_shader split |
| [#111](https://github.com/traumzip/Ounce2NX/pull/111) | 1/4 tools: extract, translate, pack |
| [#112](https://github.com/traumzip/Ounce2NX/pull/112) | 2/4 DrawMeshTasks |
| [#113](https://github.com/traumzip/Ounce2NX/pull/113) | 3/4 task shaders |
| [#114](https://github.com/traumzip/Ounce2NX/pull/114) | 4/4 lighter barriers |
| [#145](https://github.com/traumzip/Ounce2NX/pull/145) | `gpu_mesh_indexed` |
| [#146](https://github.com/traumzip/Ounce2NX/pull/146) | `gpu_mesh_task_args` |
| [#147](https://github.com/traumzip/Ounce2NX/pull/147) | `gpu_mesh_cull` |
| [#148](https://github.com/traumzip/Ounce2NX/pull/148) | `gpu_mesh_cond` |
| [#149](https://github.com/traumzip/Ounce2NX/pull/149) | `gpu_mesh_batch` |
| [#150](https://github.com/traumzip/Ounce2NX/pull/150) | `gpu_skip` for mesh draws |
| [#151](https://github.com/traumzip/Ounce2NX/pull/151) | `gpu_skip_shadow` |
| [#184](https://github.com/traumzip/Ounce2NX/pull/184) | `shader_mesh_direct`: mesh bodies store in place (EVT167) |

### Others

| PR | What | Why closed |
|---|---|---|
| [#92](https://github.com/traumzip/Ounce2NX/pull/92) | `gpu_render_condition = draws`, `gpu_cond_wait` | contained in #106 |
| [#125](https://github.com/traumzip/Ounce2NX/pull/125) | Graphics service deadline 90 s | weak evidence: no run shows 90 s saved a frame |
| [#130](https://github.com/traumzip/Ounce2NX/pull/130) | Table blocks from the GPU arena | contained in #131 |
| [#133](https://github.com/traumzip/Ounce2NX/pull/133) | Lazy self-test: load fault and FPSR/FPCR | test coverage only, no known bug |
| [#137](https://github.com/traumzip/Ounce2NX/pull/137) | `gpu_vpool_zero_drop` | a game write made at that moment can be lost |
| [#152](https://github.com/traumzip/Ounce2NX/pull/152) | `--gfx-scratch-max` | contained in #153 |
| [#155](https://github.com/traumzip/Ounce2NX/pull/155) | ZBIC NSO decoding | vendors 52,650 lines of GPL-2.0 code into an MIT repo |
| [#181](https://github.com/traumzip/Ounce2NX/pull/181) | Raw memory table: virtual pools' mapped runs, CPU rows first on overflow | large, for two rare cases seen in no other game |

### Zelda's movies and the build with everything

The Zelda profile also needs P4rfa1t's [#54](https://github.com/traumzip/Ounce2NX/pull/54) for its movies (the fork's later-SDK `nn::codec` hooks,
deferred decoder worker and libvpx cap are in it); `help/pr54-on-v0.1.6.1` on this fork is #54
merged into v0.1.6.1, offered to its author.

`integration/all-prs` on this fork is v0.1.6.1 with every PR open on 2026-12-19 (and #54) merged,
the ones closed since included and the conflicts between them resolved: it builds, and the Zelda
profile passes sdftp and the runtime's parser. It does not have the later updates to #117 and the
other PRs now on v0.1.6.3.

## Not proposed, and why

Branches marked (pushed) are on this fork without a PR.

- Done by upstream itself (closed): `game_mode` (#78, v0.1.6 Console mode), PACGA (#91, v0.1.6
  rewrites it to MOVZ #0), stand-in retry and early block (#132), in-flight IPC buffers (#136,
  v0.1.6 `Inflight.msg`).
- Already in v0.1.5: CASP register pairs; pinned-thread wait (`pinfault.c`); program bound with
  only its own kind; agl SHAB/NDSR scanning; the list-entry cap (v0.1.5 splits at 512).
- Covered by others' open PRs: in-flight Map/UnmapPhysicalMemory (#57); extractor speed-up (#10);
  uam early return and negative multiply (#52).
- Build options with no measurement of their own: `--direct-task` (came with EVT172's other
  changes) and the mesh `maxregs.txt` caps (measured only with the Zelda-only `--one-probe`).
- No evidence or no gain: thread-limit boost (pushed; `96 -> 96` in every Zelda log, and it
  would raise later apps' limit too); push-constant block as 32 bits (pushed; no known case);
  draw pools fallback (pushed; never seen acting); memory callbacks switch (EVT63 gave nothing);
  `gpu_depth_equal` (pushed; `lequal` drew black shapes); `gpu_map_small_headroom_mib` (pushed;
  negative, EVT158); `memory_reserve_mib` (pushed; no profile used it); `gpu_pool_share_kib`;
  `gpu_mesh_thin`; `gpu_zcull = on` (v0.1.5 takes `all`).
- Closed after porting, no measured gain: raw-address table (#166) and shader prekey (#165);
  #181 (closed too) and commits on #102/#138 make upstream's raw window cover what the table did.
- Needs more: supervisor pace while out of memory (with the fork's OOM wait only);
  game-thread objects without FP (pushed; identical binary today, overlaps #57/#58); uam
  barrier allocator and `--o2n-fast` (console runs first; `--o2n-fast` needs the allocator).
- Talk first, see below.

### Overlaps with upstream: talk first

| Piece | Why not as it is |
|---|---|
| LZ4 memory packing (`memory_pack*`, `memory_oom_wait`, `memory_backoff_ms`) | Not sent: a second packer that runs only with `lazy_alias` and the pinned-fault helpers off; Zelda's warp was fixed by #99. Asked on #39 whether #58 is the place for the game's own memory. |
| RomFS image and romfs-prep | Were drafts #161/#162, now closed; the image vs `romfs.o2n-pack` question is in #162. |
| Rawflat | Needs the fork-only raw table and mesh helpers. |
| `gpu_black_watch`, `gpu_mesh_hidden`/`gpu_mesh_light` | Large, Zelda-stage specific, and weak or no measured gain. (The upscaler stand-in went up as #160 with a key list, now closed.) |

## What stays in the fork

The Zelda research tools and diagnostics (wait timeline, stall reports, census, pass mosaic,
NaN hunt, D-pad hotkeys, drawfix, shader bisect, probes), HANDOFF and PROGRESS notes, and
everything under `docs/zelda-evt/`.
