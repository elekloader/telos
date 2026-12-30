# TELOS (Analog Four MKII)

Mods kept on the Analog Four MKII itself, for OS 1.56 with elekloader's core-a4mk2 0.15 or newer. Version
0.8, in TELOS 0.8 (release file `telos-0.8-a4mk2-1.56.elemod`), with the Drive Loader 0.16 vendored. TELOS
0.4 (the Drive Loader 0.3) passed elkbench's emulator gate under TELOS's name and ran on a unit; 0.8 ran on
one on 2026-12-30, updated from 0.4.1, and a mod kept its saved data.

TELOS on the A4 is elekloader's A4 Drive Loader (`mods/drive-loader-a4mk2`, in
[`vendor/drive-loader-a4mk2`](../vendor/drive-loader-a4mk2/README.md)) under TELOS's name. Only the
SETTINGS row differs (`row.s`), and `mod.json` passes TELOS's version to the loader
(`DL_TELOS_VERSION`), which INFO reports. The store, the library, the SysEx handler, the `/mods` route,
the boot link, per-project state and the MODS page are the loader's, unchanged.

## Install

Build your OS with TELOS in elekloader, as any mod: this folder (with `vendor/` beside it) and
core-a4mk2 0.15 or newer with your stock OS file, then flash it as any OS update. Back up your projects first;
the stock OS file puts the unit back. **It is `drive-loader` to the linker.** The module's id is `drive-loader`
(its title stays TELOS), so +Drive mods that require `drive-loader` load under TELOS with no change,
and a build has TELOS or the Drive Loader, never both: same id, same claimed names
(`data-route:mods`, `settings:MODS`).

## Using it

- **Sending mods.** `tools/telos.py --device analog-four-mk2`, TELOS's web view and `elekloader mods`
  send, list, read, switch and remove mods over TELOS's SysEx, as on the other boxes, over USB only
  (the A4 maps it onto `/mods`). That is the only way in from a computer: the unit's Data root has no
  `/mods`, so Elektron Transfer and Elektroid neither see nor hold it.
- **On the unit.** SETTINGS > GLOBAL, then MODS (TELOS), the last row, with TELOS's gear. It opens the
  Drive Loader's MODS page: a file browser of `/mods` (MOVE and MOVE HERE move a mod's pointer between
  folders) and the build list (a `*` marks a mod with saved data, and APPLY & RESTART reboots into a
  changed build, keeping the working project; a save keeps CHECKING n MODS up until it ends, then asks RESTART TO APPLY? when the saved build differs from the running one), as in elekloader's `mods/drive-loader-a4mk2/PAGE.md`.
- **Projects keep their mods.** Each project slot keeps its mod list and its own +Drive storage layout
  (`/mods/.projects`). Loading a project whose mods or layout aren't the running ones asks LOAD
  PROJECT MODS (or LOAD PROJECT MOD DATA) AND RESTART? in stock's confirm window: YES makes them live
  and restarts, NO keeps the running mods and leaves the project's saved mod data alone (elekloader's
  `mods/drive-loader-a4mk2/PROJECTS.md`).
- **Mod storage.** A mod sent to TELOS keeps its storage as it would flashed (the Drive Loader 0.5
  to 0.7): fields inline or in the project's extension (`"inline"` true, false or `"prefer"`), arrays
  and byte blobs, perf and step fields, cold blobs (`"cold": true`, needs core-a4mk2 0.15)
  and a field's `"offset"`. A mod that asks an id pool (`"pool_ids"`, such as a SMPL machine) gets its ids as a flashed
  mod does (the Drive Loader 0.8). So a mod with a cold blob or a machine id can be sent to TELOS
  rather than built into the OS.
- **Moving a mod between TELOS and the build.** A mod's saved data keeps its place when the mod moves
  from TELOS into the flashed build or back (the Drive Loader 0.13, with fixes to 0.16). A build that takes a mod in needs
  the unit's `.store` (and `.units`), read from the unit before the flash, and the lockfile of the build
  on the unit: elekloader's `docs/DRIVE-CARRY.md`.
- **When.** At core-a4mk2's `ev_boot_drive`, once the +Drive is readable and before the project load.
  The mods chosen in `/mods/active` are linked into the +Drive mods' area.
- **Skipping.** Hold [NO] at power-on to skip the mods once. A start that didn't get 10 s in skips them
  once on the next start.
- **The store.** Sectors 0x3000..0x7a000 of the +Drive, which stock never addresses: a directory in two
  copies and each file one run of sectors. Each mod is stored once in the hidden library `/mods/.lib`;
  folders hold pointers to it. FORMAT +DRIVE leaves it alone; TELOS's FORMAT empties it.

## How it differs from TELOS on the Digitone mk1

| | Digitone mk1 | Analog Four MKII |
|---|---|---|
| Transfer | TELOS's SysEx (`tools/telos.py`) | TELOS's SysEx on `/mods` (USB), the only way in |
| Store | 2 MB from sector 0x380000, 63 files | sectors 0x3000..0x7a000: the library `/mods/.lib`, folders of pointers, up to 1,024 entries |
| Page | one row per mod, APPLY & RESTART | the Drive Loader's browser and build list, APPLY & RESTART |
| SETTINGS row | MODS (TELOS), gear | MODS (TELOS), the same gear |
| Projects keep their mods | yes | yes, and each project's own +Drive storage layout |
| Skip at power-on | no | hold [NO] |
