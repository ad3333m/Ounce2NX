# Large games: preparing the RomFS

Most games run from their dump's `romfs` folder copied as it is
([usage.md](usage.md), `sdftp.py push-romfs`). A few cannot:

- **Too many files.** The runtime lists the RomFS at boot and holds at most
  32768 entries (`src/runtime/romfs_boot.c`), and a FAT32 folder holds about
  65536 names (a long name takes three or more). Such a game runs from one
  image of its whole RomFS instead, `romfs.o2n-image`, in parts that FAT32
  holds.
- **Too much memory.** A Switch 2 game sizes its textures, models and heaps
  for 12 GiB; the Switch 1 process has about 3.2 GiB. Smaller copies of the
  largest files, and a resource size table that matches them, let it fit.

`tools/romfs-prep/o2n_romfs_prep.py` does both from the dump alone. Every
changed file goes to a work folder; the dump is never written. A profile
that needs it has a `romfs.ini` that says which steps to run
([games/oot-test/romfs.ini](../games/oot-test/romfs.ini)).

## What it needs

- Python 3 with numpy, and the system's libzstd (`libzstd.so.1`).
- For the texture diet: Mesa's EGL (`libEGL.so.1`, BC6H/BC7 decoding; a
  software renderer is enough) and `astcenc` on `PATH` (ASTC).
- For the image: a C compiler. `make romfs-tools` builds
  `build/host/o2n_romfs_image`, or by hand:

  ```bash
  cc -O2 -Iinclude -o build/host/o2n_romfs_image \
      tools/host/o2n_romfs_image.c src/common/romfs.c src/common/util.c
  ```

- Disk: the image is as large as the RomFS after the diet (about 18 GiB for
  Ocarina of Time), plus a few GiB of changed files.

## Running it

```bash
python3 -I tools/host/o2n_nup.py extract <game>.nup <dump>    # if the dump is a NUP file
python3 -I tools/romfs-prep/o2n_romfs_prep.py all --profile games/<folder> \
    <dump>/updates/<version>/romfs <work> <work>/romfs.o2n-image [-j <jobs>]
```

`all` runs, in order, the steps `romfs.ini` turns on. Each one can also be
run alone, with the same `<romfs>` and `<work>`:

| Step | What it does |
|---|---|
| `textures <romfs> <work>` | The texture diet (`diet_build.py`). A texture with mip levels loses its largest levels: one when its longer side is 512 or more, more until the side is at most 1024; the levels it keeps are the game's own bytes. A texture without mip levels is decoded, averaged 2x2 and encoded again until its side is at most 2048 (at least once from 512, or 256 under `UI/`). Vertex animation, float and integer formats and cube maps are left alone. Writes `<work>/changed/**.bntx.zs` and `<work>/textures.tsv`. |
| `models <romfs> <work> [-k K]` | Each shape of each model (`*.bfres.zs`) loses its K most detailed levels (`fres_droplod.py`; `levels` in `romfs.ini`), or one where K do not fit; its other levels and its runtime objects stay as they were, and every kept mesh is checked byte for byte. Writes `<work>/models.tsv`. |
| `heap <romfs> <work> NAME=KIB ...` | Sets heap sizes in `System/HeapSize/*.HeapDef.byml.zs` (`[heap]` in `romfs.ini`). |
| `rstb <romfs> <work>` | Lowers each changed file's entry in `System/Resource/ResourceSizeTable.*.rsizetable.zs` by what the file lost, keeping the game's margin, so the game asks for less memory when it loads it. Run it after `textures` and `models`. |
| `image <romfs> <work> <out>` | Writes the whole RomFS, the changed files in place of the dump's, as `<out>/0`, `1`, ... (0xFFFF0000 bytes each, the last one shorter) with `build/host/o2n_romfs_image`. |
| `check <out> <romfs> <work> [--full]` | Reads the image back: every file's size and its first and last 64 KiB (with `--full`, all of it) against the file it came from. |

A changed file is compressed the way the game's own file was: its zstd
dictionary (from `Pack/ZsDic.pack.zs`), its window, a content size and no
checksum. The same dump and the same libzstd give the same bytes.

## Copying it to the console

The runtime looks for the image next to the update's `romfs` folder, so that
folder must be there, empty:

| On the PC | On the SD card |
|---|---|
| `<work>/romfs.o2n-image/0`, `1`, ... | `/switch/ounce2nx/games/<folder>/updates/<version>/romfs.o2n-image/0`, `1`, ... |
| (an empty folder) | `/switch/ounce2nx/games/<folder>/updates/<version>/romfs/` |

With the card in the PC this takes minutes; over FTP, hours. The runtime's
log names the image when it uses it (`romfs image: <folder>, N parts, ...`). Do not
also copy the loose `romfs` files: the image is what the game reads.

## Other files made from the RomFS

- **Shader pack** (`shaders.pack`): the whole extraction and build in
  [usage.md](usage.md#shader-pack), from the same dump. The texture diet does
  not change shaders.
- **Shader prekey table** (`shaders.prekey`, optional): lets the runtime give
  back the memory of shader code the game keeps loaded.

  ```bash
  python3 -I tools/shaders/o2n_shprekey.py <dump>/updates/<version>/romfs shaders.prekey
  ```

  Copy it to `/switch/ounce2nx/games/<folder>/shaders.prekey`, next to
  `shaders.pack`.
- **Movie pack** (`movies.pack`): `tools/host/o2n_movies.py`, as in
  [usage.md](usage.md#movies). It holds only movies; a pack made before this
  tool that also carried a lowered size table still works, because the
  runtime serves a range only over the bytes it was made for, and the image
  already holds the new table.

## Not from the RomFS: the shader fix pack

Some games build shaders at run time that no RomFS file holds. The runtime
writes each shader its pack lacks to
`/switch/ounce2nx/games/<folder>/logs/shader-dumps/<key>.bin` and lists the
keys in `logs/shaders-missing.txt`. Translating those dumps
(`tools/shaders/o2n_shbuild.py`) and packing them with
`tools/host/o2n_shpack.py` into `shaders.fix.pack` next to `shaders.pack`
needs runs on a console; a dump alone cannot make it.

The prepared files hold data from your dump. Do not share them.
