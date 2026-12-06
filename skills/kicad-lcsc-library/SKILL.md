---
name: kicad-lcsc-library
description: Fetch symbol, footprint and 3D model for a part from its LCSC part number (Cxxxx) into a project-local KiCad library with easyeda2kicad, register it in the project's library tables, then check it automatically - symbol pin count matches pad count, pitch and pad extent match the dimensions encoded in the footprint name, courtyard present, 3D model referenced through ${KIPRJMOD} - and render SVGs for a visual check. Use when the user says "get the footprint from LCSC", "make a symbol for part C...", "add a JLC part to KiCad", "easyeda2kicad", "LCSC library", "there is no footprint for this IC", "quickly draw a schematic with JLC parts", or gives a list of LCSC part numbers. Not for Altium libraries.
license: MIT
compatibility: KiCad 10, Python 3, easyeda2kicad 1.0.1 in its own virtual environment. Needs network access to call the EasyEDA API. Run on Windows 11 with KiCad 10.0.1.
metadata:
  version: "1.0"
---

# KiCad library from LCSC part numbers

Goal: get a usable symbol + footprint + 3D model for a JLC part in a few seconds, and know at once
what has to be checked again before it goes on a board. EasyEDA footprints are drawn by other
people: most are correct, but every import must be checked.

## 1. One-time setup

```
python -m venv <tools folder>/easyeda2kicad-venv
<tools folder>/easyeda2kicad-venv/Scripts/pip install easyeda2kicad
```

Put the venv outside any cloud-synced folder (on Linux / macOS the `pip` is under `bin/`). Then set the
environment variable `EASYEDA2KICAD` to the `easyeda2kicad` executable in that venv, or put it on `PATH`.

## 2. Import and check

```
python scripts/lcsc_import.py --project <project folder> C83783 C2040 C2671361 [--lib NAME] [--overwrite] [--no-table]
```

**Parts go into the project's own library**, not into a separate `LCSC` library: one library per project, holding
only the parts that project uses, so that fixing a part for one board never changes another
(`kicad-schematic`, `references/drawing_rules.md` section 4). `NAME` defaults to the stem of the `.kicad_pro`; the
library is `<project>/NAME.kicad_sym`, `NAME.pretty`, `NAME.3dshapes`. A project without a library gets one. A
project still pointing at several libraries is converted first with `kicad-schematic/scripts/project_lib_sym.py`
and `kicad-pcb-layout/scripts/project_lib_fp.py`.

The script:

1. Stops if the project is open in KiCad (`.lck` file): it writes the project library.
2. Calls `easyeda2kicad --full --project-relative` into a staging library `<project>/lib/_import`.
3. Runs `check_lib.py` with KiCad's Python on the staging library and renders symbol and footprint SVGs into `<project>/lib/_check/`.
4. Merges the parts into the project library: Footprint fields become `NAME:<footprint>`, 3D paths
   `${KIPRJMOD}/NAME.3dshapes/...`, model files copied. A symbol or footprint already there with the same name is
   kept unless `--overwrite`. Runs `kicad-cli sym upgrade` on the library (easyeda2kicad writes the 2021 format),
   then deletes the staging files.
5. Adds `NAME` to `sym-lib-table` and `fp-lib-table` if missing.

Checked 06/12/2026 on an existing project library (35 symbols, 28 footprints): C2671361 (THVD1450, SOIC-8) merged,
36 symbols, Footprint field and 3D path point into the project library, the library still loads in `kicad-cli`.

## 3. What the script checks

| Check | How | Warns when |
|---|---|---|
| Readable by KiCad 10 | `pcbnew.FootprintLoad` | it cannot be read |
| Symbol pins match pads | compares the set of pin numbers with the set of pad numbers | missing pad, extra pad, duplicate pin number |
| Pin count in the name | `SOIC-8_...`, `LQFN-56_...` | pad count is neither N nor N+1 (thermal pad). Skipped for SOT-23, TO-220, SOD-123 because there the number is the package name |
| Pitch | measured within each pad row | no measured value matches `-P` in the name (off by more than 0.02 mm) |
| Pad extent | outer edges of the two pad rows against `-LS` in the name | the outer pad extent is shorter than the lead span to the lead tips |
| Courtyard | layer F/B.CrtYd; for SMD footprints, distance from the pads to the courtyard outline | none, or less than 0.1 mm outside the pads. EasyEDA draws it on the pad edge; redraw it outside pads and body, 0.15 mm for 0201/0402 and 0.25 mm for other parts (`kicad-pcb-layout` layout rules section 2 row 11) before the part is placed |
| 3D model | path in the footprint | absolute path, or the file does not exist |
| Footprint field of the symbol | must point into the imported library (`NAME:<name>` after the merge) | points to another library |

## 4. What the script does NOT check, do it by hand

- **Pad sizes against the land pattern in the datasheet.** Open the datasheet (Datasheet field of the symbol), compare pad length, pad width and the distance between the two rows. For fine-pitch ICs (<= 0.5 mm) and QFNs this is mandatory.
- **Thermal pad and thermal vias** of QFN, DFN: EasyEDA usually has no vias, and sometimes no segmented paste windows.
- **Pin 1 and the orientation of polarized parts** in the SVG images.
- **Symbol pinout** against the pin table in the datasheet, especially for ICs with many pins and parts sold under one number in different packages.
- **The LCSC part number is the part you want.** Check the MPN and Manufacturer fields in the symbol.

## 5. Verified on which parts

Run 28/11/2026, KiCad 10.0.1, easyeda2kicad 1.0.1:

| Part number | Part | Pins / pads | Pitch measured / in name | Warnings |
|---|---|---|---|---|
| C83783 | BL4054B, SOT-23-5 | 5 / 5 | 0.95 / 0.95 | none |
| C2040 | RP2040, LQFN-56 + thermal pad | 57 / 57 | 0.4 / 0.4 | none |
| C25744 | 0402 resistor | 2 / 2 | not in the name | none |
| C2671361 | THVD1450, SOIC-8 | 8 / 8 | 1.27 / 1.27 | none |
| C8545 | 2N7002, SOT-23-3 | 3 / 3 | 1.9 / 1.9 | none |
| C99999999 | non-existent number | | | error reported, nothing created |

All five libraries are readable by KiCad 10; the symbols are stored in the old (2021) format and KiCad upgrades them on save.
Not checked yet: placing these footprints on a real board and comparing them with the datasheets.

## 6. Traps

| Trap | How to avoid it |
|---|---|
| Without `--project-relative`, 3D models point to an absolute path, and on another machine the models are lost | The script always passes this flag, and runs with the project as working directory |
| `--output` pointing to a folder that does not exist makes easyeda2kicad stop with an error | The script creates `lib/` first |
| A separate `LCSC` library per project, or one shared by several projects, breaks the one-library rule: updating a part there changes every board that uses it | Import into the project library (default since 12/2026); move an old `LCSC` library into it with `project_lib_sym.py` / `project_lib_fp.py` |
| A part already in the library is skipped by easyeda2kicad, not updated | Add `--overwrite` to fetch it again |
| The Manufacturer field contains Chinese text | Harmless; edit it if a BOM sent to a customer must be in English |
| Measuring pitch across two different pad rows gives a wrong number (SOT-23-3 gives 0.95 instead of 1.9) | `check_lib.py` measures within each row |
| A KiCad MCP server's `part_fetch` can fetch the EasyEDA data of a part but does not produce KiCad files, and cannot search LCSC | Use this script to get the files |

## 7. Data licence

Symbols, footprints and 3D models come from the official JLCEDA/EasyEDA library. The terms attached to the data
require attribution when it is reused. A library used only inside a project needs nothing; when sharing an
imported library publicly (for example in an open repo), credit "JLCEDA/EasyEDA Official Library"
with https://lceda.cn/ and https://easyeda.com.

## 8. Related

- Export the JLC order package once the board is done: `kicad-jlc-fab`. The `LCSC Part` field easyeda2kicad writes into the symbol is picked up by `jlc_export.py` as the order part number.
- Design review: `kicad-design-review`. Layout: `kicad-pcb-layout`.
