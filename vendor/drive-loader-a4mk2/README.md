# The A4 MKII's Drive Loader (vendored)

Every file here is elekloader's `mods/drive-loader-a4mk2/` file of the same name, unchanged, from
[elekloader/elekloader](https://github.com/elekloader/elekloader) branch `drive-loader-id-pools` commit
`4b79273`, on top of main `66ff737` (drive-loader-a4mk2 0.8, id pools for loaded mods (draft upstream,
not yet run on a unit); 0.7, #501: a loaded mod's storage "offset"; 0.6, #498: cold blobs for loaded
mods, with core-a4mk2 0.15; 0.5, #494: extension storage and perf and step fields for loaded mods, with
core-a4mk2 0.14; 0.4, #477: the data cache pushed by line address; 0.3, #466: TELOS's SysEx on `/mods`,
the hidden library `/mods/.lib`, and per-project mods and storage; GPL-2.0-or-later; the Analog Four
MKII's +Drive mods loader, by Iced-Cream). Each loader version up to the one before it ran on a unit
upstream.
Its `page.s`, `mod.json` and docs (`README.md`, `LIBRARY.md`, `PAGE.md`, `PROJECTS.md`, `TELOS.md`) are
not copied: TELOS for the A4 builds these sources with its own `a4mk2/row.s` and `a4mk2/mod.json`. The
loader's design (the store, the `/mods` route, the boot link, the MODS page, the library, TELOS's SysEx
and per-project state) is in its README, PAGE.md, LIBRARY.md, TELOS.md and PROJECTS.md there. TELOS
passes its own version to the loader (`DL_TELOS_VERSION`, `a4mk2/mod.json`'s `cflags`), which INFO
reports; the loader's own version is the one above.

`page.c`'s comments still describe the loader's own row (MODS, a lightning bolt); in TELOS the row is
`a4mk2/row.s`'s.

To update them, copy the files from a newer elekloader and note its commit here. A change TELOS needs in
them belongs in elekloader first.
