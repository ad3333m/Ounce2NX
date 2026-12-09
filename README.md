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
commits are named after it. The latest is EVT106, version `0.1.56-evt106`.

### Where it stands (2026-12-09)

- The game boots to its title menu, and its movies play.
- For a new save, the intro movie plays in full, with HD Rumble.
- **It is stuck where gameplay starts.** After the new save's intro, and
  when an existing save loads, the game stops on its first frames of
  gameplay.
- Both stops are the same GPU write fault on the game's compute queue. The
  compute shader `a039399e6336de1b` writes at an address near 46 GiB
  (`0xb8a920000`, `0xbbd5f0000`) that no GPU memory backs. The shader reads
  and writes memory through the runtime's raw-memory table. In the new-save
  run it was the first compute dispatch of gameplay. EVT106 runs that
  queue's compute work one dispatch at a time between GPU timestamps, and it
  named this shader in both runs. The faults in EVT103 and EVT105 were at
  the same kind of address.
- Next (EVT107, planned): when the fault comes, find the row of the
  raw-memory table that points at the faulted page. Also check each table
  the runtime builds for rows that point outside GPU memory.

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
