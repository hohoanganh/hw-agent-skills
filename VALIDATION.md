# What has been validated

For people deciding whether to trust a skill; agents do not need this file. KiCad 10.0.1 on Windows 11 unless noted.
Other platforms and older KiCad versions are untested. No skill here measures a real board.

## kicad-design-review

`kicad_review.py` was run end to end on one public open-hardware board.
`redundant_parts.py` was run on a 263-part, 4-layer board.

## kicad-pcb-layout

Rules and traps come mostly from two real boards: a 4-layer mixed-signal board with an isolated section and about 400
designators, and a 2-layer I/O board. The block-script pipeline was used on a 4-layer, 263-part board: 9 scripts, about
1260 tracks, rebuild 5 to 10 minutes. `project_lib_fp.py`: 108-part, 2-layer board, 28 footprints, 8 model files,
`lib_footprint_mismatch` 31 to 5.

## kicad-schematic

Rules settled on a 9-sheet, 450-part board imported from Altium and a smaller 2-layer I/O board. `grid_snap.py`: Tiny
Tapeout demo board, 114 of 114 pin groups kept. `project_lib_sym.py`: 6-sheet, 108-part board, 89 of 89 nets unchanged,
PDF pixel-identical, `lib_symbol_issues` 193 to 0.

## kicad-jlc-fab

| Date | Board | Result |
|---|---|---|
| 28/11/2026 | Olimex ESP32-C3-DevKit-Lipo Rev D (open hardware, KiCad 7 upgraded to 10.0.1 in the copy) | Zip of 14 files (9 layers, 2 drill, 2 drill maps, 1 job); CPL 53 parts (22 top, 31 bottom), 5 logos dropped; BOM 28 rows, the schematic has no LCSC part number field; BOM - CPL match. Not uploaded to JLC |
| 04/12/2026 | 4-layer board, double-sided assembly, 389 parts (KiCad 10.0.1) | Zip of 16 files; BOM 117 rows after merging 1 duplicate part number row; 8 parts split out as hand-soldered leaving BOM 109 rows, CPL 381 (196 top, 185 bottom), BOM - CPL 0 mismatches. Uploaded to JLC: size and layer count read correctly, "109 parts detected, 109 confirmed". Rotation off on both sides, handled with option B. `via_fee.py`: 736 vias, 2 vias with a 0.25 mm hole, neither costs extra. Boards not received yet, JLC's assembly drawing not reviewed yet |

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

## ddr-layout-review

Run end to end on one routed board: the DDR4 x32 interface (controller plus two x16 chips, 71 nets) of the
`vme-wren` demo shipped with KiCad 10.0.1. Detection matched the schematic groups, the self-check found 0 short
paths on 44 two-pad nets, and DQ lengths came out tuned to equal copper values as the designer intended. That board
matches with package delays the script did not have, so its raw DQS P/N differences (up to 2.5 mm) are an example of
why package length matters, not a defect found. Not yet run on a DDR3, LPDDR4 or two-rank board.
