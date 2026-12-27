---
name: kicad-lcsc-library
description: Fetch symbol, footprint and 3D model from an LCSC part number (Cxxxx) into a project's own KiCad library with easyeda2kicad, register it, then check pins against pads, pitch and pad extent against the footprint name, courtyard and 3D paths, and render SVGs. Use when the user says "get the footprint from LCSC", "make a symbol for part C...", "add a JLC part to KiCad", "easyeda2kicad", "LCSC library", "there is no footprint for this IC", or gives a list of LCSC part numbers. Not for Altium libraries.
license: MIT
compatibility: KiCad 10, Python 3, easyeda2kicad 1.0.1 in its own virtual environment, network access. Checked on KiCad 10.0.1, Windows 11.
metadata:
  version: "1.1"
---

# KiCad library from LCSC part numbers

EasyEDA footprints are drawn by other people: most are correct, every import is checked.

## 1. One-time setup

```
python -m venv <tools folder>/easyeda2kicad-venv
<tools folder>/easyeda2kicad-venv/Scripts/pip install easyeda2kicad
```

Keep it outside cloud-synced folders (`bin/` instead of `Scripts/` on Linux / macOS). Point `EASYEDA2KICAD` at the
executable, or put it on `PATH`.

## 2. Import and check

```
python scripts/lcsc_import.py --project <project folder> C83783 C2040 [--lib NAME] [--overwrite] [--no-table]
```

Parts go into the **project's own library** (`NAME.kicad_sym`, `NAME.pretty`, `NAME.3dshapes`; `NAME` defaults to the
`.kicad_pro` stem), not a shared `LCSC` library, so fixing a part never changes another board. A project that still uses
several libraries is converted first with `kicad-schematic/scripts/project_lib_sym.py` and
`kicad-pcb-layout/scripts/project_lib_fp.py`.

The script refuses to run while the project is open in KiCad, imports into a staging folder, runs `check_lib.py`, renders
SVGs to `<project>/lib/_check/`, merges and registers the library. Existing parts are kept unless `--overwrite`.

## 3. Read the warnings

| Check | Warns when |
|---|---|
| Pins against pads | a pad is missing, extra, or a pin number is duplicated |
| Pin count in the name (`SOIC-8`) | pads are neither N nor N+1 (skipped where the number is a package name, e.g. SOT-23) |
| Pitch (`-P` in the name) | no measured pitch matches within 0.02 mm |
| Pad extent (`-LS` in the name) | the pads are shorter than the lead span |
| Courtyard | none, or less than 0.1 mm outside the pads. EasyEDA draws it on the pad edge: redraw it outside pads and body before placing (0.15 mm for 0201/0402, 0.25 mm otherwise) |
| 3D model | absolute path or missing file |
| Footprint field | points to another library |

## 4. Check by hand

- **The part itself**: MPN and manufacturer are the ones you want.
- **Land pattern against the datasheet**: pad length, width, row distance. Mandatory for pitch <= 0.5 mm and QFN.
- **Thermal pad**: EasyEDA usually has no vias and sometimes no segmented paste.
- **Pin 1, polarity marks and symbol pinout** in the SVGs against the datasheet.
- **Datasheet by script**: `https://www.lcsc.com/datasheet/<Cxxxx>.pdf` returns an HTML page; the PDF is the
  `datasheet.lcsc.com/datasheet/pdf/<hash>.pdf` link inside. Check for `%PDF`. Some are scans: read them as images.

When something looks wrong, or before writing `.kicad_mod` by script: `references/traps.md`. The worst one: the layer token
is `F.CrtYd`, not `F.Courtyard`; the wrong name makes the board impossible to load.

## 5. Data licence

Use inside a project needs nothing. When publishing an imported library, credit "JLCEDA/EasyEDA Official Library" with
https://lceda.cn/ and https://easyeda.com.

The `LCSC Part` field written into the symbol is what `kicad-jlc-fab` uses as the order number.
