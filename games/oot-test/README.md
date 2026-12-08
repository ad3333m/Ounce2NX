# Experimental Ocarina of Time profile

This profile targets update 131072 and pins all four executable module build
IDs. Its title ID is separate from the original game's and must stay stable
to retain test save data.

Console boot and gameplay have not been validated. The lazy heap budget and
render/texture limits are starting values for testing, not measured game
requirements or performance recommendations.

Use the complete shader extraction and build, not a pack of selected shader
archives. Executable preparation requires the host ZBIC decoder; the runtime
needs CASP/PACGA rewriting and the compact raw global-memory table support.
VRS is unavailable in the Switch 1 backend; VPRS output writes are currently
discarded by the translator. Check rendering, residency and GPU queue errors
on hardware before considering this a supported game.

Local dump, icon and pack paths belong in the ignored `local.ini`. No game
data, keys, artwork or executable bytes belong in this profile.
