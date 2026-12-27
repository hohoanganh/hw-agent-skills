# Moving a schematic onto one project library

Rule: **one library per project, holding only the parts that project uses** (`drawing_rules.md`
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
