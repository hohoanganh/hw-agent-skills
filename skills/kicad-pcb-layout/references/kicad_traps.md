# KiCad traps: checking and scripted edits

Seen on KiCad 10.0.1. Routing traps: `autorouter_traps.md`. Libraries, 3D models, imports, work copies, Local
History: `project_file_traps.md`. Schematic files: `kicad-schematic/references/kicad_sch_traps.md`. Add a new row
with the KiCad version; a trap that belongs to one project stays in that project.

## Checking and reading results

| Trap | How to avoid it |
|---|---|
| A reference designator at 180 degrees with "Keep upright" off prints upside down on the silkscreen. DRC says nothing and a small 3D render hides it | A label placement script sets the drawn angle (`GetDrawRotation`) to 0 or 90 and calls `SetKeepUpright(True)`; `layout_audit.py` reports `silk_text_upside_down` (symbols with no letter or digit, such as "+", are skipped) |
| DRC without a zone refill does not see unconnected items that depend on zone fills (it reported 0 while 2 were really open) | Always pass `--refill-zones` |
| `--schematic-parity` reports 0 mismatches at error level but hundreds of net-name warnings | Run with `--severity-all`. The proof of correct connectivity is a pad-by-pad netlist comparison: a small script that reads the schematic netlist and the board and lists every pad whose net differs |
| A script reports success while DRC finds hundreds of violations (label placement reported 416/416 placed, DRC found 199 overlaps) | Trust DRC + `layout_audit.py`, not the numbers a script reports about itself |
| Removing tracks from the DRC `track_dangling` list opened a connection | Remove dangling ends one at a time and rerun DRC after each removal |
| The diode symbol numbers pin 1 = anode while the footprint numbers pad 1 = cathode (silkscreen bar at pad 1). DRC, schematic parity and the netlist diff are all clean, yet the silkscreen and the CPL corner show the polarity reversed against the circuit. Seen on a relay flyback diode: assembled to the silkscreen, it shorts the supply when the relay turns on | Before exporting the fab package, check the polarity mark of every diode, LED and polarised capacitor against the nets in the schematic (`kicad-jlc-fab/scripts/pin1_dir.py`, rows marked for review). Fix: rotate the footprint 180 degrees in place and swap the two pad numbers, nets stay on the existing copper |
| One mistake in `.kicad_dru` (a misspelt constraint name, a missing parenthesis, or a **UTF-8 BOM**; PowerShell 5.1 `Set-Content -Encoding utf8` adds one) makes KiCad **ignore the whole file**. kicad-cli says nothing, exits 0, and DRC looks "cleaner" | Write rule files from Python (UTF-8 without BOM). After every edit run `jlc_rules.py check <board> --drc`, which inserts a canary rule into a copy to prove the file is read (KiCad 10.0.1) |
| A looser custom rule **overrides** the Board Setup constraint: with the board minimum track width at 0.3 mm, adding a rule `track_width min 0.01mm` gives 0 DRC errors. Board Setup is a floor only when no rule matches | Every rule in `.kicad_dru` must itself respect the fab floor; `jlc_rules.py check` checks rule by rule |
| A later rule in `.kicad_dru` wins over an earlier one (same constraint type, same matching objects). An unconditional rule at the end of the file overrides every conditional rule above it (HV, isolation, ...) | Put the fab floor block at the **top** of the file; project rules come after it |
| The violation description in the DRC JSON is not reliable about which rule fired: a `track_width` violation caught by a custom rule still says "board setup constraints" (a `hole_clearance` violation names the rule correctly) | Do not filter violations by rule name. To learn which rule fires, toggle the rule on a copy |

### Found on an 8-layer SoC board (KiCad 10.0.6, 2026-12)

| Trap | How to avoid it |
|---|---|
| 576 imported footprints had **no courtyard**: bodies lay on top of each other and DRC was clean. Rules with `intersectsCourtyard()` never fired either | `footprint_health.py` right after the import; add courtyards before placing. Confirm with the STEP model, not only with courtyards |
| All 68 pads of a QFN had no solder paste after an Altium import; nothing reports it | `footprint_health.py`, line `no_paste` |
| A Kelvin or feedback track has the **same net name** as the rail it measures. A zone or a router joins the two at the wrong place, and DRC sees one net | List the parts that `footprint_health.py` calls `same_net_part`, look at each sense track by eye. Better: a net tie in the schematic so the sense line has its own name |
| DRC stops counting at 199 per type (499 for unconnected items) | A count of exactly 199 or 499 is "at least" |
| A check ran into its time limit and the **old** report was read as the new one | Delete the report first, or write each run to a new name |
| DRC on a copy without its `.kicad_pro` filled the zones with default clearances: 56 false unconnected items | Copy the whole project folder |
| Counting "vias in pads" by comparing centres found 2 of 316 | Test the via against the pad shape (`footprint_health.py` does). The number decides the via-filling option of the order |
| Two supply domains 0.3 mm apart, and an isolator placed the wrong way round, passed because no rule named the domains | Before gate A: one `clearance` rule per pair of domains, and a table of the measured smallest distance per pair |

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
| Reading `.kicad_pcb` / `.kicad_sch` as text and writing it back: CRLF becomes LF and the diff covers the whole file | Read/write in binary or with `newline=''`. After writing, diff against the backup |
| A staircase between two parallel 45 degree segments cannot be stretched: joining them with a horizontal / vertical segment gives a length equal to the offset (0.099 mm), which is always a micro segment | The offset itself has to go (align the two segments). There is no way to redraw the staircase long enough |
| pcbnew `PCB_TRACK` is not hashable (`set()` raises `unhashable`) | Keep a set of `id(track)` while holding the list of wrappers alive |
| PowerShell: piping `layout_audit.py` into `Select-Object -First N` kills the process before `--json` is written (corrupt JSON file) | Redirect stdout to a file and read the file. Do not pipe into `Select-Object -First` |
| Switching the GND zone to Thermal: DRC reports `starved_thermal` (an 0603 pad squeezed between tracks gets only 1 spoke). A `min_resolved_spokes` rule in `.kicad_dru` could not lower the 2-spoke requirement (KiCad 10.0.1). Worse, on a second board the same rule made kicad-cli **drop another custom rule in the file without a word** (a relaxed clearance for a fine-pitch IC): 12 false clearance errors appeared, and `jlc_rules.py check` still passed because the rest of the file was read | Do not use `min_resolved_spokes`. Try rotating the spokes per pad (`PAD.SetThermalSpokeAngleDegrees`: 45 degrees is usually enough). Set large pads (SOIC, SMA, optocoupler) to Solid individually. A through-hole pin or connector pad that reaches ground on an inner layer can instead get a small rule area on the outer layer (no copper fill, pad size + 0.5 mm) so the pour stops short of it. A small pad with no other way out gets Solid individually, with the reason written down. After any rule edit compare the DRC counts by type before and after |
| `ZONE.SetOutline(shape)` from Python crashes the process (exit code -1073741819) on fill / save: the function takes ownership of the pointer and Python frees it again | Edit the outline in place: `o = z.Outline(); o.RemoveAllContours(); o.NewOutline(); o.Append(...)` or `o.BooleanAdd(...)`. Never pass a new `SHAPE_POLY_SET` into `SetOutline` |
| KiCad's Python has no PyMuPDF, and you need a cropped image of a board region | Export a PDF with `kicad-cli pcb export pdf --mode-single --layers ...` (page coordinates = board coordinates, mm), then crop with a system Python that has `fitz` |
| Rotating spokes can disconnect the pad completely: `starved_thermal` disappears but the pad moves to `unconnected_items` (seen on one capacitor at a 30 degree spoke angle) | After changing spokes, look at both the error count and `unconnected_items` |
| Deleting the items DRC reports as `track_dangling` breaks connections: a long segment that connects several pads along its length (a power rail through 3 resistors) is reported as dangling only because one end overshoots. Deleting the whole segment loses the connections, and after a few rounds the chain is gone | Pick the exact object by its `uuid` from the DRC JSON. Trim the overshooting end of a reported segment back to the farthest remaining connection point, and delete a segment only when it has no connection point left. After each round check that `unconnected_items` did not grow |
| Net names in `pcbnew` are escaped (`PC4{slash}SPI_SCK`), while the `kicad-cli pcb drc` JSON writes `PC4/SPI_SCK`: a script that takes the net from DRC and compares it with `GetNetname()` treats the pads of the net itself as obstacles, so no net with `/` in its name can be routed (25 connections on one board) | Compare with `o.GetNet().GetDisplayNetname()` (KiCad 10 has no `pcbnew.UnescapeString`). To find a net by its DRC name, build a table `{n.GetDisplayNetname(): n}` instead of calling `FindNet` |
| Copying the "board standard" from a reference project brings its layer count along (a 2-layer board became 4-layer from the reference and had to be converted back after routing was finished) | Ask about the layer count, or check it against the original file, before copying a stackup |
| `pcbnew.SaveBoard()` into a folder whose `.kicad_pro` does not belong to the loaded board (board loaded from another file name) writes a default `.kicad_pro`: DRC then reports hundreds of track width / via / clearance errors that are not real | Load and save the board under the project's own file name, keep a copy of `.kicad_pro`, compare its size after the script. It happened again with a script that loaded a temporary backup (`out/x_pre.kicad_pcb`) and saved into the project folder: `.kicad_pro` went back to defaults (17 kB to 9 kB) and DRC showed 199 `track_width` + 112 `clearance` false errors. To rerun from a backup, **copy it over the project file and load from there**. Before every DRC compare the hash of `.kicad_pro` with the original |
| Running `kicad-cli` on a project that is open in KiCad (in a cloud-synced folder) left a `.kicad_pro.lck` that could not be removed; KiCad showed an error dialog | Run `kicad-cli` only on a copy of the project |
| KiCad 10 Python: `FOOTPRINT.GetFieldCount()` no longer exists and `PCB_FIELD(...)` needs a `FIELD_T` | Use `HasField(name)`, `SetField(name, value)`, `GetField(name)` |
| Footprints converted from EasyEDA / LCSC draw the courtyard right on the pad edge (0.02 to 0.03 mm). DRC passes, but the JLC spacing rules (courtyard to courtyard) then only measure pad to pad, so the board is denser than the rules intend | Check with `layout_audit.py` (`courtyard_tight`) or `check_lib.py` right after import; redraw the courtyard outside pads and body in the library (0.15 mm for 0201/0402, 0.25 mm for other parts, `layout_rules.md` section 2 row 11), update the footprints on the board, then place. Redrawing after layout means moving parts (one board: 86 spacing violations) |
| Replacing a footprint by one with a courtyard (test point pad with a 1 mm courtyard ring) creates courtyard overlaps between parts placed close together | Nudge the part **along the direction of its own track** and move the track end with it; any other direction bends a straight or 45 degree track |
| A clean-up that deletes zero-length track segments board-wide also touched nets nobody asked to change | Limit clean-ups to the nets you edited, then compare DRC counts before / after |
| After `b.Remove(x)`, once Python collects the wrapper of `x`, both `b.GetTracks()` and `t.GetStart()` return `SwigPyObject` (`'SwigPyObject' object is not iterable`) | Take `ALL = list(b.GetTracks())` **once** before any `Remove`, and keep removed objects in a list (`KEEP.append(x)`) until the script ends |
| `diff_pair_gap (max ...)` in `.kicad_dru` reports `diff_pair_gap_out_of_range` on segments that are uncoupled on purpose too: pad stubs 1.27 mm apart, the run after a via, skew-tuning bumps (KiCad 10.0.1) | Give the gap only `min` / `opt`; keep the straight run at the gap by construction and say so in a comment on the rule. A clearance rule for the pair's net class must exclude the partner net (`B.NetClass != '...'`), or it flags the 0.15 mm gap between P and N |
| `b.BuildConnectivity()` while the old zone fill is still in the file: a newly added via gets the net of the old copper island it sits on (a GND via became a power rail via), and DRC does not report it | `for z in b.Zones(): z.UnFill()`, then `ZONE_FILLER(b).Fill(b.Zones())`, **without** calling `BuildConnectivity`. At the end of the script `assert` the net of every new via |
| A new zone of the same net overlapping an old one: the net breaks into dozens of "clusters" (leftovers of the old zone, island removal works per zone) | Remove the zone being replaced, then refill. Count the clusters of the net before / after |
| KiCad 10: `b.GetBoardPolygonOutlines(poly)` is missing an argument, `TransformOvalToPolygon` is gone, `pcbnew.WriteDRCReport` hangs | `GetBoardPolygonOutlines(poly, True)`; `track.TransformShapeToPolygon(poly, layer, clearance, maxError, pcbnew.ERROR_INSIDE)`; run DRC with `kicad-cli` |
| `PCB_TEXT.GetBoundingBox()` is about 1.75 x the text height (it includes line spacing): a silkscreen placement script thinks a dense board has no room left | Compute a tight box yourself: height `(lines - 1) x 1.62 h + h + stroke`, width from the bbox. Treat tented vias as soft obstacles (avoid them first, overlap only when nothing else fits) |
| A Bash heredoc used to patch a script with `\n` or `\(` in it: the search string no longer matches, the `assert` stops the patch, and the **old** script keeps running without anyone noticing | Edit scripts with a file edit tool. After patching, print one confirmation line and check that the item names in the output changed |

### More pcbnew traps (KiCad 10.0.6, 2026-12)

| Trap | How to avoid it |
|---|---|
| `item.Duplicate()` can keep the UUID of the original, and two items with one UUID confuse later edits | `Duplicate(False)` on KiCad 10, then compare the number of unique `m_Uuid` with the number of items |
| Setting the offset of a 3D model through SWIG had no effect on the saved file | Edit the `(offset ...)` of the footprint as text, KiCad closed |
| A rule area built through SWIG came out with wrong flags | Write the `(zone ... (keepout ...))` block as text, then let DRC prove it with a deliberate violation |
| `FootprintLoad` in a loop is slow when models are embedded in the library | Load each footprint once and copy it |

## Renaming references

| Trap | How to avoid it |
|---|---|
| Renaming references breaks auto-generated net names: PCB pads keep `Net-(D223-K)` while the schematic now says `Net-(D26-K)`; multi-unit parts use `Net-(U12A-OUTA)` | Rewrite `Net-(REF-` / `unconnected-(REF-` in the PCB with the same map, allowing a unit letter after the number (`scripts/renumber_refs.py` does both) |
| Renaming references in documents with a regex hit things that only look like references: part names (`ESP32-C6`), requirement IDs (`R1`, `D2`), radii (`R2,5`), ranges (`C90-C97`, only the first end renamed), and references right after an escaped `\n` in code strings were missed | Scan first and print each hit with context; exclude a preceding `-`; fix ranges and code strings by hand |
