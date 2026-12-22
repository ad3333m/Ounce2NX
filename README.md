# Ounce2NX

Ounce2NX runs Switch 2 games natively on a Switch 1, from your own game
dumps. Each game gets its own installable NSP.

The game's code runs directly on the Switch 1. Ounce2NX fills in what the
Switch 1 is missing and converts the game's shaders for its GPU.

## Games (work in progress)

Each game has a profile in `games/`, with a page of its own:

| Game | Page | State |
|---|---|---|
| Pokopia | [games/pokopia](games/pokopia/README.md) | In progress |
| Mario Tennis Fever | [games/mariotennis](games/mariotennis/README.md) | In progress |
| Fast Fusion | [games/fast-fusion](games/fast-fusion/README.md) | In progress |
| Donkey Kong Bananza | [games/bananza](games/bananza/) | Experimental, needs overclocking |
| Mewgenics | [games/mewgenics](games/mewgenics/) | Experimental |
| Zelda: Ocarina of Time | [games/oot-test](games/oot-test/README.md) | Experimental, in this fork: see below |

The desktop app shows experimental games. To hide them, set
**Settings** > **Experimental** to **Hidden**.

## Zelda: Ocarina of Time (this fork)

> **Disclaimer.** This is a personal research project. It does not aim to be
> a faithful copy of the game, and it never will be. Its only goal is to find
> out what a limited piece of hardware can do with extreme optimization and
> heavy cuts to the game's features. Expect missing effects, lower detail and
> a lower frame rate than on a Switch 2.

### Final status (2026-12-22)

This is the best I could get out of a very complex game on very limited hardware. I'm not going to keep improving it. Pull requests are welcome from anyone who wants to try. If this work gets accepted into the original project, the fork will stop existing.

Every fix uncovers the next problem, and the road from here isn't practical. It would take resources I don't have, and even if I had them, it wouldn't make sense: getting further would mean changing the art direction of a beautiful game to fit hardware it was never designed for.

#### Where it stands (Mariko, handheld, battery)
- It boots, plays, saves and holds over long sessions. There's no crash I know of.
- With grass, plants, tall grass, tree leaves and distant trees off and a 512x288 floor, the GPU needs 21–28 ms a frame in the lighter areas at 614 MHz, but Lake Hylia still needs 38–48 ms. Steady mode holds 20 fps; 30 fps needs a faster GPU than the stock clock tool allows.
- The long hitches left are memory: the game's working set doesn't fit, so memory is packed to the SD card and game threads wait for it. At the lake that's hundreds of waits in a single frame.
- The water "neon" artifacts remain.

#### Why Pokopia and Bananza run well and this doesn't
Those games fit the Switch 1: what they keep in memory fits in 4 GB, and their frame fits the GPU's budget with modest cuts. Ocarina of Time misses on both counts, and by a wide margin:
- **GPU:** with full detail, Hyrule Field takes 60–80 ms a frame at 704x396 and 768 MHz, against 16.7 ms for the Switch 2's 60 fps and 33 ms for 30 fps. Turning off every piece of vegetation still leaves 44–49 ms: the base renderer itself (main pass, depth pre-pass, lighting, water, hundreds of small draws) is the cost, and nothing short of rewriting it removes that.
- **Mesh shaders:** the game draws much of its world with mesh shaders, which the Switch 1's Maxwell GPU doesn't have; the runtime emulates them with compute work, at a cost on every frame.
- **Memory:** the game uses 1.7–2.0 GB of its own plus about 1.9 GB in GPU pools that can't be packed, on a console with about 3.2 GB for the game. Everything else competes for what's left, and riding across Hyrule Field streams in another ~300 MB.
- **Hardware gap:** the Switch 2 has about 4–8x the GPU, 3–4x the memory bandwidth, 3x the RAM, and DLSS. The details are in the table below.

Thanks to everyone who tested, especially WhiteCoreWebUI and BakedMountain92. Their reports found more than half of what got fixed.

### How it continues (2026-12-22)

Arthur has stopped working on this game. WhiteCoreWebUI, one of the testers named above, carries
the research on as a collaborator of this repository, with the help of AI assistants. The
disclaimer above still holds: this is research, not a faithful copy of the game.

How the work is split:

- **This repository stays the reference.** Only what has held up on a console comes here, as pull
  requests, one topic each, with the measurements that support it.
- **New work starts in an experimental fork,
  [WhiteCoreWebUI/Ounce2NX](https://github.com/WhiteCoreWebUI/Ounce2NX)** (branch `switch1-4gb`).
  Ideas, diagnostics and half-finished fixes are tried there first and may be dropped again.

The test-by-test record goes on as before:

- **Every build that goes to a console is an EVT**, numbered on from Arthur's. EVT221 to EVT223
  are on his last branches (perf/hitch, zelda/next2); EVT224 is the first build of the
  continuation. The title's version ends with the number (`0.1.170-evt224`).
- **Commits keep his pattern**: the technical change first, then `Zelda: EVTnnn (what it
  changes)` with its entry in [PROGRESS.md](games/oot-test/PROGRESS.md) and the profile, then
  `Zelda: EVTnnn result on the console` once it has run. Each entry says what changed, why, and
  what the console showed, with the numbers. Builds of the experimental fork get their EVT number
  there; a pull request here names the EVT it was tested as.
- **The clocks are part of every result.** Arthur measured on battery at 614 MHz. The tester's
  console is a Switch 1 (Mariko, 4 GB) with sys-clk at CPU 1785 MHz, GPU 922 MHz and memory 1600
  MHz, on the charger, and results from it say so. Overclocking is the user's own choice and risk.

What is being worked on:

- **The water's neon lines are fixed** in the experimental fork (EVT224): two existing switches,
  `gpu_barrier_l2 = on` and `gpu_l2_wait = lists`, found by a bisect on the console. With the
  vegetation rows off, Lake Hylia runs at about 21 fps at 922 MHz. A pull request for the profile
  is next.
- **Memory left behind by earlier scenes.** On a Switch 1 the game's texture heap (pool 129) only
  grows: from the Temple of Time over Castle Town to the Lake Hylia bridge it went from 370 to 750
  MiB, and the bridge then had no memory free and fell to a few fps. Loaded there straight from a
  save, the same bridge has about 130 MiB free and the tester saw about 19 fps. Capping the heap
  does not help (at 640 MiB the game evicts and reloads textures all the time). The plan is to
  have the game drop the textures it only keeps as a cache at the black loading screens between
  scenes.
- **The CPU side of the frame.** In crowded places such as the market the service thread needs
  45 to 60 ms a frame to turn about 2000 of the game's draws into the Switch 1's commands, more
  than the GPU needs for them.

### Earlier status

This fork works toward the Switch 2's Zelda: Ocarina of Time. Status on
2026-12-16 (EVT204):

- **Works:** the game boots, plays its movies, loads saves and plays. The
  menus and the 3D picture are right; `language = pt-BR` in its game.ini
  gives Brazilian Portuguese. Memory holds over long runs; since EVT199 the
  runtime leaves its own memory out of what the game is told (from
  WhiteCoreWebUI's fork), so no fixed trim is needed.
- **Speed:** too slow to enjoy in the heavier places. On battery (GPU at 614
  MHz) temples and the desert reach 20 to 60 fps, but Kakariko takes 60 ms
  or more a frame. The cost is spread over about a thousand draws a pass and
  the emulated mesh shaders, not the pixels: a smaller picture (EVT198) gave
  nothing. The vertex and pixel shaders with raw memory reads save 3.5 to 5
  ms a frame with the mesh shaders' quicker reads (EVT203: a fix pack from
  `tools/shaders/o2n_rawflat.py`), not enough to feel.
- **Cut for speed:** grass, plants and ivy, rain, the 1000x1000 shadow maps;
  fewer lights, fog cells and environment map faces. The trees' leaves are
  drawn. The settings app has Object detail and Foliage distance rows
  (EVT200, EVT201), and a Frame rate row (EVT204: adaptive 20/30/60). Keep
  detail at Lower, as Lowest loses water. Optional rows, off by default:
  Volumetric fog, Fog density, Tree leaves, 30 FPS logic, Texture memory,
  Resolution floor and Model meshlets ([the profile's page](games/oot-test/README.md#optional-rows)). Docked (GPU at 922 MHz), Hyrule
  Field and the market run at 15 to 29 fps.
- **The author's research ideas are done for now.** What is left untried is
  listed at the end of [PROGRESS.md](games/oot-test/PROGRESS.md#where-this-stands-12-16).
  Pull requests are welcome. What could go back upstream, split into small
  PRs: [docs/upstream-prs.md](docs/upstream-prs.md).

### Why it can't match the Switch 2, and what we aim for

The same game at the same quality and 60 fps is out of reach on a Switch 1,
whatever is cut. The hardware gap is too wide:

| | Switch 1 | Switch 2 |
|---|---|---|
| GPU | 256 Maxwell cores, about 0.4 TFLOPS handheld (768 MHz) | 1536 Ampere cores, about 1.7 TFLOPS handheld, 3 TFLOPS docked |
| Memory bandwidth | about 25 GB/s (about 34 GB/s overclocked) | about 68 GB/s handheld, 102 GB/s docked |
| RAM | 4 GB | 12 GB |
| Upscaling | none | DLSS |

What our measurements show (December 2026):

- **GPU:** in Hyrule Field the GPU spends 60 to 80 ms a frame, already at
  about 704x396. 60 fps needs 16.7 ms, so about 75 to 80% of the GPU work
  would have to go. A smaller picture doesn't get there: much of the cost
  is geometry, shadows, the light lists and the fog volumes, which don't
  shrink with the resolution.
- **CPU:** turning the game's GPU commands into the Switch 1's takes 5 to
  25 ms a frame on top of the game itself, more when memory runs low.
- **Memory:** the game and its GPU pools need more than the 4 GB the
  console has, so memory is packed and read back from the SD card. That,
  more than the average frame rate, is what makes it hitch.

Turning off volumetric fog, shadows, plants, bloom and other post effects,
and simplifying the water, gains maybe 1.5 to 2.5 times. Reaching 60 fps
would mean rewriting the game's whole rendering with simpler shaders of our
own, which would be a different-looking game, not this one.

The target was a steady 30 fps in most places, with fewer hitches, and
20 fps in the heaviest areas. Where that ended up is in the final status
above.

More about it:

- [The profile's page](games/oot-test/README.md): the state in detail, how it
  runs on a Switch 1, settings and setup
- [Test by test](games/oot-test/PROGRESS.md): the whole road so far, with
  console screenshots

## What you need

- A Switch 1 on firmware 23.5.0 or newer, with Atmosphère, signature
  patches and an NSP installer
- Your own dump of the game: its `exefs` and `romfs` folders, or a `.nup`
  file
- Optional: your own dumps of the game's DLC
- Your console's keys (`prod.keys`)
- A PC with Linux, or Windows with WSL2
- A way to copy files to the SD card: an FTP app on the Switch, USB, or a
  card reader
- ffmpeg, if you want to re-encode a game's movies

## Getting started on Linux

1. Download `Ounce2NX-x86_64.AppImage` from [Releases](../../releases) and
   start it:

   ```bash
   chmod +x Ounce2NX-x86_64.AppImage
   ./Ounce2NX-x86_64.AppImage
   ```

2. In **Setup**, choose your keys file.
3. In **Console**, choose how to reach the SD card and test the connection.
4. In **Games**, open your game and follow its steps: choose the dump,
   build the title, build the shader pack and the movie pack, copy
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
- File dialogs need zenity: `sudo apt install zenity`. Without it, you type
  the path. A Windows path like `D:\switch\prod.keys` works too.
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
- [docs/engine-switches.md](docs/engine-switches.md): GPU and memory
  switches for a profile
- [docs/romfs.md](docs/romfs.md): preparing a large game's RomFS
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
  fork builds on; the Zelda port also takes the shader packs' unbuffered
  reads and the log's larger buffer from 0.1.4
  ([5afa1fe](https://github.com/traumzip/Ounce2NX/commit/5afa1fe)); since
  EVT180 main is built on 0.1.5, merged whole, and the Zelda profile uses its
  `gpu_skip` diagnostic, extended to mesh draws, to leave out the plants (EVT183)
- [P4rfa1t](https://github.com/P4rfa1t/Ounce2NX): the shader compiler's
  products by negative constants
  ([7749df3](https://github.com/P4rfa1t/Ounce2NX/commit/7749df3b493be0c4cd6a09cf1158491cd26d917b)),
  the exit of shaders that return early
  ([96ed2e9](https://github.com/P4rfa1t/Ounce2NX/commit/96ed2e95316f6f9708768348a3f32314737e07aa)),
  and the idea behind the quicker reads by GPU address in mesh shaders
  ([traumzip/Ounce2NX#60](https://github.com/traumzip/Ounce2NX/pull/60))
- [nmorgowicz](https://github.com/nmorgowicz/Ounce2NX): the same exit fix,
  in the form used here
  ([10db3ac](https://github.com/nmorgowicz/Ounce2NX/commit/10db3ac1bfeb4ff52b1fe8b0212e97b827ad6c77))
- [ad3333m](https://github.com/ad3333m/Ounce2NX): command memory that ends
  past its pool
  ([16b96f3](https://github.com/ad3333m/Ounce2NX/commit/16b96f3158c602ce0ab0befd54eb53b219cd1fc3))
- [WhiteCoreWebUI](https://github.com/WhiteCoreWebUI): Zelda tests on
  another Switch 1 and findings used here: the check of depth-only mesh
  shaders, the mesh shaders missing from the pack, packing at a higher
  priority when memory is short, and the textures left in the Switch 2's
  byte order when the game fills them without a flush (EVT178)
  ([issue #1](https://github.com/arthur-moebios/Ounce2NX/issues/1)); and
  memory brought in for a thread that faults inside a preemption-free
  section, outside the exception, packed memory moved to a file on the
  SD card, and the runtime's own memory left out of what the game is told
  (EVT199)
  ([2e96055](https://github.com/WhiteCoreWebUI/Ounce2NX/commit/2e96055))
- [robbcocco](https://github.com/robbcocco): the IPC buffers a request in
  flight keeps from memory passes
  ([49a13ff](https://github.com/robbcocco/Ounce2NX/commit/49a13ff26f120f213f4c6f9da4fd712e0ca11413))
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
  upscaling, and the edge direction and length formulas of Zelda's resize
  (EVT165)
- [Mesa](https://gitlab.freedesktop.org/mesa/mesa)'s NAK compiler,
  Ryujinx's decoder tables and yuzu's instruction list: the encoding of
  Maxwell's image atomics (EVT165)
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
