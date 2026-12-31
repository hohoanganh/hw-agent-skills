# Schematic drawing rules, with the reason for each

These rules were settled while redrawing a 9-sheet, 450-part board (power, battery charger, MCU module,
Ethernet, LTE modem, isolated RS-485 / RS-232, relay I/O) imported from Altium into KiCad, and on a smaller
2-layer remote I/O board. A rule that does not fit a case is applied by its reason, and the exception is
written down, not silently skipped.

Tags: **[audit]** = `sch_audit.py` checks it; **[eye]** = check on the PDF / SVG.

## 1. Page

| Rule | Why |
|---|---|
| Every sheet A3, the root sheet (sheet symbols only) and any cover or power-tree page included **[audit]** | One paper size prints and reads the same; mixed A4 / A2 sheets shrink text on paper |
| Title block filled on every sheet: Title, Rev, Date **[audit]** | A printed page must say what and which revision it is |
| Revision written as `X.Y` (`0.1` first prototype, `1.0` first release) | Sorts and compares as text; old files may carry other forms, keep them |
| Nothing outside the paper frame **[audit]** | Off-page objects are not printed and get lost |
| Every object on the 50 mil (1.27 mm) grid: library pins at multiples of 1.27 from the symbol origin, parts, wires, labels **[audit]** | Off-grid ends do not snap; a wire drawn later stops 0.25 mm short of a pin and does not connect. Altium imports keep a 10 mil grid (ERC floods with `endpoint_off_grid`) |

## 2. Blocks

| Rule | Why |
|---|---|
| One functional block = one frame (rectangle, default colour), plain title (not bold, not italic) at the top left inside the frame. Power stages may be titled by what they do, e.g. `24V to 3V8@3A` **[eye]** | The sheet reads as a block diagram; the title says the job, not the part number |
| Signal flow left to right: input on the left, IC in the middle, output on the right; feedback and support parts beside the pins they serve **[eye]** | Same reading direction as the board and as a block diagram |
| **Inside a block, parts are joined by wires**, not by a label on each pin **[audit]** | A label-per-pin block hides a floating pin: a label used once looks connected. Real case: a buck FB pin on a lone label, converter ran open loop, ERC silent |
| A label at the end of a short stub on every pin is still label-per-pin. The audit flags a part whose every pin ends in its own stub to a label or power symbol, with no wire to another part (WARN). Two cases are accepted and reported as INFO: a pull-up / pull-down drawn rail - resistor - label (better wired to its pin when the pin is in the same block), and a connector that is the board's interface **[audit]** | Stubs make the sheet look wired while it is still a label list. Seen on an Altium-imported camera board: 42 parts drawn this way on one sheet |
| A single-sheet board has no global labels, so its port frame is the board-to-board or main connector itself: place that connector at the top left, its pins running to short labels, and draw the circuit to the right **[eye]** | Same reading order as a multi-sheet set: interface first, circuit after |
| New parts go next to the block they belong to, not into a "new parts" area | A dump area is where they stay forever, unreviewed |
| No wire across a part body; crossings without a junction only when unavoidable **[eye]** | Crossings read as joints on a printed page |
| Decoupling caps in a row at the supply pin they serve, ground symbols below | Reviewer counts caps per pin at a glance |
| A connector or header drawn with its pins pointing **down or sideways into free space**, each pin with its own short wire: a label, or its own ground symbol per ground pin. The supply pin loops round to a power symbol pointing up. No wire of one pin crosses the wire of another **[eye]** | A 1x7 debug header drawn pins-up had its two ground pins joined by a wire that crossed three signal wires; the printed sheet read as four joints |
| A row of pull-ups (I2C, open-drain lines): resistors side by side, each a straight wire down to its own label, labels at the same height and reading the same way **[eye]** | Staggered labels and a label on top of a frame line were the first things a reviewer marked on one sheet |
| A ground tie (0 ohm or net tie joining AGND and GND) sits in its own small frame with a one-line note on where the grounds meet **[eye]** | The single meeting point of two grounds is a design decision; buried in a corner note it gets copied, moved or doubled |
| The supply node behind a ferrite or filter inductor that feeds a sensitive pin gets a power symbol of its own name (`+3V3_AVDD`) **[eye]** | Unnamed, it becomes `Net-(U3-AVDD)` on the board, falls into the default net class with signal widths, and no one can search for it |
| A power-tree page (frames, text, arrows only): solid line = power, dashed arrow = control, dashed frame = not fitted (DNP) | Shows the whole power path on one page without parts |

## 3. Labels and power symbols

| Rule | Why |
|---|---|
| Net that stays in one sheet: **local label** (`label`) **[audit]** | Global scope for a local net invites accidental joins with another sheet's net of the same name |
| Net that crosses sheets: **global label**, and only those **[audit]** | Makes the sheet's interface explicit |
| **All global labels of a sheet sit in one port frame at the top left.** Each row: global label, a short wire (2.54 mm), a local label of the same name. Global on the left, local on the right. Inside the circuit only local labels **[audit]** | The interface of a sheet is read in one place, like a connector pin list. Adding a cross-sheet signal means adding a row to the frame on **both** sheets |
| ERC `same_local_global_label` for these rows is expected, not an error | Each row deliberately pairs the two label types |
| Every named net keeps **one** local label on its wire, lying along the wire (horizontal on a horizontal wire) | Gives the net a readable name in the netlist and on the PCB; more labels than that is label-per-pin again |
| A label that connects goes at the **end** of a short wire, never in the middle of a wire with a stub beyond it **[audit]** | Altium imports leave a dangling stub past the label: ERC `unconnected_wire_endpoint` by the hundred |
| Rails by **power symbols**, positive rails named with `+` (`+3V3`, `+24V`, `+VBAT_LTE`); never a global label for a rail **[audit]** | A rail is everywhere; a power symbol is global by nature and reads as a rail |
| A label with the same name as a power symbol must not be a local label **[audit, ERROR]** | It is not joined to the rail: converting such a global to local cuts the net. Keep it global or replace it by the power symbol |
| Avoid **four-way junctions**: no point where wires leave in all four directions. Split it into two T-joints at least one grid step apart (move the part or the power symbol to one side) **[eye]** | A junction dot is small; on a faded print four wires meeting read as two wires crossing without a connection |
| Power symbols **point up**, ground symbols **point down**, never sideways. Where the anchor sits under other parts or text, extend the wire to free space and put the symbol there. A `PWR_FLAG` on a ground net hangs down too. The direction lives in the library drawing: a power symbol has its pin at `(0 0)` pointing 90° and its bar and name at positive y in the `.kicad_sym` file, and is placed at 0°; never a symbol drawn upside down and placed at 180° to compensate **[audit]** (direction taken from the drawing, `power` check) | A rail read at a glance: up is supply, down is return. A sideways symbol reads like a label or a connector pin |
| Separate ground symbols per isolation domain (`GND`, `GND_ISO`, chassis) | The isolation barrier is visible on the sheet |
| Two nets with confusingly close names (`VBAT+` after the fuse vs `BAT+` at the charger output) get a note on the sheet and in the project notes | Real mix-ups happened when editing the power block |

## 4. Symbols and fields

| Rule | Why |
|---|---|
| Use the project's / house library symbols; generic `Device:R`, `Device:C` only when the library has nothing, and say so **[audit, INFO]** | One drawing style across the set |
| **One library per project, holding only the parts that project uses**: `<project>.kicad_sym`, `<project>.pretty`, `<project>.3dshapes` in the project folder, one entry each in `sym-lib-table` / `fp-lib-table`. A part taken from the KiCad libraries, another project or an import is copied in first; 3D models included, not pointed at the KiCad install folder | Updating a footprint or symbol to fix this board must not change any other board; a project that only opens with someone else's library or KiCad version cannot be rebuilt later |
| Building that library from an existing design: symbols from the sheets' own `lib_symbols` cache (the picture stays the same), footprints exported from the **board** when the board copies were edited after import; then prove it with the netlist before/after, a pixel diff of the schematic PDF, ERC `lib_symbol_issues` and DRC `lib_footprint_mismatch` | The cache is what is drawn now; an old library file may differ from it. On a real board, 31 footprints had been hand-edited (fab layer, silkscreen, mounting holes) and re-loading them from the old library would have undone the work |
| Name a shared symbol by function (`R`, `C`, `LED`, `D_TVS_Bi`), an IC by its part number; the order code lives in the part's fields | A capacitor symbol named after a 100 nF part number but used for 10 uF parts misleads every reader |
| House style for passives: resistor as a **zigzag**, non-polarised capacitor as **two thin plates about 2 mm wide**, polarised capacitor keeps its polarity mark, inductor as **four arcs** with pin numbers hidden | Matches the style of the existing Altium sheets the team reads |
| **Every part body has the standard colour**: closed shapes (IC and connector boxes, diode and LED triangles, fuse, crystal, optocoupler, test point, jumper) use fill `background`, arrow heads use fill `outline`, and no symbol carries a colour of its own. No white or empty bodies. Resistor zigzag, capacitor plates, coil arcs and power symbols have nothing to fill **[audit]**; fix with `symbol_color.py` | Imported symbols (Altium, EasyEDA) come in white or with fixed line colours, so one sheet mixes white and yellow parts and looks unfinished; a fixed colour also ignores the reader's theme |
| Swapping a symbol graphic: keep value, footprint and the position of pin 1; compare the netlist before and after | A symbol swap that moves pin ends silently disconnects wires |
| No pin name of a symbol overlaps another pin's name or number. Two adjacent pins with long names on facing edges (bottom row next to a side row) move apart by one or two grid steps in the library, then the wires on the sheet follow **[eye]** | `PVDDL` written over `OUTL+`, and `GND` run into `D1-` as "GNDD1-", on two symbols of one review; ERC and the audit are silent about text |
| One field set for the whole project (for example `Manufacturer`, `Manufacturer Part Number`, `LCSC Part Number`, `Package`) | BOM scripts and the order house read one column name; old scripts keep generating old names, check after running them |
| A value change changes the order code in the same edit | A script once changed R values but kept the old part codes: the board would have been built with a 2.1 V rail instead of 3.9 V |
| Reason for a non-obvious part choice in a `Design_Note` field, in English | It travels with the part into the BOM and the PCB |
| DNP parts marked DNP in the field and on the sheet | Assembly and review see the same thing |

## 5. Designators

| Rule | Why |
|---|---|
| Capacitors `C`, resistors `R`, **every connector, header and jumper `J`** (not `JP`, `CN`, `P`) **[audit, INFO]** | One prefix per kind; jumpers are connectors to the assembly house |
| IC and box symbols: designator (`U1`) **outside the body, above it, right-aligned** to the body's right edge; value / part number (`STM32F030K6T6`) **outside the body, below it, right-aligned** the same way. Fields justified right, one grid step (1.27 mm) clear of the body and of pin tips on that side, never inside the box. When bottom pins run down to ground symbols, the value goes under the ground symbols and their rail names **[eye]** | Text inside the body mixes with the pin names; a fixed corner lets a reviewer find the reference and part number of every IC without searching |
| Number per sheet, then by position; one test point type (symbol `TP`, round pad) | Finding a part from its number on a large set |
| Renaming a designator renames it everywhere: schematic, PCB, auto net names (`Net-(JP7-A)` → `Net-(J7-A)`), design-rule files, documents. Keep a CSV old → new | Notes and reports written before the rename still use old numbers |

## 6. Text

| Rule | Why |
|---|---|
| Everything inside design files in **English**, short, ASCII, standard terms (`RS485 ISOLATION`, `DNP`, `KEEP OUT`): labels, sheet names, notes, frame titles, title block, and **every symbol field** (Value, Description, Design_Note, assembly and vendor fields). Vietnamese written without diacritics is not English either. Vendor names copied from LCSC with Chinese text keep the Latin part (`HCTL(华灿天禄)` becomes `HCTL`). Unit signs copied from distributor descriptions (Ω, ±, ℃) are accepted in fields only **[audit]** | Fields travel into the BOM, the PCB and the order; read by fabs, other engineers, customers and tools; non-ASCII breaks some exporters and fonts. Seen on one camera board set: 14 Vietnamese descriptions and notes, 20 Chinese vendor fields, Vietnamese rule names, all passing the old non-ASCII check because they had no diacritics |
| Text never on top of a part, a wire or another text **[eye]** | Check on the PDF; scripts misjudge text width |
