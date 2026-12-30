# TELOS (Analog Rytm MKII)

Mods kept on the Analog Rytm MKII itself, for OS 1.74 with elekloader's core-ar2 0.29 or newer. Version
0.8, in TELOS 0.8 (release file `telos-0.8-ar2-1.74.elemod`), with the Drive Loader 0.30 vendored. TELOS
0.4 (the Drive Loader 0.15) passed elkbench's emulator gate under TELOS's name and ran on a unit; 0.8 ran on
one on 2026-12-30, updated from 0.4.1, and a mod kept its saved data.

TELOS on the Rytm is elekloader's Drive Loader (`mods/drive-loader-ar2`, in
[`vendor/drive-loader-ar2`](../vendor/drive-loader-ar2/README.md)) under TELOS's name. Only the
SETTINGS row differs (`row.s`), and `mod.json` passes TELOS's version to the loader
(`DL_TELOS_VERSION`), which INFO reports. The `/mods` route, the library, the SysEx handler, the boot
link, per-project state and the MODS page are the loader's, unchanged.

## Install

Build your OS with TELOS in elekloader, as any mod: this folder (with `vendor/` beside it) and
core-ar2 0.29 or newer with your stock OS file, then flash it as any OS update. Back up your projects first;
the stock OS file puts the unit back. **It is `drive-loader` to the linker.** The module's id is `drive-loader`
(its title stays TELOS), so +Drive mods that require `drive-loader` load under TELOS with no change,
and a build has TELOS or the Drive Loader, never both: same id, same claimed name (`data-route:mods`).

## Using it

- **Sending mods.** `tools/telos.py --device analog-rytm-mk2`, TELOS's web view and `elekloader mods`
  send, list, read, switch and remove mods over TELOS's SysEx, as on the other boxes; the Rytm maps it
  onto `/mods`, the loader's own store in raw eMMC sectors beside the +Drive (an upload goes to the
  library with a pointer in `/mods/transfers`). That is the only way in from a computer: the unit's
  Data root has no `/mods`, so Elektron Transfer and Elektroid neither see nor hold it. The first
  boot of 0.6 or later moves an older TELOS's +Drive `/mods` into the store.
- **On the unit.** SETTINGS > GLOBAL, then MODS (TELOS), the last row, with TELOS's gear. It opens the
  Drive Loader's MODS page: a file browser of `/mods` (MOVE moves a mod's pointer between folders) and the
  build list with the other boxes' words (ON, +ON, -OFF, OFF, E<n>), a `*` for a mod with saved data,
  and APPLY & RESTART, which reboots into a changed build keeping the working project (a save keeps CHECKING n MODS up until it ends, then asks RESTART TO APPLY? when the saved build differs from the running one); as in
  elekloader's `mods/drive-loader-ar2/PAGE.md`.
- **Projects keep their mods.** Each project slot keeps its mod list and its own +Drive storage layout
  (`/mods/.projects`). Loading a project whose mods or layout aren't the running ones asks LOAD
  PROJECT MODS AND RESTART? in stock's confirm window: YES makes them live and restarts, NO keeps the
  running mods and leaves the project's saved mod data alone (elekloader's
  `mods/drive-loader-ar2/PROJECTS.md`).
- **Mod storage.** A mod sent to TELOS keeps its storage as it would flashed (the Drive Loader 0.18
  and 0.19): fields inline or in the project's extension (`"inline"` true, false or `"prefer"`), arrays
  and byte blobs, scene, perf, step and sample fields, cold blobs (`"cold": true`, needs core-ar2 0.29)
  and a field's `"offset"`. A mod that asks an id pool (`"pool_ids"`, such as a SMPL machine) gets its ids as a flashed
  mod does (the Drive Loader 0.20). So a mod with a cold blob or a machine id can be sent to TELOS
  rather than built into the OS.
- **Moving a mod between TELOS and the build.** A mod's saved data keeps its place when the mod moves
  from TELOS into the flashed build or back (the Drive Loader 0.26, with fixes to 0.30). A build that takes a mod in needs
  the unit's `.store` (and `.units`), read from the unit before the flash, and the lockfile of the build
  on the unit: elekloader's `docs/DRIVE-CARRY.md`.
- **When.** At core-ar2's `ev_boot_drive`, with the +Drive mounted and the working project loaded,
  before audio and the UI start. The mods chosen in `/mods/active` are linked into the +Drive mods' area.
- **Skipping.** Hold [NO] at power-on to skip the mods once. A start that didn't get 10 s in skips them
  once on the next start.

## How it differs from TELOS on the Digitone mk1

| | Digitone mk1 | Analog Rytm MKII |
|---|---|---|
| Transfer | TELOS's SysEx (`tools/telos.py`) | TELOS's SysEx on `/mods`, the only way in |
| Store | 2 MB from sector 0x380000, 63 files | raw eMMC from byte 0x00608000 (the Drive Loader's STORE.md): the library `/mods/.lib`, folders of pointers |
| Page | one row per mod, APPLY & RESTART | the Drive Loader's browser and build list, the same state words, APPLY & RESTART |
| SETTINGS row | MODS (TELOS), gear | MODS (TELOS), the same gear |
| Projects keep their mods | yes | yes, and each project's own +Drive storage layout |
| Skip at power-on | no | hold [NO] |
