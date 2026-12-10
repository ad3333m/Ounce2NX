# Experimental Donkey Kong Bananza profile

This profile targets update 458752 and pins the three executable module
build IDs (`main`, `sdk`, `rtld`; the game has no `subsdk`). Its title ID is
separate from the original game's and must stay stable to retain test save
data.

Console boot and gameplay have not been validated. The lazy heap budget and
render/texture limits are the Ocarina of Time profile's starting values, not
measured game requirements. The profile has no patches yet: the ones in
`games/oot-test/patches` are words of that game's code.

The game has 77,383 RomFS files, more than the runtime lists at boot, so it
runs from a prepared RomFS image: `romfs.ini` lists the steps and
[docs/romfs.md](../../docs/romfs.md) how to make and copy it from a dump.

Use the complete shader extraction and build, not a pack of selected shader
archives.

Local dump, icon and pack paths belong in the ignored `local.ini`. No game
data, keys, artwork or executable bytes belong in this profile.
