# ZBIC host decoder

`zstd.c`, `zstd.h` and `zstd_errors.h` are Atmosphere-NX's single-file zstd
with `ZSTD_ZBIC_SUPPORT`, mirrored by https://github.com/kinnay/zbic.
The files were obtained from the vendored upstream copy in the locally
installed Hookshot v3.0.2 source on 2026-12-07, without modifications.
That copy records its original fetch as 2026-11-04.

The ZBIC additions are GPL-2.0; the included LICENSE preserves that text.
The zstd portions retain their upstream copyright and licence notices.

Ounce2NX loads this decoder only in the host preparation tools. The Switch
runtime does not link it. `tools/host/o2n_zbic.py` contains the build command;
the complete C sources and headers are here. No Hookshot bridge code or
prebuilt binary is included.
