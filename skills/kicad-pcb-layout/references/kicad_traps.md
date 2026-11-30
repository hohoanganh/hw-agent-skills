# KiCad traps that already cost time (shared by all projects)

Most of these come from two real boards laid out with KiCad 10.0.1: a 4-layer mixed-signal board with an isolated
section and about 400 designators, and a 2-layer I/O board. Traps that belong to a single project stay in that
project's notes. This file keeps only the ones that can repeat on another board. Add new rows with the KiCad
version they were seen on.

## Checking and reading results

| Trap | How to avoid it |
|---|---|
| DRC without a zone refill does not see unconnected items that depend on zone fills (it reported 0 while 2 were really open) | Always pass `--refill-zones` |
| `--schematic-parity` reports 0 mismatches at error level but hundreds of net-name warnings | Run with `--severity-all`. The proof of correct connectivity is a pad-by-pad netlist comparison: a small script that reads the schematic netlist and the board and lists every pad whose net differs |
| The "unrouted" count in the Freerouting log is far from the real number of unconnected items | Import the SES, refill zones, run DRC |
| A script reports success while DRC finds hundreds of violations (label placement reported 416/416 placed, DRC found 199 overlaps) | Trust DRC + `layout_audit.py`, not the numbers a script reports about itself |
| Removing tracks from the DRC `track_dangling` list opened a connection | Remove dangling ends one at a time and rerun DRC after each removal |

## Editing the board with pcbnew / kicad-python

| Trap | How to avoid it |
|---|---|
| A via placed on top of a track of another net on an inner layer: on reopening, KiCad silently changes the net of the via and DRC reports no short | Before adding a via, check the distance to copper of other nets on **every** layer |
| `HitTest` on a track only considers the centre line, so a part gets placed on top of a wide track | Grow the test box by half the track width. Treat static copper areas as obstacles |
| An "inside the board" test using the 4 corners misses small cutouts | Sample densely along the component edges |
| After `Remove()`, the wrappers of other objects turn into broken `SwigPyObject`s | Read everything first, remove last. When editing a library, use one process per footprint |
| `update_items` (kicad-python) drops the 3D model when a part is moved | Reattach the 3D model right after the move and check with a render |
| The KiCad MCP server used so far can add tracks / vias but cannot delete them | Delete with kicad-python |
| Chamfering by cutting back and joining diagonally: the diagonal lies inside the corner and cuts into the pad the corner wraps around | Check clearance before chamfering each corner, run DRC after chamfering |
| Removing tracks by coordinate window cut the only feed path of a net. DRC showed just one line about an unconnected zone | After removing, list every copper fragment of the net together with the pads it touches |
| A wide track ending in a small pad sticks out and violates clearance | Neck down the last segment into the pad, run DRC |
| A home-made router that does not treat zone fill as an obstacle: tracks of another net run through the fill | Count copper fragments again after routing |
| Reading `.kicad_pcb` / `.kicad_sch` as text and writing it back: CRLF becomes LF and the diff covers the whole file | Read/write in binary or with `newline=''`. After writing, diff against the backup |
| Freerouting track ends that miss each other by a few micrometres (<= 6 um): the audit reports false T-junctions, and after snapping the ends together hundreds of zero-length segments appear (one board: 179 ends, 121 segments) | Snap track ends of the same layer / net within 6 um to one point (prefer a pad or via centre), then delete segments shorter than 2 um. A short tidy script does both steps |
| Removing staircases (a micro segment joining two parallel segments offset by 0.1 mm) by sliding the adjacent segment: 8 of 12 places violated clearance, one of them a 2 mm isolation rule. Freerouting staircases usually exist to dodge a neighbouring net | Fix place by place, run DRC after each group, keep only the places where DRC is clean. Two pads slightly offset: let the track enter the pad off-centre within the audit threshold instead of a staircase. Tight bus: align the whole run and move the via at the end, do not move the long track |
| A staircase between two parallel 45 degree segments cannot be stretched: joining them with a horizontal / vertical segment gives a length equal to the offset (0.099 mm), which is always a micro segment | The offset itself has to go (align the two segments). There is no way to redraw the staircase long enough |
| pcbnew `PCB_TRACK` is not hashable (`set()` raises `unhashable`) | Keep a set of `id(track)` while holding the list of wrappers alive |
| PowerShell: piping `layout_audit.py` into `Select-Object -First N` kills the process before `--json` is written (corrupt JSON file) | Redirect stdout to a file and read the file. Do not pipe into `Select-Object -First` |
| Switching the GND zone to Thermal: DRC reports `starved_thermal` (an 0603 pad squeezed between tracks gets only 1 spoke). A `min_resolved_spokes` rule in `.kicad_dru` could not lower the 2-spoke requirement (KiCad 10.0.1) | Try rotating the spokes per pad (`PAD.SetThermalSpokeAngleDegrees`: 45 degrees is usually enough). Set large pads (SOIC, SMA, optocoupler) to Solid individually. A small pad with no other way out gets Solid individually, with the reason written down |
| `ZONE.SetOutline(shape)` from Python crashes the process (exit code -1073741819) on fill / save: the function takes ownership of the pointer and Python frees it again | Edit the outline in place: `o = z.Outline(); o.RemoveAllContours(); o.NewOutline(); o.Append(...)` or `o.BooleanAdd(...)`. Never pass a new `SHAPE_POLY_SET` into `SetOutline` |
| KiCad's Python has no PyMuPDF, and you need a cropped image of a board region | Export a PDF with `kicad-cli pcb export pdf --mode-single --layers ...` (page coordinates = board coordinates, mm), then crop with a system Python that has `fitz` |
| Rotating spokes can disconnect the pad completely: `starved_thermal` disappears but the pad moves to `unconnected_items` (seen on one capacitor at a 30 degree spoke angle) | After changing spokes, look at both the error count and `unconnected_items` |
| Deleting the items DRC reports as `track_dangling` breaks connections: a long segment that connects several pads along its length (a power rail through 3 resistors) is reported as dangling only because one end overshoots. Deleting the whole segment loses the connections, and after a few rounds the chain is gone | Pick the exact object by its `uuid` from the DRC JSON. Trim the overshooting end of a reported segment back to the farthest remaining connection point, and delete a segment only when it has no connection point left. After each round check that `unconnected_items` did not grow |
| A home-made grid router puts track ends at the cell centre next to the copper edge: KiCad treats them as dangling, and the dangling cleanup that follows deletes the whole newly routed chain | After importing the tracks, extend every end that does not touch copper along the segment direction (<= 0.4 mm) until it is inside the copper. Do not mass "pull ends to the via centre" (it makes tracks cross) |
| Freerouting 2.5 ran 100 passes without connecting one more net (open count unchanged) when the DSN kept only a few nets and the rest were deleted from the network section (log: `via net 'GND' not found`) | Do not raise the pass count. Route the last few connections by script / hand and verify with DRC |
| `ExportSpecctraDSN` exports zones by their **outline**, and Freerouting knows nothing about zone priority: a GND plane on In1 covering the whole board overlapped the isolated ground zone. With a 1 mm isolation clearance no via could be placed in the isolated area, and the isolated 3.3 V rail stayed open at 31 connections in every run | In the DSN, replace the outline with the outline minus the higher-priority zones (+ isolation clearance): `SHAPE_POLY_SET.BooleanSubtract`, then `Fracture` |
| A keepout between two pads that fills the gap up to the pad edges: Freerouting adds its 0.2 mm clearance to the keepout and blocks the escape from the pads as well. Fanout escaped only 50 % of the SMD pins | Make the keepout a thin 50 um strip in the middle of the gap, and only for gaps >= 0.45 mm (in a narrower gap DRC already keeps tracks out) |
| Freerouting 2.5: pass 2 onward is worse than pass 1 (389 -> 590 to 616 unrouted) and then falls back to pass 1. Exporting a DSN from the routed board to continue makes fanout rip up the old tracks, with a worse result (213 -> 625) | Run `max_passes=1` and compare variants by DRC after import. Patch the rest by script. `(fanout off)` in the `-dr` file has no effect |
| Net names in `pcbnew` are escaped (`PC4{slash}SPI_SCK`), while the `kicad-cli pcb drc` JSON writes `PC4/SPI_SCK`: a script that takes the net from DRC and compares it with `GetNetname()` treats the pads of the net itself as obstacles, so no net with `/` in its name can be routed (25 connections on one board) | Compare with `o.GetNet().GetDisplayNetname()` (KiCad 10 has no `pcbnew.UnescapeString`). To find a net by its DRC name, build a table `{n.GetDisplayNetname(): n}` instead of calling `FindNet` |
| A home-made grid router gives up at the start point (opens 1 cell) when the start is a track end / zone that sits exactly one clearance away from copper of another net. With 0.5 mm pitch pins, a 0.1 mm grid puts the pad centre off-grid and violates clearance | Open the cells that lie on copper of the net itself (tracks, vias, filled zone) around the start / end point. For 0.5 mm pitch pins use a 0.05 mm grid |
| Copying the "board standard" from a reference project brings its layer count along (a 2-layer board became 4-layer from the reference and had to be converted back after routing was finished) | Ask about the layer count, or check it against the original file, before copying a stackup |
| `pcbnew.SaveBoard()` into a folder whose `.kicad_pro` does not belong to the loaded board (board loaded from another file name) writes a default `.kicad_pro`: DRC then reports hundreds of track width / via / clearance errors that are not real | Load and save the board under the project's own file name, keep a copy of `.kicad_pro`, compare its size after the script |
| Running `kicad-cli` on a project that is open in KiCad (in a cloud-synced folder) left a `.kicad_pro.lck` that could not be removed; KiCad showed an error dialog | Run `kicad-cli` only on a copy of the project |
| KiCad 10 Python: `FOOTPRINT.GetFieldCount()` no longer exists and `PCB_FIELD(...)` needs a `FIELD_T` | Use `HasField(name)`, `SetField(name, value)`, `GetField(name)` |
| Replacing a footprint by one with a courtyard (test point pad with a 1 mm courtyard ring) creates courtyard overlaps between parts placed close together | Nudge the part **along the direction of its own track** and move the track end with it; any other direction bends a straight or 45 degree track |
| A clean-up that deletes zero-length track segments board-wide also touched nets nobody asked to change | Limit clean-ups to the nets you edited, then compare DRC counts before / after |

## Editing schematic files from scripts

| Trap | How to avoid it |
|---|---|
| Script computing schematic pin positions of a rotated + mirrored symbol gets them wrong | KiCad rotates first, then mirrors (`(mirror x)` flips Y after the rotation). Check the formula against existing wire end points before trusting it (KiCad 10.0.1) |
| A symbol inserted by script is listed in the netlist but none of its pins connect | Each sheet keeps its own copy of every symbol it uses in `(lib_symbols ...)`. Copy the definition into that sheet's `lib_symbols` too, then compare the netlist pin by pin (`scripts/netlist_diff.py`) |
| Inserting text before `(sheet_instances` or `(embedded_fonts` in a sub-sheet lands inside `lib_symbols`: KiCad cannot load the file and the netlist silently loses the whole sheet | Sub-sheets have neither at top level. Insert before the final `)` of the file and count components in the netlist afterwards |
| Renaming references breaks auto-generated net names: PCB pads keep `Net-(D223-K)` while the schematic now says `Net-(D26-K)`; multi-unit parts use `Net-(U12A-OUTA)` | Rewrite `Net-(REF-` / `unconnected-(REF-` in the PCB with the same map, allowing a unit letter after the number (`scripts/renumber_refs.py` does both) |
| Swapping a symbol changed the name KiCad picks for a net that has no single driver (`RESET_N` became `LTE_RST`); the PCB then reports pad net mismatches | Diff net names, not only pins. Rename the PCB net to the new name, or add a label that fixes the name |
| Power symbols imported from Altium share one library symbol across several nets (one `+3V3` bar used for `+3V8`, `VDDH`, ...). The net name follows the Value, but the hidden pin keeps the library name and shows as faint wrong text with hidden pins visible | Give each net its own power symbol whose pin name, Value and description equal the net name |
| Labels placed mid-wire with the far end dangling (Altium habit): ERC `unconnected_wire_endpoint`, and ERC reports the wire start, not the dangling end | Move the label to the dangling end and turn the text back over the wire. Check both ends before deciding which one is open |
| A local label and a global label with the same name on one sheet (`same_local_global_label`) | Only connected when they sit on the same wire. Check the netlist for nets split into `/sheet/NAME` and `NAME` before dismissing the warning |

## Renaming references in documents

| Trap | How to avoid it |
|---|---|
| Renaming references in documents with a regex hit things that only look like references: part names (`ESP32-C6`), requirement IDs (`R1`, `D2`), radii (`R2,5`), ranges (`C90-C97`, only the first end renamed), and references right after an escaped `
` in code strings were missed | Scan first and print each hit with context; exclude a preceding `-`; fix ranges and code strings by hand |

## Libraries, import from Altium, exporting files

| Trap | How to avoid it |
|---|---|
| Footprints imported from Altium carry a solder paste margin of -100 mm, so there is no stencil opening | Check the paste settings of every newly imported footprint |
| Static copper areas imported from Altium do not avoid new pads / tracks, which causes shorts | Convert them to KiCad zones or remove them |
| The Footprint Editor always shows F.Fab / B.Fab. Drawing on them puts the drawing on the board | Do not draw on the Fab layers |
| The Gerber plot settings saved in the board select extra layers: Fab, Courtyard, Margin, Comments | Select the layers again before sending files to the fab |
| On some installs the stock KiCad libraries are disabled in the global library tables | To use `power:` symbols / stock footprints, enable them again (`%APPDATA%\kicad\<version>\*-lib-table` on Windows) |
| Freerouting 2.5.0 does not run on Java 21 | Use Java 25 |
| `pcbnew.LoadBoard` from a script opens a modal "Message" box when a font is missing; an unattended run hangs with no output | Call `wx.LogNull()` right after `import pcbnew` and give every subprocess step a timeout |
| A review script that copies only the files in the project folder leaves out hierarchical sheets kept in subfolders: the netlist is nearly empty and parity reports dozens of false issues | Follow the `Sheetfile` properties from the root sheet and copy each file with its relative path |
