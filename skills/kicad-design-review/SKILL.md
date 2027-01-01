---
name: kicad-design-review
description: Review a KiCad design (schematic + PCB) before ordering and answer whether it can be ordered and what must be fixed first. One script runs DRC, ERC, parity, netlist, board statistics, BOM cross-check and renders; then a block-by-block electrical review where every claim has a number behind it. Use when the user says "review this board", "check my KiCad project", "design review", "is this ready to order", "pre-order check", "check the RS-485 port", "is the protection enough", "TVS / surge / ESD review", or points at a folder with .kicad_pcb / .kicad_sch files. To do the layout use kicad-pcb-layout.
license: MIT
---

# KiCad design review

Goal: tell the designer **whether the board can be ordered and what to fix first**. Every finding traces back to a
file, a net or a calculation that the reader can check in a minute.

## Rules

- The script gathers facts; it does not understand the circuit. The electrical review is the real work.
- Never write to the source project. The script works on a copy. If a `~*.lck` file exists the copy is the last save:
  say so in the report.
- Recompute, do not trust names. A net called `+3V3` is whatever its feedback divider makes it.
- A datasheet value taken from memory or a search snippet is labelled as such, not presented as verified.
- Grade every finding: (1) must fix before ordering, (2) needs confirmation, (3) checked and passed. Keep list 3: it
  shows what was looked at. Always add "not checked". Nothing here measures a real board.

## 1. Collect

```
python scripts/kicad_review.py <project-folder or board.kicad_pcb> --out <work-folder> [--bom bom.csv]
```

Standard library only. `kicad-cli` comes from `--kicad-bin`, `KICAD_BIN`, `PATH` or the usual folders. Put `--out`
outside cloud-synced folders. Run it once and read the printed summary first; do not re-derive its numbers.

Output: `drc.json`, `erc.json`, `netlist.txt` / `netlist.xml`, `board_stats.json` (size, layers, widths, vias, net
lengths, footprint positions), `layout_audit.json` (only if `kicad-pcb-layout` sits next to this skill), two renders,
`summary.json`.

How to read it:

- **`unconnected` must be 0**; anything else is level 1.
- **DRC errors** are not automatically level 1. Per type: does it open or short a net, weaken a joint, or only break a
  rule stricter than the fab needs? State count, rule value, measured value.
- **DRC counts can vary between runs** on identical input (fiducials, holes). The script runs DRC three times and keeps
  the union. For repeated patterns measure every instance before stating a count.
- **Parity**: only real net or footprint differences matter for ordering, not field mismatches or logos.
- **Library warnings** in bulk mean the libraries are not on this machine. Report the count once.
- **Library nicknames** (`lib_id`, `(footprint "nick:`, `(model`): more than one library, another project's, or 3D models in
  the KiCad install folder is level 2. Fix: `kicad-schematic/scripts/project_lib_sym.py` and
  `kicad-pcb-layout/scripts/project_lib_fp.py`.
- **Older source format**: DRC ran on an upgraded copy. Name both versions.
- **BOM**: missing designators are logos, fiducials or unassembled parts. An empty part-number column blocks assembly,
  not bare-board fabrication; say which one a finding blocks.

The script cannot tell you, so check or list as open: do existing Gerbers match this board file; fabrication parameters
(thickness, copper, colour, finish: never assume); fit in the enclosure.

## 2. Electrical review

Work from `netlist.txt`, one block at a time: nets involved, part values, result of the calculation. What to compute:
`references/electrical_checks.md`: "How to run the pass" first, then only the sections for blocks the board has (power
path, LDO, supply sequence, load switch, switching regulator, charger, ADC divider, MCU, crystal, audio and drivers, SoC,
USB, two boards on a cable, ESD/surge layout, RS-485 and field inputs, RF, redundant parts, order data).

For RS-485, field inputs and power inputs also use `references/rs485_protection_rules.md`, port by port; document
sources are in `references/sources.md`.

Parts that may be redundant (cheapest to settle before layout):

```
python scripts/redundant_parts.py <work-folder>/netlist.xml [--json redundant.json]
```

**Power on the board.** A correct schematic can still lose its margin in the copper. Go through
`../kicad-pcb-layout/references/power_check.md`: current table, drop, vias, tidy copper, and `kicad-pdn-sim` for a rail that feeds
an SoC or DDR. The report gets one row per rail with the lowest voltage at the pin and the rail with the least margin named.

**Heat of the SoC and of power ICs with an exposed pad.** Go through `../kicad-thermal-sim/references/soc_cooling.md`: vias over the whole
pad, plane whole under it, and how the heat leaves the board (heat sink, metal posts, gap pad). More copper alone is seldom the answer on a small board.
The report names the power used, says whether it is assumed, and lists the first-board measurement.

## 3. Layout numbers

If `layout_audit.json` exists, report its counts separately, as improvements for the next revision unless they break a
fab limit. Always state: smallest track and how many segments use it, against the fab minimum; smallest via and annular
ring; parts on one side or both.

## 4. Report

In the user's language, conclusion first:

```
Title, date, source (repository, commit or file date), licence if public
Three lines: can it be ordered, how many findings, what kind of design
Scope: what the conclusions rest on; no real board was measured
1. Design package            files and status; size, layers, part count
2. Must fix before ordering  finding / consequence / action
3. Needs confirmation        point / numbers / what would settle it
4. Checked and passed        item / result with the number
5. Layout numbers            item / count / status
6. Not checked
Conclusion with its conditions
```

Numbers carry units and conditions ("3.41 V at 5.0 V input"). Do not soften level 1 or inflate level 2. Keep the raw JSON
next to the report. For a later revision review only the changed blocks, then rerun the script.
