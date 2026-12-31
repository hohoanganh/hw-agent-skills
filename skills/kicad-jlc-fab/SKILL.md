---
name: kicad-jlc-fab
description: Export a JLCPCB order package from a KiCad project with one command (Gerber + drill zip, BOM and CPL with JLC columns), cross-check BOM against CPL, find missing LCSC numbers, split out hand-soldered parts, check polarity marks and surcharged vias, and walk the person ordering through the JLC order page. Use when the user says "export gerbers from KiCad", "export files for JLC", "make BOM and CPL", "JLC assembly order", "pick and place", "centroid file", "check the JLC order page", "check the JLC price again", "which parts do I hand solder", "JLC says out of stock", or wants to order a board from a .kicad_pcb. To review the design first use kicad-design-review.
license: MIT
compatibility: KiCad 10 (kicad-cli), Python 3 with shapely (electrical check); pin1_dir.py and via_fee.py need KiCad's bundled Python. Checked on KiCad 10.0.1, Windows 11.
metadata:
  version: "1.3"
---

# JLCPCB order package from KiCad

The scripts export and cross-check. They do not guess what only a person knows.

**Always ask, never choose:** thickness, mask colour, finish, copper weight, quantity; which parts are hand-soldered;
whether to correct rotation or let JLC do it; optional paid items. For QFN/DFN or pitch <= 0.65 mm recommend ENIG
(house default). Record the answers in the project's fabrication notes (`Fabrication_Notes_*.txt`).

**The person ordering logs in, saves the cart, confirms and pays.** The agent never does.

| Read | When |
|---|---|
| `references/polarity_and_vias.md` | step 3, before every upload |
| `references/order_page.md` | step 4, on the JLC page (PCB, BOM, rotation, quote, after ordering) |
| `references/release_package.md` | building the release folder with `release_pack.py` |
| `references/traps.md` | an export or upload looks wrong |

## 1. Export

```
python scripts/jlc_export.py <project folder | board.kicad_pcb> --out <output folder> [--rot jlc_rotation.json] [--no-bom] [--drill-origin] [--open-ok NET]
```

**The electrical check runs first, and nothing is written unless it passes** (exit code 1). Two layers:

1. DRC on the saved file with schematic parity. Shorts, opens, electrical clearance and wrong nets block. Other DRC errors
   are only counted: compare with the last run and explain any increase. Part spacing rules (`courtyard_clearance`) are
   left out here, the layout check covers them.
2. `gerber_net_check.py` rebuilds the circuit from the copper shapes and plated holes of the exported Gerbers and compares
   every part pin with the schematic netlist. It ignores the nets stored in the board file, so it also works on an existing
   KiCad zip with X2 attributes: `python scripts/gerber_net_check.py <zip> --sch <root.kicad_sch>`.

A net that is in pieces by design (GND wires of an FPC cable) goes in `--open-ok GND`. No flag lets a short pass; do not
add one. The result and the hashes of board and sheets are in `<out>/electrical_check.json`; `release_pack.py` refuses a
package that is unchecked, failed, or older than the design. The fab's own electrical test compares boards with the
Gerbers it received, so it passes boards made from wrong Gerbers.

Put `--out` outside cloud-synced folders and leave it untouched: later steps rebuild from it. The source project is not
modified. `--no-bom` is for a bare PCB; `--drill-origin` when the board has a Drill/Place File Origin.

Output: `<name>_gerber.zip`, `<name>_BOM_JLC.csv` (grouped, DNP excluded), `<name>_CPL_JLC.csv` (mm).

Check in the printed result:

- **Copper layer count** equals the board's. Missing copper, outline (`.gm1`) or drill is warned.
- **LCSC field**: `NONE` means no part-number field was found. JLC does not assemble rows without a number; all are listed.
- **Merged rows**: same LCSC number written two ways. Clearly different values under one number mean a wrong number.
- **BOM vs CPL**: a designator on one side only is usually a plug-in or hand-soldered part. Ask, do not assume an error.
- Pad-less logos are dropped from the CPL and negative Y is normal. Bottom-side parts cost more and need their own
  rotation check.

## 2. Split out hand-soldered parts

Ask which parts stay out of assembly, then:

```
python scripts/jlc_hand_solder.py --raw <jlc_export output> --dest <release folder> --refs J5,J6,RL1,U16
```

It writes a reduced BOM and CPL plus `<name>_Hand_Solder.csv` (not for upload). Never edit the CSV by hand: rerun with the
new `--refs`, update the counts in the notes, and upload **both** files again.

Plug-in parts need not be hand-soldered: JLC does it for a small fee (under 5 USD for 10 boards with two parts, 12/2026).
Good candidates are parts JLC does not stock, consigned parts, and parts to adjust or test first. A row with part number
`-` or empty stays "no part selected": split it out or confirm it is skipped.

## 3. Polarity marks and vias

On a copy (`<out>/_work` works), with KiCad's Python:

```
"<KiCad>\bin\python.exe" scripts/pin1_dir.py <_work> T
"<KiCad>\bin\python.exe" scripts/pin1_dir.py <_work> B
"<KiCad>\bin\python.exe" scripts/via_fee.py <_work>
```

JLC orients parts by the silkscreen. For every diode, LED, polarised capacitor and IC the mark must exist **and** agree
with the circuit; a line `CHECK: pad 1 = anode` can mean a part assembled backwards while DRC and netlist are clean. Fix
the footprint before exporting. Details and the via surcharge rule: `references/polarity_and_vias.md`.

A board used as an enclosure face, masked all over, needs at least one mask opening per side or JLC cancels it after
payment (`references/polarity_and_vias.md`).

Optional stock check: `python scripts/jlc_stock.py <BOM>.csv --boards N`. The BOM tab at order time still decides.

Package built again after an edit: `python scripts/release_diff.py <old package> <new package>` lists per Gerber layer
what changed, holes added or removed, and CPL rows that moved. Explain every line before replacing the old package
(`release_package.md` section 2, step 8).

## 4. Order page

Follow `references/order_page.md` tab by tab, comparing the page with the fabrication notes. Read the page again at every
step. If a part is out of stock, change it in the **schematic and PCB** and export again, not only in the CSV. Afterwards
record what was chosen in the notes.
