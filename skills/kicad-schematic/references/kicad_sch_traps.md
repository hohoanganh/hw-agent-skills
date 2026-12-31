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
| Swapping a symbol changed the name KiCad picks for a net that has no single driver (`RESET_N` became `LTE_RST`); the PCB then reports pad net mismatches | Diff net names, not only pins. Rename the PCB net to the new name, or add a label that fixes the name | 2026-12 |
| Power symbols imported from Altium share one library symbol across several nets (one `+3V3` bar used for `+3V8`, `VDDH`, ...). The net name follows the Value, but the hidden pin keeps the library name and shows as faint wrong text with hidden pins visible | Give each net its own power symbol whose pin name, Value and description equal the net name | 2026-12 |
| A local label and a global label with the same name on one sheet (`same_local_global_label`) | Only connected when they sit on the same wire. Check the netlist for nets split into `/sheet/NAME` and `NAME` before dismissing the warning | 2026-12 |
| **`top_level_sheets` in the `.kicad_pro` holds a different UUID from the `(uuid …)` at the top of the root `.kicad_sch`** (a project built from a copy of another project, or a root file written by a script). The KiCad 10 GUI takes the root UUID from the `.kicad_pro` and writes every `(path "/<uuid>/<sheet>"` with it; kicad-cli takes it from the `.kicad_sch`. After a save from the GUI, kicad-cli sees foreign paths: the part count is right, but **the netlist drops every unlabelled net** (186 to 84 nets, 765 to 562 pins on one board), ERC only adds `wire_dangling`, DRC parity reports hundreds of `net_conflict`. Rewriting the sub-sheet paths to the file UUID does not last: **the next save from the GUI writes them back** | Compare `top_level_sheets[].uuid` in the `.kicad_pro` with the `(uuid …)` at the top of the root file; compare the netlist before and after (`kicad-schematic/scripts/net_groups.py`) whenever the GUI has saved. Fix: change the `(uuid …)` at the top of the root `.kicad_sch` to the one in the `.kicad_pro` (one line) and leave the paths the GUI wrote | 2026-12 |

## Writing the file by script

| Trap | How to avoid | Date |
|---|---|---|
| Pin position: KiCad **rotates first, then mirrors** on screen (`(mirror y)` flips x after rotation, `(mirror x)` flips y). Fields of a symbol rotated 90 / 270 are stored at angle 90 to display horizontal; at 180, `justify right` displays as left | Use `schlib.Symbol.pins()`; check against an existing mirrored symbol's wires; export SVG before copying back | 2026-11 |
| Moving pins of a library symbol: every sheet that uses it has its own copy in `lib_symbols`, and the drawing follows that copy, not the library. The wires on the old pin ends stay where they were and now end in the air | Edit the library **and** the `lib_symbols` copy of each sheet in the same run, move the wire ends to the new pin positions, then ERC (`unconnected_wire_endpoint`, `pin_not_connected`) and `net_groups.py` before / after | 2026-12 |
| Field text of a mirrored symbol: with `(mirror y)` the justification is mirrored too, so `justify right` displays left-aligned | For a right-aligned look on a mirrored symbol write `justify left`; check in the PDF, not in the file | 2026-12 |
| A vertical local label (angle 90): `justify left bottom` makes the text run up the wire away from the anchor, `justify right bottom` makes it hang back down over the wire it names | Use `left bottom` for a label at the lower end of a vertical wire; look at the PDF | 2026-12 |
| Changing a part's ground from one ground to another (AGND to GND) by script: the net follows the power symbol's **Value**, the drawing follows its `lib_id` | Change both on that symbol instance, then `net_groups.py` before / after: only the pins you meant change group | 2026-12 |
| Naming a node with a new power symbol renames the net on the board at the next update (`Net-(U3-AVDD)` becomes `+3V3_AVDD`); a scripted board edit has to rename it by hand. A net class pattern such as `+*` then moves the net to the power class, with other widths and clearances | Replace the net name in the `.kicad_pcb` (all places, count them), run DRC with schematic parity, and compare pad nets before / after | 2026-12 |
| Sub-sheet files have no top-level `(sheet_instances` / `(embedded_fonts`. Searching for them to insert objects lands inside `lib_symbols`: "Failed to load schematic", or the sheet silently disappears from the netlist | Insert new objects before the final `)` of the file; after writing, count parts in the netlist | 2026-11 |
| A symbol placed by script but missing from that sheet's `lib_symbols`: the part shows up in the netlist, its pins connect to nothing | Copy the library symbol into `lib_symbols` of the same sheet | 2026-11 |
| KiCad on Windows writes CRLF. Reading in text mode and writing back turns the whole file into LF; the diff shows every line | Python: open with `newline=''` for read and write; compare the diff with the backup, only edited lines may differ | 2026-11 |
| Auto net names of multi-unit parts carry the unit letter: `Net-(U22A-…)` | A regex that renames designators must accept the unit letter | 2026-11 |
| Script changes a value but keeps the old order code | Change value and code together; check code against value before every BOM export | 2026-11 |
| The board changed first (a button removed, test points added during layout) and the schematic has to follow. A new symbol with a fresh uuid makes parity report the board's footprint as extra and the symbol's as missing until "Update PCB from Schematic" is run | Give the new symbol the uuid that ends the footprint's path on the board (`(path "/<sheet uuid>/<symbol uuid>")`) and the same reference; parity is then 0 without touching the board. Render the block: a rewritten note can run past its frame | 2026-12 |
| A project library drew its power symbols upside down (bar at `(xy -1.27 -2.54)`, below the pin; y points up in `.kicad_sym`) and every instance was placed at 180°, so the sheet looked right. A second board copied the symbol and placed it at 0°: every rail symbol pointed down, ERC 0 and `sch_audit.py` 0. Only the PDF showed it | Before reusing a power symbol from another project, check the sign of the bar's y in the library. To fix a library drawn this way, flip the y of its graphics and remove the 180° from every instance in the same edit, then compare netlists. Export the PDF after any symbol change | 2026-12 |
| Redrawing a sheet by script: power symbols whose lib id differs from the net name (`GND_POWER_GROUND` carries `GND`, `+3V3_BAR` carries `+3V3`) | Take the templates from the sheet's own power symbols keyed by the **Value** field, and keep each template's own rotation: an imported `_BAR` rail drawn bar-down at 0° is placed at 180°, forcing 0° draws it upside down | 2026-12 |
| Redraw keeps every pin group but the PCB still shows renamed nets | A net is named by the label on it: a wire drawn without the old label becomes `Net-(L1-Pad4)`. Compare names as well as pin groups (`net_groups.py` lists "renamed"), and keep two-pin parts on the same pad numbers (a resistor turned 180° swaps its pad nets on the PCB) | 2026-12 |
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
| Headings, frames and notes drawn between the paper edge and the drawing border: `sch_audit.py` only checks "off the paper", so an Altium import with headings at x 5 mm and port frames at x 10 mm passed while the PDF showed lines crossing the A3 border | After export, scan the PDF with PyMuPDF `page.get_drawings()` for anything outside the border (10 mm margin + 2 mm ruler on A3); move headings, rectangles and polylines only, never labels or wires | 2026-12 |

## Found on an imported SoC schematic (KiCad 10.0.6, 2026-12)

| Trap | How to avoid | Date |
|---|---|---|
| `(in_pos_files yes)` written into a symbol of a `.kicad_sch`: KiCad 10.0.6 does not load the sheet any more | After every scripted edit load the sheet with `kicad-cli sch export netlist` before going on | 2026-12 |
| A symbol instance with a `lib_name` that points to no entry in `lib_symbols` loses its pins; the sheet still opens | Compare the number of pins per part before and after | 2026-12 |
| A leftover wire of 0.165 mm: ERC reports an open end where nothing is visible | List wires shorter than half a grid step and delete them | 2026-12 |
| GND symbols with an empty Value create nets such as `NetC1_1` instead of GND | After an import list all power symbols with an empty Value | 2026-12 |
| `footprint_link_issues` in bulk after moving to a project library: the footprint filter of the symbol still has the old names | Update `ki_fp_filters` together with the Footprint field | 2026-12 |
