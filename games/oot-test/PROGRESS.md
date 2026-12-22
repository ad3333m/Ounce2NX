# Zelda: Ocarina of Time, test by test

The whole road of this profile, from the first boot to the latest test on
the console. For where it stands now, what is left and how to set it up, see
the profile's [README](README.md).

How to read it:

- Each build that went to the console is an **EVT**, numbered in order. The
  title's version ends with the number (`0.1.117-evt167`), and commits are
  named after it.
- Each entry has what the build changed and what the console showed. A build
  often answers the question the one before it left.
- Frame times depend on the GPU clock: 614 MHz on battery and 922 MHz on the
  charger or docked. The target is on battery, 50 ms a frame (20 fps) or
  less.
- Until EVT130 the times of single passes, mesh draws and dispatches read
  1/1.6276 of the real ones (EVT131 found it). Frame times were right.
- The switches named here (`gpu_...`, `memory_...`) are explained in [engine
  switches](../../docs/engine-switches.md).
- "Queue 1" is the game's graphics queue, "queue 2" its async compute queue.

## The road in short

| Runs | What it was about | What came out of it |
|---|---|---|
| [EVT1-51](#evt1-51-boot-and-memory) | Boot and memory | The game boots to its menu, with a 9.5 GiB heap on 3.2 GiB; the first scene runs out of memory |
| [EVT52-64](#evt52-64-reaching-the-3d-scene) | Crashes on the way to the 3D scene | The cause was per-core data of threads folded onto two cores |
| [EVT65-77](#evt65-77-missing-shaders-calls-and-memory) | Missing shaders, dropped calls, memory | 4 to 10 fps in a scene with only the HUD; the RomFS is made from the dump alone |
| [EVT78-95](#evt78-95-mesh-shaders-and-gpu-culling) | Mesh shaders and the GPU's culling | Mesh shaders run as compute; raw memory loads were read as floats |
| [EVT96-112](#evt96-112-task-shaders-and-gpu-stops) | Task shaders and GPU stops | Gameplay runs with no hang and no refused submission |
| [EVT113-117](#evt113-117-every-shader-and-the-first-3d-picture) | Every shader of the game | **First 3D picture** (EVT117) |
| [EVT118-134](#evt118-134-the-right-picture) | Colours, depth, conditions, deadlocks | **The right picture** (EVT127); the Spirit Temple loads (EVT134) |
| [EVT135-154](#evt135-154-flicker-black-blocks-and-white-streaks) | Flicker, black blocks, white streaks | White streaks gone (EVT153), copies in order (EVT141) |
| [EVT155-162](#evt155-162-mesh-speed-and-memory) | Mesh speed, GPU memory | Faster mesh draws; memory that holds up |
| [EVT163-167](#evt163-167-whole-picture-on-battery) | Whole picture, on battery | **Playable rooms at 20 to 24 fps on battery**, no black blink |
| [EVT168-175](#evt168-long-frames-and-the-warp) | Long frames, speed, the warp and memory | 24 to 28 fps in most of the play on battery (EVT171); memory holds through several scenes and the warp works (EVT173) |

## EVT1-51: boot and memory

2026-12-08. These builds are not written up one by one: the first commits
hold them together
([1280da9](https://github.com/arthur-moebios/Ounce2NX/commit/1280da9) is
EVT51, the stable baseline that later builds are compared with).

The problem: the game asks for more memory than a Switch 1 process has (3285
MiB). What these builds made:

- **Memory on demand.** The game sees a 9.5 GiB heap. Each 64 KiB chunk is
  mapped at its first touch.
- **Memory given back.** Chunks that read all zero, and memory only the GPU
  used, go back near the limit.
- **A texture cut.** Levels over `texture_size` are not drawn, and their
  memory goes back. Since EVT39 each texture gets a GPU block of its own in
  place of 2 MiB windows, which freed about 240 MiB.
- **Packing.** Memory left alone for 5 s is packed with LZ4 and unmapped; a
  touch brings it back. In the menu it froze the game (EVT45 to EVT50), so
  EVT51 keeps it for emergencies. EVT167 fixes the cause and packs again.
- **Patches** for the Switch 2 parts a Switch 1 lacks: the NVN version
  check, virtual microphones, thread pools, and shadow maps, output and
  engine buffers sized for 12 GiB.

Where the memory went when EVT44 ran out of it, in the first scene:

| Part | MiB |
|---|---|
| The game's other data | about 1000 |
| The engine's own heaps (sound, probes, models, modules) | about 870 |
| Textures | about 400 |
| Model buffers | 350 |
| The runtime | about 300 |
| Switch 2 shader code, never run here | 286 |
| Render targets | 232 |

Lessons that still hold:

- The game uses all 96 threads of the process. A new runtime thread takes
  the place of one of its own (EVT47: the movie decoder's).
- Inside the SDK's preemption-free sections a thread pinned by the kernel
  may make only three system calls. Any other ends the process (EVT39,
  EVT40).
- Runtime code that runs on the game's threads may not touch the floating
  point registers.

## EVT52-64: reaching the 3D scene

2026-12-08 and 2026-12-09.

### EVT52 to EVT56 (12-08)

**Change.** Five steps on top of the baseline:
- a table of every shader in the game's files (the prekey table), so the
  memory of shader code goes back at once: about 284 MiB;
- `gpu_pool_parts`: a large pool gets GPU blocks only where it is used (the
  terrain's pool: 59 MiB used of 202);
- atomics on misaligned addresses, which the Switch 1's CPU refuses, run in
  the exception entry;
- the table of GPU addresses for raw-memory shaders is built in O(n log n)
  and kept while nothing changes. It had been built again for every draw, at
  one or two frames a second;
- crash reports show the memory behind the registers.

### EVT57 (12-08)

**Change.** The blocks of single textures stay out of the raw-memory table.
With them it needed 11140 rows, and the shaders' lookup holds 8191: the
draws were skipped, and the game crashed right after.

**Result.** The game goes on to a scene where three runs crash in the same
place, in its draw-list code.

### EVT58 (12-08)

**Change.** Packing can be turned off (`memory_pack = off`), as it was the
suspect.

**Result.** A GPU page fault at frame 976, in a table of addresses freed
while the GPU still had draws that read it.

### EVT59 (12-08)

**Change.** Such a table is freed only after its fence was sent and passed.

**Result.** A crash at frame 1146: a reclaim pass gave back memory in the
middle of the game's own map call.

### EVT60 (12-08)

**Change.** Reclaim passes leave out the range of a map or unmap call in
flight.

**Result.** With packing on again, the draw-list crash is back.

### EVT61 (12-08)

**Change.** The crash log says whether packing ever touched the memory
behind each register.

**Result.** The crash again. Two chunks near it had been packed, but not the
one that held the bad entry.

### EVT62 (12-08)

**Change.** `memory_pack = own`: the lazy heap is never packed, only the
memory the game maps itself.

**Result.** The crash again, with almost nothing packed. Packing is not the
cause.

### EVT63 (12-09)

**Change.** The runtime stops calling the game's command memory callbacks
while the game has them turned off.

**Result.** The crash again.

### EVT64 (12-09)

**Change.** Threads the game puts on cores 3 to 5 run on cores 1 and 2 here.
They are now told their own core's number. The game keeps data for each
core, and two threads had been writing to the same one.

**Result.** **The crash is gone.** The game gets to the 3D scene and shows
the HUD only: 144 of the scene's shaders are not in the pack.

## EVT65-77: missing shaders, calls and memory

2026-12-09.

### EVT65 (12-09)

**Change.** The game builds some shaders at run time, so no file holds them.
The console dumps up to 1024 of them (64 before), and they are translated on
the PC into a fix pack, `shaders.fix.pack`.

**Result.** Still the HUD only, with 51 of the missing shaders in. 94 more
are missing.

### EVT66 (12-09)

**Change.** Counts the calls to Switch 2 features that do nothing here.

**Result.** The whole console goes down at the game's start: the game opened
ten sessions of the system's network service, which ran out of them.

### EVT67 (12-09)

**Change.** The game's copies of that session share one. The game does not
go on-line here.

**Result.** No more of that.

### EVT68 and EVT69 (12-09)

**Change.** The counts are listed every 10 s, over several lines.

**Result.** In the scene, about 790 calls a frame to bind textures
(`BindTexturesDeferred`) do nothing, and some 50 mesh draws are dropped.

### EVT70 (12-09)

**Change.** `BindTexturesDeferred` binds textures.

**Result.** About 4 frames a second, with the GPU at 77 MHz at times.

### EVT71 (12-09)

**Change.** The game asks for a CPU boost at boot. On a Switch 1 that mode
slows the GPU to 77 MHz, so the request is no longer passed on.

### EVT72 (12-09)

**Change.** The replay of the game's commands is timed by kind.

**Result.** Indexed draws take 98 us each, most of it in looking up the
table of GPU addresses.

### EVT73 (12-09)

**Change.** That table is reused while no memory pool changes.

**Result.** About 10 frames a second in the scene, 4 before.

### EVT74 (12-09)

**Change.** A timing window also ends after 20 s.

**Result.** Playing the ocarina ends the game.

### EVT75 (12-09)

**Change.** One vibration command that only a Switch 2 knows is answered by
the runtime.

**Result.** The ocarina plays, and then the game runs out of memory.

### EVT76 and EVT77 (12-09)

**Change.** Reports on where the game's memory is. Also since this point,
the game's RomFS is prepared from the dump alone
([docs/romfs.md](../../docs/romfs.md)): smaller textures, models and heaps,
and one image in place of 186,583 files.

**Result.** The texture pool grows from 257 to 428 MiB: the game places each
new texture in fresh memory.

## EVT78-95: mesh shaders and GPU culling

2026-12-09. Most of the scenery is drawn by mesh shaders, a stage the Switch
1's GPU does not have, and a chain of compute shaders decides on the GPU
what gets drawn.

### EVT78 (12-09)

**Change.** A mesh shader runs as a compute shader that writes its vertices
and indices to a ring buffer, followed by a normal draw of them.

**Result.** The 3D picture stays black.

### EVT79 to EVT82 (12-09)

**Change.** The passes of one frame are summed up and read back, after the
first mesh draw. It took four builds to get that frame: the game never
registers an image the usual way, stops with `diagnostics = on`, and ran out
of memory.

**Result.** The scene's target is cleared and drawn to, but gets no
geometry.

### EVT83 (12-09)

**Change.** The mesh draws' inputs and outputs are read back.

**Result.** Every mesh draw is indirect, and its record asks for 0
workgroups.

### EVT84 and EVT85 (12-09)

**Change.** The compute dispatches that write those records are logged, with
their order.

**Result.** The culling chain on queue 2 runs no workgroups either.

### EVT86 to EVT88 (12-09)

**Change.** The first culling shader's buffers and pointers are read back
around its dispatch.

**Result.** It gets its inputs and writes none of its outputs.

### EVT89 to EVT93 (12-09)

**Change.** Its pointers, the depth pictures it samples and the raw-memory
table are checked as the GPU sees them.

**Result.** All of them are right.

### EVT94 (12-09)

**Change.** A build of that shader with counters at each of its 11 exits.

**Result.** 3008 of its 3072 threads leave at the item count, which reads 0.
The pointer before it reads 0x4f1d0b00 where memory holds 0x9d0b0000: the
same number as a float.

### EVT95 (12-09)

**Change.** **Found.** The shader translator took every word read from raw
memory for a float and converted it. Such loads now keep their bits. 40
shaders that read raw memory, and 9 mesh shaders, are translated again.

## EVT96-112: task shaders and GPU stops

2026-12-09 and 2026-12-10.

### EVT96 (12-09)

**Change.** Task shaders, the stage that feeds most mesh shaders, run as a
compute step of their own. The extractor finds them in the game's files: 17
task and 491 mesh shaders.

**Result.** The game stops at the first frame with them: the GPU driver
refuses a submission of 2041 entries.

### EVT97 (12-09)

**Change.** A list of commands ends well before the driver's limit.

**Result.** The game stops at its first task-fed mesh draw.

### EVT98 (12-09)

**Change.** The loops of task and mesh shaders end after 65536 rounds.

**Result.** No change.

### EVT99 (12-09)

**Change.** The GPU writes a timestamp after each step of the first 32
task-fed draws.

**Result.** The GPU had not stopped. The driver refuses a submission while
its ring of commands is full, and the game's work in it was dropped.

### EVT100 (12-09)

**Change.** A refused submission is sent again for up to 3 s while the GPU
works the ring down.

**Result.** The game goes on to load a save, then a GPU page fault.

### EVT101 (12-09)

**Change.** Every mesh draw is trailed, and a fault names the runtime's own
memory.

**Result.** The fault comes at the draw whose outputs and task payloads lie
on two sides of the ring buffer's end.

### EVT102 (12-09)

**Change.** Both come from one piece of the ring.

**Result.** Past that fault, over 1000 mesh draws. The game then stops on a
GPU error.

### EVT103 (12-09)

**Change.** Every GPU channel is read when the game stops.

**Result.** The fault is on queue 2: a write far outside all GPU memory.

### EVT104 (12-09)

**Change.** Each submit checks every queue's channel, so the fault is found
where it happens.

**Result.** Out of memory while the save loads.

### EVT105 (12-09)

**Change.** The game's 11,589 textures are cut to 256 pixels, from 2710 to
603 MiB. They go to the card in an overlay over the RomFS image
(`movies.pack`).

**Result.** Memory is fine: the least free went from 0 to 476 MiB. The write
fault is back.

### EVT106 (12-09)

**Change.** A compute trail names the dispatch at fault.

**Result.** Compute shader `a039399e6336de1b`, at the start of gameplay, for
a new save and an existing one.

### EVT107 and EVT108 (12-10)

**Change.** The raw-memory table is checked at the fault, then the addresses
the shader computes.

**Result.** Both are right. But the fault address minus the table's address
is the same game buffer's address each time.

### EVT109 (12-10)

**Change.** **Found, in the shader compiler (uam).** Its lowering of atomics
had no case for global memory, so a raw global atomic was treated as a
storage-buffer access. That added buffer 0's address, the raw-memory table,
to the atomic's own. The fix is in `tools/shaders/uam/o2n-uam.patch`, and
the two shaders that use raw atomics are built again.

**Result.** **Gameplay starts**, with no GPU fault. It hangs a few frames
in, at mesh draw
#1633. No channel reports an error, but the driver's submissions time out.
Then presenting stops, and the game crashes on a null pointer.

### EVT110 (12-10)

**Change.** The compute trails are logged when a submission is refused.

**Result.** The compute queue did not hang in a dispatch. The GPU ended
every dispatch of the frame before. It stopped before the first dispatch of
the next frame, behind a wait on an event that the main queue signals each
frame. The main queue had stopped too, before that frame's first mesh draw.
The two queues may be waiting on each other.

### EVT111 (12-10)

**Change.** Events and syncs are trailed too.

**Result.** EVT111's event trail found the cause. At that frame, the main
queue waits for an event that the game sets from the CPU, after it has
submitted the frame. The frame's work behind that wait (about 120 mesh draws
with task shaders) did not fit in the GPU's command list ring of 2048
entries. The submission was refused, the game could not go on to set the
event, and after 3 s the rest of the submission was dropped. The dropped
commands then led to the crash.

### EVT112 (12-10)

**Change.** EVT112 asks the GPU driver for a ring of 8192 entries for the
game's queues. If the driver refuses, it asks for 4096, then 2048.

**Result.** The driver gave all seven game queues 8192 entries. The ring
still filled a few times, but each submission went in within 17 ms.

**Gameplay runs**, with no hang and no refused submission, past frame 2000.

## EVT113-117: every shader, and the first 3D picture

2026-12-10.

### EVT113 (12-10)

**Change.** EVT113 adds 20 of the 23 vertex, pixel and compute shaders that
gameplay used and the fix pack lacked. The other 3 are compute shaders that
uam cannot build yet. Two need more registers than TGSI can index
(`7c511cc23ff85d14`, `fa3033d05c0a41d6`). One uses a texture offset that is
not a constant (`d17eefaff4f0bc23`).

**Result.** No 3D picture yet: the presented frame was black. The scene's
960x540 target had colour but no depth, and the upscale pass that makes the
1280x720 frame ran with no shader. That pass is a small neural network
(`agl_ndsr*.pck`), and its compute shaders were the ones uam could not
build.

### EVT114 (12-10)

**Change.** **Every shader of the game in one pack**, so they no longer turn
up one at a time. The engine keeps its own shaders in agl shader archives
(`.sharcb`) and network packages (`.pck`), which the extractor did not read.
It reads them now and finds 42,828 shaders, including all 168 that the
console dumped and no earlier extraction had. The translator now runs the
HMMA helper as a loop, and it adds a non-constant texture offset to the
coordinates. All shaders were built again with the current translator and
uam: 42,303 of 42,308 vertex, pixel and compute shaders and all 516 mesh and
task shaders. The 5 that fail are compute shaders that need too many
registers; the game has not asked for them. The pack holds every shader the
old main pack and fix pack had.

**Result.** EVT114 stopped at boot, right after the game's first RomFS
reads. Six new agl pixel shaders need 0x10000 of scratch per warp; the
largest before needed 0xe000. The first queue reserved 8 MiB more, before
the game asks how much memory it has. The game sizes its heap from that
answer: 6876 MiB instead of 6884. Then it ends itself, as it did with
`diagnostics = on`.

### EVT115 (12-10)

**Change.** EVT115 writes the same pack with its graphics scratch held at
0xe000 (`o2n_shpack.py --gfx-scratch-max`). The runtime refuses those six
shaders at load, and the game has not asked for them.

**Result.** EVT115 booted and ran to frame 756, with the picture still
black. Then it hung and crashed the way EVT109 to EVT111 did. Queue 1 waited
for an event that the game sets from the CPU after it submits the frame.
With every shader in the pack, the work behind that wait (more than 425 mesh
draws with task shaders) overflowed the 8192-entry ring.

### EVT116 (12-10)

**Change.** The ring asks for 32768 entries.

**Result.** EVT116 ran to frame 1954 with no hang and no refused submission,
at about 10 frames a second. The title and menus show, but gameplay is still
black. All four dispatches of the upscale pass now run with their real
shaders, yet the images they write stay zero. Those shaders read their sizes
and scales from constant bank 24, which holds the NVN2 push constants. The
game pushes 0x74 bytes before the pass with
`nvnCommandBufferPushComputeConstants`, which was a stub. The shader pack
also dropped bank 24 from every shader that reads it (63 of them).

### EVT117 (12-10)

**Change.** EVT117 records the pushed bytes, binds them as bank 24 to the
compute shaders that read it, and ships those 63 entries as a fix pack over
EVT115's pack.

**Result.** **The first 3D picture**: the Desert Colossus with its sky, sand
and HUD, at about 10 frames a second (105 ms of GPU time a frame). It is
broken, though. Ground patches are missing, Link and most objects are
absent, and long thin triangles hang in the air. About 110 frames into
gameplay, a task-fed mesh draw reads unmapped GPU memory and the game stops.

The "11 mesh draws, culling counts zero" finding of EVT113 to EVT117 was
taken 5 frames after the first mesh draw. The game's camera was still at (0,
1.5, 3), and its GPU culling rightly kept nothing.

<p><img src="../../docs/zelda-evt/evt117.jpg" width="480" alt="EVT117"><br><em>The first 3D picture, once the compute push constants were bound as bank 24. Broken, about 10 fps.</em></p>

## EVT118-134: the right picture

2026-12-10 and 2026-12-11.

### EVT118 (12-10)

**Change.** No fix: it measures at a settled frame, 60 presents in. It times
every pass, every mesh draw step and every compute dispatch on the GPU. It
also reads back 48 mesh draws' counts against the room the runtime gives
them, and runs the culling shader with counters at each of its exits (a fix
pack entry).

**Result.** EVT118 hung 25 presents into gameplay, before its measured
frame. No submission was refused and no GPU channel failed. Queue 1 had 20
ring slices the GPU had not passed, and queue 2 had one. Then the graphics
service timed out and the game stopped. The trails that would say where each
queue stopped are logged only at a refused submission or a channel failure.

### EVT119 (12-10)

**Change.** The only GPU change since EVT117 was the probed culling shader.
EVT119 drops it (the fix pack is EVT117's again). It also logs the mesh,
compute and event trails in the stall report, with the waits of the list
each queue stopped in, and measures at 30 presents in.

**Result.** EVT119 did not hang. It ran slowly (about 110 ms a frame) and
looked blurred and flickering. The game renders the scene at 569x320 and
upscales it to 1280x720. Its timed frame spent 98 ms in queue 1's passes:
- 31 ms in the upscale pass;
- 27 and 13 ms in the two scene passes (37 ms of mesh draws in all);
- 7 ms in one full-screen shadow draw.

Queue 2's compute took 17 ms. The upscale pass's last dispatch is a small
neural network: 194 tensor-core matrix products per thread group, emulated
through shared memory.

### EVT120 (12-10)

**Change.** EVT120 replaces that dispatch with a linear 2D engine blit from
the texture it reads to the image it writes.

**Result.** EVT120 crashed while the save loaded, 28 presents after the
first mesh draw. It hit the same GPU page fault as EVT117: a read in the
mesh dispatch of a draw fed by task shader a5288d0a6c4971fd.
- The faulting addresses are game addresses plus 4 GiB: 0x68abf7000 in
  EVT120, 0x6741c5000 in EVT117.
- When none of a draw's tasks launches a mesh workgroup, the mesh dispatch
  still runs one. It reads task 0's payload, which no task wrote, so it gets
  whatever the mesh ring held before. That can be 0xffffffff, an unused
  primitive's index from an earlier draw.
- The payload's first word picks the meshlet, an index into the game's
  storage buffer, and uam reads it with no bounds check.

### EVT121 (12-10)

**Change.** EVT121 zeroes task 0's payload before each task dispatch.

**Result.** EVT121 had no GPU page fault. It ran from the first mesh draw
until it ran out of memory after a teleport (3284 of 3285 MiB in use).
- Its timed frame spent 66 ms in queue 1's passes, against EVT119's 98 ms:
  the blit saved about 31 ms.
- The screenshots show the desert with false colours on some frames and
  right ones on others. The network's input is E5BGR9 (a shared exponent),
  and the 2D engine copies it as raw bits. The frames of the other variant,
  whose dispatch was not replaced, had right colours.

<p><img src="../../docs/zelda-evt/evt121.jpg" width="480" alt="EVT121"><br><em>The neural upscaler's dispatch as a 2D blit: false colours, because its E5BGR9 input was copied as raw bits.</em></p>

### EVT122 (12-10)

**Change.** EVT122 replaces the blit with the runtime's own compute shader
(`upnn_csh.glsl`). It reads the game's texture with texel fetches, so the
texture unit decodes the format, filters it bilinearly and writes the game's
image. Only the image needs to be registered now, so both variants are
replaced.

**Result.** EVT122's resize ran from the first mesh draw (present 734).
Then, 25 presents in, the game's sync wait went unanswered for 20 s, as
EVT118's did at the same point.
- No GPU fault, no refused submission, and every fenced sync had passed by
  the stall report. The graphics service thread was idle, waiting for work.
- The mesh trail's scan found mesh draw #2501 not drawn. Its log, moments
  later, found it drawn and #2502 reached. So queue 1's GPU still moved: a
  frame that took tens of seconds rather than a GPU that stopped. The trail
  gives no time between draws, so where that time went is not known.

### EVT123 (12-10)

**Change.** EVT123 keeps the resize. Its stall report adds the GPU time of
the last mesh draws: the longest draws, the longest gaps between draws (with
the game's records between), and whether the GPU writes more marks in the
half second after.

**Result.** EVT123 did not stop. It played to frame 2583, with the 3D world
in the right colours. The resize takes 1 ms of GPU time a frame (the network
upscaler took 31 ms). Two problems remain:
- Up to frame 2480 frames took about 107 ms, almost all of it GPU time:
  queue 1's passes take 69 ms, the emulated mesh draws 37 ms of that (26 ms
  in the mesh shaders), and queue 2's compute 17 ms.
- From frame 2481 the raw-address table needed 8197 ranges, past the 8191
  rows the shaders' lookup holds. From then on every raw-memory draw and
  dispatch was skipped, and each one walked every pool again to rebuild a
  table that could not fit. That took the replay from 13.5 to 128 ms a
  frame: 186 ms frames, with the GPU idle 58 ms of each.

<p><img src="../../docs/zelda-evt/evt123.jpg" width="480" alt="EVT123"><br><em>A runtime compute resize instead of the blit: right colours, about 107 ms a frame.</em></p>

### EVT124 (12-10)

**Change.** EVT124 builds the table without the pieces that send pools' CPU
addresses when the whole table does not fit. The game's raw-memory shaders
use GPU addresses. An address that no row holds is only skipped, never sent
elsewhere.

**Result.** EVT124's table fit: 4085 ranges without the CPU pieces, no more
pool walks, and replay back at about 4 ms a frame. The picture did not
change (white Link, a pale temple), and gameplay is GPU-bound at 72 to 126
ms a frame. A scene load ran out of memory at frame 2993. Its readback shows
why the objects are not drawn: the colour pass repeats the depth prepass's
289 draws against a second depth target, and that target held only the clear
value (1.0), so no draw passed its depth test. The game fills that target
with a depth clear and then a copy of the prepass's depth. deko3d sends
copies to the copy engine, which nothing orders with the 3D work around it.

<p><img src="../../docs/zelda-evt/evt124.jpg" width="480" alt="EVT124"><br><em>An overflowing raw-memory table rebuilt to fit. The picture is unchanged.</em></p>

### EVT125 (12-10)

**Change.** EVT125 puts a full barrier before each run of copies and another
after it (with the texture and Zcull caches invalidated). The pass summary
also logs each pass's depth test and the frame's copies and depth clears.

**Result.** EVT125 was slower in places and flickered more; the depth stayed
at 1.0. Its new lines show the copy is not the problem. The prepass's depth
is copied into the second target, but later passes clear that target to 1.0
again, the colour pass among them, right before its 290 draws test for an
equal depth. The game's code wraps such clears in
`nvnCommandBufferSetRenderEnableConditional` (40 call sites): the GPU is
meant to skip them unless two counters in memory differ. The runtime logged
that call as unsupported and ran everything.

<p><img src="../../docs/zelda-evt/evt125.jpg" width="480" alt="EVT125"><br><em>Full barriers around copy-engine copies. The colour pass's depth target read back as 1.0, so most of the scene did not draw.</em></p>

### EVT126 (12-10)

**Change.** EVT126 sends it to the GPU. A call that `o2n-deko3d.patch` adds
to deko3d writes the 3D engine's render enable (the counters' address and
the compare mode), and `SetRenderEnable` or the end of a submit sets it back
to always. The pass summary counts the draws and clears each pass had under
it.

**Result.** EVT126 stopped at gameplay start (frame 1157) with a GPU page
fault in a task-fed mesh draw's mesh step: a read at 0x693550000, the game's
storage buffer plus 0xe8000000. That is the EVT117/EVT120 fault, which
EVT121 fixed by zeroing task 0's payload, and the same mesh shader ran
thousands of times in EVT125. The render enable stayed on the GPU from the
game's call to its next `SetRenderEnable`. deko3d's `dkCmdBufPushData`, the
zeroing among it, writes through the 3D engine's inline-to-memory methods,
which that enable can drop, while the mesh emulation's compute steps still
ran.

### EVT127 (12-10)

**Change.** EVT127 keeps the game's condition in the runtime and sets the
render enable only around each of the game's draws and clears (for a mesh
draw, around its final draw), back to always right after. Everything the
runtime sends in between runs whatever the counters say.

**Result.** EVT127 fixed the picture: the temple, the cliffs, Link, the HUD
and the minimap are drawn properly. Some artifacts remain: pale flat patches
on the ground, holes that show the sky, and an occasional black frame. It is
slow, though:
- Steady frames take about 105 ms, with the GPU busy about 101 ms.
- The clock tool lowered the GPU from 922 to 614 MHz around frame 1400.
- In the timed frame (922 MHz), 50 ms went to the passes on queue 1, and 28
  ms of that went to the mesh emulation: task steps 5.5 ms, mesh steps 16.7
  ms, draws 5.0 ms, 143 mesh draws.

Each task-fed mesh draw had four full barriers. Two of them also invalidated
the L2 cache.

<p><img src="../../docs/zelda-evt/evt127.jpg" width="480" alt="EVT127"><br><em>The render enable set only around the game's draws and clears: the picture is right, at about 105 ms a frame.</em></p>

### EVT128 (12-10)

**Change.** EVT128 keeps the full barrier only where the command front end
reads arguments that a shader wrote, after meshfix. It waits for idle after
the task and mesh dispatches, and drops every L2 invalidation in the mesh
steps. The game's own barriers have never had one (`gpu_barrier_l2 off`).

**Result.** EVT128 drew better textures, but it still flickers and is still
slow:
- In the timed frame (922 MHz), the mesh emulation took 26.8 ms instead of
  27.8 ms. The task steps fell from 5.5 to 2.6 ms, and meshfix rose from 0.4
  to 1.6 ms.
- Gameplay frames ran at about 111 ms. The GPU dropped from 922 to 614 MHz
  as gameplay started, as it did in EVT127.

The flicker hides whole screen-aligned blocks of terrain and cliff. The sky
shows through them, and they change from frame to frame. The colour pass
draws with depth EQUAL against a copy of the prepass depth, which the copy
engine makes. Zcull, the GPU's coarse depth culling by screen tile, does not
see copy-engine writes. The runtime also drops the game's Zcull save and
restore calls, and some of the game's depth clears are conditional.

<p><img src="../../docs/zelda-evt/evt128.jpg" width="480" alt="EVT128"><br><em>Lighter barriers between mesh steps. Screen blocks still flicker, and a white streak crosses the screen.</em></p>

### EVT129 (12-10)

**Change.** EVT129 adds a `gpu_zcull = on | off` game setting (on by
default) and turns it off for Zelda. The game's queues are then made without
Zcull, and only the exact per-pixel depth test decides.

**Result.** EVT129 stopped 25 presents into gameplay, like EVT118 and EVT122
did.
- The GPU paused for 12.3 s between two mesh draws of queue 1, then ran its
  backlog at full speed. Nothing was refused, and no channel reported an
  error.
- The graphics service gave up after 20 s, and the game stopped.
- The stall report at 15 s came after the GPU had moved on, so it could not
  show what the GPU had waited on.

### EVT130 (12-10)

**Change.** EVT130 changes only diagnostics, and Zcull stays off. The stall
report now comes at 5 s, inside such a pause, and again at 15 s.

**Result.** Never run on the console. An offline pass over the logs of
EVT119 to EVT129 gave a set of [engine
switches](../../docs/engine-switches.md) to try, one at a time.

### EVT131 (12-10)

**Change.** The compute and mesh trails are off (`gpu_trails = off`): the
compute trail made 84 of queue 2's 123 dispatches a frame wait for no reason
of the game's. Each queue's waits are timed instead, and the log has the
console's temperature. GPU times are converted from the timer's real unit
(614.4 ticks a microsecond): EVT128's frame had 84 ms of passes on queue 1,
not 52, and EVT129's pause of 12.3 s was the service's whole 20 s.

**Result.** Two runs, two stops, one cause. The first stopped 26 presents
into gameplay, as EVT118, EVT122 and EVT129 had. The second, on the charger,
ran at 18 to 20 fps and stopped at the Spirit Temple's door.
- The graphics service waited inside deko3d for room in a queue's own
  command memory: 2 MiB on queue 1, 256 KiB on queue 2.
- The GPU could not free it, as it waited for a signal the service had not
  sent yet.

<p><img src="../../docs/zelda-evt/evt131.jpg" width="480" alt="EVT131"><br><em>On the charger (922 MHz), about 18-20 fps. The run stopped at the Spirit Temple's door. This print is from a second run of EVT131.</em></p>

### EVT132 and EVT133 (12-10)

**Change.** deko3d's command memory for a queue follows what the game asks
for, 8 times that: 4 MiB on queues 1 and 2. EVT132 had a first try with
more, and was never run on the console.

**Result.** **That deadlock is gone.** The run stopped at the Spirit Temple
for another reason: memory reached 0 MiB free once, the stand-in block for
buffers without GPU memory could not be made, and was never tried again. A
buffer then got address 0.

### EVT134 (12-11)

**Change.** The stand-in block is made early, while memory is free, and
tried again if it fails.

**Result.** The Spirit Temple loads with no fault, at 40 to 55 ms a frame on
the charger. The picture has stale or black screen blocks with a staircase
edge, and white streaks from Navi and the lights.

<p><img src="../../docs/zelda-evt/evt134.jpg" width="480" alt="EVT134"><br><em>Inside the Spirit Temple, with no fault, at 40-55 ms a frame. Stale screen blocks in a staircase, and white streaks.</em></p>

## EVT135-154: flicker, black blocks and white streaks

2026-12-11.

### EVT135 (12-11)

**Change.** The game draws its final picture right after the dispatch that
writes it, with no barrier. The Switch 2's driver orders the two, and deko3d
lets them overlap. `gpu_compute_wait = on` makes draws and dispatches wait
for such work.

**Result.** Too slow, about 110 ms a frame: about 80 waits a frame fell
between dispatches. Then the runtime's own heap (80 MiB) was full, a new
block of shader programs failed, and the game crashed.

### EVT136 (12-11)

**Change.** `gpu_compute_wait = draws` waits only before draws, signals and
fences. The program and texture tables grow in the GPU's memory, not in the
runtime's heap. The frame pacing summary now shows what the heap holds.

**Result.** EVT136 ran without a crash; the runtime heap peaked at 70.6 MiB.
The picture still has black blocks where Navi's glow piles up over the
frames. Their edges follow geometry, and several start right at the screen's
centre lines. The game draws its colour pass, and several passes before it,
under conditional rendering: the GPU skips those draws and clears when two
occlusion counters compare as the game asked. The GPU's front end reads the
counters when the command gets there, while the draws whose reports write
them may still be in the pipeline.

<p><img src="../../docs/zelda-evt/evt136.jpg" width="480" alt="EVT136"><br><em>No crash, about 51 ms a frame. Black blocks where the colour pass, all of it under conditional rendering, did not draw.</em></p>

### EVT137 (12-11)

**Change.** EVT137 adds `gpu_cond_wait = on | off` (off by default) and
turns it on for Zelda: the first draw or clear under each condition waits
for all the work before it (a full barrier). OpenGL drivers for this GPU
wait for the query the same way before a conditional render that must wait.
The pass listing now shows where each condition is set and ended, and the
reports written to its counters.

**Result.** EVT137: most of the temple now draws whole, with no black
blocks. One print out of eight is still broken, and Navi's glow leaves long
white trails. The game sets about 250 conditions a frame there, one for each
object or pass. Each block reports counter type 16 (a top-of-pipe timestamp
in NVN's list) to its first counter after its draws. The waits (about 225 a
frame) took frames from about 50 to 71 ms at 922 MHz.

<p><img src="../../docs/zelda-evt/evt137.jpg" width="480" alt="EVT137"><br><em>Each condition waits for its counters: 7 of 8 prints whole, but 71 ms a frame.</em></p>

### EVT138 (12-11)

**Change.** EVT138 adds `gpu_cond_wait = needed`, which Zelda uses. A
condition waits only when its counters may have been written since the
queue's last full wait:
- a report to one of them;
- the game's compute work;
- a wait on a sync or an event;
- more reports than the runtime tracks.

The runtime's own full barriers (copy runs, mesh task steps) count as such
waits. The pass listing now keeps every condition's address and shows what
the CPU sees in its counters.

**Result.** EVT138 stopped at the first gameplay frame:
- queue 2 was held at an event wait;
- queue 1 was inside a submit, with 61 ring slices the GPU had not passed;
- the service thread waited for room in queue 1's ring.

Earlier EVTs stopped the same way at gameplay start (EVT118, 122, 129 and
131).

### EVT139 (12-11)

**Change.** Diagnostics only. Each event wait in the stall report now shows
the event's current value.

**Result.** EVT139 (battery, GPU at 614 MHz) did not stop.
- Frames took about 65 ms in the temple (GPU busy 64 ms).
- `needed` waited before about 12 of 148 conditions a frame.
- Most of the picture was right, but screen blocks still flashed black or
  stale, worst while the scene loaded.

<p><img src="../../docs/zelda-evt/evt139.jpg" width="480" alt="EVT139"><br><em>Waits only when the counters may have changed: 65 ms a frame on battery. Blocks flash again.</em></p>

### EVT140 (12-11)

**Change.** The conditions on the objects compare counters no report writes.
The CPU sees zero in them, even in their time words, so a shader must write
them. EVT140 adds gpu_cond_wait = stores: needed, plus any of the game's
draws whose shaders store to memory. The hardware header's does-global-store
bit marks those shaders; uam sets it for buffer and image stores and for
atomics. After such a draw, the next condition waits. The pacing line counts
these draws and waits, and the first 16 storing shaders are logged.

**Result.** EVT140 (charger, GPU at 922 MHz) looked the same as EVT139.
- Only 3 of the game's shaders store to memory, in about 2 draws a frame.
  They added no wait.
- Both prints at the temple's entrance show a black rectangle at the same
  place as EVT139's, and a dark mosaic over the rest.

The rectangle is shaped like a memory range: it starts mid-row and ends at a
row's end. The game copies its depth prepass into the colour pass's depth
target with the copy engine, and the colour pass tests depth equal. A copy
that lands late leaves part of the target with the last frame's depth:
- where the camera moved, nothing draws, and the screen goes black or
  mosaic;
- with a still camera, the picture comes out right.

<p><img src="../../docs/zelda-evt/evt140.jpg" width="480" alt="EVT140"><br><em>The same as EVT139: a black rectangle at the temple's entrance (a late depth copy).</em></p>

### EVT141 (12-11)

**Change.** The full barriers around a run of copies order the 3D and
compute work only. EVT141 adds gpu_copy_sync = on:
- before each run, the 3D engine releases a semaphore once its earlier work
  is done, and the channel waits for it;
- after the run, the copy engine releases one after its copies, and the
  channel waits for that.

These are the nvc0 fences: a 3D QUERY_GET with fence, a copy engine one-word
semaphore, and a host acquire. They come from a new call in
o2n-deko3d.patch.

**Result.** EVT141 (charger) closed before the temple's scene loaded.
- At frame 1459 no frame came for 20 s, and the game was stopped.
- The graphics service waited for room in queue 1's command ring. Queue 1's
  GPU had not passed 51 sent lists, and in the oldest one every game event
  wait was already met. Queue 2 waited on an event that queue 1 signals.
- EVT138, with no copy engine fences, stopped the same way: queue 1's GPU in
  a list with no event wait at all.

### EVT142 (12-11)

**Change.** So the stop may be the old intermittent one, or a copy engine
fence that is never released. EVT142 tells them apart at the next stall:
- each copy engine fence first writes its payload to a fifth word as the
  channel gets there (a host release with no wait for idle), then waits. The
  stall report reads the words: a fence the channel reached whose semaphore
  was not released is where it waits;
- the runtime's own fence waits in game queues 1-4 (a big-scratch dispatch,
  the scene upscaler, the DLSS stand-in, the present upscaler) are kept with
  their record and fence. The stall report lists those in the list the GPU
  stopped in, signalled or not;
- the stall report names the ring slice the graphics service waits for, and
  the queue that last fenced each sync the GPU has not passed.

The fences' memory is now uncached on the GPU side too, so the CPU reads
what the GPU wrote.

**Result.** EVT142 (charger, GPU at 922 MHz) did not stop. It ran at about
50 ms a frame (20 fps), GPU-bound.
- The black rectangle at the temple's entrance is gone from the prints: the
  copy engine fences (EVT141) keep the depth copy in order.
- Some frames have black edges and patches over the scene, where the colour
  pass drew nothing. The same view 3 s earlier was whole.
- Navi and the torches leave rows of white glows at their earlier places,
  and long white streaks. It looks like an effect that keeps bright pixels
  from earlier frames.
- In the pause menu, some item slots are solid gold or black rectangles.

<p><img src="../../docs/zelda-evt/evt142.jpg" width="480" alt="EVT142"><br><em>Copy engine fences (EVT141): the rectangle is gone, about 50 ms a frame. Black edges on some frames, and Navi's white trails.</em></p>

### EVT143 (12-11)

**Change.** The colour pass tests depth equal against the copy of the depth
prepass. EVT143 adds gpu_depth_equal = lequal: the game's draws that test
depth equal without writing it test less or equal, so a fragment a little
nearer than the prepass's still draws. For the glows:
- the frame listings show every queue 1 dispatch with the textures and
  images it binds (size and format);
- the upscaler's resize logs its input and output again whenever they
  change. EVT142 logged only the title's first two runs.

**Result.** EVT143 stopped on a black screen as gameplay started (frame
1069), the intermittent stop of EVT118, 122, 129, 131, 138 and 141.
- The graphics service waited 14 s for room in queue 1's command ring.
- Queue 1's GPU was in list 2424, 32 records (1027009-1027040) with no event
  wait and no runtime wait. Queue 2 waited on an event that queue 1 signals.
- The copy engine fences are not the cause: the last one the channel reached
  was released.

### EVT144 (12-11)

**Change.** The flight recorder keeps the last 32768 records of each queue,
so it still held that list, about 20,000 records back, but the stall report
dumped only the last 121. EVT144 (EVT143 plus this) dumps the list each
queue's GPU stopped in, with the 128 records before it. Each indirect draw,
dispatch and mesh draw there also gets the words at its GPU address as they
are at the stall: a count or grid size that no one wrote yet would keep the
GPU busy for seconds.

**Result.** EVT144 (charger, GPU at 922 MHz) did not stop and felt a little
faster, but looked worse:
- large black triangles and boxes drew over doorways and stairs;
- the game keeps that geometry out with the equal depth test. With less or
  equal it is nearer than the prepass's depth, so it draws.

<p><img src="../../docs/zelda-evt/evt144.jpg" width="480" alt="EVT144"><br><em>Depth test less or equal instead of equal: black triangles and boxes over doorways and stairs. EVT145 goes back to equal.</em></p>

### EVT145 (12-11)

**Change.** So the colour pass draws geometry that the depth prepass does
not have, and the equal test is part of the picture. EVT145 goes back to
gpu_depth_equal = equal. Its listings:
- give each queue its own budget of dispatch lines (EVT144's queue 2 used
  all 160 before queue 1's first dispatch);
- log the shaders and fragment textures of the first two draws of each queue
  1 pass, to read the bloom and streak passes;
- leave out the game's 4x4 dummy textures, and split long lines instead of
  cutting them at 240 characters.

**Result.** EVT145 (charger) stopped on a black screen as gameplay started
(frame 1073), as EVT143 had:
- queue 1's GPU was in a depth prepass list (80 draws, 43 of them mesh
  draws, an occlusion counter after each) with no wait and no indirect draw;
- it still moved: the graphics service waited 15 s for one slice of the
  command ring, then 2 ms for the slice ten further on;
- after 20 s the service call deadline marked the graphics service stuck,
  and every later call failed (800,000 errors), so the game could not draw
  again even when the GPU caught up.

### EVT146 (12-11)

**Change.** EVT144 went through the same point at 78 ms a frame. So the GPU
sometimes crawls through a frame there. EVT146:
- adds gpu_trails = mesh: the mesh trail alone, a GPU timestamp after each
  step of a mesh draw and no wait. The stall report then names the longest
  mesh draws and the longest gaps between them, with their records;
- raises the service call deadline from 20 s to 90 s, so a frame the GPU
  crawls through no longer ends graphics for good. A line says when frames
  come again after a stall.

**Result.** EVT146 (charger) stopped on a black screen after the save loaded
(frame 1688):
- this time queue 1's GPU did not move: the graphics service waited for the
  same slice of its command ring at 5 s and at 15 s (17 s, then 27 s), and
  the call ran out at 90 s;
- neither stall report had the NVN part: it was read from the report's
  thread only once the service was marked stuck, and the longer deadline put
  that past both reports;
- before it, memory ran low (58 MiB free): over 2,000 buffers had no GPU
  memory and read the shared stand-in block.

### EVT147 (12-11)

**Change.** Every run since EVT139, stalled or not, logged records dropped
for lack of command memory, but only when the game finalized a command
buffer: not when, nor what. A piece dropped for want of control memory loses
every record in it, event signals included. EVT147:
- reads the NVN report from the stall report's thread once the graphics
  service has waited 10 s for a GPU;
- logs each drop as it happens: why, the record's op, its bytes and the
  present (16 lines per kind).

**Result.** EVT147 (charger, 922 MHz) did not stop: gameplay ran at about 60
ms a frame.
- Its drops were all records put into command buffers that never had command
  memory (0 of 0 bytes). No piece was dropped for want of control memory.
- The prints show Navi's light as long white streaks of blurred glows at her
  earlier positions (the torches too).

### EVT148 (12-11)

**Change.** EVT148 bisects the fragment shaders around the colour pass: the
light passes before it and the effect and bloom passes after it, 31 shaders
(gpu_bisect, 11 phases of 4 s; the phase number is in the top-left corner).
Its listing also logs each new shader pair of a queue 1 pass past its first
two draws.

**Result.** EVT148 stopped on a black screen at its first gameplay frame. It
was a deadlock:
- queue 1's GPU waited at the frame's start for an event the game's CPU
  sets;
- meanwhile the game sent the rest of the frame, more than the 16 MiB
  command ring holds;
- the graphics service waited for ring room while holding its mailbox;
- the game's main thread, which sets the event, waited for the mailbox
  (nvnSyncWait).

### EVT149 (12-11)

**Change.** EVT149 does not wait for good: when the GPU has not passed the
ring's next slice in 250 ms, the commands go on in spill slices of 256 KiB
(at most 128 a queue, made on demand) until it does. Blocks the GPU has
passed go back once the ring has room again. The shader bisect stays.

**Result.** EVT149 (charger, 922 MHz) did not stop, and its ring never
needed spill slices. Gameplay ran at 49 to 65 ms a frame.
- The bisect prints, two static views and one print per phase, showed that
  the trails go through the bloom chain: with the bloom blur left out they
  turn into rows of sharp dots.
- The trails need several of the listed shaders, so the bisect could not
  single one out.
- Every print also had a large black stair-step area that EVT147, without
  the bisect, did not have.

### EVT150 (12-11)

**Change.** EVT150 takes the bisect off the card and adds a pass mosaic.
With both sticks pressed in, the next frame's queue 1 passes go to
mosaic-<k>.bmp in the log folder (up to 3 a run): each pass's first colour
target, scaled into a 256x144 tile, for the frame's last 70 passes. A log
line names each tile's pass, so the mosaic shows which pass first has the
trails.

**Result.** EVT150 (charger, 922 MHz) did not stop. The ring used spill
slices once, for 508 ms while the scene loaded. Gameplay ran at about 49 ms
a frame.
- The three mosaics show the trails already in the colour pass (queue 1 pass
  63, 213 draws under conditional rendering). There they are rows of dark
  dots on straight lines from Navi or a torch to the screen's edge, crossing
  the floor, a step and a wall without bending.
- The bloom chain's first step turns each dot into a bright one: it clamps
  with a min, and the GPU's min of a NaN and a number is the number. The
  dots are likely NaN pixels from a sliver triangle thinner than a pixel,
  with a vertex far away.

<p><img src="../../docs/zelda-evt/evt150.jpg" width="480" alt="EVT150"><br><em>About 49 ms a frame. Rows of dark dots run from Navi to the screen's edge; the bloom turns them into the white trail on the left.</em></p>

### EVT151 (12-11)

**Change.** EVT151 adds a NaN hunt to the mosaic, in two frames:
- the mosaic's frame copies each queue 1 pass into a float target whole, and
  counts the pixels that are not finite. The first pass with some is written
  as hunt-<k>.bmp (NaN in magenta);
- ten presents later, 8 of those pixels are copied before each draw into
  that target. The log names the draw, and its shaders, after which each
  pixel stopped being finite.

**Result.** EVT151 ran two hunts. The pixels that are not finite are NaN
(all bits set), and they first show at the end of the colour pass: 54 in one
view, 26 in the other. The passes before it into the same texture have none.
hunt-1.bmp shows them as the dotted lines from Navi.
- Both hunt frames also had a large black area in the colour pass, where
  draws under conditional rendering did not land (the blocks that still
  flash), and the NaN dots lie inside it.
- The second frames found no pass into the first frame's texture: the game
  takes turns between scene textures from frame to frame.

<p><img src="../../docs/zelda-evt/evt151.jpg" width="480" alt="EVT151"><br><em>A black band where draws under conditional rendering did not land; the NaN dots inside it still make the trails.</em></p>

### EVT152 (12-11)

**Change.** EVT152 moves the trigger of the mosaic and the hunt to the
D-pad's right and down, held together. In Zelda both sticks pressed in move
Link and the camera, and the hunt's second frame needs the same view. That
frame now follows every queue 1 pass into a texture of the first target's
size and format, and keeps the texture of the colour pass of the same
number.

**Result.** EVT152 found the draw. In the second hunt all 8 followed pixels
turned NaN at the same draw of the colour pass: a mesh draw with a task
shader (task 47f9b384, mesh bc9d26e2, pixel shader c56d9581). The mesh
shader is procedural ground cover, with four threads an item.
- All the dotted lines point at the screen's centre: the hunt's pixels lie
  on lines through 284,160 of the 569x320 target.
- A vertex the Switch 1 puts at the centre has an all-zero position (a
  vertex the workgroup did not write: its stage memory starts zeroed) or one
  that is not finite. A triangle with one such vertex draws as a sliver from
  the centre to the other two, too thin to fill most pixels: a dotted line.
  Its colour comes from zero or NaN inputs.
- About 54 to 62 ms a frame, no stall.

### EVT153 (12-11)

**Change.** EVT153 adds `gpu_mesh_cull` (on for Zelda). After each mesh
dispatch a small runtime shader drops the primitives with such a vertex
before the draw. The frame pacing lines count what it dropped for each mesh
shader, so the next log shows which shaders make them and whether the
vertices are unwritten or not finite. The hunt stays on the D-pad.

**Result** (build e9c31efe, charger, 922 MHz):
- No white streaks. In the screenshot Navi and the torches leave no trail,
  and both NaN hunts found no pixel that is not finite in any pass. EVT152's
  found 38 and 126.
- Only bc9d26e2 had primitives dropped: about 70 a frame of some 1,300, all
  with an all-zero vertex, none with one that is not finite. So these
  vertices were never written.
- Mesh shader 977f8bc8 was not checked: its header was not read.
- Thin dark dotted lines remain at the top right, without bloom. The back
  wall of the Spirit Temple's stair hall shows black triangles.
- About 80 ms a frame in that hall, where EVT150 took 48. The check added an
  atomic from every thread on one word the GPU does not cache: an estimated
  16,000 a frame, all on the same word.

<p><img src="../../docs/zelda-evt/evt153.jpg" width="480" alt="EVT153"><br><em>No white streaks: Navi and the torches are clean. Thin dark dotted lines remain at the top right, and the back wall shows black triangles. About 80 ms a frame.</em></p>

### EVT154 (12-11)

**Change.** EVT154 keeps the check and counts only what it drops, about 70
atomics a frame. It also logs the mesh draws left unchecked, by shader, so
the next log shows how much the check misses.

**Result** (build 77bf776b, charger, 922 MHz):
- The white streaks stay gone. The flicker is back strong.
- About 51 ms a frame (GPU busy 50.6 ms) in the Spirit Temple, back to
  EVT150's level: EVT153's 80 ms were its counters.
- The check sees only 4 mesh draws a frame of about 70. The other shaders'
  code was given back before their programs were set (the prekey table), so
  their position words are not known.
- The one timed frame, just after the scene loaded: queue 1 took 64.7 ms
  from its first pass to its last, and the mesh draws' steps 57.6 ms of it.
  Task dispatch 6.4, meshfix 3.9, mesh dispatch 28.7, draw 17.7. The colour
  pass took 33.4 ms (736 draws, 94 of them mesh), the pass before it 20.8 ms
  (740, 94 mesh), a 128x128 pass 13.8 ms.

<p><img src="../../docs/zelda-evt/evt154.jpg" width="480" alt="EVT154"><br><em>Still no white streaks; dark dotted lines leave Navi. About 51 ms a frame, back to EVT150's level. The flicker is back strong (not in a still).</em></p>

## EVT155-162: mesh speed and memory

2026-12-11.

### EVT155 (12-11)

**Change.** EVT155 goes after the speed first. It turns on
`gpu_mesh_indexed` with the fix pack built for it, which holds an indexed
pass-through vertex shader for each of the 492 mesh shaders. Until now that
shader ran three times a triangle; indexed, the vertex cache runs it about
once a vertex. The D-pad's left and down now time the next frame: the pass
and mesh time lines, at the place where the game is slow, up to 8 times a
run.

**Result** (build dcb02345, charger, 922 MHz):
- Every mesh draw is indexed (20 mesh shaders, none without an indexed
  vertex shader), with no fault. The flicker is milder; the game is still
  slow.
- 45.2 ms a frame (GPU busy 43.9 ms) in the temple's last window, 61 to 69
  ms in the earlier ones.
- The post-load timed frame: the mesh draws' draw step took 11.9 ms where
  EVT154's took 17.7 (235 mesh draws, 52.4 ms in all their steps). A later
  frame: 79 mesh draws, 19.1 ms of queue 1's 29.7.
- The mesh readback: each mesh draw launched only 15 to 65 mesh workgroups,
  but took about 240 us. Its steps run one after the other, each after a
  wait for idle, so the GPU mostly waits.
- No frame was timed from the D-pad.

<p><img src="../../docs/zelda-evt/evt155.jpg" width="480" alt="EVT155"><br><em>Mesh draws indexed: no new fault. Milder flicker, still slow (45 ms a frame). Dark dotted lines from Navi and a small black triangle by the stairs remain.</em></p>

### EVT156 (12-11)

**Change.** EVT156 turns on `gpu_mesh_task_args` (same fix pack): the task
shaders write the mesh arguments, so each task-fed draw loses the meshfix
run and one wait for idle. The timed frames also give each listed mesh
draw's step times. They count what the game records between two mesh draws:
binds and state only, other draws, or a blocker (a barrier, a dispatch, a
copy, a wait). That says whether the compute steps of several mesh draws
could run together, which is the larger gain.

**Result** (build a8559731, charger, 922 MHz):
- No fault. The task shaders wrote the mesh arguments (no meshfix run), but
  the frame time did not move: 45 to 46 ms a frame where the game settled.
- A timed frame: 236 mesh draws took 53.8 ms of queue 1's 55.7 (task step
  14.6, mesh step 29.6, draw step 8.6). One mesh shader, 3439aaa0, took
  about 3 ms a draw, three draws a frame; most others took tens of
  microseconds.
- 194 of the 235 gaps between two mesh draws held a blocker. The line naming
  the record kinds was cut by the log, so which blocker is not known yet.

<p><img src="../../docs/zelda-evt/evt156.jpg" width="480" alt="EVT156"><br><em>Task shaders write the mesh arguments: no fault, no gain (45 ms a frame). Dark dotted lines from Navi remain.</em></p>

### EVT157 (12-11)

**Change.** The slow mesh shaders read memory through raw addresses. The
shader translator emits a helper for each such read: it looks the address up
in the host's table of pools (the last entry used, a hint for its 2 MiB
chunk, then a binary search of 13 unrolled steps). The GLSL compiler inlines
the helper at every call. 3439aaa0 calls it 118 times and compiled to 542
KB, where a mesh shader without raw reads is 13 to 30 KB. Each read also
waited for two table reads in a row before the read itself.

EVT157 rewrites those helpers when `o2n_mesh.py` wraps the mesh and task
shaders, with the same results:
- The binary search becomes a loop (`compact_raw_search`).
- The entry used last is kept in variables of the invocation
  (`cache_raw_entry`), so a read in the same pool as the last one reads no
  table word.
- 237 helpers in 156 mesh and task shaders. 3439aaa0 goes from 542 to 241
  KB; the largest, from 994 to 426 KB.
- The fix pack on the card is rebuilt with them; the meshsw pack is the way
  back.
- The record kinds between mesh draws now go on several lines.

**Result** (build 975ea2f8, charger, 922 MHz):
- No fault from the rewritten shaders. 3439aaa0's mesh step went from about
  3.0 to 2.2-2.7 ms a draw. In the temple's hall the GPU was busy 51 ms a
  frame, where EVT156 took 59 at the same point.
- Large black rectangles covered the hall's upper half in every print. At
  the entrance a 2 MiB window of pool 73 was refused with 108 MiB free,
  because 128 MiB are kept for the game. Four of its buffers then read the
  stand-in block. The same four buffers were lost in EVT140, EVT146 and
  EVT150, which showed the same black rectangle; the runs that kept them did
  not.
- Every later address query of that range ran a reclaim pass again. The
  service thread took 80 ms a frame, 57 of them there, and frames took 110
  ms on average.
- The blockers between mesh draws are the occlusion counters: 188 of the 188
  gaps with a blocker hold one.

<p><img src="../../docs/zelda-evt/evt157.jpg" width="480" alt="EVT157"><br><em>Compact raw helpers: faster mesh shaders, no fault. Black rectangles over the hall: pool 73 buffers without GPU memory (the map was refused at 108 MiB free).</em></p>

### EVT158 (12-11)

**Change.** EVT158 changes no code. Zelda's profile and the card's
`game.ini` set `gpu_map_headroom_mib = 64`, `gpu_map_small_headroom_mib =
32` and `memory_backoff_ms = 2000`. GPU maps then keep 64 MiB for the game
(32 for maps of 1 MiB or less). A service reclaim pass that finds under 1
MiB is not run again for 2 s, so the map is refused at once.

**Result**: the game ran out of memory entering the next scene (crash at
frame 2102, no print):
- GPU maps took the room between 64 and 128 MiB free. That is the room the
  game's packing needs for its store. In EVT157, packing went from 262 to
  562 MiB while at least 80 MiB stayed free.
- In EVT158 it stopped at 145 MiB packed: 13 stages found no room for the
  store, and the backoff turned packing off 25 times. Free memory reached 0,
  the game's own maps failed, and five threads faulted on lazy memory that
  could not be mapped.

### EVT159 (12-11)

**Change.** EVT159 goes back to 128 MiB and no backoff. It adds a narrower
fix as a new switch, `gpu_map_buffer_headroom_mib = 64`:
- A buffer whose 2 MiB window finds no room gets a GPU block over its own
  256 KiB grains, while 64 MiB stay free. That is at most 256 such blocks,
  shared by the small buffers around them.
- Its window then runs no reclaim pass. The block goes into the window
  index, so later queries of that buffer need no service call.
- Pool 73's four buffers took 0.3 MiB in all. Their 2 MiB window would have
  needed 2 MiB with 128 kept.

**Result**: a GPU page fault at the first gameplay frame (no print):
- The buffer blocks worked: 85 made (22 MiB), none refused.
- Memory went down to 18 MiB free while the scene loaded. Pool 13's 2 MiB
  for virtual pool 14 was then refused with 56 MiB free, because 128 MiB are
  kept for the game.
- Pool 14 holds the game's render targets. A 960x540 target stayed on the
  pool's unmapped pages, queue 1 read there, the GPU channel failed and the
  game stopped. EVT81 and EVT90 faulted in pool 14 the same way.

### EVT160 (12-11)

**Change.** EVT160 lets a virtual pool's pages keep 16 MiB for the game
instead of 128, after the same reclaim pass. A buffer without room only
draws wrong, but a render target without pages stops the GPU. A log line
counts the runs that were mapped only thanks to the smaller headroom.

**Result**: no GPU fault, and the game reached the temple's hall. It then
ran out of memory (frame 2468):
- Free memory went 153, 110, 24 and then 0 MiB. Packing stayed at 269 MiB,
  where EVT157 went from 262 to 562 MiB at the same point.
- When a GPU map is refused, the service runs a reclaim pass (at most every
  250 ms), and each pass ends with a packing stage. EVT159 had taken that
  pass away from buffer windows, to save the service's time. Those passes
  were what kept EVT157 at 80 MiB or more.
- Pool 73's window was refused with 52 MiB free, under the buffer blocks' 64
  MiB, so the hall's buffers still read the stand-in block and the black
  rectangle was still there.

<p><img src="../../docs/zelda-evt/evt160.jpg" width="480" alt="EVT160"><br><em>Temple hall reached with no GPU fault; black rectangle still there (pool 73 refused at 52 MiB free), then out of memory: packing had lost the service's passes.</em></p>

### EVT161 (12-11)

**Change.** EVT161 runs the window's reclaim pass again before a buffer
block is tried. A buffer that gets its block then answers later queries
without a pass, which is where EVT157's service time went.

**Result**: no crash, and memory held up (least free 56 MiB; packing reached
717 MiB). But the game was slow: frames of 117 ms on average in the temple,
the service taking 87 ms a frame.
- Pool 73's buffers all got their blocks (0 reads of the stand-in block),
  yet the black rectangle is still there. Pool 73 holds only buffers, so the
  rectangle has another cause.
- Each service call that ran a reclaim pass took 343-358 ms, almost all of
  it the pass's packing stage (up to 300 ms) on the service thread. Every
  game thread that called the service waited for it: frames of 350-880 ms.

<p><img src="../../docs/zelda-evt/evt161.jpg" width="480" alt="EVT161"><br><em>Temple hall with no crash and memory holding up; the black rectangle stays even with pool 73's buffers on their own blocks; slow (117 ms frames: the service packed for 350 ms at a time).</em></p>

### EVT162 (12-11)

**Change.** EVT162 moves that packing stage to the supervisor. The service's
pass still gives back zero pages (quick), then leaves what it still wants
for the supervisor. The supervisor's next tick (within 100 ms) packs it, at
most every 250 ms, like the service's passes did, reading at low priority on
three cores. Packing keeps its pace, and the service answers the game
meanwhile.

**Result**: the service is free again (87 ms a frame on average in the
window that holds the scene's load, where EVT161 took 117; 52 ms in a
lighter scene, at 614 MHz). But packing got too slow, and the black
rectangle stayed.
- A stage at low priority packed 7-19 MiB where EVT161's packed 17-19: each
  pause found only some 7 chunks ready. Free memory went down to 38 MiB, and
  17911 buffer queries got no memory: smeared patches on the floor that
  EVT161 did not have. A tester's run in Kokiri Forest also packed too
  little ([issue #1](https://github.com/arthur-moebios/Ounce2NX/issues/1)).
- A second run ended out of memory at the hall's door: 66 MiB free went to
  none in 4 s. Packing writes into memory of its own, and with none free it
  had no page to write to, so it stopped for good.
- Each block of the black rectangle has one corner at the exact centre of
  the screen, where the Switch 1 draws a vertex that was left all zero. It
  is already in the depth prepass: depth is wrong there, and the colour
  pass, which draws only at equal depth, leaves it black.

<p><img src="../../docs/zelda-evt/evt162.jpg" width="480" alt="EVT162"><br><em>Faster again (87 ms a frame with the load), but packing fell behind: smeared patches on the floor, buffers without memory; a second run ended out of memory. The black rectangle's corner is the exact centre of the screen: a zero vertex in the depth prepass.</em></p>

## EVT163-167: whole picture, on battery

2026-12-13.

### EVT163 (12-13)

**Change.** A study of upstream 0.1.4, its forks and this runtime found the
likely cause of the black rectangle, and time spent for nothing. EVT163
takes these in, each with its own line in the log:
- The shader compiler (uam) made `x * -3` into `5x + 1`. Mesh shader
  bc9d26e2, behind the white streaks, and its depth-only twin e6df2f14 both
  number their vertices that way: some triangles would name vertices nobody
  wrote. Fix by
  [P4rfa1t](https://github.com/P4rfa1t/Ounce2NX/commit/7749df3b493be0c4cd6a09cf1158491cd26d917b).
- The same compiler left out the last block of some shaders that return
  early, an endless loop on the GPU when drawn (43 in the pack, none seen in
  the hall). Fix by
  [nmorgowicz](https://github.com/nmorgowicz/Ounce2NX/commit/10db3ac1bfeb4ff52b1fe8b0212e97b827ad6c77)
  and, on their own,
  [P4rfa1t](https://github.com/P4rfa1t/Ounce2NX/commit/96ed2e95316f6f9708768348a3f32314737e07aa).
- A scan of the compiled shaders named 1139 with one of the two faults, and
  all of them changed when compiled again. The 6 mesh, 1070 vertex and 42
  pixel shaders are in the fix pack, and the one compute shader that never
  ended. The other 20 compute shaders wait for a test of their own, as they
  may do work they skip today. 6240 shaders the scan left out were compiled
  again too: none changed.
- The ground cover's colour draw ran 11 of its tasks and its depth draw 48,
  of some 91 the game asks for: an indirect draw only ran those sure to fit.
  Where only the depth was drawn, the colour pass left the picture black.
  Both now run up to 256.
- `gpu_mesh_cond`: a mesh draw the game's occlusion condition rejects
  launches no mesh workgroups. Until now only the draw itself was skipped,
  after its whole compute work: 9.4 ms in EVT156's timed frame, 4.9 ms in
  EVT162's.
- `gpu_mesh_cull` also checks depth-only mesh shaders whose header was not
  read (the tester's idea), which will tell if e6df2f14 still has such
  vertices. Shaders that never drop anything are checked less.
- Command memory that ends past its pool is used up to the pool's end, not
  refused whole. Refused, it made 30 to 48 command buffers a run lose their
  draws. Fix by
  [ad3333m](https://github.com/ad3333m/Ounce2NX/commit/16b96f3158c602ce0ab0befd54eb53b219cd1fc3).
- Packed data may now go over the end of a 64 KiB page. Until now a chunk
  packed to more than half a page wasted most of the rest: in EVT161's load,
  120 MiB more packed took 106 MiB more store. 4 MiB of empty pages also
  stay ready, so packing goes on with nothing free.
- Packing reads longer before each pause, so each pause packs more. Below 96
  MiB free it reads above the game's priority (the tester's idea), away from
  the game's main core and only while it finds enough, and below 64 MiB it
  does not wait to be asked. A request that came during a stage is no longer
  lost, and memory for a render target waits for the packing it asked for.
- Shader packs are read in one SD request a shader, not three, and the log
  is written in larger pieces ([upstream
  0.1.4](https://github.com/traumzip/Ounce2NX/commit/5afa1fe)).

**Result**, on battery (GPU at 614 MHz): the big black rectangle is gone, no
buffer query was refused (17911 in EVT162), and free memory never went under
66 MiB. `gpu_mesh_cull` found nothing to drop in the whole run. A frame of
the scene's load takes 8 % less time than in EVT162, but the temple hall
still takes 76 ms a frame. This run drew textures at up to 512 pixels, not
256: the settings app on the card was 0.1.2, which does not know 256 and
saved 512. Three things were left, and each has its cause:
- Black blocks with stepped edges in the hall, and holes in Link on the
  Equipment page: each triangle of some draws covered its whole bounding
  box. NVN's polygon state has four fields. The runtime keeps it as deko3d's
  rasterizer state, which has more, and Zelda sets its four on a stack
  object it never initialises. deko3d's "fill rectangle" bit was then
  whatever the stack held: on in 25 of the 74 such states in past stall
  reports, others in each run. The depth prepass drew those boxes too, so
  the colour pass, which draws only at equal depth, left the picture behind
  them.
- Menu highlights as big squares: the texture diet read the alpha of grey
  pictures as their green, and wrote 123 of the menu's textures back opaque.
  The squares had been there since the first diet.
- The pass that looked like a 10 ms shadow map is the graphics queue waiting
  for the compute queue's fog.

<p><img src="../../docs/zelda-evt/evt163.jpg" width="480" alt="EVT163"><br><em>On battery: the big black rectangle is gone, memory holds up. Dark slivers by the right staircase remain, and in some frames black blocks with stepped edges. 76 ms a frame.</em></p>

<p><img src="../../docs/zelda-evt/evt163-menu.jpg" width="480" alt="EVT163, Equipment page"><br><em>The Equipment page: highlights as big squares (menu textures that lost their alpha), and holes in Link (triangles drawn as their bounding boxes).</em></p>

### EVT164 (12-13)

**Change.**

- A polygon state is bound without the fields NVN does not have. The frame
  pacing lines count the states that had the leftover bit. A triangle's box
  has twice its area, so this should also save time.
- The 13 files with the broken menu textures are built again and go in
  `movies.pack`. The diet's reader is fixed, and checks itself with a known
  block.
- `compact_raw` (EVT157, until now only for mesh and task shaders) goes over
  the vertex, pixel and compute shaders that read memory through raw
  addresses: 2108 shaders, 527 MB of code down to 221 MB. The fog's compute
  shader and the mist's pixel shader are among them.
- A mesh draw that the game's condition rejects still runs one mesh
  workgroup, as a dispatch of none is not known to be safe. That one now
  only writes unused indices. It ran the whole shader before: 58 to 440 us a
  draw, for 16 to 25 draws a frame.

**Result**, on battery: the menus are right, and the temple hall stands
whole, with no ghosting and no blocks. 5 to 6 % of the polygon states had
the leftover bit. The hall takes 68 to 70 ms a frame, 76 in EVT163, and
memory never went under 66 MiB free. Left: the whole screen goes black for
an instant now and then, edges are jagged, and it is slow. The present probe
reads 1 frame in 600, and saw no black one.

<p><img src="../../docs/zelda-evt/evt164.jpg" width="480" alt="EVT164"><br><em>On battery: the hall is whole, with no blocks, streaks or ghosting. Edges are jagged, and the whole screen blinks black now and then (not in a still). 68 to 70 ms a frame.</em></p>

<p><img src="../../docs/zelda-evt/evt164-menu.jpg" width="480" alt="EVT164, Equipment page"><br><em>The Equipment page is right: highlights with their shapes, and Link whole.</em></p>

### EVT165 (12-13)

**Change.**

- The black-frame watch, `gpu_clear_known = probe` and `gpu_data_invalidate
  = alternate`, see [engine switches](../../docs/engine-switches.md).
  WhiteCoreWebUI saw black blinks in Kokiri Forest too, with the HUD still
  on them, so the watch follows the 3D picture's stages, before the HUD.
- The resize's parameters have a place of their own, outside the ring of
  constants that each frame writes over.
- Zelda's own anti-aliasing (SMAA) did nothing: its edge weights were all
  zero in 54 readbacks. uam encoded an atomic on a bound image in the form
  that takes the image's handle from a register, and nothing had written
  that register. The three shaders that use one are built again.
- The neural upscaler's stand-in resize, from 569x320 to 1280x720, now
  follows edges and sharpens, in place of plain bilinear.
- uam gave barrier 5 to every load once its six were taken, so a run of
  loads waited for each result before the next load. Loads now share
  barriers. Only scheduling bits change: 5273 shaders in the fix pack are
  timed again, and a separate checker found no hazard in their 28 million
  instructions. The mist's and the fog's shaders also look up each record's
  address once, not once a load.

**Result**, docked (GPU at 922 MHz), so not comparable with EVT164's run on
battery: the player saw no blink, and none of the 638 gameplay frames
watched was dark in any of the nine places. That does not prove the blink
gone: the run was short, and the new resize was not in use. 0 of the 8256
gameplay clears known to be false would have run. The least free memory was
161 MiB. But a frame took 90 to 100 ms:
- Docked, the game renders at 427x240 and picks another shader of its neural
  upscaler, `d99fbeeb53d38847`. The stand-in knew only two, so the whole
  network ran: 32 ms a frame.
- Docked, the fog volumes are five times larger.
- `gpu_data_invalidate` made no difference that can be told from the noise.

<p><img src="../../docs/zelda-evt/evt165.jpg" width="480" alt="EVT165"><br><em>Docked: the hall is whole with clean edges, from 427x240, because the game's whole neural upscaler ran. No blink seen. 90 to 100 ms a frame.</em></p>

### EVT166 (12-13)

**Change.**

- The light resize stands in for all 52 of the game's upscaler shaders (one
  for each scale and preset). They have the same interface: one texture in,
  one image out.
- `game_mode = handheld`: see [engine
  switches](../../docs/engine-switches.md).

**Result**, on battery and handheld: the picture is right, the hall takes 51
to 57 ms a frame (68 to 70 in EVT164) and most rooms 40 to 50. The player
went through many of the temple's doors with no fault. Two things were left:
- The warp with the ocarina ran out of memory, and the game closed. The
  scene it goes to loads while the old one still stands, and needs some 250
  to 300 MiB more; 158 were free, after minutes of standing still. In an
  earlier run, with 187 MiB free, a scene change got down to 4.
- The watch caught the black blink: 48 dark frames in 6256, always one at a
  time, lit up to the tone map and dark from the resize's input on. Between
  the two is the game's anti-aliasing (SMAA). Its last pass stores only the
  pixels inside limits that it reads from its push constants. They are the
  same every frame, so the runtime wrote them once for each round of its 2
  MiB ring of constants. When the ring came round, new blocks went over them
  while the GPU still had to read them.

<p><img src="../../docs/zelda-evt/evt166.jpg" width="480" alt="EVT166"><br><em>On battery, handheld: the temple is whole and clean. The screen still blinks black now and then (not in a still). 40 to 57 ms a frame. The warp with the ocarina ran out of memory.</em></p>

### EVT167 (12-13)

**Change.** For the blink (no switch):
- A block of constants is written again, and a queue's bindings are sent
  again, once the ring has moved 128 KiB past them. The logs show the CPU at
  most 1290 KiB ahead of the GPU. `tests/compute_ring.c` runs the ring with
  a GPU that is behind: the old code goes wrong from 40 KiB on, at 60 as
  often as the console did; the new code never, up to 1700.
- The watch says whether SMAA's constants were still as sent.

For speed (the shader pack only):
- The mesh shaders write their vertices and indices straight into the
  buffers (`o2n_meshbuild.py --direct-out`). They used to fill a copy in
  shared memory, with a loop of atomics for every index, and copy it out at
  the end: about half of a workgroup's time, by a model of its latency that
  agrees with the one shader the console timed. Shared memory goes from some
  5.6 KiB to 0.5 a workgroup, so more of them run at once. Mesh shaders took
  12 ms of a hall frame in EVT166.
- The 64-bit shifts in these shaders no longer branch.
- The last 4 mesh shaders are in the pack. They have per-primitive outputs,
  which the tools refused. WhiteCoreWebUI pointed them out.

For memory:
- `memory_pack = on`: cold chunks of the lazy heap are packed too. They had
  been left out since EVT62 because of crashes that EVT64 found to come from
  the per-core data of threads folded onto two cores. The menu freezes that
  had also spoken against it are the next point.
- A fault inside one of the SDK's preemption-free sections is served. The
  kernel pins a thread at every fault taken there, and a pinned thread may
  not map memory. The exception entry let it go and tried again, which
  pinned it again, for good: the log of an early run counts 860694 rounds in
  ten seconds. The memory now comes in outside the exception. WhiteCoreWebUI
  found this and the way out of it.
- No pause waits for good for a thread in such a section: the kernel lets
  the caller go only once the section ends, and the section may be waiting
  for a paused thread. A pass waits 0.5 ms and then leaves its pause out; a
  chunk that comes back lets the thread run on after 20 ms.
- A chunk is read-only while its bytes are checked before it is packed, and
  a chunk that comes back holds the graphics service's thread for that
  moment too, not only the game's threads. A write by that thread could get
  lost in either place: a test on an emulated kernel
  (`tests/section_fault_aarch64.c`) showed it within a hundred packs.
- A pass leaves alone the buffers of an IPC request that the runtime answers
  itself, also while it sends requests of its own from the same thread (by
  robbcocco).
- `memory_pack_steady = 768`: see [engine
  switches](../../docs/engine-switches.md).
- The log says what each burst of memory needed and what packing had won
  before it ("memory burst").

**Result.** On battery and handheld, 5537 frames:
- **The black blink is gone**: 0 dark frames in 4461 of play. The menus are
  right, and no primitive went astray.
- The rooms of the temple take 40 to 50 ms a frame (20 to 24 fps), its
  entrance hall 61. The heaviest mesh shader went from 8.4 to 2.9 ms in a
  load frame, and all mesh shaders there from 24.7 to 17.2.
- The warp with the ocarina still ran out of memory, now in its loading
  screen. 539 MiB were free before it, but the game mapped some 570 more in
  23 seconds while the old scene still stood. Packing won almost nothing in
  that time: it takes only memory that was left alone for 5 seconds.
- A few single frames keep the GPU busy for 0.2 to 0.8 s. Older runs had
  them too.
- A texture flickers now and then.

<p><img src="../../docs/zelda-evt/evt167.jpg" width="480" alt="EVT167"><br><em>On battery, handheld: no black blink any more, in any of 4461 frames. 40 to 50 ms a frame in the rooms. The warp with the ocarina gets to its loading screen and runs out of memory there.</em></p>

## EVT168: long frames and the warp

2026-12-14.

### EVT168 (12-14)

**Change.** Six parts, each written and then checked by a second pair of
eyes, and the six together once more.

The single frames of 0.2 to 0.8 s:
- They are not GPU work. The graphics queue stands at an event that the
  game's CPU sets: 551.6 of 593.9 ms in EVT167's frame 3215. Meanwhile a
  worker thread packs the picture of an autosave, with two JPEG encodes of
  about 0.8 s each. A thread census that EVT166 took in such a frame shows
  exactly that worker running.
- The runtime made it worse twice. After a wait for the graphics thread it
  gave a game thread the priority it ran at, which can be one lent by
  another thread, so low workers climbed to the level of the frame's own
  jobs. And the picture, 8.4 MiB read byte by byte, was not cached for the
  CPU.
- `caller_priority = own` and `gpu_readback_cached = on` undo both. New log
  lines name the busiest game threads of a long frame and what each queue
  waited for.

The warp with the ocarina:
- Packed memory is also written to a file on the SD card while the game
  plays (`memory_pack_card = 512`; the idea is WhiteCoreWebUI's). When a new
  scene takes the memory, the copies in RAM go at once: some 350 MiB of them
  in EVT167's state before the warp.
- While free memory falls fast, packing goes on without rests
  (`memory_pack_burst = on`).
- A thread that finds no memory waits up to 30 s for some
  (`memory_oom_wait = 30`), outside the exception, so it holds up no other
  thread. In EVT167 the thread that could have freed memory stood behind
  such a wait for 22 s. The loading screen may take longer.
- The runtime's own heap (80 MiB) was full of small holes by then: 1483
  tables for shaders that read memory by address could not be made, and the
  draws that need them were left out. Such blocks now come from the GPU's
  arena when the heap has no room.

The cost of a normal frame:
- `gpu_mesh_batch = alternate`: the compute steps of a run of mesh draws go
  together: all tasks, one wait, all mesh workgroups, one wait. Alone, each
  draw makes the GPU go idle three or four times, about 21 us even when it
  draws nothing.
- `gpu_probe_every = 4`: the pass that drew some 220 draws into a 128x128
  target, 6.6 ms of a 55 ms frame, is the game's environment map (the scene
  around the camera again, for reflections and ambient light). It now draws
  one face in 4 frames, so this light follows in about 1.2 s, not 0.4.
- `gpu_fog_grid = alternate`: the fog's three-dimensional textures are
  filled at 70% of the game's cells each way, a third of them in all. The
  passes without any draw that took 2 to 5 ms seem to be this work of the
  compute queue, taking its turn on the GPU.
- 266 pixel shaders in the fix pack have their instructions in a better
  order, so less time goes to waiting for results. A model gives 1 to 1.7 ms
  in the colour pass.
- `gpu_black_watch` is off: the blink it was made for is gone.

For the log: `gpu_queue_times = on` (who has the GPU in a timed frame),
`gpu_draw_timing = on` (one frame in 150 timed draw by draw) and
`gpu_light_cap = count` (how many lights a pixel loops over).

**Result.** It crashed while a save was loading, so there is no gameplay
and nothing above was measured.
- Free memory fell below 256 MiB for the first time, the RAM copies of 8 MiB
  went as planned, and the first chunk that had to come back from the card
  ended the process.
- The thread leaves the exception to read the card, through the way out made
  in EVT167 for threads that the kernel has pinned. That way calls
  `SynchronizePreemptionState`. The kernel allows it only to a pinned thread,
  and this one was not. For any other thread it is an unknown system call.
- The emulated kernel of the tests let every thread call it, so they passed.

### EVT169 (12-14)

**Change.** EVT168 again, with that way out mended. The kernel's source was
read for every step of it, and the emulated kernel made as strict: EVT168's
code now fails 10 of its 13 modes.
- The call is made only by a thread that is pinned. The game's own calls of
  it go through the same check.
- No thread waits inside the exception for another one that brings memory in.
  With a third thread pinned on that one's core, all three stopped for good.
- A thread whose preemption count is set but that the kernel did not pin
  (another one is pinned on its core) may make no system call at all, not
  even leave the exception. Its count is now 0 while it is being served.
- A thread that is outside runs above the game's threads, as others may spin
  on the lock it holds.
- The status lines took three locks that a thread waiting for memory can
  hold. Only the thread that writes those lines gives memory back, so it
  would have waited the full 30 s in vain. They read without the locks now.
- A crash inside one of the SDK's preemption-free sections leaves a report.
- A self-test at boot sends real chunks to the card and back through that
  way, on the console's own kernel, before the game starts, and checks every
  register and byte. If it finds a fault, the card and the long wait are off
  for that run. If a start dies in it, the next one leaves both off. EVT168's
  code dies in it.

**Result.** The save loads again, play is even, and the warp still has no
memory. On battery, in handheld mode, with the clock tool (GPU 614 MHz).

The way out to the card:
- The self-test at boot passed, and the crash of EVT168 is gone.
- Over the run 653 MiB went to the card and 187 MiB came back, in some
  12,000 reads. No read or write failed and no chunk was lost.

Frames, over 4869 of them in a row (4444 to 9312, some 260 s):
- 51 to 56 ms on average. One frame took over 100 ms, and none took 200.
- The two switches set to `alternate` gave four combinations, each measured
  three or four times:

  | ms between frames | Fog at 70% | Fog at the game's size |
  |---|---|---|
  | Mesh draws in batches | 51.1 | 52.8 |
  | Mesh draws alone | 54.0 | 55.9 |

  So the batches save about 3 ms and the smaller fog grid about 2 ms. Within
  a batch a mesh draw takes 211 us of GPU time, and alone 280 us.
- The environment map costs about 1 ms a frame, with one face in 4 frames.
- The log does not name the place, so these times are not set against
  EVT167's rooms (40 to 50 ms) or its hall (61 ms).

The single slow frames:
- The game read back two save pictures in this run, at frames 3419 and 3420.
  Those frames took 115 and 123 ms, where such frames took 200 to 800 ms.
  Each read took 34 ms of CPU time.
- That is only two, and the long even stretch had none. More saves during
  play have to confirm it.

The warp with the ocarina:
- It did not crash, but it did not get through. From about frame 9950 the
  game mapped some 530 MiB more, and 256 MiB were free when it began.
- The 512 MiB file on the card was full, and so was memory: 0 MiB free. From
  then on the same chunks were packed and brought back over and over, some
  30,800 packs in the last minutes.
- The last frames took 12 to 47 s each. The log ends there without a crash
  report, so the game was most likely closed by hand.
- The card gives room for what nobody reads. Here the game reads most of it
  again, so more waiting does not help: the warp needs more room, or less
  memory in use before it starts.

### EVT170 (12-14)

**Change.** More room for the warp. EVT169's log was read for what kept memory
full at its end. It found three things that more waiting could not give back:
- The file on the card was full at 512 MiB, so some 110 MiB of packed bytes
  stayed in memory. The file is 1 GiB now.
- A chunk that does not compress to 48 KiB or less was never packed, and was
  tried again every five minutes: 4678 times in that run. These are an
  estimated 100 to 290 MiB. They go to the card whole now, once they are cold,
  and their memory comes back when little is free. An eighth of the file stays
  free for chunks that do compress.
- The card took 7.5 MiB a second, in writes of 512 KiB at a low priority. While
  a scene loads, writes are up to 2 MiB now and go before the game's reads.
  While the game plays they stay as they were, as a chunk that is needed again
  may wait behind one.

Also:
- A census in the log says what stays in memory while little is free, and why:
  in the GPU's pools, read lately, brought back too often, and so on. The line
  on memory outside the lazy heap stopped after 8192 regions and left out about
  1 GiB; it counts them all now.
- The two switches EVT169 measured stay at their better setting: mesh draws in
  batches, and the fog grid at 70%.
- The self-test at boot also sends a chunk that does not compress to the card
  and back.

The warp needed an estimated 250 to 380 MiB more than EVT169 had. Whether this
is enough has to be seen on the console.

**Result.** Tested on 2026-12-14, in handheld mode, with the GPU at 614 MHz.

Play:
- From frame 1390 to 4106 a frame took 43 to 46 ms (about 22 fps). The GPU was
  busy for 32 to 38 ms of that. Other stretches took 47 to 69 ms.
- The rest is ours. The thread that sends the game's drawing to the GPU took 23
  to 28 ms a frame for it, where EVT167 took 5 to 7. The logs of the three
  builds, compared by kind of command, show the cost only in the few kinds that
  look at the fog's and the lights' buffers since EVT168. Each look searched
  every memory pool, for about 1 ms, some 17 times a frame: an estimated 18 ms.

The warp with the ocarina:
- It crashed, after some minutes of play. Memory was at 0 MiB from frame 5434,
  with more than 1.2 GiB packed, 480 MiB of it only on the card. Then a buffer
  the GPU got no memory for was read at address 0x4000, and the GPU stopped.
- The card took about 13 MiB a second, too little for the pace of the load.
  Some 1.45 GiB lie in memory pools the GPU uses, which cannot be packed.
- So a larger file is not the way. The warp must also work right after the game
  starts, with nothing packed ahead. It needs less memory in use.

### EVT171 (12-14)

**Change.** Speed, with 30 fps on battery as the goal. The warp waits.
- The search for a buffer's memory asks the index of GPU memory blocks first,
  which names the pool, and looks only there. This also goes for the game's
  events, conditions and timestamps.
- The mist that lies over the ground is a map of 512x512 cells that the compute
  queue moves every frame. It took 8.4 ms of a timed frame in EVT170, and 4.8 of
  them went to the mist's velocity, which is never seen itself. That part runs
  in every other frame now (`gpu_flow_half`). The visible map is still made in
  every frame.
- The log's count of lights reads the larger grids the game uses.

**Result.** Tested on 2026-12-14, in handheld mode, with the GPU at 614 MHz.
- Most of the play took 35 to 43 ms a frame (about 24 to 28 fps; EVT170: 43 to
  46 ms). The best stretch took 35.3 ms. 30 fps needs 33.3.
- The search is fixed: sending the game's drawing to the GPU takes 3 to 5 ms a
  frame, where it took 23 to 28. The GPU is the limit now, and is idle for only
  1 to 5 ms a frame.
- One place took 64 to 85 ms (frames 9038 to 10371). Of 74 ms of GPU work there,
  28 went to the mesh draws of the colour pass.
- The mist's velocity was left out in every other frame, as planned. The log
  ended normally.

### EVT172 (12-14)

**Change.** The mesh draws, which wait for memory more than they compute.
- A mesh shader reads its vertices by GPU address. Each read looked up the
  address in a table first, in up to 13 steps, and the code around it made the
  shader wait for one read before it sent the next. The look-up now starts at
  the address's 2 MiB block and has one branch that is rarely taken. The read
  itself is always sent: an address outside the game's memory is led to zero
  bytes, so it still reads 0 and cannot stop the GPU.
- The shader compiler keeps track of reads that are under way from one block of
  code to the next, and waits only where a value is needed. This part of the
  compiler is not in the repository yet.
- The faster task and compute shaders prepared for EVT168 are in as well.
- In a model of one thread group, the three shaders that cost most in the slow
  place take 0.55 of the time of EVT171's. The console has to confirm it.
- The new fix pack needs this build. EVT171's pack also works with it.
- The idea comes from P4rfa1t, whose pull request
  [traumzip/Ounce2NX#60](https://github.com/traumzip/Ounce2NX/pull/60) takes the
  look-up out of the shaders. We keep the check, because some of this game's
  address ranges have holes.

**Result.** Tested on 2026-12-14 in two runs, handheld: one on battery (GPU at
614 MHz), one on the charger (922 MHz). Both ended with the game closed.

Speed:
- The mesh draws got cheaper, about as the model said. Per vertex, and at the
  same clock, eleven mesh shaders compare like this: four take 0.41 to 0.69 of
  EVT171's time and three 0.75 to 0.84. bc9d26e2 takes 1.06, and three with few
  draws, in other scenes, 1.12 to 2.10.
- On the charger the GPU worked for 28 to 31 ms a frame. The best long stretch
  took 35.4 ms a frame, 28 fps.
- On battery the frames took 45 to 86 ms. The run went through heavier places
  than EVT171's, and for a good part of it little memory was free. So it does
  not say whether a frame got faster as a whole.

Why it closed, both times: no memory was left.
- The memory the game maps itself grew with every scene, from 1.6 GiB after the
  save had loaded to 2.6 GiB on battery and 3.0 GiB on the charger. Packing
  could not keep up. On the charger a buffer then got no GPU memory. On battery
  a draw read a shadow map whose memory the game had already replaced.
- The game does drop what it no longer needs, but only while less than 128 MiB
  of its memory is free. It works that out from the totals the system reports,
  and those are ours: what was packed or given back looked free again. So the
  game always saw room left, and kept every scene it had been through.

### EVT173 (12-14)

**Change.** Memory: the game is told of a budget it can keep to.
- Once the game maps memory itself, the free memory it is told of is at most
  2048 MiB less what it has mapped (`memory_game_budget_mib`). It should then
  drop old scenes from about 1920 MiB on. One scene needs some 1640.
- Nothing is refused. Should one scene need more than the budget, the game is
  told that nothing is free, and goes on as before.
- The log counts how often the game was told of less.

Scenes the game dropped have to load again when the player returns. This should
also help the warp, as it does not depend on what was packed before.

**Result.** One run of some 8400 frames, in the Spirit Temple and the Temple of
Time, partly on the charger. Nothing closed or broke.

Memory:
- What the game maps itself levelled off at 1919 MiB, as planned. During and
  after the warp it reached 2189.
- At least 148 MiB stayed free, most of the time 250 to 560. No request for
  memory failed or had to wait.
- The warp with the ocarina completed, for the first time, and the autosave
  after it too. It has not been tried right after starting the game.

Speed, in ms a frame, with the time the GPU worked:

| Place | GPU clock | Frame | GPU |
|---|---|---|---|
| Spirit Temple, on battery | 614 MHz | 42 to 43 | 37 to 40 |
| Spirit Temple, on the charger | 922 MHz | 34 to 37 | 28 to 32 |
| Temple of Time, on the charger, while it loads | 922 MHz | 55 to 63 | 28 to 33 |
| After the warp, on battery | 614 MHz | 66 | 58 |

- The long frames on the charger in the Temple of Time are not the GPU's. The
  graphics service spent the time on new textures and memory blocks.
- In a timed frame on battery, the fog, the mist, the lights and other compute
  work took 16 ms of the GPU.

### EVT174 (12-14)

**Change.** Two pieces of GPU work less. The shader packs stay EVT172's.
- The game guards some of its clears with a condition. For 13 to 15 of them a
  frame the runtime knows beforehand that they will not run. They were left out
  already, but their condition was still sent, with a full wait before it when
  its counters were new. Now nothing is sent (`gpu_clear_known = on`). In
  EVT165 to EVT167, none of 237,349 such clears would have run.
- The velocity of the low mist is made in one frame of four, no longer in every
  other one (`gpu_flow_half = quarter`). It takes some 4.5 ms in the frame that
  makes it, so about 1 ms a frame on average. The mist may move more slowly.

**Result.** One run of some 14,280 frames, all of it on the charger (GPU at 922
MHz), in handheld mode: the Temple of Time, a warp with the ocarina, the Desert
Colossus and the Spirit Temple. Nothing closed or broke, and at least 102 MiB
stayed free. The places are read off the order of the loads in the log.

| Place | ms a frame | GPU, ms |
|---|---|---|
| Temple of Time, while it loads | 54 to 64 | 24 to 40 |
| Temple of Time, loaded | 57 on average, 38 to 40 without its 12 longest frames | 34 |
| Warp, then Desert Colossus | 50 to 51 | 20 to 35 |
| Spirit Temple | 40 to 45 | 28 to 30 |
| The last 7800 frames, in one place | 35 to 37 | 25 to 27 |

- The Temple of Time felt much slower than the rest. Its textures are not the
  cause: in the list of the largest kinds, every texture of the game itself is
  at 256 pixels or less, but for the menus' pictures.
- The long frames come from the runtime's own writes to the SD card
  (`memory_pack_card`, since EVT168). By then it had written 234 MiB in 37 s,
  and a single write took up to 3.6 s. The game reads its files, its shaders
  and the memory packed there from the same card, so frames of 0.4 to 2.6 s
  waited while the GPU had nothing to do.
- With less than 256 MiB free the runtime wrote as fast as the card took it, to
  get back to 384. In the Temple of Time 164 to 278 MiB were free.
- In the last place the GPU stands idle for some 9 ms between two frames.
  Without that gap it would run at 30 fps on the charger.

### EVT175 (12-14)

**Change.** The SD card is left alone in play. The shader packs stay EVT172's.
- In play, packed memory is written to the card only while less than 160 MiB is
  free (`memory_pack_card_below = 160`), and only up to 224. While a scene
  loads, or when a request finds no memory, it goes as before, for the warp.
- The packed memory that stays in RAM takes up to some 200 MiB more. So the
  game is told of a budget of 1856 MiB, not 2048, and should stay at some 1728.
  A scene it left may have to load again sooner.

**Result.** One run of some 5,790 frames, handheld, with the Spirit Temple and
then a warp with the ocarina to the Sacred Forest Meadow, a new place. Nothing
closed. The charger was out from about frame 3605 to 5729.

| Place | GPU clock, MHz | ms a frame | GPU, ms |
|---|---|---|---|
| Spirit Temple | 922 | 35 to 39 | 28 to 30 |
| Spirit Temple | 614 | 40 to 45 | 33 to 39 |
| Sacred Forest Meadow, arriving | 614 | 107 | 99 |
| Sacred Forest Meadow | 614 | 79 | 78 |

- It felt slower than EVT174, which ran on the charger only. On the charger the
  two are the same (35 to 37 ms).
- The memory holds: the game stayed at 1727 MiB, at least 227 MiB were free, and
  the card was left alone in play.
- On the charger the GPU stands idle for 6.8 ms from a frame's end to the next
  one's first work. Two causes are the runtime's own or can be shortened:
  - The game makes some 60 textures a frame. For each, the runtime read its
    table of some 8000 textures from the start to find a free place: 3.5 ms a
    frame.
  - After a present the game asks every 1 ms whether the GPU has got to a mark,
    so it learns of it up to 1.5 ms late.
- In the meadow every leaf glows as if it were a lamp. They are too bright in the
  colour pass already, before the bloom. The pixel shaders, and the vertex shader
  of some bushes, gave the right values on a PC. The foliage drawn with mesh
  shaders is not checked yet.
- There, some plants launch up to 993 mesh workgroups where 496 had room, so
  parts of them were not drawn.

<p><img src="../../docs/zelda-evt/evt175.jpg" width="480" alt="EVT175"><br><em>On battery, handheld: the Sacred Forest Meadow after the warp. Every leaf glows. From the game's own small log picture (256x144), so it is blurred.</em></p>

### EVT176 (12-14)

**Change.** Less waiting between two frames, and a look at the leaves. The shader
packs stay EVT172's.
- A bit for each place in the texture table tells the free ones, so a new texture
  finds its place at once.
- When the game sleeps after it has asked for the GPU's mark, the sleep ends once
  the mark changes. It looked once a millisecond, now ten times.
- The room for the outputs of mesh shaders goes from 8 to 24 MiB, so plants of up
  to some 1480 workgroups are whole. That takes 16 MiB more memory.
- With the D-pad's right and down held, the log folder also gets `light-<k>.bin`:
  the constants, light probes and addresses the leaves' shaders read in that
  frame. The log gets the first vertices of the foliage, with their light.

**Result.** One run of 3,153 frames, handheld, in the Sacred Forest Meadow. The
game closed on the way out. It did not get to the Spirit Temple, so the shorter
wait between frames is not measured there yet.

| Sacred Forest Meadow | ms a frame | GPU, ms |
|---|---|---|
| On battery (GPU at 614 MHz) | 93 to 126 | 93 to 126 |
| Mostly on the charger (922 MHz) | 83 | 82.5 |

- The close was a GPU page fault. The game gave back the memory of the scene's
  static shadow map, but its texture pool still named that texture, and a draw
  read it. EVT172 closed at a warp for the same reason.
- The glowing leaves are holes. The meadow's densest plants launch up to 1947
  mesh workgroups in one draw, and the room was for 927. The depth pass draws the
  same plants with smaller vertices and had room for all. The colour pass draws
  only where the depth is equal, so where its leaves were missing the bright sky
  stayed, and the bloom made it glow.
- Six mesh shaders that light the plants took 44 of the 82 ms on the charger. They
  work out the light of every leaf, with some 70 memory reads a thread. Most
  leaves stand behind others.

<p><img src="../../docs/zelda-evt/evt176.jpg" width="640" alt="EVT176"><br><em>On battery, handheld: the Sacred Forest Meadow. Left, the colour pass with the sky in place of leaves; right, the finished picture. From the game's own small log pictures.</em></p>

### EVT177 (12-14)

**Change.** For the meadow: the missing leaves, the crash and the light of hidden
leaves. The card gets a new fix pack, with six mesh shaders rebuilt.
- The room for the outputs of mesh shaders goes from 24 to 40 MiB. A draw whose
  size the GPU decides gets nearly all of it, not half: 2300 workgroups or more
  of the densest plants.
- When the game gives back the memory of a texture that its texture pool still
  names, the entry becomes a small placeholder texture.
- The six shaders look at the depth the pass before wrote (`gpu_mesh_hidden`).
  Where no pixel can show a leaf, they leave out its light. The picture should
  stay the same: on a PC the old and new shaders gave the same vertices, and no
  triangle with a visible pixel was left out.

**Result.** One run of some 5,750 frames, handheld, until the player closed the
game. It left the Sacred Forest Meadow, where EVT176 had closed, and played on
for some 3,700 frames. The log has no GPU error and no failed memory request.

| Place | GPU clock, MHz | ms a frame | GPU, ms |
|---|---|---|---|
| Sacred Forest Meadow | 614, then 922 for the last 30 frames | 98 | 98 |
| Sacred Forest Meadow | 922 | 59 to 70 | 52 to 70 |
| The last place visited | 922 | 33.8 | 28.7 |

- The shadow map's memory was given back with its texture still named, as before.
  The placeholder took its place and nothing faulted.
- On the charger the last stretch ran close to the 30 fps limit. On battery only
  the meadow was measured.
- Leaving out the light of hidden leaves gained less than hoped. At 922 MHz, one
  of the six shaders (`3439aaa071d868ae`) costs about half as much a vertex. Four
  cost the same as before, and the sixth has no figure to compare. The likely
  reason: the GPU runs 32 threads together, so one visible leaf makes all of them
  go through the light.
- The meadow is lighter than in EVT176 (83 ms), but part of that may be the view:
  the timed frames had fewer plants.
- The player says the leaves are about 90% better, with defects left, and that the
  meadow is still very slow.

### EVT178 (12-14)

**Change.** For the meadow again: textures in the wrong byte order, and the light
of the plants. The card gets a new fix pack, with the same six mesh shaders rebuilt.
- The two consoles store textures in a slightly different byte order. The runtime
  puts a texture right when the game sets it up or reports new data. The game also
  fills some textures later and reports nothing: those stayed in the Switch 2's
  order. Now they are put right when a draw binds them (`tex_bind_convert`).
  [WhiteCoreWebUI](https://github.com/WhiteCoreWebUI) found this in the forest's
  ground and told us in the fork's issue 1; the code here is our own.
- The GPU runs 32 threads together, so one visible leaf made 31 others wait for its
  light. The six shaders now only note the visible leaves, and a second dispatch
  works out the light of those alone (`gpu_mesh_light`). On a PC the old and new
  shaders gave the same vertices for every leaf that can show.

**Result.** One run, handheld, first on battery and then on the charger. It ended
in the Sacred Forest Meadow. The log has no crash. The player spoke of the speed
only, so whether the ground's textures came out right is not known yet.

| Place | GPU clock, MHz | ms a frame | GPU, ms |
|---|---|---|---|
| Sacred Forest Meadow, the last three stretches | 922 | 70 to 74 | 69 to 73 |
| Other places | 922 | 33.5 to 38 | |

- The second dispatch brought no clear gain: the plants' shaders cost about as much
  a vertex as in EVT177.
- 54 textures were converted at a bind.
- The meadow is held up by the GPU alone. Of 69 ms, the colour pass takes 34 and
  the depth pass before it 14. The plants' mesh shaders take some 42 ms of it all,
  and the grass alone 12.5 in the colour pass.

### EVT179 (12-14)

**Change.** For the speed of the meadow's plants. The card gets a new fix pack.
- The likely cause, not measured on the console: the GPU keeps 512 registers a lane for all the thread groups that wait
  for memory at once. The plants' shaders took 255 each, so only two groups fitted,
  and both waited for memory most of the time.
- Why so many: a leaf took its light from the eight light probes around it, 56 of its
  some 72 memory reads, and kept all the numbers until the end. Now it takes one of
  the eight, picked with the odds their weights give (`o2n_probe.py`). The pick comes
  from the plant's place, so a leaf keeps its probe from frame to frame. This is the
  one change that can be seen: neighbouring plants may differ a little more in light.
- Those eight shaders are then held to 80 registers, so six groups fit. 126 other
  mesh shaders are held to 128, for four.
- The test for hidden leaves used a box around each leaf. It now also asks for the
  leaf's own depth at the pixel and for the pixel to be inside the leaf.
- `gpu_mesh_light` goes to `alternate`: the log will say whether the second dispatch
  still pays.
- 37 much-used pixel shaders are rebuilt with the faster compiler of EVT172, which had
  only been used for mesh and compute shaders.

By a model of the GPU's waits, the grass could get through up to four times as fast;
slow memory may leave less of that. 30 fps in the meadow is not expected from this
alone, least of all on battery.

On a PC the new plant shaders gave the same results as the old ones when the eight
probes are equal, but for one run of 120 of one shader, where the test itself read
an address that holds nothing. No leaf with a pixel of its own was left out.

The same comparison for the 126 other mesh shaders was still running when this was
written: 56 done, all equal. A check of the shaders' scheduling found no hazard in any
of the new mesh and pixel shaders it can read.

**Result.** The speed is not measured yet. The transfer to the card broke off: the new
program arrived, the new fix pack and `game.ini` did not. One run on the charger (GPU
at 922 MHz) used the new program with EVT178's shaders and settings, so it says
nothing about the changes above. It went through 3,149 frames and more without a GPU
error, at 50 to 68 ms a frame in play, where the GPU took 38 to 59 of them.

The fix pack and `game.ini` went to the card after that run, and were read back.

**The frame limit.** The player then set `fps_limit` from 30 to 60 and `texture_size`
from 256 to 512, and says the game runs better overall. The same settings file also
has the log and both traces off, so that run left no log and the gain has no figures.
What the two logged runs at 30 say (GPU at 922 MHz):

| Stretch | ms a frame | GPU, ms | Asleep for the limit, ms |
|---|---|---|---|
| EVT178, frames 2578 to 3163 | 34.1 | 23.6 | 18.0 |
| EVT178, frames 2049 to 2577 | 38.0 | 33.7 | 10.9 |
| EVT178, the meadow, frames 4692 to 4978 | 69.7 | 69.2 | 0.0 |

- In light places the limit itself held the game at 30 fps.
- Near 33 ms it seems to cost frames too: the game slept 10.9 ms a frame and still
  missed the limit, with the GPU idle for some 4 ms.
- In the meadow it did nothing. There the GPU is the limit.
- What the log costs is not known. It writes some 150 to 200 lines a second to the SD
  card.

The work pauses here. To go on: one run with `log_level = info`, `fps_limit = 60`, in
the meadow, at the same GPU clock as EVT178's 70 to 74 ms.

### EVT180 (12-15)

**Change.** The fork on top of [upstream's 0.1.5](https://github.com/traumzip/Ounce2NX)
(traumzip's work: Bananza, RAM compression, the fourth CPU core and much more), in the
branch `upstream-0.1.5`. Zelda keeps the fork's own ways where both sides built the same
thing: the LZ4 memory packing (its profile has `memory_pack = on`, so upstream's RAM
compression and its extra threads stay off), the raw-address table for its shaders
(`xlate-host.json`), and its render conditions. The card keeps EVT179's fix pack.
- `game.ini` from the branch's `sdftp.py` had `gpu_zcull` twice, and lacked the
  temporary storage the game mounts at boot (the card had that line by hand). Both are
  put right: one `gpu_zcull`, which also takes upstream's `all` and `main`, and
  `temporary_storage` from the profile's `temporary_storage_size`.

What to look at: the memory checks at boot pass, no crash when memory runs short,
the forest's ground textures (EVT178) stay right, no black frames, and the frame times
against EVT179's.

**Result.** The run that came back still had EVT179's program: its NSP was not the
one installed. It did use EVT180's `game.ini`, EVT179's fix pack, `fps_limit` 60,
`texture_size` 512 and the log, on battery (GPU at 614 MHz), so it is the first
measure of EVT179's shader cuts. No crash, no GPU error.

| Sacred Forest Meadow, on battery | ms a frame | GPU, ms |
|---|---|---|
| EVT176 | 93 to 126 | 93 to 126 |
| EVT179's shaders, four stretches | 76 to 88 | 76 to 87 |

- The grass (`fed302d791a4ba43`) took 10 to 12 ms a frame at 614 MHz. In EVT178 it
  took 12.5 at 922 MHz, which is some 19 at 614.
- The GPU is busy all the time: 0.4 ms a frame of gap between two frames. The rest
  of the meadow's GPU time is spread over many draws. The plants' depth pass and
  shadow map take some 4 ms, and the environment map's faces 1.4 ms a frame on
  average, up to 6 ms in the frames that draw one.
- Other places on battery: 41 ms a frame, and 59 to 63 in a heavier one.

### EVT181 (12-15)

**Change.** The keys that let Donkey Kong Bananza run smoothly, on Zelda, with the
merged program of EVT180, which has not run yet either:
- `fourth_core = on`: the console's fourth core takes the runtime's graphics thread
  and the game's threads that ask for it.
- `gpu_present_wait = game`: a present with no free window texture waits in the game's
  own thread, as on the console.
- `gpu_map_quick = on`: small GPU maps are made at once.

Bananza's RAM compression stays off: Zelda keeps the fork's LZ4 packing. Most of these
keys spare the CPU. In the meadow the GPU is the limit, so the gain there may be small.

**Result.** Stopped at boot, before the first picture: svcBreak at `sdk+0x1a5560`
right after the game read its language file. That is the stop of EVT114. The game
checks its memory budgets at boot (a function at `main+0x10adb10` looks up `Malloc`,
`ReservedExtra`, `VirtualAddressMemory`, `Program` and `MountRomCache`). It stops once
the used memory it is told of (GetInfo 22) passes about 250 MiB: EVT179 told it 250,
EVT181 257. The runtime merged from upstream 0.1.5 holds 6.2 MB more of its own
(BSS 19.8 to 26.0 MB: bigger texture and NVN tables), and that counts as the game's.
The Bananza keys could not be judged.

### EVT182 (12-15)

**Change.** A new `game.ini` key, `memory_used_trim_mib` (0 to 64): with lazy memory,
the used and total memory the game is told of are that much lower, so the free memory
it sees stays the same. Zelda's profile sets 8, which brings the used memory it is told
back to about 249 MiB. Everything else is EVT181 (upstream 0.1.5 + Bananza's keys).

**Result.** It boots: the game was told 249 MiB, and the heap is the same as before. No
crash in some 4,500 frames, until the player closed it. It is not faster, though. On battery
the forest stretches took 74 to 90 ms a frame; on the charger (GPU at 922 MHz), 55 to 75. The
GPU is the limit, and Bananza's keys spare the CPU. The mesh draws take 33 to 62 ms of it, and
the plants alone 14 to 26 ms. Each plant shader has a twin of the same vertices in the depth
pass, and some in the shadow map: 3 to 13 ms more.

### EVT183 (12-15)

**Change.** The plants are left out. `gpu_skip`, a diagnostic of upstream's, now also leaves
out mesh draws whose mesh or task shader is listed. Zelda's profile lists the 9 plant shaders
of the colour pass and their 7 twins in the depth and shadow passes. Grass, bushes and leaves
are gone, and with them 20 to 37 ms a frame of EVT182's forest stretches. Take the two
`gpu_skip` lines out of the profile (or `game.ini`) to have them back.

**Result.** It crashed some 50 frames into the Sacred Forest Meadow, while the place was
still loading, so its speed there was not measured. The crash is in the game's own CPU code:
a data abort at `main+0x1a0c318`. The game walks a list of 16-byte entries and reads a point
of 32 bytes by the entry's word at +12. The last entry had -1 there, and the read went
128 GiB past the table. None of the 16 shaders left out writes memory: not the mesh shaders,
not their task shader `47f9b38490dcf9a2`, not their pixel shaders. The list is not GPU
output either. So the crash is not tied to the skip for sure. `fourth_core = on` (EVT181)
also puts game threads on a core of their own, which can bring out a race.

### EVT184 (12-15)

**Change.** EVT183 without Bananza's keys (`fourth_core`, `gpu_present_wait`,
`gpu_map_quick`): they gave nothing in EVT182, and `fourth_core` is the other suspect of the
crash. The plants stay left out. If the meadow crashes again, the skip is the cause.

**Result.** No crash: the Sacred Forest Meadow, two ocarina warps, and the player closed it
after some 10,200 frames. So `fourth_core` was the likely cause of EVT183's crash, not the
skip. On the charger (GPU at 922 MHz) almost every place ran at 30 fps:

| On the charger | ms a frame | GPU, ms |
|---|---|---|
| EVT182, forest places | 55 to 75 | 53 to 75 |
| EVT184, the same kind of places | 27 to 37 | 15 to 39 |
| EVT184, Kakariko graveyard (rain) | 61 | 55 |

The graveyard is GPU-bound too, with no single cost: the two colour passes 19 ms, the
rain's mesh draw (`3fa631a86435d3e8`) 3.4 ms, the shadow maps 3.6 ms, an environment map
face 5.8 ms in one frame of four. The service spent 1.4 ms a frame on textures there.

The plants showed as white, glowing shapes in the meadow (the player's print and the pass
mosaic). The depth pass still drew some plants: `65a079a285d693a0` draws `eb021183bf9b0092`'s
in it, with a vertex count within 0.1% of theirs, which the pairing by equal counts missed.
That depth stayed with no colour over it, and the light passes lit it as an open surface.

<p><img src="../../docs/zelda-evt/evt184.jpg" width="480" alt="EVT184"><br><em>On the charger: the Sacred Forest Meadow with the plants left out. The plants whose depth was still drawn show as white shapes.</em></p>

### EVT185 (12-15)

**Change.** Two more mesh shaders are left out: `65a079a285d693a0` (the plants' depth, above)
and `a8df4b4354adef06` (plant depth in the shadow map, with the same depth-only pixel shader as
`d98076e4148db34f`).

**Result.** No crash, some 4,400 frames on the charger, closed by the player. The Sacred Forest
Meadow is fast now: 36 ms a frame (GPU 35), against 52 to 58 ms in this run's other heavy stretches
and 61 ms in EVT184's graveyard. The Kakariko graveyard is still slow. Most of the white shapes are
gone, but some remain: the large leaf cards round the meadow, and thin dotted lines on its walls.
The depth pass still draws them with `101ecb327aafe9b1`: few vertices (about 800 to 3,800) over many
pixels (up to 191,000), with an alpha-tested pixel shader (`b2bc05744cbb9550`: a texture array and a
discard, as the other plant twins' pixel shaders have). It costs 2 to 7 ms a frame in the meadow.

<p><img src="../../docs/zelda-evt/evt185.jpg" width="480" alt="EVT185"><br><em>On the charger: the Sacred Forest Meadow. The plants and most of their white shapes are gone; the leaf cards round it still show white.</em></p>

### EVT186 (12-15)

**Change.** `101ecb327aafe9b1` is left out too. It is the first EVT on main since main moved to
upstream's 0.1.5.

**Result.** No crash, some 10,200 frames on the charger. Leaving `101ecb327aafe9b1` out changed
nothing: the white shapes in the Sacred Forest Meadow are the same. The pass mosaic shows why: in
the colour pass the sky's own gradient fills them. They are not depth with no colour over it but
holes: the leaves round the meadow and the ivy on its walls are left out with the other plants, and
the sky behind them shows through, bright against the dark meadow.

Two other places stand out:

| On the charger | ms a frame | Most of it |
|---|---|---|
| Kakariko in the rain | 42 | GPU 41 |
| Kakariko graveyard | 55 | `d1cb997bfbc1a924` 9.8 ms for about 760 pixels; the rain (`3fa631a86435d3e8`) 9.6 ms |
| Lake Hylia | 66 | GPU 66, spread over some 2,400 draws a frame; green bars of light over the water |

<p><img src="../../docs/zelda-evt/evt186.jpg" width="480" alt="EVT186"><br><em>On the charger: the Sacred Forest Meadow. The white shapes are the sky, seen through where the left-out leaves were.</em></p>

### EVT187 (12-15)

**Change.** The leaves round the meadow and the ivy come back: `fed302d791a4ba43` (the plant shader
with the most pixels on screen) with `d98076e4148db34f` and `a8df4b4354adef06` (its depth and
shadow), and `e842ebc3779d1d1a`. Grass and bushes stay out. `101ecb327aafe9b1` is drawn again. In the
graveyard `d1cb997bfbc1a924` is left out.

**Result.** No crash, some 21,700 frames on the charger (Lake Hylia, the Sacred Forest Meadow, the
Fire Temple's entrance). The leaves round the meadow are back and the big white shapes are gone. Thin
dotted lines remain on its walls and trees: the ivy, still left out. The meadow costs 47 ms a frame
with the leaves (36 without, EVT185). The graveyard was not visited.

Lake Hylia is the slowest place so far, 66 to 69 ms a frame. The passes take about 44 ms of it; the
other 24 ms a frame are outside every pass. There the runtime adds about 38 full GPU waits a frame:
`gpu_target_barrier`, from upstream's 0.1.5, puts a barrier where the game drew and then binds other
render targets with none between. The meadow has 4.6 ms outside the passes.

<p><img src="../../docs/zelda-evt/evt187.jpg" width="480" alt="EVT187"><br><em>On the charger: the Sacred Forest Meadow with its leaves back. The ivy on the walls is still left out, as dotted lines.</em></p>

### EVT188 (12-15)

**Change.** `gpu_target_barrier = alternate`: the barrier is on and off in turns, one frame pacing
report each, so one run in Lake Hylia compares both. Also the ivy comes back (`edeefae4c37b0257`
with its depth, `a934ed1af79131cc`).

**Result.** On battery (handheld, GPU at 614 MHz, texture_size 512, fps_limit 60), over the
windows slower than 25 ms: 45.6 ms a frame between presents. The GPU was busy for 44 to 63 ms of
the 56 to 67 ms windows: the GPU is what holds it back. Vertex shaders took 14.0 ms a frame, the
emulated mesh shaders 10.4 ms, the 569x320 colour pass 17 ms. The barrier's on and off windows
were in different places, so they say nothing about it.

### EVT189 (12-15)

**Change.** Speed before picture: on battery the GPU is the whole bottleneck, and a Switch 1 player
can take a considerable downgrade. Four switches the profile already had go further:

- `gpu_light_cap = 4`: a pixel takes at most four of its cluster's lights; the light-loop pixel
  shaders are the dearest of the colour pass.
- `gpu_probe_every = 12`: a face of the environment map in one frame of twelve (was four); a face
  costs 4 to 6 ms on battery. Reflections and ambient light follow the camera in about 3.5 s.
- `gpu_fog_grid = 50`: the fog volumes on a quarter of the game's cells (was half).
- `gpu_mesh_light = off`: no clear gain since EVT178.

`gpu_target_barrier` still alternates, as in EVT188.

**Result.** On battery, same settings, the same table: 38.6 ms a frame between presents (EVT188:
45.6), vertex shaders 11.7 ms a frame (14.0), mesh shaders 9.4 ms (10.4), the colour pass 16.0 ms
(17). The slowest place (frames 7045 to 7284) still took 84 ms a frame, with the GPU busy 63 ms.

### EVT190 (12-15)

**Change.** EVT189 with a new fix pack: 16 of the colour pass's dearest pixel shaders compiled again
with fewer registers, so more groups of them run at once (`games/oot-test/ps-maxregs.txt`: at most
128, or 102 for those that had 103 to 128; they came out at 82 to 110, with 2 to 5.5 KiB of local
memory a warp). Each was first rebuilt byte for byte from its source with the compiler that made the
card's module, then again with the cap. The six dearest of all were reordered at the binary level in
EVT168 and stay as they are. No register hazard was found in the new modules.

The shader build is one step now. `tools/shaders/o2n_shbuild.py --profile games/oot-test` (and the
desktop app's Shader pack step) reads `games/oot-test/shaders.ini` and builds the task and mesh
shaders too, in the forms the runtime draws with, with the pack's scratch cap (without it the game
stops at boot) and the register caps above. The uam changes of EVT168 to EVT172 (`--o2n-fast`, the
loads of `flat_raw`) are in `tools/shaders/uam/o2n-uam.patch` now: before, they were only in the
compiler of our own builds, and a pack built from the repository could not build the plants.

**Result.** On battery, but in other places than EVT189's and with texture_size 256: 53.6 ms a
frame over the windows slower than 25 ms (EVT189: 38.6), slower to the player. Most of the run
was Kakariko in the rain, never measured on battery before: 100 to 105 ms a frame, the GPU busy
104 ms, the rain's one mesh draw (3fa631a86435d3e8, 166,000 vertices) 18 to 20 ms of it. Of the 16
new shaders only three were drawn in both runs, too few to tell. What the run did show is the
target barrier: the windows with it on took 53 to 70 ms a frame and the ones right after, with it
off, 31 to 35.

### EVT191 (12-15)

**Change.** EVT189 with `gpu_target_barrier = off`, and EVT179's fix pack back on the card
(EVT190's 16 capped shaders out until a run shows them better). One change against EVT189.

**Result.** Slow everywhere to the player, on battery and then on the charger (handheld both times,
texture_size 256): 28 to 81 ms a frame over the windows, worst where there are plants or rain. In
the slowest windows (72 to 80 GPU ms a frame) the emulated mesh shaders took 44 to 50 ms: about 30
mesh draws a frame alone at 0.7 to 1.2 ms each, the rest in batches. Their time follows the vertices
they make, 80 to 95 ns a vertex: the rain (3fa631a86435d3e8, 146,000 vertices, and its twin
a667b8bba94befa2) 17 ms a frame, the leaves and plants 10 to 15. EVT189's cuts (lights, probes, fog)
touched none of that.

The player saw leaves and grass "dance". Eight screenshots of a burst (about 0.2 s apart, Hyrule
Field, Link standing) differ only where grass is: rocks, a tree and hills match to JPEG noise, with no
shift. No camera jitter then, and no extra draws (mesh draws a frame follow the place: 15 in the fast
windows, 90 in the slow ones): the game's wind sway, seen at 30 to 80 ms a frame of uneven length.

### EVT192 (12-15)

**Change.** `gpu_mesh_thin` (new, [engine switches](../../docs/engine-switches.md)): the listed mesh
shaders draw one of every n of their mesh workgroups. The runtime gives 256 / n in mesh parameter 7
and the mesh wrapper (`tools/shaders/o2n_mesh.py`) runs the body only where a hash of the workgroup
(its task and its number among the task's) falls under it; the others draw nothing. A shader and its
depth twin, found by equal vertex counts in EVT188 to EVT191's logs, get the same n, or the pre-pass
would leave holes. Rain 1 in 4 (3fa631a8 + a667b8bb); rain effects and shadows 1 in 3 (acf47e25,
d4171cf9, e8c66728, a8df4b43, 3500af98); leaves and plants 1 in 2 (fed302d7 + d98076e4, edeefae4 +
a934ed1a, 066f5daf). Shaders that draw large surfaces (millions of pixels: a203347b, 3a6340a0,
fed01393) are not listed. n is in game.ini, so it changes without a new pack.

The 12 modules were built by the recipe of the card's (EVT178/179: the full build's jobs, the
translated GLSL of `o2n-full/mesh-out`, the EVT172 uam, the profile's register caps and probe
list): with the wrapper of the last commit it gave the card's 12 modules byte for byte, then the new
wrapper. Registers did not change; local memory stayed or shrank. The hash takes shifts and xors
only, so the barrier hazard check reads every instruction (46,645, none found).

**Result.** Not played: the player asked for harder cuts first (EVT193).

### EVT193 (12-15)

**Change.** The player: less pretty and steadier, play matters most now. No rain drops (the rain
mesh 3fa631a86435d3e8 and its twin a667b8bba94befa2, 17 ms a frame in EVT191's rain), no
acf47e2515a2aad1 (157,000 vertices for 4,300 pixels, seen only in the rain), and no shadows from the
four mesh shaders that draw only into shadow maps (a8df4b43 the leaves', 3500af98, d4171cf9,
e8c66728): `gpu_skip`, 20 keys now. Leaves and plants go from 1 in 2 to 1 in 3 (`gpu_mesh_thin`),
and three more heavy plant shaders with no twin in the logs (f81c2abf8d1249a9, 6a1ceebb6cff56dd,
e842ebc3779d1d1a) draw 1 in 2: their modules were rebuilt the way EVT192's were, the old wrapper
first giving the card's byte for byte, with no register or local memory change and no barrier
hazard (4,941 instructions).

**Result.** Handheld, texture_size 128, fourth_core on. Up to 60 fps in the desert by the Spirit
Temple, 17 to 48 ms a frame over the log's windows, but important things were no longer drawn and
the plants looked worse. Two mistakes in the lists: d4171cf9 and e8c66728 draw into the scene's
own 569x320 depth as well as into the shadow map, so they are not shadows only; f81c2abf draws in
the main pass with five pixel shaders (materials) and e842ebc3 with one of its own, so they are
object shaders, not plants, and drawing half their workgroups left half of those objects out.
Taking a pass's target and size from the log's per-shader lines first would have shown it.

### EVT194 (12-15)

**Change.** Back to what is surely rain, plants or a shadow map. `gpu_skip`: the rain drops
(3fa631a8 + a667b8bb), acf47e25 (rain only) and the two mesh shaders that draw only into the
1000x1000 shadow map (a8df4b43, 6a1ceebb). `gpu_mesh_thin = 2`: the leaves and plants with their
twins (fed302d7 + d98076e4, edeefae4 + a934ed1a) and 066f5daf with its 284x160 depth pass
3500af98. d4171cf9, e8c66728, f81c2abf and e842ebc3 draw everything again. Same fix pack as
EVT193: a rebuilt module with no `gpu_mesh_thin` line draws all its workgroups.

**Result.** Handheld, texture_size 128, fourth_core on. The desert is fine now (16.6 to 17.5 ms
a frame, the 60 fps limit, over four windows); 28 to 41 ms elsewhere. Kakariko stays slow: 55 to
63 ms a frame, 57 to 61 ms of it on the GPU, and the plants looked wrong. In two prints 0.2 s apart
with Link standing still, different tufts are drawn: which workgroups `gpu_mesh_thin` keeps follows
the task workgroups' order, and that order changes from frame to frame. Drawn 1 in 2, the four
plant shaders still took 10 to 12 ms a frame in Kakariko (fed302d7 4 ms, edeefae4 2.5,
a934ed1a 2 to 2.7, d98076e4 1.2 to 2.2); the rest is the town itself, many small draws of 1 to 2 ms.

### EVT195 (12-15)

**Change.** No plants: fed302d7 + d98076e4 and edeefae4 + a934ed1a join `gpu_skip`, which keeps
the rain drops, acf47e25 and the two shadow-map-only mesh shaders out as in EVT194.
`gpu_mesh_thin` is not used any more; 066f5daf and 3500af98 (the 284x160 pass) draw everything
again. Same fix pack as EVT193.

**Result.** No plants anywhere, and the player finds it a fair cut for play. The desert keeps
the 60 fps limit; Kakariko went from 55 to 63 ms a frame to 49 to 52 (GPU busy 48.6 to 51.4 ms).
Where those go, by pass: the two main scene passes take 31 ms with about 1,150 draws each (the
town's houses, walls, people and objects; 175 and 54 shader pairs), the shadow maps about 3 ms,
transparencies and effects about 3, clears and copies 3 to 5. The terrain's mesh shader
(101ecb32) shows 6 ms a frame, but its pixel shader is tiny (91 lines, 2 texture reads) and all
the mesh draws drawn alone take 2.6 ms a frame together: the 6 ms is mostly queue 1 waiting there.
Queue 1 was held 10.9 ms a frame at waits, 9.3 of them for queue 2, the compute queue (the GPU runs
one queue at a time). EVT180's timed frame had about 13 ms of compute there: light lists 2.7, an
unnamed 64x64 dispatch (292c4efd) 3.3 plus four after it 1.9, fog 2.4, six small 32x32 ones 1.4.
Few shaders draw only into the shadow maps (1 ms in Kakariko): the others draw the scene as well.

### EVT196 (12-15)

**Change.** `gpu_skip_shadow` (new, [engine switches](../../docs/engine-switches.md)): every draw
and mesh draw into a depth-only render target that is square and 512 pixels or more on a side is
left out. Those are Zelda's shadow maps (1000x1000, 1600x1600, 512 to 518); its 256x144 and
284x160 depth passes are not square and stay. The game's clears still run, so nothing is in shadow.
For the next cut, the player holds the D-pad's left and down in Kakariko: that frame is timed with
every queue's work (`gpu_queue_times` is on), which names what the compute queue spends there.

**Result.** Cut too much: water, trees and more went missing. About 100 draws a frame were left
out. Only the 1000x1000 targets (depth format 0x32, 125 draws with the leaves' shadow shaders
EVT194 had already left out) are shadow maps; the square 1600x1600 and 512 to 518 targets have
another format (0x34, as the 256x144 and 284x160 depth passes) and take large surfaces such as the
terrain's (3a6340a0, a203347b), likely depth seen from above that the water and the trees read.
No frame was timed with the D-pad in this run.

### EVT197 (12-15)

**Change.** `gpu_skip_shadow` takes the sizes of the square depth-only targets to leave out (up to
4; `on` keeps meaning 512 or more). The profile gives `1000`: only the shadow maps, about 1.3 ms a
frame in Kakariko (EVT195).

**Result.** Not tested yet.

### EVT198 (12-16)

**Change.** The output picture goes from 1280x720 to 1024x576 and the 3D's largest size from
1280x720 to 960x540 (`patches/50-output-720p.ini`: the output at main+0x1202ee0/e4 and its copy at
main+0x31f39f4/f8; the float constants at main+0xe8303c/44 and the base copy at main+0x31f3a00/04).
The runtime stretches the picture to the screen. Donkey Kong Bananza's upstream profile runs
smoothly at 1024x576 with its scene down to 960x540, through its `scene_size` lines and NDSR rate
hook; Zelda has neither its renderer size getters nor that controller, so these sizes are the
nearest knobs. Up to EVT197 the game drew its scene at 569x320 inside the 1280x720 targets. The
questions: does the scene follow the smaller sizes down, what does that give in fps, and does the
picture still fill the screen. Only the profile changed: no new runtime, title or shader pack.

**Result.** The console run (frames 1-4216, handheld, GPU at 614 MHz): the scene followed the smaller size
down, 427x240 in every summary after the first (569x320 up to EVT197). It did not get faster in
play: 32 to 52 ms between presents in the busy summaries, with the GPU busy 22 to 43 ms a frame,
as before. The mesh shaders alone took about 10 ms a frame (7821 batched mesh draws at 471 us and
3616 alone at 240 us in the last summary's 452 frames). Zelda's GPU time goes to work that does
not follow the pixels (emulated mesh shaders, the light lists and fog volumes in compute, vertex
work), as WhiteCoreWebUI's test at 285x160 showed in #1; Bananza's does.

### EVT199 (12-16)

**Change.** The runtime notes its own used memory (GetInfo 7 and 22) right before the game's
modules load, and lazy memory leaves it out of the used and total memory the game is told
(`o2n_gate_note_own_use` and `less_own` in `src/runtime/gate.c`, from WhiteCoreWebUI's
switch1-4gb fork, 2e96055). The game then sees only its own use, as on a Switch 2; the free
memory it is told stays the same. `memory_used_trim_mib` goes back to 0: with the fixed 8 MiB,
any growth of the runtime before the game sizes its heap could stop the boot again (WhiteCoreWebUI
needed 64 with his own changes). The sizes stay as in EVT198.

**Result.** Not tested yet.

### EVT200 (12-16)

**Change.** Two things, in the profile only (no new runtime, title or shader pack):
- The leaves and plants are drawn again (fed302d7 + d98076e4, edeefae4 + a934ed1a, left out
  since EVT195): the trees were bare without them. The rain, acf47e25, the grass of EVT183 and
  the shadow-map-only mesh shaders stay out.
- The Object detail row (new, `asm/80-object-detail.s`): Game's choice, Lower (default) or
  Lowest. Models take their coarser levels from half or a quarter of the distance: the start
  distance coefficient of each model (LodStartDistCoefForConsole, +0x44 of its model info) is
  scaled where the game's eight inlined level picks read it. The sites are those of Hookshot's
  Object detail slider (`nx2/oot_gfx.py`, from hotoni's Graphics-Menu), which raises it for more
  detail; their words match this dump. The distance where a model reaches its last level is left
  alone, so nothing is hidden sooner.

Why not the depth prepass. The frame's passes (EVT198's log): the prepass draws about 960 draws
into the scene's depth (3305) with depth written; the game copies that depth (3931) for the colour
pass, which repeats the draws with an equal test and no depth write. Between the two, the light
volumes and shadow masks test against 3305 (the 0x25 target), the 213x120 and 106x60 passes
read it, and after the colour pass the transparencies test and write 3305 again. Without the
prepass all of those read an empty depth, and the equal test is what keeps out the geometry
that EVT144's `lequal` drew as black boxes. Its depth-only draws (vertex shader ab00a715 with
the empty pixel shader 00ce4088, and the mesh shaders with ea1bf96b) took about 5.6 ms of
EVT198's timed frame.

**Result.** The trees are back, and the player found it still slow. Handheld on battery (GPU at
614 MHz), Object detail at Lower: from frame 1801 to 14994 one place held 78 to 80 ms a frame, the
GPU busy 78 ms. In its timed frames the colour pass took 36 ms and the depth prepass 24, with
1100 draws each; the mesh draws 32 ms of it. The leaves and plants drawn again are 19 ms a frame:
fed302d7 7.2 ms and its depth twin d98076e4 5.5 (115,000 vertices each), edeefae4 4.4 and
a934ed1a 2.3 (101,000 each). They are the foliage system's, not models with levels, so Object
detail does not reach them; the terrain's mesh draw (101ecb32) showed 7.4 ms for 1248 vertices.
Next: the foliage distance and grass density of hotoni's Graphics-Menu (Hookshot's
`host/oot_gfx.c`: the foliage parameters' eight floats at +0x38 and the grass density at +0x68).

The same place (Kakariko, as the five runs before) with Object detail at Lowest: 34 to 48 ms a
frame over the windows (GPU busy 35 to 50), against 78 to 80 at Lower. In the timed frames each
scene pass had about 600 draws (1100 at Lower) and the leaves' mesh draw 46,600 vertices (115,000),
the plants' 23,800 (101,000). The camera was not still this time, so part of it may be the view.

### EVT201 (12-16)

**Change.** The Foliage distance row (`patches/85-foliage-distance.ini`, plain patches): Game's
choice, Half (default) or Quarter. The foliage's LOD setting (game__foliage__ResLodSetting, eight
floats at +0x38..+0x54: Dist_LowTree and the other distances of trees, leaves, ornaments and
undergrowth) gets its defaults from its constructor (main+0xfea770), as move-wide immediates
(135, 40, 30, 35, 40, 60, 10, 45); the patches lower each immediate's exponent. A scene's foliage
file (Foliage/ResFoliageScene in Pack/Foliage.pack.zs) may set some of them in LodSetting and
LodSetting_hh; Kakariko's sets none, so these are its distances. Kokiri Forest's own handheld
setting (with HandheldAggressive) is about half of them already; Graveyard, Hyrule Castle and the
Zora places set their own too, which stay. These are the objects Hookshot's Foliage distance slider
scales every frame (host/oot_gfx.c, from hotoni's Graphics-Menu); there the defaults are enough.

**Result.** Kakariko, handheld on battery, Object detail at Lowest and Foliage distance at Quarter
(Half had felt slow): 63 to 100 ms a frame. The colour pass 26.6 ms (14 of it mesh draws), the
prepass 12.5. The plants (edeefae4 + a934ed1a) still drew 79,000 vertices each, 8.5 ms a frame;
the leaves 41,600. In the player's two prints the canal by the windmill has no water and the tree
before the windmill has no leaves. The water came back with Object detail at Lower (EVT200), so
Lowest most likely takes some models to a level that draws nothing; the tree may be either row.
Use Lower and Game's choice until that is sorted out.

### EVT202 (12-16)

**Change.** The plants and ivy (edeefae4 + a934ed1a) are left out again; the trees' leaves stay.
Foliage distance defaults to Game's choice. Profile only.

**Result.** Not tested yet.

### EVT203 (12-16)

**Change.** The vertex and pixel shaders with raw memory reads get the mesh shaders' `flat_raw`
(EVT172) over EVT164's `compact_raw`: their loads go out without waiting on the test of the one
before. New tool, `tools/shaders/o2n_rawflat.py`: it rebuilds them from a work dir into a fix pack
over the card's. 119 of the shaders Kakariko loads (69 vertex, 50 pixel) were on the card for the
run; the tool also takes a 120th that the run's list missed (5ad65c0e, pixel). Their entries: 13.0
MB down to 11.7 MB. Same runtime (EVT199 NSP), same profile.

**Result**, on battery, Kakariko: the picture is as before. The rebuilt shaders' vertices cost 0.17
to 0.22 us each, 0.25 to 0.26 before, in every window of the log: 3.5 to 5 ms of a 60 to 80 ms
frame. Not felt in play. The waits were part of their cost; most of it is the reads themselves and
the rest of the frame.

### EVT204 (12-16)

**Before.** A third-party package of this profile went around (EVT189's files, the game's own
data, and a launcher of its own). The player ran it docked, then the same files with this fork's
runtime (EVT199) instead of the package's. Both runs went from Hyrule Field to the market, its
pot rooms and its crowded square. The GPU ran at 922 MHz.

| Docked, the package's files | Package's runtime | This fork's runtime |
|---|---|---|
| GPU in the heavy stretches, ms a frame | 38 to 48 (70 at the end) | 40 to 44 (53 once) |
| Most frames | 34 to 67 ms (15 to 29 fps) | 34 to 67 ms (15 to 29 fps) |
| Frames of 1 s or more | 13 | 10 |

The same speed: what felt better than the battery runs was the dock. The package's game.ini had
one patch of its own, an adaptive frame rate (below). The stops came from shaders read in play,
from scene changes and from GPU blocks. In the long frames of the second run, shader loads took 8
of 32 s, in bursts of 200 to 400 shaders in one frame (about 1 s) on reaching a new place. The
shader prefetch had read 3244 shaders ahead and dropped 2666 of them unused: it keeps 512 at most.

**Change.**

- `shader_prefetch_mib = 64`: the prefetch keeps up to 4096 shaders and 64 MiB, the most.
- A Frame rate row in the settings app (`patches/90-adaptive-fps.ini`), on by default as in those
  runs: the game paces itself at 60, 30 or 20 fps from its frame times.

**Result.** Not tested yet.

### EVT206 (12-19)

**Before.** EVT205 (fork main a08416e: upstream v0.1.6.1, WhiteCoreWebUI's earlier fixes, the
Volumetric fog, Tree leaves, 30 FPS logic and Texture memory rows) stopped at boot when the card
had only the RomFS image (`romfs.o2n-image`, no `romfs` folder), and drew no plants when the card's
shader packs were a third-party package's, which lacks this fork's mesh shaders. The first is fixed
in the runtime (da565fd); the second needs this fork's `shaders.fix.pack`.

**Change.** WhiteCoreWebUI's fork PRs #15 to #20, each tested on a Switch 1 by him:

- #15: render targets with an empty colour slot in the middle keep their later slots (Hi-Z max
  depth pass; the fog's square cutouts in Kokiri go away).
- #16: on a scene load that drains the memory reserve, GPU blocks wait for memory to be reclaimed
  instead of failing (deko3d 0x767).
- #18: the memory packer's slots for the game's own memory come in 32 KiB pieces, so they still fit
  in a fragmented runtime heap late in a session.
- #19: texture mip levels cut by `texture_size` give back their 4 KiB pages too.
- #17 and #20 are shader build options (`--fast`/`--flat-raw` for vertex, pixel and compute
  shaders; one light probe instead of eight in 772 vertex shaders). They take effect only in a
  rebuilt `shaders.fix.pack`.

**Result.** Not tested yet.

### EVT207 (12-19)

**Before.** EVT206 on battery with `texture_size = full` ran much better, but many textures were
still wrong. Its log: 8121 Switch 2 tiled CPU textures noted, 4095 waiting and 3126 pushed out of
the runtime's list of 4096 (`dropped (list full)`); at `texture_size = 512`, 1105 pushed out; at
128 (EVT203), none. A texture pushed out is not converted when the game writes it again.

**Change.** The list holds 16384 textures (`RAW_MAX` in nvn.c; 2 MiB of runtime memory).

**Result.** Not tested yet.

### Resolution floor and Fog density rows (12-19, no run yet)

**Before.** The runtime's scene size lines of EVT206 and EVT207 (handheld, on battery) gave
427x240 in nearly every frame, 720x405 in a few at the start: the game's dynamic resolution sat at
its floor. The runtime's own render size and dynamic resolution do nothing for Zelda, whose
profile has no `scene_size` sites. BakedMountain92 asked for fog density presets in fork issue
#11 (the fog too heavy in handheld; the row had only On and Off).

**What the game does.** Its dynamic resolution is RomFS data read by a controller in main. In
`System/GameGraphics/ModelSceneExtensionParam/Default` (Pack/Bootup), `DynamicResolutionParam`
has two palettes of levels (ResolutionReduceScale by Priority), chosen by `ResolutionParam`'s
ResolutionLevelPaletteType: 0.75, 0.71112, 0.66667, 0.62223, 0.58334, 0.53334, 0.5 and 0.4445
for the 1920x1080 base (LoadThreshold 108, ReduceCounterMax 3, IncreaseCounterMax 30), on down
to 0.37223 and 0.33334 for 2560x1440 (95, 2, 30). The share applies to the 3D's largest size
(960x540 since EVT198): 720x405 to 427x240, as logged. main+0x31c3b30 loads the palette into a
list of at most 16 levels when the mode changes and at start; each frame main+0x8065e0 estimates
the GPU cost of each level and picks the largest share that fits under the budget, else the last
level. On a Switch 1 that is always the last. Scene sites would not fit: the runtime's dynamic
resolution needs a live scene size, a floor built in code or a frame budget in code, and Zelda
has its floor and budget in data. So the row is plain patches on the controller.

The fog's two layers are filled each frame by main+0x3ba300 from the environment's blended
parameters (getter main+0x3ba5b0, ids from the game's list: 32 VolumeFog_NearDensity, 35
VolumeFog_FarDensity, 123 VolumeFog_DensityScale). The palettes set them, VFDensityScale1/2 from
0.1 to 2.0 in some places. Where the GPU reads them was not traced.

**Change.** Two rows, game's choice by default:

- Resolution floor (`patches/55-resolution-floor.ini`): the controller loads only the first 6, 3
  or 1 levels (the list's capacity at main+0x31c3cc0 set by a mov): floor 512x288, 640x360, or a
  fixed 720x405. A fixed 960x540 also loads 1.0 as that one level's share (main+0x31c3cb0), the
  size the game uses with its dynamic resolution off.
- Fog density (`asm/88-fog-density.s`, cave+0x120..0x160): the near and far density of both
  layers times 0.75, 0.5 or 0.25 as main+0x3ba300 stores them (main+0x3ba448 and +0x3ba484).

**Questions for a run.** Does the scene size line follow the floor (512x288, 640x360, 720x405,
960x540), and what does it cost in ms a frame? Does the haze thin out with Fog density, with no
change of colour or light, and does the fog area of a dungeon (VolumeFogAreaParam) thin out too?

**Result.** Not tested yet.

### EVT210's long frames (12-19, no run yet)

**Before.** EVT210, on the official charger with `texture_size = full` and Texture memory at the
game's 2400 MiB, felt full of stops. Its frame pacing windows: 144 frames of 100-200 ms and 60 of
200 ms or more in 2404 frames (EVT208, `texture_size = 512` and 1024 MiB: 94 and 43 in 6358). The
long-frame lines (16 a window at most) give 102 frames of 100 ms or more, 24.9 s in all:

| Led by | Frames | Frame time | What the time was |
|---|---|---|---|
| pool range | 31 | 10.5 s | making GPU blocks: 6.9 s of 6.9 |
| texture init | 30 | 6.0 s | making GPU blocks: 3.9 s of 3.7 |
| submit | 26 | 3.9 s | 2.3 s of submits, 0.7 s of it blocks and 0.4 shader loads |
| a quiet service thread | 15 | 4.5 s | not in the counters (below) |

- Making a GPU block is mostly waiting. Free memory sat under the 128 MiB kept for the game (118
  MiB at the median of the reclaim lines; EVT208 219), so a new block first ran the graphics
  thread's own reclaim pass (about 30 ms) and then 100 ms of waits, and then took the memory
  anyway with 4 MiB kept. 205 such maps were logged (23.7 s); the median needed 64 KiB with 114
  MiB free, and the waits gave back some 3 MiB a map. The graphics thread is held meanwhile, so
  the game's threads wait for it: 26.2 s of service-call waits in those frames.
- The quiet frames (frame 1576: 1127 ms, service thread 18 ms, no block, fault or reclaim pause)
  fall in stretches where the game read packed memory back from the card: 1.1 to 3.1 s of card
  reads in the status interval around each, against 1.6 s at the median. The whole run read 197
  MiB back in 8877 reads, 36.9 s, on the game's own threads, and wrote 658 MiB (44.9 s): with
  less than 160 MiB free the card is written in play too (`memory_pack_card_below`). The three
  log writes of 1.0 to 2.6 s fell in those stretches. The counters did not cover card reads per
  frame, so this is the likely cause, not a measured one.
- Card traffic follows the free memory, which follows the settings. Card reads per 1000 frames:
  EVT208 (512, 1024 MiB) 4.4 s, EVT208c (full, 1024 MiB) 9.9 s, EVT209 (full, game's) 10.1 s,
  EVT210 15.4 s. EVT208 and EVT208c ran the same build, the texture size the only change: 21.6
  and 44.0 frames of 100 ms or more per 1000.

**Change.**

- `gpu_map_quick = on` (off since EVT184, where it gave nothing to frames that waited for the GPU):
  a block of at most 32 MiB that leaves 4 MiB free is made at once. 200 of EVT210's 205 slow maps
  were such.
- The long-frame lines get one more: packed chunks restored, card reads (count, time, the
  longest), card writes, GPU maps that waited for the headroom, and the supervisor's log writes
  and reclaim passes. The window summary gets the same per frame.
- While a thread waits for memory, the supervisor writes the log every 0.5 s instead of every 5
  ms round; a log write of 0.5 s or more gets a line that splits writes from the fsync.

**Questions for a run.** Do the "making N GPU blocks took" times of long frames fall to a few
ms, and the end line "small GPU maps made at once (gpu_map_quick)" count most maps? Does the
memory still hold through a warp (no "no room to map" error, no crash for want of memory)? In the
quiet long frames, does the new "waits no service call shows" line give card reads that fill the
frame? For comparison, the same route with `texture_size = 512` or Texture memory 1024 MiB.

**Result.** Not tested yet.

### Burst packing by what it costs (12-19, no run yet)

**Before.** EVT210c (gpu_map_quick on, Texture memory 1024) sat near 101 MiB free at the median,
and the game budget keeps it there, so the fixed edge of 96 MiB started a burst again and again:
204 burst stages packed 1985 MiB in 46 s, 200 of them for low free memory alone and one for a
fast fall. 24305 of 42888 packed chunks came back by touch, 9138 card reads took 56.8 s on the
threads that touched them, and the replay of a submit took 900 to 1326 ns a record in those
windows against 370 in a window without bursts.

**Change.** `memory_pack_burst = auto`, the profile's default now (`on`, `urgent` and `off` stay).
A failed map, a fast fall and the minute after a failed map get the full burst, as with `on`. For
less than 96 MiB free alone the runtime looks at the last windows of 10 s: while 40% or more of
the chunks packed come back within 30 s, or card reads take 15% of the time, there is no burst
and the steady packing waits 10 s, not 5, for a chunk to be cold; two calm windows (under 20% and
5%) end that. Otherwise the burst is gentle: the usual ages and back-offs, up to 160 MiB free,
at the background passes' low priority down to 64 MiB free. The card's copies go by
`memory_pack_card_below` there, not by the scene-load limits (384 MiB). The rules are in
`o2n/packpolicy.h`, tested on the host. Also: sdftp.py copied `memory_pack_burst` only as on or
off, and refused `urgent`.

**Questions for a run.** Read the `memory packing policy:` lines (every 10 s with activity):
calm or thrash, churn, card reads and their ms, burst ticks by kind (failed maps, fast falls,
full, gentle with MiB, held back). Against EVT210c: fewer card reads and restores in the frame
pacing windows, fewer hitch frames, replay ns a record nearer 370; and no more failed maps
(`memory: a map found no memory` lines, OOM waits) or longer warps than before. The end-of-run
`burst ticks by cause` line has the totals.

**Result.** Not tested yet.

### Memory census and shader code blocks at 0 MiB free (12-20, no run yet)

**Before.** EVT218 (battery, Temple of Time, Hyrule Field, Lon Lon Ranch, Texture memory 1024,
texture_size 512) sat at 0-4 MiB free from frame ~6680 on and ended in a failed
MapPhysicalMemory. At frame ~6984: process 3284 of 3285 MiB; lazy heap 2112 MiB mapped (1861 in
pools: 129 858, 2012 213, 2066 78, 13 77; 256 outside pools), 365 MiB of it packed; the game's
own memory 579 MiB in memory (252 in pools), 524 MiB packed; GPU arena 192 MiB (184 in use);
runtime heap 78 of 80 MiB; pack store 57 MiB. Pool 129 ended at 1056 MiB mapped, 1054 MiB of it
under GPU window blocks, which neither packing nor give-backs can take. texture_size had left
out 329 MiB of larger levels in all and given back 15. Shader code blocks 8 and 9 were made in
loads in 2004 and 2969 ms: a burst of 196 loads in one frame filled block 7 before a present saw
it half full, and the load's own block waited for reclaim passes.

**Change.**

- `shader_code_ahead = on` (new default) keeps one code block made ahead at all times; `half` is
  EVT217's rule. `shader_code_small = on` (new): a load with none made ahead takes a block from
  the GPU arena's room without waiting, a whole one or a smaller one down to 256 KiB, before the
  way that waits (o2n/codeblk.h, tested on the host).
- Census lines (counts only): `memory: GPU window blocks at present N` (window MiB that no live
  texture and no buffer uses, and how much of it is mapped), the `texture_size` line's MiB of live
  textures' left-out levels kept mapped under windows, and `memory: GPU arena` (code blocks,
  mesh and command rings, how code blocks were made).
- `gpu_queue_scratch_kib` (default 0, unchanged): caps the first queue's 16 MiB of scratch; the
  shader lines now give the most scratch any loaded graphics and compute shader needed.

**Questions for a run.** Any `shader code block ... made in a load in` over a few ms? Does
`memory: GPU window blocks` show tens of MiB without a live texture in pool 129 (then reaping
windows is worth building)? How many MiB of left-out levels stay under windows? What do
`graphics scratch at most` and `compute` reach after a long run (below 0x2000 both:
`gpu_queue_scratch_kib = 8` saves 14 MiB)?

**Result.** Not tested yet.

### EVT224 (12-22)

**Change.** The profile sets `gpu_barrier_l2 = on` and `gpu_l2_wait = lists`: every game barrier
that invalidates texture or shader caches waits for the GPU and flushes the L2, and the wait comes
at list ends and lone fences too. EVT221 to EVT223 are on perf/hitch and zelda/next2; this one is on
main alone, so the number follows theirs.

**Why.** A tester's bisect at Lake Hylia (fork issue comment 7927797298; Switch 1 with sys-clk at
CPU 1785 MHz, GPU 922 MHz and memory 1600 MHz, on the charger; child save, by day), one key at a
time from the old game.ini: `gpu_self_read` alone, `gpu_barrier_l2 = on` alone and `gpu_l2_wait`
alone all left the neon lines on the water and their bloom; `on` with `lists` took them away. On
perf/hitch the flush after the light grid shader only (`compute c109d8aafce9a7f3`, fix/neon-l2) left
them too, so it is not that one dispatch's hand-over alone.

**Cost.** In the bisect 22.7 fps down to 17.6 (82 to 94 such barriers a frame on queue 1). At the
same spot with the adult save the GPU took 57 to 69 ms a frame with both keys against 61 to 63 ms
with neither: the scene's own change was larger than the flushes.

**Result.** Console (perf/hitch merged into the fork, same keys, adult save): the neon lines and
their bloom are gone at Lake Hylia; GPU 65 to 66 ms a frame with every vegetation row On, 46 ms with
them Off (21 fps at the lake on the charger).

### EVT220 (12-20)

**Change.** The pack store's card file is a log: writes take the slots at a write head, one after
the other, in runs of up to 512 KiB (2 MiB while a scene loads), gathered from anywhere in the
store; chunks packed together sit together; a blob over two pages whose copies follow each other
is one read; chunks that came back within 30 s of packing go to warm pages, written and dropped
last (memory_pack_card_layout = log, memory_pack_card_warm = on). New "memory pack churn:" line.

EVT219 (3317 frames): 650 of 726 MiB of store writes were made while scenes loaded, none ahead of
need; late writes of 64-110 KiB at scattered offsets ran at 3.6-9 MiB/s against 23-32 MiB/s for
2 MiB writes. EVT219 long run (8232 frames, a fight in Hyrule Field at f7000-7983): 0-5 MiB free,
167 chunks a second came back within 30 s of packing, 64 card reads a second.

**Result.** Console, battery (3147 frames, a fight in Hyrule Field): 29.6 frames of 100 ms or
more per 1000 (EVT219: 26.5 short run, 58.5 long run), 8.6 of 250 ms, 1.9 of 1000 ms. The player
found fights better. The worst frame, 8770 ms at f2286, was a scene load (texture init 5454 ms,
636 shader loads, 1241 packed chunks restored, 399 card reads in 932 ms). The store wrote 2 MiB
in 16 writes of 64 pieces per 5 s; reads behind a store piece 17-39 ms at most. The churn line
put 63-120 MiB of the working set out of memory around that load, then 13-44 MiB.

### EVT219 (12-20)

**Change.** The log goes out in batches (a write every 2 s, an fsync every 5 s) on the pack
store's own fs session; core-mask lines rate-limited; an "SD card:" status line every 5 s.

EVT217 (Texture memory 768, battery): of 21 frames with 400 ms or more of SD reads, 14 began
behind a pack store write and the other 7 all fell inside a log write (the log was written and
fsynced every 100 ms); one log write of 104 KiB took 5151 ms. EVT218 (2625 frames): no shader code
block made in a load took more than 3 ms (EVT217: 2004 and 2969 ms).

**Result.** Console, battery, Texture memory 768, Hyrule Field and Lon Lon Ranch (3317 frames):
frames of 100 ms or more 26.5 per 1000 (EVT218: 36.9, EVT217: 39.0), 6 of 1 s or more, worst 2669 ms.
The log wrote 407 KiB in 5 writes and 1 fsync per 5 s; no slow read fell behind a log write. The
1 s frames left were all at the arrival in Hyrule Field (f1970-1983: 440 and 377 new shaders, and
up to 605 packed-memory reads a frame) but one (f2683, 18 packed reads in 1244 ms). The pack store
wrote 721 MiB, all with memory short; 213 MiB were read back.

### EVT218 (12-20)

**Change.** Shader code blocks without the wait (one block always made ahead; a load with none
ready takes a smaller one from the GPU arena's room); window, arena and left-out-level census
lines; gpu_queue_scratch_kib (off by default); grass shadows default to Off.

EVT217 on the console (Temple of Time, Hyrule Field, Lon Lon Ranch, battery): free memory at 0-4
MiB from the field on; shader code blocks 8 and 9 were made in loads in 2004 and 2969 ms; frames
of 1 s or more: 21 in 8005 frames. Pool 129 (Texture memory 1024: 1056 MiB) was filled to the top
and 1054 MiB of it lay under 2 MiB window blocks (EVT215), so none of it could be packed or given
back (EVT210c, one block per texture: 73 MiB given back).

**Result.** Not tested yet.

### EVT217 (12-20)

**Change.** Shader lists written by the supervisor instead of the graphics service thread;
pack-store writes in 512 KiB pieces that wait for card reads in flight
(memory_pack_card_piece_kib); the next shader code block made ahead at a present
(shader_code_ahead); new shader loads timed by phase, and card reads behind store writes counted.

**Result.** Not tested yet.

### Fix pack 209a-hoist on EVT216 (12-20)

**Change.** The card's fixpack209a with 32 mesh shaders rebuilt with `--hoist` (o2n_hoist.py):
same registers, spill bytes a thread 17,920 -> 10,400 in all; the grass 3fa631a8 688 -> 112.
13 of the 45 shaders hoist kept came out worse than the card's with today's toolchain and were
left as they were (toolchain drift since fixpack209a; look into it before a whole-pack rebuild).

**Result.** On battery, Temple of Time then Hyrule Field, 4163 frames: the grass ran at 6.9-7.5 us
a workgroup against 8.2-9.1 in EVT216's run (averages 7.13 against 8.47, -16%), about 1.5 ms a
frame at ~1150 workgroups. No visual change reported. Hitches were dominated by the scene
arrivals (502 shader loads in 1319 ms with only 66 ms reading; 269 in 1142 ms), so this short run
does not compare with EVT216's long one on that count.

### EVT216 (12-20)

**Change.** EVT215's texture blocks plus the first mesh pass: gpu_mesh_cond_ind = alternate
(indirect mesh draws without a task follow the game's condition), gpu_mesh_batch_ind = alternate,
gpu_mesh_empty_skip = on, and mesh cost lines a frame and by shader. If a mesh draw faults, set
gpu_mesh_batch_ind back to off first.

**Result.** Into the Spirit Temple and around it, 10868 frames on battery: no crash, no hang.
nvdrv's free memory held at about 10.4 MiB (lowest 10383 KiB), 0 refusals; texture blocks of
their own 9 live of 139 made, 130 gone with their textures. Frames of 100 ms or more: 16.7 per
1000 frames (EVT210c 39.0, 210d 31.9); 48 of 250 ms or more, 8 of 1 s or more (worst 2610 ms).
The worst ones are SD card reads: single packed-chunk reads of 650-1080 ms and 2 shader loads
of 484 ms, while card writes ran, and 565-576 shader loads at a scene arrival. Mesh switches:
gpu_mesh_batch_ind on cost more in 2 of 3 paired summaries (32.3 vs 30.7, 31.0 vs 24.2, 16.3 vs
20.2 ms of mesh GPU time a frame; batched indirect draws ran ~7x the workgroups, their worst-case
room), so it is off now; gpu_mesh_cond_ind held back 330 and 2401 draws in two summaries, no
fault, so it is on. The grass 3fa631a8 (128 registers, 688 local bytes) took 6.3 ms a frame in
Hyrule Field.

### EVT215 (12-19)

**Change.** Only textures with levels left out get a block of their own; the rest share their
2 MiB window's block. Blocks are freed in uncached pools too. Refusal floors by purpose: textures
below 4.5 MiB free, pools and buffers below 3 MiB, a queue's ring and spill slices only at the
1 MiB stop.

**Result.** Not tested yet.

### EVT214 (12-19)

**Change.** Texture blocks of their own (texture_size) go with their textures, and new nvmap
handles and GPU mappings are refused before nvdrv's 24 MiB runs out (o2n/nvroom.h);
`memory_pack_burst = on` again.

**Result.** The console stayed up, but the game hung on a black screen after the Spirit Temple's
loading screen. No texture block was ever freed (5421 live of 5421 made: the release skipped
uncached pools, and every pool is uncached under gpu_cached_pools uncached), so nvdrv's memory
fell to the 3 MiB floor; 2029 refusals, among them (inferred) a spill slice of queue 2's command
ring, and the graphics service then waited on the GPU for good (the EVT148 deadlock). Runs since
EVT206 with texture_size 512 or 1024 bottomed out at 0.4-8 MiB free, full at 10.8-14 MiB.

### EVT213 (12-19)

**Change.** `memory_pack_burst = auto` is the default: bursts by what packing costs (see "Burst
packing by what it costs" below); Texture memory loses its 512 MiB choice (GPU errors, no gain,
fork issue #11).

**Result.** The console crashed entering the Spirit Temple (child, after an ocarina warp to the
Colossus): the scene went black with white placeholders, then Atmosphère's fatal screen (0x34,
std::abort). nvdrv's memory for the process (24 MiB, GetStatus) fell from 24503 KiB at boot to
85 KiB: one nvmap handle per texture block of its own in pool 129, kept until the pool went, and
the temple's ~2000 more pools on top; the first 0x235c (SharedMemoryTooSmall, nvdrv 0x1000) then
7373 failed deko3d blocks. EVT210c had been at 4308 KiB, close already. `o2n_nv_out_of_memory`
waited for an error word nvdrv never set. Auto packing: in a thrash nearly the whole run (churn
30-70%, card reads up to 52% of a window), no gain.

### EVT212 (12-19)

**Change.** `memory_pack_burst = urgent` (not the profile's default) and burst ticks counted by
cause; frame pacing tells restores on the graphics service thread; rows for the costly model
d1cb997b and the rain mesh acf47e25.

EVT211 on the console (battery): both alias self-tests passed (2D array and 3D); texture 588 is
a 3D BC4 texture and its 128 slice targets are now drawn through the alias, but Lon Lon Ranch's
fence and the ivy stems still show as plain sky (the fence's posts with the sky's gradient), so
588 was not their cause. Model meshlets: Vertex shaders crashed at boot (data abort at o2n+0x36ed0,
lr main+0xa618, far 0x10, before any mesh draw).

**Result.** Not tested yet.

### EVT211 (12-19)

**Change.**

- The BC alias also takes layers of 2D arrays and cube maps, and slices of 3D textures. EVT210
  refused texture 588 128 times as "not a 2D image of one sample": by its pool (0x20000 bytes) it
  is most likely a 64x64x64 BC4 volume the game encodes slice by slice. Boot self-tests for a BC4
  array and a BC4 3D texture.
- Frame pacing lines name the waits no service call shows (packed memory restored, card reads,
  GPU maps waiting for the headroom, supervisor log writes); the supervisor writes the log at most
  every 0.5 s while a thread waits for memory; `gpu_map_quick = on` again.
- Foliage test rows: Grass shadows, Grass, Tall grass and ivy, Distant trees, Plants, Leaf shadows.

EVT210 on the console: the alias self-test passed; the language row worked (pt-BR); Resolution
floor 640x360 held the scene at 640x360; Hyrule Field's ridged ground was gone in a run with
Texture memory 1024 (cause not pinned down); Death Mountain showed as a flat sky-coloured
silhouette and Lon Lon Ranch's fence and the ivy stems as flat cyan. With gpu_map_quick the map
waits went (110 maps at once) but the hitch count stayed: submit bursts of 120+ submits a frame
and memory packing (1985 MiB packed in bursts) remain.

**Result.** Not tested yet.

### EVT210 (12-19)

**Change.**

- Render targets, clears and copies through an uncompressed view of a block-compressed texture
  (the game encodes a 64x64 BC4, texture 588, by drawing 16x16 RGBA16_Uint over it) are drawn
  through an alias of that level instead of being skipped, after a boot self-test. Whether that
  texture is the terrain's, and whether Hyrule Field's ridged ground goes, is for this run.
- Language row in the settings app (`language` in settings.ini, over game.ini's).
- EVT209's charging profiles worked on the console: `handheld_charging_official at boot` with the
  official charger (psm opens in the game process).

**Result.** Not tested yet.

### EVT209 (12-19)

**Change.** Charging profiles as sys-clk has them: `[handheld_charging]`, `[handheld_charging_usb]`
and `[handheld_charging_official]` in settings.ini, with sys-clk's fallback (usb or official, then
charging, then handheld). The runtime reads the charger through psm at boot and at most once a
second after; the settings app offers the new profiles. The card's shader fix pack has the four
foliage mesh shaders the meshsw build had left out (a203347bb7bdbd03, 3a6340a04bf09797,
28f82c129deea140, 58d06e7230b59741): no mesh draw is skipped now, but a white strip shows on Hyrule
Field; the field's ridged ground is older and not from the texture cut (texture_size full too).

**Result.** Not tested yet.

### EVT208 (12-19)

**Change.**

- Settings per mode: settings.ini takes `[handheld]` and `[docked]` sections over the base
  settings, and the settings app edits them ("Settings per mode"). The runtime follows the
  console's real mode: here the Volumetric fog and Tree leaves rows and the fps limit switch live
  on a dock change; Texture memory, texture size and the other patch rows at the next start in
  that mode.
- The ocarina's microphone modes no longer crash (c98ad19), and the Resolution floor and Fog
  density rows (4f29aa2).
- The shader fix pack on the card has WhiteCoreWebUI's fork PRs #17 (`--fast`), #20 (one light
  probe in 772 vertex shaders) and #21 (zero-output pixel shaders: the sky's neon bands).

**Result.** Not tested yet.

## Where this stands (12-16)

The research ideas of this fork are done for now. Kakariko on battery takes 60 ms or more a frame
of GPU time, spread over about a thousand draws a pass and the emulated mesh shaders; no single cut
of EVT183 to EVT204 changed that. What is left, untried:

- Compute shaders with raw memory reads still have EVT164's helpers; EVT203 gave the vertex and
  pixel shaders `flat_raw` (3.5 to 5 ms a frame) and left them out.
- The foliage distances of scenes that set their own (LodSetting_hh in their ResFoliageScene file)
  and the grass density (+0x68 of the foliage object, 50.0) are not reached by EVT201's patches.
- The depth prepass cannot simply go (EVT200's notes).
