# What has been validated

For people deciding whether to trust a skill; agents do not need this file. KiCad 10.0.1 on Windows 11 unless noted.
Other platforms and older KiCad versions are untested. No skill here measures a real board.

## kicad-design-review

`kicad_review.py` was run end to end on one public open-hardware board.
`redundant_parts.py` was run on a 263-part, 4-layer board.
The sections on supply sequence, load switches, crystals, audio and boards on a cable were added 12/2026 from the full
schematic review of one camera-type SoC board and its expansion board. Design files, datasheets and calculation only: not measured.

## kicad-pcb-layout

Rules and traps come mostly from two real boards: a 4-layer mixed-signal board with an isolated section and about 400
designators, and a 2-layer I/O board. The block-script pipeline was used on a 4-layer, 263-part board: 9 scripts, about
1260 tracks, rebuild 5 to 10 minutes. `project_lib_fp.py`: 108-part, 2-layer board, 28 footprints, 8 model files,
`lib_footprint_mismatch` 31 to 5.

Added 12/2026 from an 8-layer, about 660-part board with an RK3566, LPDDR4 and an IO microcontroller (KiCad 10.0.6). **That board has not been built
yet**, so its rules and traps come from design files:

- `rail_drop.py`: a test board with known answers at 20 degC (0.3 mm track 82.1 mV against 82.0, 2 mm track 11.7 against 12.2, 50 x 10 mm zone 2.44
  against 2.44, track with two vias 47.9 against 47.8). On the real board 9 rails in 21 s; within 12 % of an earlier separate script on 7 rails,
  larger on two thin 3.3 V rails where that script gave 121 and 143 mV and this one 90 and 195 mV; on the first of them the load pins were
  not the same, the second is not explained. `power_net_check.py` agrees on the second within 10 % (440 mohm at 0.4 A). Never compared with a measurement.
- `footprint_health.py`: that board (664 parts, 3 s) and its state after import (496 parts): found the missing courtyards, a QFN with 68 of 69
  pads without paste, and 8 parts with both pads on one net.
- `layout_audit.py`: bottom-side text at 270 degrees is no longer reported as upside down. `jlc_rules.py`: the multilayer floor is 0.0889 mm
  (3.5 mil), not 0.09. `project_lib_fp.py`: a second run no longer stops on a model that is already in place.

`power_copper.py` (12/2026, KiCad 10.0.1): a 4-layer, 38 x 38 mm SoC board before and after its power layer was redrawn, and a 2-layer board joined to
it. Via pairs closer than 0.10 mm: 53 to 7, the same counts as a separate script used during that work; touching zones 14 to 0;
vias held by fill only 90 to 23. A planted via with copper on one layer was reported. 3 s for the larger board. Neither board has been built yet.

`copper_under.py` (31/12/2026, KiCad 10.0.1): a 4-layer, 38 x 38 mm board before and after the copper under its two Ethernet transformers was cleared. Under the parts the
ground plane went from 85-86 % to 0-1 %, the power plane from 80-85 % to 1-7 % (the rest is a strip kept on purpose under the chip-side pairs); the gap of the cable-side ground went
from 0.13 to 0.50 mm on all four layers. A separate script working on exported outlines gave the same figures. Ground under the five buck inductors: 84-100 %, not changed.
Files only: no emission or surge test was done on a board.

`anchor_power_vias.py` (30/12/2026, KiCad 10.0.1): a 4-layer, 60 x 115 mm board with 62 power vias, 32 of them held by fill only. It
anchored 26 with 0 / 45 / 90 degree tracks (at most one bend) and left 6 stitching vias with no clean path. DRC 0, `layout_audit.py` 0 new
items. A first hand-written pass on the same board, anchoring at any angle, had added 11 off-45 segments and 10 oblique pad entries. Not built.

## enclosure-cnc-fit

Run 12/2026 on one two-part aluminium case with its board, Blender 5.2 and cadquery 2.8. **No part has been made.** `fit_check.py`: 49 positions, 0
contacts, play 0.15-0.25 mm, thinnest wall 0.55 mm; on simple boxes it found the lip that blocks the way, the 1.0 mm floor and the 0.3 mm gap
(reported 0.25, it rounds down to 0.05 mm steps). `cnc_check.py`: 0 unreachable corners on both parts; 4 of 4 found on a pocket with sharp corners,
0 on the same pocket with radii.

## kicad-schematic

Rules settled on a 9-sheet, 450-part board imported from Altium and a smaller 2-layer I/O board. `grid_snap.py`: Tiny
Tapeout demo board, 114 of 114 pin groups kept. `project_lib_sym.py`: 6-sheet, 108-part board, 89 of 89 nets unchanged,
PDF pixel-identical, `lib_symbol_issues` 193 to 0.
`sch_compare.py` (30/12/2026): a 5-sheet set before and after a tidy-up, 9 areas on 3 pages; the pictures were used to approve the edit.

## kicad-pdn-sim

Seven rails of one 4-layer, 38 x 38 mm SoC board (KiCad 10.0.1, 12/2026). Self-test: resistance exact, inductance within 13 % of the formula, RC
step within 1 %. DC against an independent 0.05 mm solver: 10.4 and 9.6 mV. Regulator model against a datasheet plot: 66-69 and about 65 mV.
A what-if and the re-exported edited board gave the same DDR minimum. Run again after the power layer was redrawn, same config: core rail 804 mV
worst case as before, DDR 1298 to 1308 mV. **Never compared with a measurement.**

## kicad-jlc-fab

| Date | Board | Result |
|---|---|---|
| 28/11/2026 | Olimex ESP32-C3-DevKit-Lipo Rev D (open hardware, KiCad 7 upgraded to 10.0.1 in the copy) | Zip of 14 files (9 layers, 2 drill, 2 drill maps, 1 job); CPL 53 parts (22 top, 31 bottom), 5 logos dropped; BOM 28 rows, the schematic has no LCSC part number field; BOM - CPL match. Not uploaded to JLC |
| 04/12/2026 | 4-layer board, double-sided assembly, 389 parts (KiCad 10.0.1) | Zip of 16 files; BOM 117 rows after merging 1 duplicate part number row; 8 parts split out as hand-soldered leaving BOM 109 rows, CPL 381 (196 top, 185 bottom), BOM - CPL 0 mismatches. Uploaded to JLC: size and layer count read correctly, "109 parts detected, 109 confirmed". Rotation off on both sides, handled with option B. `via_fee.py`: 736 vias, 2 vias with a 0.25 mm hole, neither costs extra. Boards not received yet, JLC's assembly drawing not reviewed yet |
| 30/12/2026 | `release_diff.py`, 4-layer board rebuilt after a copper-only edit (KiCad 10.0.1) | BOM, CPL and hand-solder list identical; mask, paste, silkscreen, outline identical; the 4 copper layers changed; 1 of 481 plated holes moved 0.014 mm, the via that was moved on purpose. Not ordered yet |
| 31/12/2026 | Electrical check on a 4-layer board (736 pins), a 2-layer board (173 pins) and an FPC cable (48 pins), KiCad 10.0.1 | Both boards and the cable pass (cable with `--open-ok GND`). Four faulty versions exit 1 with no zip: a real net mix-up, a planted short, a missing via, swapped TX / RX. 9 s for the 4-layer board, 3 s of it for the Gerbers. Files only, no board built yet |

## kicad-lcsc-library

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

Checked 06/12/2026 on an existing project library (35 symbols, 28 footprints): C2671361 (THVD1450, SOIC-8) merged,
36 symbols, Footprint field and 3D path point into the project library, the library still loads in `kicad-cli`.

## kicad-thermal-sim

Run on one 2-layer 93 x 87 mm RS-485 relay I/O board (four 5 V relays, buck 24 V to 5 V, isolated DC-DC), two
cases (coils only; plus 5 A through each contact). Not yet compared with a thermal-camera measurement: do that
on the first built board and record the difference here.

Also run (12/2026) on a 28 x 38 mm 2-layer open-hardware ESP32-C3 board with a linear Li-ion charger, two cases
(charge current 100 mA and 667 mA): 68 k nodes, 278 k tetrahedra, each solve 3 s on GPU, energy error 0 %.
Charger IC 0.13 W gave 42 °C, 0.87 W gave 103 °C at 25 °C ambient. Simulated, not measured.

`pad_heat_export.py` and `pad_heat.py` (31/12/2026, KiCad 10.0.1, numpy, scipy 1.18): self-test against three closed-form values (even heating, both ends of a
fin) within 0.1 %. Run on a 4-layer, 38 x 38 mm SoC board (QFN-96, 1.5 W assumed) before and after four thermal vias were added: 27 and 31 vias counted, 69.3 and
69.0 K above air; a separate first version of the model gave 69.4 and 69.0 K. Run on the Tiny Tapeout demo board shipped with KiCad (RP2040, QFN-56): the first version counted 0
vias there because that board draws them as one-pad footprints; fixed, 3 found. 10 to 30 s per board. Not compared with KiTherm or with a
measured board: use it to rank changes, not to quote a temperature.

## ddr-layout-review

Run end to end on one routed board: the DDR4 x32 interface (controller plus two x16 chips, 71 nets) of the
`vme-wren` demo shipped with KiCad 10.0.1. Detection matched the schematic groups, the self-check found 0 short
paths on 44 two-pad nets, and DQ lengths came out tuned to equal copper values as the designer intended. That board
matches with package delays the script did not have, so its raw DQS P/N differences (up to 2.5 mm) are an example of
why package length matters, not a defect found.

Also run 12/2026 on an LPDDR4 x32 interface (one chip, two channels, 70 nets, 8 layers, KiCad 10.0.6): self-check 0 of 70. With 6.01 / 6.90 ps/mm the
data lanes are within -5.2..+3.6 ps of their DQS, in line with a separate script of that project (5.1 ps). Limits in ps and `max_vias_per_net` were
proven to fail on a profile that is too tight. Against the AM62x numbers that layout fails one rule: CK is 37-106 ps
shorter than DQS. The public RK3566 reference board (8 layers, 70 of 70 nets measured with the same script and delays) fails it too, by 5-74 ps. Files only, the board has
not run a memory test. Not yet run on a DDR3 or two-rank board.
