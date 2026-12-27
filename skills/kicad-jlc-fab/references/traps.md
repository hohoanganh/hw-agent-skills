# Traps when exporting and ordering

| Trap | How to avoid it |
|---|---|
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
| `print` of a character outside the Windows console code page (`℃`, `Ω`) stops a script with `UnicodeEncodeError` | Set `PYTHONIOENCODING=utf-8`, or call `sys.stdout.reconfigure(encoding="utf-8")` at the top of the script |
