# Traps when exporting and ordering

| Trap | How to avoid it |
|---|---|
| A stray via placed during a manual edit moved 5 tracks and 3 vias of the 5 V rail to another net. Saved and exported, two ICs would have had no supply on every board. The export script ran no DRC then, and 38 accepted DRC errors hid new ones (12/2026) | The electrical check in `jlc_export.py` is now mandatory. Tested on that board and on a planted short, a missing via and swapped TX / RX: all four blocked |
| Schematic has no LCSC part number field: the BOM has all rows but JLC assembles nothing | Read the "LCSC part number field" line of the output. Add an `LCSC` field to every symbol before ordering |
| `kicad-cli pcb export pos` includes pad-less logos in the position file | The script already filters by pad count |
| A footprint with the "Exclude from position files" attribute is missing from the CPL | Intended for hand-soldered parts. Otherwise clear that attribute in KiCad |
| Old KiCad project (6, 7): DRC and export run on the format-upgraded copy | The original is left untouched. Check layer count and size again on the JLC page |
| Double-sided board: bottom-side rotation is wrong most often | Check the bottom side separately in the preview |
| An inner layer of type `power` (GND plane) was once dropped from the Gerber zip: the script only accepted `signal` layers, a 4-layer board gave a 3-layer package (03/12/2026, fixed) | Compare the "copper layers" line the script prints with the board's layer count, and open the zip and count the `.g1`, `.g2` files |
| Two BOM rows with the same LCSC part number (same part, different footprint name): JLC reports a duplicate (04/12/2026, the script now merges them) | Read the "merged N rows with duplicate LCSC part number" line |
| Diode symbol pin 1 = anode, footprint pad 1 = cathode: silkscreen and CPL show reversed polarity, DRC and netlist comparison are both clean (04/12/2026) | `pin1_dir.py`, the `CHECK` lines, compare the cathode net with the circuit (`polarity_and_vias.md`) |
| Editing BOM / CPL by hand over several rounds while ordering (removing, adding parts back): row counts drift between files, notes and the JLC page | `jlc_hand_solder.py` rebuilds from the original export; update the counts in the notes right after each run |
| Replacing an out-of-stock part only in the CSV: the next export goes back to the old part | Change the part number field in the schematic (and PCB), export again |
| Board with full solder mask and no openings (enclosure panel): empty mask Gerber, or none from Altium; JLC cancels the item after payment with "no both top & bottom solder mask" (12/2026) | Add a small mask opening on each side, e.g. a ring around the screw holes over bare laminate (`polarity_and_vias.md`). Check each mask file in the zip has at least one shape |
| `print` of a character outside the Windows console code page (`℃`, `Ω`) stops a script with `UnicodeEncodeError` | Set `PYTHONIOENCODING=utf-8`, or call `sys.stdout.reconfigure(encoding="utf-8")` at the top of the script |
| Test pads that are only bridged, mounting holes and logos reached the CPL (2026-12) | Set "exclude from position files" and "exclude from BOM" on them; compare CPL and BOM references both ways |
| Via in pad left open under a BGA or QFN: solder runs into the hole | Count them with `footprint_health.py` (kicad-pcb-layout). If there are any, the order needs **epoxy filled and capped** vias; ask, it costs extra |
| Impedance numbers calculated for one stackup, another one ordered. The price of the special stackup shows only after it is selected on the quote page | Write the stackup code into the ordering notes and check it on the page |
| "Only the 3D models changed" and the fab files were not compared | Export again and compare: drill, BOM and CPL byte by byte; copper layers after sorting the lines, because zone order can differ |
| The order number of the release is in a file that the packing script writes again | Keep hand-written notes in a file of their own |
