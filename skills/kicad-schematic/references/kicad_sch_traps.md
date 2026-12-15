# Traps when editing KiCad schematics (paid for on real boards)

KiCad 10.0.1 unless noted. Add new traps with the date.

## Connectivity

| Trap | How to avoid | Date |
|---|---|---|
| A wire that ends on the **middle** of another wire is not connected without a junction. KiCad 10 ERC reports `unconnected_wire_endpoint`; the netlist has two nets | Cut the other wire at the T point, or add a junction. `sch_audit.py` reports it as ERROR | 2026-12 |
| ERC puts `unconnected_wire_endpoint` at the **start** of the wire, not necessarily at the open end | Look at both ends | 2026-11 |
| A global label used once is never reported as dangling: a pin on a lone label looks connected | Run the single-pin net check (`sch_audit.py`, it exports the netlist with kicad-cli) | 2026-11 |
| A local label named like a power symbol (`VDDIO`, `+3V8`) is a different net from the rail | Keep it global or use the power symbol; `glob2local.py` skips such names | 2026-11 |
| Changing global labels to local renames the nets to `/<sheet>/NAME`; the PCB then shows renamed nets | Expected; "Update PCB from Schematic" renames copper without moving it. Compare by pin groups, not names | 2026-11 |
| `/` in a label is stored as `{slash}` by KiCad; a script may write it plain. Both spellings joined the same net in a KiCad 10 netlist | Normalise when comparing names (`schlib.norm`) | 2026-12 |
| A pin left unconnected in the schematic but connected on the PCB loses its net on "Update PCB from Schematic" (a regulator VIN did; the board would have lost a rail) | Before updating the PCB, compare the net of every pin between schematic and PCB | 2026-11 |
| `--schematic-parity` DRC at error severity showed 0 while warnings held 604 net-name mismatches | Run `--severity-all`; prove connectivity by pin groups (`net_groups.py`) | 2026-11 |

## Writing the file by script

| Trap | How to avoid | Date |
|---|---|---|
| Pin position: KiCad **rotates first, then mirrors** on screen (`(mirror y)` flips x after rotation, `(mirror x)` flips y). Fields of a symbol rotated 90 / 270 are stored at angle 90 to display horizontal; at 180, `justify right` displays as left | Use `schlib.Symbol.pins()`; check against an existing mirrored symbol's wires; export SVG before copying back | 2026-11 |
| Sub-sheet files have no top-level `(sheet_instances` / `(embedded_fonts`. Searching for them to insert objects lands inside `lib_symbols`: "Failed to load schematic", or the sheet silently disappears from the netlist | Insert new objects before the final `)` of the file; after writing, count parts in the netlist | 2026-11 |
| A symbol placed by script but missing from that sheet's `lib_symbols`: the part shows up in the netlist, its pins connect to nothing | Copy the library symbol into `lib_symbols` of the same sheet | 2026-11 |
| KiCad on Windows writes CRLF. Reading in text mode and writing back turns the whole file into LF; the diff shows every line | Python: open with `newline=''` for read and write; compare the diff with the backup, only edited lines may differ | 2026-11 |
| Auto net names of multi-unit parts carry the unit letter: `Net-(U22A-…)` | A regex that renames designators must accept the unit letter | 2026-11 |
| Script changes a value but keeps the old order code | Change value and code together; check code against value before every BOM export | 2026-11 |
| The board changed first (a button removed, test points added during layout) and the schematic has to follow. A new symbol with a fresh uuid makes parity report the board's footprint as extra and the symbol's as missing until "Update PCB from Schematic" is run | Give the new symbol the uuid that ends the footprint's path on the board (`(path "/<sheet uuid>/<symbol uuid>")`) and the same reference; parity is then 0 without touching the board. Render the block: a rewritten note can run past its frame | 2026-12 |
| A project library drew its power symbols upside down (bar at `(xy -1.27 -2.54)`, below the pin; y points up in `.kicad_sym`) and every instance was placed at 180°, so the sheet looked right. A second board copied the symbol and placed it at 0°: every rail symbol pointed down, ERC 0 and `sch_audit.py` 0. Only the PDF showed it | Before reusing a power symbol from another project, check the sign of the bar's y in the library. To fix a library drawn this way, flip the y of its graphics and remove the 180° from every instance in the same edit, then compare netlists. Export the PDF after any symbol change | 2026-12 |
| A script reported "all placed" while the check tool disagreed | Trust kicad-cli (ERC, netlist), not the count a script prints about itself | 2026-11 |

## Altium imports

| Trap | How to avoid | Date |
|---|---|---|
| 10 mil grid: about 60 % of parts off the 50 mil grid, ERC floods with `endpoint_off_grid`, new wires stop short of pins. The library was fine (all pins on grid) | `grid_snap.py` on a copy, compare netlists. KiCad's "Align Items to Grid" run by area misses items; the **Align** menu (left / right…) lines items up, it does not snap | 2026-11 |
| Net labels placed mid-wire with a dangling stub beyond (157 stubs on one 7-sheet project) | Cut the stub so the label sits at the wire end; only touch wires with exactly one open end and a label on their body. ERC dropped from 218 to 50 items on that project | 2026-11 |
| Local net labels were turned global so sheets would join | `glob2local.py`, then move the remaining globals into the port frame | 2026-11 |
| Frames drawn as four separate polyline strokes, not a rectangle | `sch_audit.py` joins strokes that share ends when it looks for the port frame | 2026-12 |
| Two `missing_footprint` ERC items for the imported title-block symbol | Ignore, or delete the imported title block and fill KiCad's own | 2026-11 |

## Working on the files

| Trap | How to avoid | Date |
|---|---|---|
| `kicad-cli` run on the project folder leaves lock files; the user's KiCad then reports the file as open elsewhere | Run it on a copy | 2026-11 |
| Cloud sync restored an older file from another machine under the main name and renamed the newer one `<name>-<machine>.<ext>` | Before writing, look for such conflict copies and check the file dates; merge pair by pair, keep the newer | 2026-12 |
