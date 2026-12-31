---
name: kicad-schematic
description: Draw, redraw and tidy KiCad schematics so they read like a hand-drawn block diagram, and check them by script. Parts in a block are joined by wires, signals flow left to right, local labels stay in a sheet, global labels only cross sheets, rails use power symbols, 50 mil grid, A3, English text. Includes an audit, two mass-fix tools and a netlist comparison. Use when the user says "draw the schematic", "redraw this block", "tidy the schematic", "clean up after Altium import", "too many net labels", "global vs local label", "port frame", "off-grid", "endpoint_off_grid", "schematic style", or edits a .kicad_sch by script. For the electrical review use kicad-design-review; for the board use kicad-pcb-layout.
license: MIT
compatibility: KiCad 7-10 files; Python 3 standard library; kicad-cli for netlists. Checked on KiCad 10.0.1, Windows 11.
metadata:
  version: "1.1"
---

# KiCad schematic: drawing style and checks

A sheet should read like a block diagram with values on it. One label per pin looks tidy but hides floating pins: a
global label used once is never reported by ERC.

| Read | When |
|---|---|
| `references/drawing_rules.md` | before drawing; every rule with its reason |
| `references/kicad_sch_traps.md` | before writing a `.kicad_sch` by script, or after an Altium import |
| `references/project_library.md` | the schematic pulls symbols from several libraries |

## 0. Before touching the files

1. `~*.lck` next to the project: it is open in KiCad. Do not write.
2. Edit a copy outside cloud-synced folders. Never run `kicad-cli` on the project folder itself (it can leave lock files).
3. Save the netlist first: `kicad-cli sch export netlist -o before.net <copy>/<root>.kicad_sch`
4. Conventions the project already settled override the defaults here.

## 1. Audit (read-only)

```
python scripts/sch_audit.py <project folder> [--json audit.json] [--allow-generic]
```

Exit code 1 while an ERROR remains.

- **ERROR**: a wire ending on the middle of another without a junction; a local label named like a power symbol. Both
  are not connected.
- **WARN**: misplaced global labels, rails carried by labels, parts joined only by labels or by a stub per pin,
  power symbols sideways or upside down, port frame not at the top left, dangling ends, single-pin nets, off-grid points, white (unfilled) symbol bodies,
  page size and title block, text that is not English (non-ASCII, or Vietnamese without diacritics).
- **INFO**: labels directly on pins, pull-ups drawn rail - R - label, interface connectors, `Device:R/C/L` symbols, `JP` / `CN` designators.

## 2. Draw or redraw, one block at a time

1. List the block's parts and the nets that leave it. Nets leaving the sheet go to the port frame (top left); nets
   staying in the sheet get one local label.
2. Place by signal flow: input left, IC in the middle, output right; support parts beside the pins they serve;
   decoupling in a row at the supply pin.
3. Wire every connection inside the block: orthogonal, on the grid, a junction at every T, no wire across a part body,
   no four-way junctions.
4. Rails use power symbols (`+3V3`, `GND`), supply up, ground down.
5. One local label per named net, lying along its wire.
6. Frame the block, plain title at the top left inside.
7. Value, footprint and order code agree, and change together.
8. Run section 4 before the next block.

## 3. Mass fixes (on a copy, dry run first)

```
python scripts/symbol_color.py <copy> [--write]  # standard body fill for every symbol, no white parts, no fixed colours
python scripts/sch_compare.py before.kicad_sch after.kicad_sch --page N --box x0 y0 x1 y1 -o area.png  # BEFORE / AFTER picture of one area for approval
python scripts/grid_snap.py  <copy> [--write]    # snap to 1.27 mm, keeping every connection
python scripts/glob2local.py <copy> [--write]    # globals used in one sheet -> local labels
```

After an Altium import: `grid_snap.py`, trim the stubs left past labels, `glob2local.py`, `symbol_color.py`, then redraw block by block.
`glob2local.py` renames nets to `/<sheet>/NAME`, so the PCB shows renamed nets until "Update PCB from Schematic". If
`grid_snap.py` reports `sheet_size_off_grid`, resize that sheet by hand.

## 4. Prove nothing broke

```
kicad-cli sch export netlist -o after.net <copy>/<root>.kicad_sch
python scripts/net_groups.py before.net after.net      # exit 0 = same pin groups
kicad-cli sch erc --severity-all --format json -o erc.json <copy>/<root>.kicad_sch
python scripts/sch_audit.py <copy>
kicad-cli sch export pdf -o check.pdf <copy>/<root>.kicad_sch
```

- Any "only before / only after" line is a real connectivity change: explain it.
- Compare ERC by type. Expected: `same_local_global_label` (one per port row), `power_pin_not_driven` (add a PWR_FLAG).
- **Look at the PDF.** Text over parts, mirrored fields and upside-down power symbols pass every other check.

Before layout, list candidates for removal with `kicad-design-review/scripts/redundant_parts.py after.net`.

Report with numbers ("343/343 pin groups unchanged, ERC 218 -> 50") and say what was not checked.

## 5. Editing `.kicad_sch` by script

The three costliest traps; the rest are in `references/kicad_sch_traps.md`.

- KiCad **rotates first, then mirrors**. Use `schlib.Symbol.pins()` for pin positions.
- Insert objects before the last `)` of the file, never at `(sheet_instances` or `(embedded_fonts`: in a sub-sheet that
  lands inside `lib_symbols` and the sheet silently drops from the netlist. Count parts afterwards.
- Read and write with `newline=''`, or every CRLF line changes.
