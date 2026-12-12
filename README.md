# Ounce2NX

Ounce2NX runs Switch 2 games natively on a Switch 1, from your own game
dumps. Each game gets its own installable NSP.

The game's code runs directly on the Switch 1. Ounce2NX fills in what the
Switch 1 is missing and converts the game's shaders for its GPU.

## Games (work in progress)

- Pokopia
- Mario Tennis Fever
- Fast Fusion
- Zelda: Ocarina of Time (this fork, experimental: see below)

Other games are untested.

## Zelda: Ocarina of Time (this fork)

This fork works toward Zelda: Ocarina of Time (title `01003b3f305ea000`,
version 131072). The profile is [games/oot-test](games/oot-test/profile.ini).
Each test build on the console is an "EVT" with its own version, and the
commits are named after it. The latest is EVT162, version `0.1.112-evt162`.
[Stage prints](#stage-prints) has a console screenshot of each test run.

### Where it stands (2026-12-11)

- The game boots to its title menu, and its movies play.
- For a new save, the intro movie plays in full, with HD Rumble.
- **Gameplay starts.** Through EVT108, the game stopped on its first frames
  of gameplay, after the new save's intro and when an existing save loaded.
  Since EVT109 it gets past that point, with no GPU fault.
- That stop was a GPU write fault on the game's compute queue, from compute
  shader `a039399e6336de1b`, near 46 GiB. The cause was in the shader
  compiler (uam), not in the raw-memory table. Its lowering of atomics had
  no case for global memory, so a raw global atomic was treated as a
  storage-buffer access. That added buffer 0's address, the raw-memory
  table, to the atomic's own address. EVT107 checked the table and EVT108
  checked the addresses the shader computed; the fault address minus the
  table's address was the same game buffer address in both. The fix is in
  `tools/shaders/uam/o2n-uam.patch`. Two shaders of the fix pack use raw
  atomics, and EVT109 ships them rebuilt.
- **Gameplay runs** since EVT112, with no hang and no refused submission;
  the test run went past frame 2000. EVT109 to EVT111 hung a few frames in
  (mesh draw #1633). No GPU channel reported an error, but the driver's
  submissions timed out and the game's compute queue had lists the GPU had
  not finished. Then presenting stopped, and the game crashed on a null
  pointer.
- EVT110's compute trail shows that the compute queue did not hang in a
  dispatch. The GPU ended every dispatch of the frame before. It stopped
  before the first dispatch of the next frame, behind a wait on an event
  that the main queue signals each frame. The main queue had stopped too,
  before that frame's first mesh draw. The two queues may be waiting on
  each other.
- EVT111's event trail found the cause. At that frame, the main queue
  waits for an event that the game sets from the CPU, after it has
  submitted the frame. The frame's work behind that wait (about 120 mesh
  draws with task shaders) did not fit in the GPU's command list ring of
  2048 entries. The submission was refused, the game could not go on to
  set the event, and after 3 s the rest of the submission was dropped. The
  dropped commands then led to the crash.
- EVT112 asks the GPU driver for a ring of 8192 entries for the game's
  queues. If the driver refuses, it asks for 4096, then 2048. The driver
  gave all seven game queues 8192 entries. The ring still filled a few
  times, but each submission went in within 17 ms.
- EVT113 adds 20 of the 23 vertex, pixel and compute shaders that
  gameplay used and the fix pack lacked. The other 3 are compute shaders
  that uam cannot build yet. Two need more registers than TGSI can index
  (`7c511cc23ff85d14`, `fa3033d05c0a41d6`). One uses a texture offset that
  is not a constant (`d17eefaff4f0bc23`).
- **No 3D picture yet.** In EVT113 the presented frame was black. The
  scene's 960x540 target had colour but no depth, and the upscale pass
  that makes the 1280x720 frame ran with no shader. That pass is a small
  neural network (`agl_ndsr*.pck`), and its compute shaders were the ones
  uam could not build.
- **EVT114 has every shader of the game in one pack**, so they no longer
  turn up one at a time. The engine keeps its own shaders in agl shader
  archives (`.sharcb`) and network packages (`.pck`), which the extractor
  did not read. It reads them now and finds 42,828 shaders, including all
  168 that the console dumped and no earlier extraction had. The
  translator now runs the HMMA helper as a loop, and it adds a non-constant
  texture offset to the coordinates. All shaders were built again with the
  current translator and uam: 42,303 of 42,308 vertex, pixel and compute
  shaders and all 516 mesh and task shaders. The 5 that fail are compute
  shaders that need too many registers; the game has not asked for them.
  The pack holds every shader the old main pack and fix pack had.
- EVT114 stopped at boot, right after the game's first RomFS reads. Six
  new agl pixel shaders need 0x10000 of scratch per warp; the largest
  before needed 0xe000. The first queue reserved 8 MiB more, before the
  game asks how much memory it has. The game sizes its heap from that
  answer: 6876 MiB instead of 6884. Then it ends itself, as it did with
  `diagnostics = on`. EVT115 writes the same pack with its graphics
  scratch held at 0xe000 (`o2n_shpack.py --gfx-scratch-max`). The runtime
  refuses those six shaders at load, and the game has not asked for them.
- EVT115 booted and ran to frame 756, with the picture still black. Then
  it hung and crashed the way EVT109 to EVT111 did. Queue 1 waited for an
  event that the game sets from the CPU after it submits the frame. With
  every shader in the pack, the work behind that wait (more than 425
  mesh draws with task shaders) overflowed the 8192-entry ring. EVT116
  asks for 32768 entries.
- EVT116 ran to frame 1954 with no hang and no refused submission, at
  about 10 frames a second. The title and menus show, but gameplay is
  still black. All four dispatches of the upscale pass now run with their
  real shaders, yet the images they write stay zero. Those shaders read
  their sizes and scales from constant bank 24, which holds the NVN2 push
  constants. The game pushes 0x74 bytes before the pass with
  `nvnCommandBufferPushComputeConstants`, which was a stub. The shader pack
  also dropped bank 24 from every shader that reads it (63 of them).
  EVT117 records the pushed bytes, binds them as bank 24 to the compute
  shaders that read it, and ships those 63 entries as a fix pack over
  EVT115's pack.
- EVT117 shows the 3D world: the Desert Colossus with its sky, sand and
  HUD, at about 10 frames a second (105 ms of GPU time a frame). It is
  broken, though. Ground patches are missing, Link and most objects are
  absent, and long thin triangles hang in the air. About 110 frames into
  gameplay, a task-fed mesh draw reads unmapped GPU memory and the game
  stops.
- The "11 mesh draws, culling counts zero" finding of EVT113 to EVT117
  was taken 5 frames after the first mesh draw, while the game's camera
  was still at (0, 1.5, 3) and its GPU culling rightly kept nothing.
  EVT118 adds no fix; it measures at a settled frame, 60 presents in. It
  times every pass, every mesh draw step and every compute dispatch on
  the GPU. It also reads back 48 mesh draws' counts against the room the
  runtime gives them, and runs the culling shader with counters at each
  of its exits (a fix pack entry).
- EVT118 hung 25 presents into gameplay, before its measured frame. No
  submission was refused and no GPU channel failed. Queue 1 had 20 ring
  slices the GPU had not passed, and queue 2 had one. Then the graphics
  service timed out and the game stopped. The trails that would say where
  each queue stopped are logged only at a refused submission or a channel
  failure. The only GPU change since EVT117 was the probed culling
  shader. EVT119 drops it (the fix pack is EVT117's again). It also logs
  the mesh, compute and event trails in the stall report, with the waits
  of the list each queue stopped in, and measures at 30 presents in.
- EVT119 did not hang. It ran slowly (about 110 ms a frame) and looked
  blurred and flickering. The game renders the scene at 569x320 and
  upscales it to 1280x720. Its timed frame spent 98 ms in queue 1's
  passes:
  - 31 ms in the upscale pass;
  - 27 and 13 ms in the two scene passes (37 ms of mesh draws in all);
  - 7 ms in one full-screen shadow draw.

  Queue 2's compute took 17 ms. The upscale pass's last dispatch is a
  small neural network: 194 tensor-core matrix products per thread group,
  emulated through shared memory. EVT120 replaces that dispatch with a
  linear 2D engine blit from the texture it reads to the image it writes.
- EVT120 crashed while the save loaded, 28 presents after the first mesh
  draw. It hit the same GPU page fault as EVT117: a read in the mesh
  dispatch of a draw fed by task shader a5288d0a6c4971fd.
  - The faulting addresses are game addresses plus 4 GiB: 0x68abf7000 in
    EVT120, 0x6741c5000 in EVT117.
  - When none of a draw's tasks launches a mesh workgroup, the mesh dispatch
    still runs one. It reads task 0's payload, which no task wrote, so it
    gets whatever the mesh ring held before. That can be 0xffffffff, an
    unused primitive's index from an earlier draw.
  - The payload's first word picks the meshlet, an index into the game's
    storage buffer, and uam reads it with no bounds check.

  EVT121 zeroes task 0's payload before each task dispatch.
- EVT121 had no GPU page fault. It ran from the first mesh draw until it
  ran out of memory after a teleport (3284 of 3285 MiB in use).
  - Its timed frame spent 66 ms in queue 1's passes, against EVT119's
    98 ms: the blit saved about 31 ms.
  - The screenshots show the desert with false colours on some frames and
    right ones on others. The network's input is E5BGR9 (a shared
    exponent), and the 2D engine copies it as raw bits. The frames of the
    other variant, whose dispatch was not replaced, had right colours.

  EVT122 replaces the blit with the runtime's own compute shader
  (`upnn_csh.glsl`). It reads the game's texture with texel fetches, so
  the texture unit decodes the format, filters it bilinearly and writes
  the game's image. Only the image needs to be registered now, so both
  variants are replaced.
- EVT122's resize ran from the first mesh draw (present 734). Then, 25
  presents in, the game's sync wait went unanswered for 20 s, as EVT118's
  did at the same point.
  - No GPU fault, no refused submission, and every fenced sync had passed
    by the stall report. The graphics service thread was idle, waiting
    for work.
  - The mesh trail's scan found mesh draw #2501 not drawn. Its log,
    moments later, found it drawn and #2502 reached. So queue 1's GPU still
    moved: a frame that took tens of seconds rather than a GPU that
    stopped. The trail gives no time between draws, so where that time
    went is not known.

  EVT123 keeps the resize. Its stall report adds the GPU time of the last
  mesh draws: the longest draws, the longest gaps between draws (with the
  game's records between), and whether the GPU writes more marks in the
  half second after.
- EVT123 did not stop. It played to frame 2583, with the 3D world in the
  right colours. The resize takes 1 ms of GPU time a frame (the network
  upscaler took 31 ms). Two problems remain:
  - Up to frame 2480 frames took about 107 ms, almost all of it GPU
    time: queue 1's passes take 69 ms, the emulated mesh draws 37 ms of
    that (26 ms in the mesh shaders), and queue 2's compute 17 ms.
  - From frame 2481 the raw-address table needed 8197 ranges, past the
    8191 rows the shaders' lookup holds. From then on every raw-memory
    draw and dispatch was skipped, and each one walked every pool again
    to rebuild a table that could not fit. That took the replay from
    13.5 to 128 ms a frame: 186 ms frames, with the GPU idle 58 ms of
    each.

  EVT124 builds the table without the pieces that send pools' CPU
  addresses when the whole table does not fit. The game's raw-memory
  shaders use GPU addresses. An address that no row holds is only
  skipped, never sent elsewhere.
- EVT124's table fit: 4085 ranges without the CPU pieces, no more pool
  walks, and replay back at about 4 ms a frame. The picture did not
  change (white Link, a pale temple), and gameplay is GPU-bound at 72 to
  126 ms a frame. A scene load ran out of memory at frame 2993. Its
  readback shows why the objects are not drawn: the colour pass repeats
  the depth prepass's 289 draws against a second depth target, and that
  target held only the clear value (1.0), so no draw passed its depth
  test. The game fills that target with a depth clear and then a copy of
  the prepass's depth. deko3d sends copies to the copy engine, which
  nothing orders with the 3D work around it.

  EVT125 puts a full barrier before each run of copies and another after
  it (with the texture and Zcull caches invalidated). The pass summary
  also logs each pass's depth test and the frame's copies and depth
  clears.
- EVT125 was slower in places and flickered more; the depth stayed at
  1.0. Its new lines show the copy is not the problem. The prepass's
  depth is copied into the second target, but later passes clear that
  target to 1.0 again, the colour pass among them, right before its 290
  draws test for an equal depth. The game's code wraps such clears in
  `nvnCommandBufferSetRenderEnableConditional` (40 call sites): the GPU
  is meant to skip them unless two counters in memory differ. The
  runtime logged that call as unsupported and ran everything.

  EVT126 sends it to the GPU. A call that `o2n-deko3d.patch` adds to
  deko3d writes the 3D engine's render enable (the counters' address and
  the compare mode),
  and `SetRenderEnable` or the end of a submit sets it back to always.
  The pass summary counts the draws and clears each pass had under it.
- EVT126 stopped at gameplay start (frame 1157) with a GPU page fault in
  a task-fed mesh draw's mesh step: a read at 0x693550000, the game's
  storage buffer plus 0xe8000000. That is the EVT117/EVT120 fault, which
  EVT121 fixed by zeroing task 0's payload, and the same mesh shader ran
  thousands of times in EVT125. The render enable stayed on the GPU from
  the game's call to its next `SetRenderEnable`. deko3d's
  `dkCmdBufPushData`, the zeroing among it, writes through the 3D
  engine's inline-to-memory methods, which that enable can drop, while
  the mesh emulation's compute steps still ran.

  EVT127 keeps the game's condition in the runtime and sets the render
  enable only around each of the game's draws and clears (for a mesh
  draw, around its final draw), back to always right after. Everything
  the runtime sends in between runs whatever the counters say.
- EVT127 fixed the picture: the temple, the cliffs, Link, the HUD and
  the minimap are drawn properly. Some artifacts remain: pale flat
  patches on the ground, holes that show the sky, and an occasional black
  frame. It is slow, though:
  - Steady frames take about 105 ms, with the GPU busy about 101 ms.
  - The clock tool lowered the GPU from 922 to 614 MHz around frame 1400.
  - In the timed frame (922 MHz), 50 ms went to the passes on queue 1,
    and 28 ms of that went to the mesh emulation: task steps 5.5 ms,
    mesh steps 16.7 ms, draws 5.0 ms, 143 mesh draws.

  Each task-fed mesh draw had four full barriers. Two of them also
  invalidated the L2 cache.

  EVT128 keeps the full barrier only where the command front end reads
  arguments that a shader wrote, after meshfix. It waits for idle after
  the task and mesh dispatches, and drops every L2 invalidation in the
  mesh steps. The game's own barriers have never had one
  (`gpu_barrier_l2 off`).
- EVT128 drew better textures, but it still flickers and is still slow:
  - In the timed frame (922 MHz), the mesh emulation took 26.8 ms
    instead of 27.8 ms. The task steps fell from 5.5 to 2.6 ms, and
    meshfix rose from 0.4 to 1.6 ms.
  - Gameplay frames ran at about 111 ms. The GPU dropped from 922 to
    614 MHz as gameplay started, as it did in EVT127.

  The flicker hides whole screen-aligned blocks of terrain and cliff. The
  sky shows through them, and they change from frame to frame. The colour
  pass draws with depth EQUAL against a copy of the prepass depth, which
  the copy engine makes. Zcull, the GPU's coarse depth culling by screen
  tile, does not see copy-engine writes. The runtime also drops the
  game's Zcull save and restore calls, and some of the game's depth
  clears are conditional.

  EVT129 adds a `gpu_zcull = on | off` game setting (on by default) and
  turns it off for Zelda. The game's queues are then made without Zcull,
  and only the exact per-pixel depth test decides.
- EVT129 stopped 25 presents into gameplay, like EVT118 and EVT122 did.
  - The GPU paused for 12.3 s between two mesh draws of queue 1, then
    ran its backlog at full speed. Nothing was refused, and no channel
    reported an error.
  - The graphics service gave up after 20 s, and the game stopped.
  - The stall report at 15 s came after the GPU had moved on, so it
    could not show what the GPU had waited on.

  EVT130 changes only diagnostics, and Zcull stays off. The stall report
  now comes at 5 s, inside such a pause, and again at 15 s.
- After EVT130, an offline pass over the logs of EVT119 to EVT129 (and
  Bananza's) added engine switches to try in later EVTs, one at a time.
  The switches are off by default; only the block index's growth has none:
  - `gpu_trails = off` drops the compute and mesh trails. The compute
    trail made every dispatch of queues 2 to 6 run alone. Estimated gain:
    1 to 3 ms a frame.
  - `gpu_compute_wait = on` (EVT135) makes a draw, dispatch, event signal
    or fence wait for the compute work before it when no game barrier
    did. Zelda draws its final picture right after the dispatch that
    writes it, with no barrier; deko3d let the two overlap, and the
    picture showed a staircase of stale screen blocks. `alternate`
    switches it every 600 frames, to compare in one run. `draws` (EVT136)
    waits only before draws, signals and fences: in EVT135, `on` put about
    80 waits a frame between dispatches and took frames from about 50 to
    110 ms.
  - `memory_backoff_ms` stops packing, and the graphics service's own
    reclaim passes, for that long after they find under 1 MiB. Near the
    memory limit those passes held the service for 250 to 360 ms at a time.
  - `gpu_map_headroom_mib` and `gpu_map_small_headroom_mib` set the memory
    left free when lazy memory is mapped for the GPU (128 MiB until now).
    In EVT127, 4 KiB maps were refused with 70 to 147 MiB free.
  - `gpu_map_buffer_headroom_mib` (EVT159) gives a buffer whose 2 MiB
    window finds no room a block over its own 256 KiB grains while that
    many MiB stay free (256 blocks at most). Such a buffer read the
    stand-in block before, and each query of it ran a reclaim pass.
  - The index of GPU memory blocks now grows past 4096 entries, instead of
    giving up for the rest of the run.
  - The shader translator can write byte stores to shared memory as two
    atomics instead of a compare-and-swap loop. The host file's
    `QueryHostSharedStoreAtomics` turns it on. All 491 mesh shaders store
    their primitive indices this way.
  - `gpu_pool_share_kib` lets pools of 64 KiB or less share one GPU block
    per aligned window of that size. In EVT127, 2608 such pools each had a
    block of their own. Each block took about 1 ms to make and about
    1.5 KiB of the GPU driver's memory. Those pools sat in 206 distinct
    2 MiB windows. The shared block stays CPU-cached; only the pools that
    ask for uncached memory have their own pages made uncached. A window
    whose memory outside the pool is mostly unmapped is left out.
  - `memory_reserve_mib` holds that much memory from the first frame on,
    while enough is free. When a map finds no memory (a lazy chunk, a
    packed chunk coming back, or a GPU map), 16 MiB of it goes back at
    once, before any reclaim pass. EVT121 and EVT124 ended out of memory
    this way.
  - `gpu_mesh_task_args = on` has the task shader's last workgroup write
    the mesh dispatch's and draw's arguments. That drops the meshfix run
    and its wait for idle after each task dispatch (about 100 a frame in
    EVT127). It needs task shaders wrapped by the new `o2n_mesh.py`; with
    an older pack, task-fed draws draw nothing. On for Zelda since EVT156.
  - `gpu_mesh_indexed = on` draws mesh triangles with their index words
    as an index buffer, so the vertex cache runs the pass-through vertex
    shader about once a vertex instead of once an index. It needs a pack
    built with `o2n_meshbuild.py --indexed-vs`; all 492 of Zelda's mesh
    shaders get one. Without it, draws stay unindexed. On for Zelda since
    EVT155, with that fix pack on the card.
  - `gpu_mesh_cull = on` (EVT153) runs a small runtime shader after each
    mesh dispatch. It drops primitives with a vertex at an all-zero or not
    finite position before the draw, and the frame pacing lines count them
    for each mesh shader. Since EVT154 they also count the mesh draws it
    leaves unchecked. It needs no new pack.
- EVT136: the program and texture tables grow in the GPU arena. In EVT135
  the runtime heap (80 MiB) was full in gameplay, a new program block
  failed, and the game crashed. The frame pacing summary now shows what
  the heap holds.
- EVT136 ran without a crash; the runtime heap peaked at 70.6 MiB. The
  picture still has black blocks where Navi's glow piles up over the
  frames. Their edges follow geometry, and several start right at the
  screen's centre lines. The game draws its colour pass, and several
  passes before it, under conditional rendering: the GPU skips those
  draws and clears when two occlusion counters compare as the game
  asked. The GPU's front end reads the counters when the command gets
  there, while the draws whose reports write them may still be in the
  pipeline.

  EVT137 adds `gpu_cond_wait = on | off` (off by default) and turns it
  on for Zelda: the first draw or clear under each condition waits for
  all the work before it (a full barrier). OpenGL drivers for this GPU
  wait for the query the same way before a conditional render that must
  wait. The pass listing now shows where each condition is set and
  ended, and the reports written to its counters.
- EVT137: most of the temple now draws whole, with no black blocks. One
  print out of eight is still broken, and Navi's glow leaves long white
  trails. The game sets about 250 conditions a frame there, one for each
  object or pass. Each block reports counter type 16 (a top-of-pipe
  timestamp in NVN's list) to its first counter after its draws. The waits (about 225 a frame) took
  frames from about 50 to 71 ms at 922 MHz.

  EVT138 adds `gpu_cond_wait = needed`, which Zelda uses. A condition waits
  only when its counters may have been written since the queue's last full
  wait:
  - a report to one of them;
  - the game's compute work;
  - a wait on a sync or an event;
  - more reports than the runtime tracks.

  The runtime's own full barriers (copy runs, mesh task steps) count as
  such waits. The pass listing now keeps every condition's address and
  shows what the CPU sees in its counters.
- EVT138 stopped at the first gameplay frame:
  - queue 2 was held at an event wait;
  - queue 1 was inside a submit, with 61 ring slices the GPU had not
    passed;
  - the service thread waited for room in queue 1's ring.

  Earlier EVTs stopped the same way at gameplay start (EVT118, 122, 129
  and 131). EVT139 changes nothing else. Each event wait in the stall
  report now shows the event's current value.
- EVT139 (battery, GPU at 614 MHz) did not stop.
  - Frames took about 65 ms in the temple (GPU busy 64 ms).
  - needed waited before about 12 of 148 conditions a frame.
  - Most of the picture was right, but screen blocks still flashed
    black or stale, worst while the scene loaded.

  The conditions on the objects compare counters no report writes. The
  CPU sees zero in them, even in their time words, so a shader must
  write them. EVT140 adds gpu_cond_wait = stores: needed, plus any of
  the game's draws whose shaders store to memory. The hardware header's
  does-global-store bit marks those shaders; uam sets it for buffer and
  image stores and for atomics. After such a draw, the next condition
  waits. The pacing line counts these draws and waits, and the first
  16 storing shaders are logged.
- EVT140 (charger, GPU at 922 MHz) looked the same as EVT139.
  - Only 3 of the game's shaders store to memory, in about 2 draws a
    frame. They added no wait.
  - Both prints at the temple's entrance show a black rectangle at the
    same place as EVT139's, and a dark mosaic over the rest.

  The rectangle is shaped like a memory range: it starts mid-row and
  ends at a row's end. The game copies its depth prepass into the colour
  pass's depth target with the copy engine, and the colour pass tests
  depth equal. A copy that lands late leaves part of the target with the
  last frame's depth:
  - where the camera moved, nothing draws, and the screen goes black or
    mosaic;
  - with a still camera, the picture comes out right.

  The full barriers around a run of copies order the 3D and compute
  work only. EVT141 adds gpu_copy_sync = on:
  - before each run, the 3D engine releases a semaphore once its
    earlier work is done, and the channel waits for it;
  - after the run, the copy engine releases one after its copies, and
    the channel waits for that.

  These are the nvc0 fences: a 3D QUERY_GET with fence, a copy engine
  one-word semaphore, and a host acquire. They come from a new call in
  o2n-deko3d.patch.
- EVT141 (charger) closed before the temple's scene loaded.
  - At frame 1459 no frame came for 20 s, and the game was stopped.
  - The graphics service waited for room in queue 1's command ring.
    Queue 1's GPU had not passed 51 sent lists, and in the oldest one
    every game event wait was already met. Queue 2 waited on an event
    that queue 1 signals.
  - EVT138, with no copy engine fences, stopped the same way: queue 1's
    GPU in a list with no event wait at all.

  So the stop may be the old intermittent one, or a copy engine fence
  that is never released. EVT142 tells them apart at the next stall:
  - each copy engine fence first writes its payload to a fifth word as
    the channel gets there (a host release with no wait for idle), then
    waits. The stall report reads the words: a fence the channel
    reached whose semaphore was not released is where it waits;
  - the runtime's own fence waits in game queues 1-4 (a big-scratch
    dispatch, the scene upscaler, the DLSS stand-in, the present
    upscaler) are kept with their record and fence. The stall report
    lists those in the list the GPU stopped in, signalled or not;
  - the stall report names the ring slice the graphics service waits
    for, and the queue that last fenced each sync the GPU has not
    passed.

  The fences' memory is now uncached on the GPU side too, so the CPU
  reads what the GPU wrote.
- EVT142 (charger, GPU at 922 MHz) did not stop. It ran at about 50 ms
  a frame (20 fps), GPU-bound.
  - The black rectangle at the temple's entrance is gone from the
    prints: the copy engine fences (EVT141) keep the depth copy in
    order.
  - Some frames have black edges and patches over the scene, where the
    colour pass drew nothing. The same view 3 s earlier was whole.
  - Navi and the torches leave rows of white glows at their earlier
    places, and long white streaks. It looks like an effect that keeps
    bright pixels from earlier frames.
  - In the pause menu, some item slots are solid gold or black
    rectangles.

  The colour pass tests depth equal against the copy of the depth
  prepass. EVT143 adds gpu_depth_equal = lequal: the game's draws that
  test depth equal without writing it test less or equal, so a fragment
  a little nearer than the prepass's still draws. For the glows:
  - the frame listings show every queue 1 dispatch with the textures
    and images it binds (size and format);
  - the upscaler's resize logs its input and output again whenever they
    change. EVT142 logged only the title's first two runs.
- EVT143 stopped on a black screen as gameplay started (frame 1069),
  the intermittent stop of EVT118, 122, 129, 131, 138 and 141.
  - The graphics service waited 14 s for room in queue 1's command
    ring.
  - Queue 1's GPU was in list 2424, 32 records (1027009-1027040)
    with no event wait and no runtime wait. Queue 2 waited on an
    event that queue 1 signals.
  - The copy engine fences are not the cause: the last one the
    channel reached was released.

  The flight recorder keeps the last 32768 records of each queue, so it
  still held that list, about 20,000 records back, but the stall report
  dumped only the last 121. EVT144 (EVT143 plus this) dumps the list
  each queue's GPU stopped in, with the 128 records before it. Each
  indirect draw, dispatch and mesh draw there also gets the words at its
  GPU address as they are at the stall: a count or grid size that no one
  wrote yet would keep the GPU busy for seconds.
- EVT144 (charger, GPU at 922 MHz) did not stop and felt a little
  faster, but looked worse:
  - large black triangles and boxes drew over doorways and stairs;
  - the game keeps that geometry out with the equal depth test. With
    less or equal it is nearer than the prepass's depth, so it draws.

  So the colour pass draws geometry that the depth prepass does not
  have, and the equal test is part of the picture. EVT145 goes back to
  gpu_depth_equal = equal. Its listings:
  - give each queue its own budget of dispatch lines (EVT144's queue 2
    used all 160 before queue 1's first dispatch);
  - log the shaders and fragment textures of the first two draws of
    each queue 1 pass, to read the bloom and streak passes;
  - leave out the game's 4x4 dummy textures, and split long lines
    instead of cutting them at 240 characters.
- EVT145 (charger) stopped on a black screen as gameplay started
  (frame 1073), as EVT143 had:
  - queue 1's GPU was in a depth prepass list (80 draws, 43 of them
    mesh draws, an occlusion counter after each) with no wait and no
    indirect draw;
  - it still moved: the graphics service waited 15 s for one slice
    of the command ring, then 2 ms for the slice ten further on;
  - after 20 s the service call deadline marked the graphics service
    stuck, and every later call failed (800,000 errors), so the game
    could not draw again even when the GPU caught up.

  EVT144 went through the same point at 78 ms a frame. So the GPU
  sometimes crawls through a frame there. EVT146:
  - adds gpu_trails = mesh: the mesh trail alone, a GPU timestamp
    after each step of a mesh draw and no wait. The stall report then
    names the longest mesh draws and the longest gaps between them,
    with their records;
  - raises the service call deadline from 20 s to 90 s, so a frame
    the GPU crawls through no longer ends graphics for good. A line
    says when frames come again after a stall.
- EVT146 (charger) stopped on a black screen after the save loaded
  (frame 1688):
  - this time queue 1's GPU did not move: the graphics service waited
    for the same slice of its command ring at 5 s and at 15 s (17 s,
    then 27 s), and the call ran out at 90 s;
  - neither stall report had the NVN part: it was read from the
    report's thread only once the service was marked stuck, and the
    longer deadline put that past both reports;
  - before it, memory ran low (58 MiB free): over 2,000 buffers had no
    GPU memory and read the shared stand-in block.

  Every run since EVT139, stalled or not, logged records dropped for
  lack of command memory, but only when the game finalized a command
  buffer: not when, nor what. A piece dropped for want of control
  memory loses every record in it, event signals included. EVT147:
  - reads the NVN report from the stall report's thread once the
    graphics service has waited 10 s for a GPU;
  - logs each drop as it happens: why, the record's op, its bytes and
    the present (16 lines per kind).
- EVT147 (charger, 922 MHz) did not stop: gameplay ran at about
  60 ms a frame.
  - Its drops were all records put into command buffers that never
    had command memory (0 of 0 bytes). No piece was dropped for want
    of control memory.
  - The prints show Navi's light as long white streaks of blurred
    glows at her earlier positions (the torches too).

  EVT148 bisects the fragment shaders around the colour pass: the
  light passes before it and the effect and bloom passes after it, 31
  shaders (gpu_bisect, 11 phases of 4 s; the phase number is in the
  top-left corner). Its listing also logs each new shader pair of a
  queue 1 pass past its first two draws.
- EVT148 stopped on a black screen at its first gameplay frame. It was a
  deadlock:
  - queue 1's GPU waited at the frame's start for an event the game's
    CPU sets;
  - meanwhile the game sent the rest of the frame, more than the 16 MiB
    command ring holds;
  - the graphics service waited for ring room while holding its mailbox;
  - the game's main thread, which sets the event, waited for the mailbox
    (nvnSyncWait).

  EVT149 does not wait for good: when the GPU has not passed the ring's
  next slice in 250 ms, the commands go on in spill slices of 256 KiB
  (at most 128 a queue, made on demand) until it does. Blocks the GPU has
  passed go back once the ring has room again. The shader bisect stays.
- EVT149 (charger, 922 MHz) did not stop, and its ring never needed
  spill slices. Gameplay ran at 49 to 65 ms a frame.
  - The bisect prints, two static views and one print per phase,
    showed that the trails go through the bloom chain: with the bloom
    blur left out they turn into rows of sharp dots.
  - The trails need several of the listed shaders, so the bisect could
    not single one out.
  - Every print also had a large black stair-step area that EVT147,
    without the bisect, did not have.

  EVT150 takes the bisect off the card and adds a pass mosaic. With
  both sticks pressed in, the next frame's queue 1 passes go to
  mosaic-<k>.bmp in the log folder (up to 3 a run): each pass's first
  colour target, scaled into a 256x144 tile, for the frame's last 70
  passes. A log line names each tile's pass, so the mosaic shows which
  pass first has the trails.
- EVT150 (charger, 922 MHz) did not stop. The ring used spill slices once,
  for 508 ms while the scene loaded. Gameplay ran at about 49 ms a frame.
  - The three mosaics show the trails already in the colour pass (queue 1
    pass 63, 213 draws under conditional rendering). There they are rows
    of dark dots on straight lines from Navi or a torch to the screen's
    edge, crossing the floor, a step and a wall without bending.
  - The bloom chain's first step turns each dot into a bright one: it
    clamps with a min, and the GPU's min of a NaN and a number is the
    number. The dots are likely NaN pixels from a sliver triangle
    thinner than a pixel, with a vertex far away.

  EVT151 adds a NaN hunt to the mosaic, in two frames:
  - the mosaic's frame copies each queue 1 pass into a float target
    whole, and counts the pixels that are not finite. The first pass
    with some is written as hunt-<k>.bmp (NaN in magenta);
  - ten presents later, 8 of those pixels are copied before each draw
    into that target. The log names the draw, and its shaders, after
    which each pixel stopped being finite.

- EVT151 ran two hunts. The pixels that are not finite are NaN (all bits
  set), and they first show at the end of the colour pass: 54 in one
  view, 26 in the other. The passes before it into the same texture have
  none. hunt-1.bmp shows them as the dotted lines from Navi.
  - Both hunt frames also had a large black area in the colour pass, where
    draws under conditional rendering did not land (the blocks that still
    flash), and the NaN dots lie inside it.
  - The second frames found no pass into the first frame's texture: the
    game takes turns between scene textures from frame to frame.

  EVT152 moves the trigger of the mosaic and the hunt to the D-pad's right
  and down, held together. In Zelda both sticks pressed in move Link and
  the camera, and the hunt's second frame needs the same view. That frame
  now follows every queue 1 pass into a texture of the first target's
  size and format, and keeps the texture of the colour pass of the same
  number.
- EVT152 found the draw. In the second hunt all 8 followed pixels turned
  NaN at the same draw of the colour pass: a mesh draw with a task shader
  (task 47f9b384, mesh bc9d26e2, pixel shader c56d9581). The mesh shader
  is procedural ground cover, with four threads an item.
  - All the dotted lines point at the screen's centre: the hunt's pixels
    lie on lines through 284,160 of the 569x320 target.
  - A vertex the Switch 1 puts at the centre has an all-zero position (a
    vertex the workgroup did not write: its stage memory starts zeroed)
    or one that is not finite. A triangle with one such vertex draws as a
    sliver from the centre to the other two, too thin to fill most
    pixels: a dotted line. Its colour comes from zero or NaN inputs.
  - About 54 to 62 ms a frame, no stall.

  EVT153 adds `gpu_mesh_cull` (on for Zelda). After each mesh dispatch a
  small runtime shader drops the primitives with such a vertex before the
  draw. The frame pacing lines count what it dropped for each mesh
  shader, so the next log shows which shaders make them and whether the
  vertices are unwritten or not finite. The hunt stays on the D-pad.
- EVT153's result (build e9c31efe, charger, 922 MHz):
  - No white streaks. In the screenshot Navi and the torches leave no
    trail, and both NaN hunts found no pixel that is not finite in any
    pass. EVT152's found 38 and 126.
  - Only bc9d26e2 had primitives dropped: about 70 a frame of some 1,300,
    all with an all-zero vertex, none with one that is not finite. So
    these vertices were never written.
  - Mesh shader 977f8bc8 was not checked: its header was not read.
  - Thin dark dotted lines remain at the top right, without bloom. The
    back wall of the Spirit Temple's stair hall shows black triangles.
  - About 80 ms a frame in that hall, where EVT150 took 48. The check
    added an atomic from every thread on one word the GPU does not cache:
    an estimated 16,000 a frame, all on the same word.

  EVT154 keeps the check and counts only what it drops, about 70 atomics
  a frame. It also logs the mesh draws left unchecked, by shader, so the
  next log shows how much the check misses.
- EVT154's result (build 77bf776b, charger, 922 MHz):
  - The white streaks stay gone. The flicker is back strong.
  - About 51 ms a frame (GPU busy 50.6 ms) in the Spirit Temple, back to
    EVT150's level: EVT153's 80 ms were its counters.
  - The check sees only 4 mesh draws a frame of about 70. The other
    shaders' code was given back before their programs were set (the
    prekey table), so their position words are not known.
  - The one timed frame, just after the scene loaded: queue 1 took 64.7
    ms from its first pass to its last, and the mesh draws' steps 57.6
    ms of it. Task dispatch 6.4, meshfix 3.9, mesh dispatch 28.7, draw
    17.7. The colour pass took 33.4 ms (736 draws, 94 of them mesh), the
    pass before it 20.8 ms (740, 94 mesh), a 128x128 pass 13.8 ms.

  EVT155 goes after the speed first. It turns on `gpu_mesh_indexed` with
  the fix pack built for it, which holds an indexed pass-through vertex
  shader for each of the 492 mesh shaders. Until now that shader ran
  three times a triangle; indexed, the vertex cache runs it about once a
  vertex. The D-pad's left and down now time the next frame: the pass
  and mesh time lines, at the place where the game is slow, up to 8
  times a run.
- EVT155's result (build dcb02345, charger, 922 MHz):
  - Every mesh draw is indexed (20 mesh shaders, none without an indexed
    vertex shader), with no fault. The flicker is milder; the game is
    still slow.
  - 45.2 ms a frame (GPU busy 43.9 ms) in the temple's last window, 61 to
    69 ms in the earlier ones.
  - The post-load timed frame: the mesh draws' draw step took 11.9 ms
    where EVT154's took 17.7 (235 mesh draws, 52.4 ms in all their steps).
    A later frame: 79 mesh draws, 19.1 ms of queue 1's 29.7.
  - The mesh readback: each mesh draw launched only 15 to 65 mesh
    workgroups, but took about 240 us. Its steps run one after the other,
    each after a wait for idle, so the GPU mostly waits.
  - No frame was timed from the D-pad.

  EVT156 turns on `gpu_mesh_task_args` (same fix pack): the task shaders
  write the mesh arguments, so each task-fed draw loses the meshfix run
  and one wait for idle. The timed frames also give each listed mesh
  draw's step times. They count what the game records between two mesh
  draws: binds and state only, other draws, or a blocker (a barrier, a
  dispatch, a copy, a wait). That says whether the compute steps of
  several mesh draws could run together, which is the larger gain.
- EVT156's result (build a8559731, charger, 922 MHz):
  - No fault. The task shaders wrote the mesh arguments (no meshfix run),
    but the frame time did not move: 45 to 46 ms a frame where the game
    settled.
  - A timed frame: 236 mesh draws took 53.8 ms of queue 1's 55.7 (task
    step 14.6, mesh step 29.6, draw step 8.6). One mesh shader, 3439aaa0,
    took about 3 ms a draw, three draws a frame; most others took tens of
    microseconds.
  - 194 of the 235 gaps between two mesh draws held a blocker. The line
    naming the record kinds was cut by the log, so which blocker is not
    known yet.

  The slow mesh shaders read memory through raw addresses. The shader
  translator emits a helper for each such read: it looks the address up
  in the host's table of pools (the last entry used, a hint for its 2 MiB
  chunk, then a binary search of 13 unrolled steps). The GLSL compiler
  inlines the helper at every call. 3439aaa0 calls it 118 times and
  compiled to 542 KB, where a mesh shader without raw reads is 13 to
  30 KB. Each read also waited for two table reads in a row before the
  read itself.

  EVT157 rewrites those helpers when `o2n_mesh.py` wraps the mesh and
  task shaders, with the same results:
  - The binary search becomes a loop (`compact_raw_search`).
  - The entry used last is kept in variables of the invocation
    (`cache_raw_entry`), so a read in the same pool as the last one reads
    no table word.
  - 237 helpers in 156 mesh and task shaders. 3439aaa0 goes from 542 to
    241 KB; the largest, from 994 to 426 KB.
  - The fix pack on the card is rebuilt with them; the meshsw pack is the
    way back.
  - The record kinds between mesh draws now go on several lines.
- EVT157's result (build 975ea2f8, charger, 922 MHz):
  - No fault from the rewritten shaders. 3439aaa0's mesh step went from
    about 3.0 to 2.2-2.7 ms a draw. In the temple's hall the GPU was busy
    51 ms a frame, where EVT156 took 59 at the same point.
  - Large black rectangles covered the hall's upper half in every print.
    At the entrance a 2 MiB window of pool 73 was refused with 108 MiB
    free, because 128 MiB are kept for the game. Four of its buffers then
    read the stand-in block. The same four buffers were lost in EVT140,
    EVT146 and EVT150, which showed the same black rectangle; the runs
    that kept them did not.
  - Every later address query of that range ran a reclaim pass again.
    The service thread took 80 ms a frame, 57 of them there, and frames
    took 110 ms on average.
  - The blockers between mesh draws are the occlusion counters: 188 of
    the 188 gaps with a blocker hold one.

  EVT158 changes no code. Zelda's profile and the card's `game.ini` set
  `gpu_map_headroom_mib = 64`, `gpu_map_small_headroom_mib = 32` and
  `memory_backoff_ms = 2000`. GPU maps then keep 64 MiB for the game
  (32 for maps of 1 MiB or less). A service reclaim pass that finds under
  1 MiB is not run again for 2 s, so the map is refused at once.
- EVT158's result: the game ran out of memory entering the next scene
  (crash at frame 2102, no print):
  - GPU maps took the room between 64 and 128 MiB free. That is the room
    the game's packing needs for its store. In EVT157, packing went from
    262 to 562 MiB while at least 80 MiB stayed free.
  - In EVT158 it stopped at 145 MiB packed: 13 stages found no room for
    the store, and the backoff turned packing off 25 times. Free memory
    reached 0, the game's own maps failed, and five threads faulted on
    lazy memory that could not be mapped.

  EVT159 goes back to 128 MiB and no backoff. It adds a narrower fix as
  a new switch, `gpu_map_buffer_headroom_mib = 64`:
  - A buffer whose 2 MiB window finds no room gets a GPU block over its
    own 256 KiB grains, while 64 MiB stay free. That is at most 256 such
    blocks, shared by the small buffers around them.
  - Its window then runs no reclaim pass. The block goes into the window
    index, so later queries of that buffer need no service call.
  - Pool 73's four buffers took 0.3 MiB in all. Their 2 MiB window would
    have needed 2 MiB with 128 kept.
- EVT159's result: a GPU page fault at the first gameplay frame (no
  print):
  - The buffer blocks worked: 85 made (22 MiB), none refused.
  - Memory went down to 18 MiB free while the scene loaded. Pool 13's
    2 MiB for virtual pool 14 was then refused with 56 MiB free, because
    128 MiB are kept for the game.
  - Pool 14 holds the game's render targets. A 960x540 target stayed on
    the pool's unmapped pages, queue 1 read there, the GPU channel failed
    and the game stopped. EVT81 and EVT90 faulted in pool 14 the same way.

  EVT160 lets a virtual pool's pages keep 16 MiB for the game instead of
  128, after the same reclaim pass. A buffer without room only draws
  wrong, but a render target without pages stops the GPU. A log line
  counts the runs that were mapped only thanks to the smaller headroom.
- EVT160's result: no GPU fault, and the game reached the temple's hall.
  It then ran out of memory (frame 2468):
  - Free memory went 153, 110, 24 and then 0 MiB. Packing stayed at
    269 MiB, where EVT157 went from 262 to 562 MiB at the same point.
  - When a GPU map is refused, the service runs a reclaim pass (at most
    every 250 ms), and each pass ends with a packing stage. EVT159 had
    taken that pass away from buffer windows, to save the service's
    time. Those passes were what kept EVT157 at 80 MiB or more.
  - Pool 73's window was refused with 52 MiB free, under the buffer
    blocks' 64 MiB, so the hall's buffers still read the stand-in block
    and the black rectangle was still there.

  EVT161 runs the window's reclaim pass again before a buffer block is
  tried. A buffer that gets its block then answers later queries without
  a pass, which is where EVT157's service time went.
- EVT161's result: no crash, and memory held up (least free 56 MiB;
  packing reached 717 MiB). But the game was slow: frames of 117 ms on
  average in the temple, the service taking 87 ms a frame.
  - Pool 73's buffers all got their blocks (0 reads of the stand-in
    block), yet the black rectangle is still there. Pool 73 holds only
    buffers, so the rectangle has another cause.
  - Each service call that ran a reclaim pass took 343-358 ms, almost
    all of it the pass's packing stage (up to 300 ms) on the service
    thread. Every game thread that called the service waited for it:
    frames of 350-880 ms.

  EVT162 moves that packing stage to the supervisor. The service's pass
  still gives back zero pages (quick), then leaves what it still wants
  for the supervisor. The supervisor's next tick (within 100 ms) packs
  it, at most every 250 ms, like the service's passes did, reading at
  low priority on three cores. Packing keeps its pace, and the service
  answers the game meanwhile.

### Stage prints

One console screenshot per test run, scaled down to 640x360. EVT138,
EVT141, EVT143, EVT145 and EVT146 left none: black screens, and a stop
while the scene loaded. EVT152's test took no screenshot.

| Run | Screenshot | What it shows |
|---|---|---|
| EVT117 | <img src="docs/zelda-evt/evt117.jpg" width="320" alt="EVT117"> | The first 3D picture, once the compute push constants were bound as bank 24. Broken, about 10 fps. |
| EVT121 | <img src="docs/zelda-evt/evt121.jpg" width="320" alt="EVT121"> | The neural upscaler's dispatch as a 2D blit: false colours, because its E5BGR9 input was copied as raw bits. |
| EVT123 | <img src="docs/zelda-evt/evt123.jpg" width="320" alt="EVT123"> | A runtime compute resize instead of the blit: right colours, about 107 ms a frame. |
| EVT124 | <img src="docs/zelda-evt/evt124.jpg" width="320" alt="EVT124"> | An overflowing raw-memory table rebuilt to fit. The picture is unchanged. |
| EVT125 | <img src="docs/zelda-evt/evt125.jpg" width="320" alt="EVT125"> | Full barriers around copy-engine copies. The colour pass's depth target read back as 1.0, so most of the scene did not draw. |
| EVT127 | <img src="docs/zelda-evt/evt127.jpg" width="320" alt="EVT127"> | The render enable set only around the game's draws and clears: the picture is right, at about 105 ms a frame. |
| EVT128 | <img src="docs/zelda-evt/evt128.jpg" width="320" alt="EVT128"> | Lighter barriers between mesh steps. Screen blocks still flicker, and a white streak crosses the screen. |
| EVT131 | <img src="docs/zelda-evt/evt131.jpg" width="320" alt="EVT131"> | On the charger (922 MHz), about 18-20 fps. The run stopped at the Spirit Temple's door. This print is from a second run of EVT131. |
| EVT134 | <img src="docs/zelda-evt/evt134.jpg" width="320" alt="EVT134"> | Inside the Spirit Temple, with no fault, at 40-55 ms a frame. Stale screen blocks in a staircase, and white streaks. |
| EVT136 | <img src="docs/zelda-evt/evt136.jpg" width="320" alt="EVT136"> | No crash, about 51 ms a frame. Black blocks where the colour pass, all of it under conditional rendering, did not draw. |
| EVT137 | <img src="docs/zelda-evt/evt137.jpg" width="320" alt="EVT137"> | Each condition waits for its counters: 7 of 8 prints whole, but 71 ms a frame. |
| EVT139 | <img src="docs/zelda-evt/evt139.jpg" width="320" alt="EVT139"> | Waits only when the counters may have changed: 65 ms a frame on battery. Blocks flash again. |
| EVT140 | <img src="docs/zelda-evt/evt140.jpg" width="320" alt="EVT140"> | The same as EVT139: a black rectangle at the temple's entrance (a late depth copy). |
| EVT142 | <img src="docs/zelda-evt/evt142.jpg" width="320" alt="EVT142"> | Copy engine fences (EVT141): the rectangle is gone, about 50 ms a frame. Black edges on some frames, and Navi's white trails. |
| EVT144 | <img src="docs/zelda-evt/evt144.jpg" width="320" alt="EVT144"> | Depth test less or equal instead of equal: black triangles and boxes over doorways and stairs. EVT145 goes back to equal. |
| EVT150 | <img src="docs/zelda-evt/evt150.jpg" width="320" alt="EVT150"> | About 49 ms a frame. Rows of dark dots run from Navi to the screen's edge; the bloom turns them into the white trail on the left. |
| EVT151 | <img src="docs/zelda-evt/evt151.jpg" width="320" alt="EVT151"> | A black band where draws under conditional rendering did not land; the NaN dots inside it still make the trails. |
| EVT153 | <img src="docs/zelda-evt/evt153.jpg" width="320" alt="EVT153"> | No white streaks: Navi and the torches are clean. Thin dark dotted lines remain at the top right, and the back wall shows black triangles. About 80 ms a frame. |
| EVT154 | <img src="docs/zelda-evt/evt154.jpg" width="320" alt="EVT154"> | Still no white streaks; dark dotted lines leave Navi. About 51 ms a frame, back to EVT150's level. The flicker is back strong (not in a still). |
| EVT155 | <img src="docs/zelda-evt/evt155.jpg" width="320" alt="EVT155"> | Mesh draws indexed: no new fault. Milder flicker, still slow (45 ms a frame). Dark dotted lines from Navi and a small black triangle by the stairs remain. |
| EVT156 | <img src="docs/zelda-evt/evt156.jpg" width="320" alt="EVT156"> | Task shaders write the mesh arguments: no fault, no gain (45 ms a frame). Dark dotted lines from Navi remain. |
| EVT157 | <img src="docs/zelda-evt/evt157.jpg" width="320" alt="EVT157"> | Compact raw helpers: faster mesh shaders, no fault. Black rectangles over the hall: pool 73 buffers without GPU memory (the map was refused at 108 MiB free). |
| EVT160 | <img src="docs/zelda-evt/evt160.jpg" width="320" alt="EVT160"> | Temple hall reached with no GPU fault; black rectangle still there (pool 73 refused at 52 MiB free), then out of memory: packing had lost the service's passes. |
| EVT161 | <img src="docs/zelda-evt/evt161.jpg" width="320" alt="EVT161"> | Temple hall with no crash and memory holding up; the black rectangle stays even with pool 73's buffers on their own blocks; slow (117 ms frames: the service packed for 350 ms at a time). |

### What it took

Memory:

- The game asks for more memory than a Switch 1 has. It gets a 9.5 GiB
  lazy heap, backed in 64 KiB chunks as it touches them. Chunks that read
  all zero are given back when memory runs short.
- The game's GPU memory pools are mapped in parts (`gpu_pool_parts`). Only
  the windows where textures, buffers and descriptors lie get mapped.
- A texture cut rewrites the game's 11,589 texture files with smaller
  textures. It also lowers the game's resource size table to match. The
  texture data goes from 2710 MiB to 603 MiB. While a save loads, the least
  free memory went from 0 to 476 MiB.

RomFS:

- The RomFS, about 18 GiB, is served from an image on the SD card in five
  parts.
- An overlay pack (`movies.pack`) replaces byte ranges of RomFS files: the
  re-encoded movies, the texture cut and the lowered size table. It serves
  every range or none, and since EVT105 it holds up to 16,384 ranges.

Shaders:

- NVN2 mesh and task shaders are translated and drawn on the Switch 1. The
  task shader runs as a compute dispatch before its mesh shader. The mesh
  shader's outputs go through a ring buffer.
- Shaders that read and write memory by GPU address, such as the GPU
  culling, go through a table of the game's memory pools.
- The game builds some shaders at run time. The console dumps them, and
  they are translated into a fix pack (`shaders.fix.pack`).

GPU work:

- A submission refused because the GPU's command ring is full is retried
  instead of dropped (EVT100).
- A mesh draw's outputs and task payloads come from one piece of the ring
  (EVT102). This fixed the GPU fault at save loading in EVT100 and EVT101.
- For diagnostics there are:
  - a flight recorder of each queue's commands;
  - a mesh-draw trail and a compute trail, both with GPU timestamps;
  - GPU fault reports that bracket the work that failed.

### Settings it runs with

- `render = 960x540` (`dynamic_floor = 768x432`) and `texture_size = 256`
- `memory = lazy` and `gpu_pool_parts = 64`
- `memory_pack = own`: packing the lazy heap gave the game stale data
- `diagnostics = off`: with it on, the game stops at boot

The RomFS image, the shader fix pack and the overlay pack are still made by
hand. The desktop app does not make them yet.

## What you need

- A Switch 1 with Atmosphère, signature patches and an NSP installer
- Your own dump of the game: its `exefs` and `romfs` folders, or a `.nup`
  file
- Your console's keys (`prod.keys`)
- A PC with Linux, or Windows with WSL2
- A way to copy files to the SD card: an FTP app on the Switch, USB, or a
  card reader
- ffmpeg, if you want to re-encode a game's movies

## Getting started

1. Download `Ounce2NX-x86_64.AppImage` from [Releases](../../releases) and
   start it:

   ```bash
   chmod +x Ounce2NX-x86_64.AppImage
   ./Ounce2NX-x86_64.AppImage
   ```

2. In **Setup**, choose your keys file.
3. In **Console**, choose how to reach the SD card and test the connection.
4. In **Games**, open your game (or add one with **New game…**) and follow
   its steps: choose the dump, build the title, build the shader pack, copy
   everything to the console.
5. On the Switch, install `/switch/ounce2nx/install/<Name>.nsp` with your
   NSP installer. Then start the game from the home screen.

You can change each game's settings in the **Ounce2NX** app in the homebrew
menu.

To copy the files yourself, see
[docs/usage.md](docs/usage.md#copying-by-hand).

## Windows (WSL2)

Run the AppImage in WSL2 with Ubuntu.

- The window needs the OpenGL drivers:
  `sudo apt install libgl1-mesa-dri`
- Movie re-encoding needs ffmpeg: `sudo apt install ffmpeg`
- WSL2 gets half of your PC's memory. If a shader pack build runs out of
  memory, give WSL2 more in WSL Settings and restart it with
  `wsl --shutdown`.
- Keep your dump in the Linux file system, for example in your home folder.
  Reading from `/mnt/c` is slow.
- USB copying is tested on Linux, not in WSL2.

## Building from source

With devkitPro installed:

```bash
./scripts/bootstrap.sh
source scripts/env.sh
make shader-tools
make gui
```

Details in [docs/building.md](docs/building.md). The command line tools are
in [docs/usage.md](docs/usage.md).

## Documentation

- [docs/gui.md](docs/gui.md): the desktop app
- [docs/usage.md](docs/usage.md): the command line tools
- [docs/building.md](docs/building.md): building from source
- [docs/profile.md](docs/profile.md): game profiles
- [docs/faq.md](docs/faq.md): questions and answers
- [docs/licences.md](docs/licences.md): third-party licences

## Legal

Only use dumps of games you own, on a console you own.

Ounce2NX contains no game files, keys or Nintendo code. Your keys stay on
your PC and are only used to pack the title. What you build from your dump
(titles, shader packs, movie packs) contains game data, so don't share it.

Questions about getting games, keys or dumps will be closed.

Ounce2NX is not affiliated with Nintendo. Nintendo Switch is a trademark of
Nintendo. Game names belong to their owners.

## Credits

- [traumzip](https://github.com/traumzip): Ounce2NX itself, which this
  fork builds on
- [devkitPro](https://devkitpro.org/), [libnx](https://github.com/switchbrew/libnx),
  deko3d and uam: toolchain, system library and graphics
- [nxnative](https://github.com/seedds/nxnative): the video decoder
  protocol, the Switch 2 shader decoder, the shader extractor's design and
  the CRA archive reader
- Ryujinx's shader library: shader translation
- [Atmosphère](https://github.com/Atmosphere-NX/Atmosphere): kernel
  reference
- [nx-hbloader](https://github.com/switchbrew/nx-hbloader): how game code is
  loaded
- [libvpx](https://chromium.googlesource.com/webm/libvpx): movie decoding
- [AMD FidelityFX Super Resolution 1](https://github.com/GPUOpen-Effects/FidelityFX-FSR):
  upscaling
- Timothy Lottes' FXAA 3.11: the anti-aliasing algorithm
- [borealis](https://github.com/xfangfang/borealis): the settings app and
  desktop app UI
- [hacBrewPack](https://github.com/gayhearts/hacBrewPack) and
  [Mbed TLS](https://github.com/Mbed-TLS/mbedtls): NSP packing
- [IBM Plex](https://github.com/IBM/plex), [stb](https://github.com/nothings/stb),
  [SDL2](https://libsdl.org),
  [python-build-standalone](https://github.com/astral-sh/python-build-standalone),
  the [AppImage runtime](https://github.com/AppImage/type2-runtime) and the
  .NET runtime

Licence texts: [docs/licences.md](docs/licences.md).

## License

MIT, see [LICENSE](LICENSE).
