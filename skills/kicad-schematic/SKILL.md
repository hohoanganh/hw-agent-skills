---
name: kicad-schematic
description: Draw, redraw and tidy KiCad schematics in a hand-drawn engineering style, and check them with a script - parts inside a functional block joined by wires (not one label per pin), signal flow left to right, local labels for nets inside a sheet, global labels only for nets that cross sheets and gathered in one port frame at the top left, rails carried by power symbols, every object on the 50 mil grid, A3 sheets with a filled title block, English text. The bundled sch_audit.py reports T-joints without a junction, dangling wire ends, global labels used in one sheet, parts joined only by labels, single-pin nets, off-grid points, non-A3 sheets and non-ASCII text; glob2local.py and grid_snap.py fix the two most common mass problems on a copy, and net_groups.py proves the netlist did not change. Use when the user says "draw the schematic", "redraw this block", "tidy the schematic", "clean up after Altium import", "too many net labels", "use wires instead of labels", "global vs local label", "port frame", "off-grid", "endpoint_off_grid", "A3 sheets", "schematic style", "review schematic drawing", or edits a .kicad_sch file by script. For the electrical review of the circuit use kicad-design-review; for the board use kicad-pcb-layout.
license: MIT
compatibility: KiCad 7-10 schematic files; scripts need only Python 3 (standard library). kicad-cli is used for the single-pin net check and netlists. Checked on KiCad 10.0.1, Windows 11.
metadata:
  version: "1.0"
---

# KiCad schematic: drawing style and checks

A schematic is read by people long after the netlist is right: whoever reviews the circuit, lays out the
board, debugs the first prototype, or ports the design to another tool. The style below makes a sheet read
like a block diagram with values on it, and it also makes wiring mistakes visible. A block drawn as one label
per pin looks tidy but hides a floating pin: on a real board a buck converter's FB pin carried a label that
nothing else used, the converter ran open loop, and ERC said nothing because a global label is never
reported as dangling.

The rules, each with its reason: [references/drawing_rules.md](references/drawing_rules.md).
Traps met when editing `.kicad_sch` by hand or by script: [references/kicad_sch_traps.md](references/kicad_sch_traps.md).

## 0. Before touching the files

1. **A `~*.lck` file next to the project means it is open in KiCad.** Do not write. Ask the user to close it,
   or work on a copy and hand the result back.
2. **Edit a copy outside cloud-synced folders**, check it, then copy back. Never run `kicad-cli` on the project
   folder itself: it can leave lock files behind and the user's KiCad then complains.
3. **Take a netlist before any change** (on the copy):
   `kicad-cli sch export netlist -o before.net <copy>/<root>.kicad_sch`
4. Read the project's own notes (README, CLAUDE.md / AGENTS.md): symbol library, field names, designator
   scheme and naming that the project already settled override the defaults here.

## 1. Audit first (read-only)

```
python scripts/sch_audit.py <project folder> [--json audit.json] [--allow-generic]
```

| Level | Check | Meaning |
|---|---|---|
| ERROR | wire ends on the middle of another wire, no junction | Not connected (KiCad 10 ERC: `unconnected_wire_endpoint`). Cut the other wire at that point or add a junction |
| ERROR | local label with the name of a power symbol | Not joined to the rail. Use the power symbol |
| WARN | global label used in one sheet only | Should be a local label (`glob2local.py`) |
| WARN | global label outside the port frame / no port frame | Globals belong in one frame at the top left |
| WARN | port row without a local label of the same name | The circuit side of that row is not joined |
| WARN | rail carried by a global label | Use a power symbol |
| WARN | parts joined only by labels | Block drawn label-per-pin; redraw with wires |
| WARN | dangling wire end, global label mid-wire | Usually the stub left past a label on an Altium import |
| WARN | off-grid pins, wire ends, labels | `grid_snap.py` on a copy |
| WARN | paper not A3, empty title / rev / date, objects off the paper | Page rules |
| WARN | non-ASCII text in labels, notes, sheet names | Design files are written in English |
| WARN | single-pin net (via kicad-cli on a temp copy) | Floating pin, or a label that joins nothing |
| INFO | labels sitting directly on pins, `Device:R/C/L` symbols, `JP` / `CN` designators | House style |

Exit code 1 when an ERROR remains. Local labels lying on a wire are not reported: one label on the wire is
how a wired net gets its name.

## 2. Drawing or redrawing a block

Work block by block, never the whole sheet at once.

1. **List the block's parts and the nets that leave it.** Nets that leave the sheet go to the port frame;
   nets that leave the block but stay in the sheet get one local label each.
2. **Place by signal flow:** input connector or source on the left, the IC in the middle, the output on the
   right; feedback and support parts (FB divider, bootstrap, compensation) next to the pins they serve;
   decoupling capacitors in a row under or beside the supply pin, ground symbols below.
3. **Wire every connection inside the block.** Orthogonal wires only, on the grid; a junction at every
   T-joint; no wire across a part body; crossings without a junction only where unavoidable.
4. **Power with power symbols** (`+3V3`, `+24V`, `GND`, `GND_ISO`), positive rails named with a leading `+`.
5. **Name every named net with one local label on its wire**, lying along the wire.
6. **Frame the block** (rectangle, default colour) with a plain title, top left inside the frame
   (power stages may be titled by function, e.g. `24V to 3V8@3A`).
7. **Fields**: value, footprint and order code agree with each other; when a value changes, the order code
   changes with it (a script once kept the old code and the board was built with the wrong divider).
8. **Check** (section 4) before moving to the next block.

When the sheet comes from an Altium import, fix the mass problems first on a copy, in this order:
`grid_snap.py` (Altium works on a 10 mil grid), trim the stubs left past labels, `glob2local.py`
(Altium's net labels were often made global so sheets would join), then redraw block by block.

## 3. Fix tools (run on a copy, dry run first)

```
python scripts/glob2local.py <copy>            # list globals used in one sheet only
python scripts/glob2local.py <copy> --write    # turn them into local labels
python scripts/grid_snap.py  <copy>            # count off-grid coordinates
python scripts/grid_snap.py  <copy> --write    # snap them to 1.27 mm, keeping every connection
```

Both keep line endings and every byte they do not change. `glob2local.py` skips names equal to a power symbol
(a local label with that name would leave the rail) and names used by hierarchical pins. After it, nets inside a
sheet are named `/<sheet>/NAME`: the PCB shows renamed nets until "Update PCB from Schematic", which is expected.

`grid_snap.py` moves a hierarchical sheet box together with its pins. An earlier version snapped the sheet pins
alone: on the Tiny Tapeout demo board (sheet placed exactly half a step off grid) KiCad pulled each pin back onto
the box edge on load, the wires stayed at the snapped point, and 17 nets to the RP2040 sheet opened.
`net_groups.py` caught it (exit 1, 17 "only before" lines). Fixed 12/2026; after the fix the same board keeps
114 of 114 pin groups. If `grid_snap.py` reports `sheet_size_off_grid`, resize that sheet by hand.

### Project library

Rule: **one library per project, holding only the parts that project uses** (`references/drawing_rules.md`
section 4). A schematic that still pulls symbols from several libraries (KiCad's own, an Altium `.SchLib`, an
`-altium-import` cache, another project's library) is moved onto `<project>.kicad_sym`:

```
python scripts/project_lib_sym.py <copy> [--lib NAME] [--names names.json]          # dry run: old id -> new name
python scripts/project_lib_sym.py <copy> [--lib NAME] [--names names.json] --write
```

It takes each definition from the sheets' own `lib_symbols` cache (what is drawn now), merges symbols that end up
with the same name and the same graphics and pins, gives `_2` to same name with a different drawing, sets every
`lib_id` to `NAME:<symbol>` and every Footprint field to `NAME:<footprint>`, drops unused cache entries, leaves
`sym-lib-table` with one entry and runs `kicad-cli sym upgrade`. `--names` is a JSON map from the old short name to
a name by function (`{"CC0603KRX7R9BB104": "C"}`): imported libraries name a symbol after the part number of the
first part that used it, and the same symbol then serves other values. Run `kicad-pcb-layout/scripts/project_lib_fp.py`
next for the footprints. Prove it: `net_groups.py` before/after, the schematic PDF before/after (a pixel diff
per page should be 0), ERC `lib_symbol_issues` 0.

Checked on a 6-sheet, 108-part board imported from Altium (6 symbol sources, 48 library ids): 35 symbols, 89 of 89
nets unchanged, PDF pixel-identical, `lib_symbol_issues` 193 → 0. Two symbols of one kind whose pins sit at
different lengths (2.54 vs 3.81 mm) stay separate: merging moves the pin ends and opens the wires. If the user
wants them merged anyway, add a short wire from each new pin end to the old one and let them redraw.

## 4. Prove nothing broke

After every change, on the copy:

```
kicad-cli sch export netlist -o after.net <copy>/<root>.kicad_sch
python scripts/net_groups.py before.net after.net      # exit 0 = same pin groups
kicad-cli sch erc --severity-all --format json -o erc.json <copy>/<root>.kicad_sch
python scripts/sch_audit.py <copy>
kicad-cli sch export pdf -o check.pdf <copy>/<root>.kicad_sch   # look at it
```

- `net_groups.py` compares nets by their set of pins, so renames do not hide or fake a change. Any "only
  before / only after" line is a real connectivity change and must be explained.
- Compare ERC **by type**, before and after. Expected types with this style: `same_local_global_label` (one
  per port row), `power_pin_not_driven` (add a PWR_FLAG where the rail enters). Anything new is a finding.
- Look at the PDF or SVG. A script can produce a netlist-correct sheet with text on top of parts or mirrored
  fields; only the picture shows it.

Before handing the schematic to layout, list parts that may be redundant (0 ohm placeholders, stacked decoupling,
DNP footprints): `kicad-design-review/scripts/redundant_parts.py after.net`. Removing a part is cheap now and costs
re-routing later.

Report with numbers: "netlist 343/343 pin groups unchanged, ERC 218 → 50 (`unconnected_wire_endpoint`
171 → 2), 0 parts joined only by labels". Say what was not checked (for example: not opened in the KiCad GUI).

## 5. Editing `.kicad_sch` by script

Scripts are fine for mass edits (snap, relabel, swap a symbol graphic, renumber) when the netlist is compared
before and after. Read [references/kicad_sch_traps.md](references/kicad_sch_traps.md) first. The three that cost
the most:

- KiCad **rotates the symbol first, then mirrors** on screen. Pin position from the library:
  `y = -y_lib; x' = x cos r + y sin r; y' = -x sin r + y cos r`, then `(mirror x)` negates y', `(mirror y)` negates x'.
  `schlib.py` implements it.
- A sub-sheet file has no top-level `(sheet_instances` or `(embedded_fonts`; searching for those to insert
  new objects lands inside `lib_symbols`, and KiCad then fails to load the sheet or **silently drops it from the
  netlist**. Insert before the last `)` of the file and count parts in the netlist after writing.
- KiCad writes CRLF on Windows. Read and write with `newline=''` (Python) so a 3-line change does not rewrite
  the whole file.

## 6. Related skills

- Electrical review of the circuit, DRC / ERC / parity in one run: `kicad-design-review`.
- Symbols and footprints from LCSC part numbers: `kicad-lcsc-library`.
- Board layout: `kicad-pcb-layout`. Order package: `kicad-jlc-fab`.
