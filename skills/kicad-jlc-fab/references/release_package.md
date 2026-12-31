# Release package layout for one KiCad board (JLCPCB order)

Built with `scripts/release_pack.py`; the notes file is written by hand following section 3. The same folder layout
works for boards from other EDA tools.

## 1. Location and names

```
<project>/<release root>/<MODEL>/<board>/
    01_Schematic/       <MODEL>_<REV>_Schematic.pdf
    02_Manufacturing/   <MODEL>_<REV>_Gerber.zip
                        <MODEL>_<REV>_BOM_JLC.csv
                        <MODEL>_<REV>_CPL_JLC.csv
                        <MODEL>_<REV>_Hand_Solder.csv      (when some parts are hand-soldered; not uploaded to JLC)
    03_Board_View/      <MODEL>_<REV>_3D_top.png, _3D_bottom.png, _3D.step
                        <MODEL>_<REV>_Silk_top.pdf, _Silk_bottom.pdf
    04_Source_Files/    <MODEL>_<REV>_KiCad_source.zip
    <MODEL>_<REV>_Release.md
```

- `<board>` matches the board's folder in the design tree (`01_Main_Board`, `02_IO_Board`...), so a product with
  several boards keeps one release folder per board.
- The revision (`X.Y`) goes in the **file names**, not in folder names. A new revision adds a new set of files next to
  the old one. A package that was ordered is a record and is never overwritten (`release_pack.py` refuses without
  `--force`).
- Mechanical deliverables of the same product go in a sibling `Mechanics/<MODEL>/` folder.
- The source zip holds only design files and the project library (`.kicad_pro/.kicad_sch/.kicad_pcb/.kicad_dru/
  .kicad_sym`, `sym-lib-table`, `fp-lib-table`, `*.pretty`, `*.3dshapes`); no backups, `.kicad_prl` or helper folders.

## 2. Order of work

1. DRC `--severity-all --schematic-parity --refill-zones`: 0 errors, 0 unconnected items. Each warning type that
   remains gets one line of explanation in the notes.
2. `jlc_export.py <project> --out <local folder> [--drill-origin]`. The electrical check must say PASSED; otherwise no
   package is written and step 5 refuses to pack.
3. If some parts are hand-soldered: `jlc_hand_solder.py --raw <out> --dest <out>_mfg --refs ...`.
4. Check `pin1_dir.py` (T, B) and `via_fee.py` (`polarity_and_vias.md`).
5. `release_pack.py <project> --model <MODEL> --rev <REV> --raw <out> [--mfg <out>_mfg] --dest <folder from section 1>`.
6. Write `<MODEL>_<REV>_Release.md` (section 3). The script only writes a skeleton with the file table.
7. Open what was built: schematic PDF has every sheet, 3D images show both sides, the Gerber zip has every copper layer
   (count the `.g1`, `.g2` files on a 4-layer board).
8. **Package made again after an edit** (the board was released, then changed): back up the old package first, build the
   new one in a local folder, then `release_diff.py <old> <new>`. Every line it reports must be explained by the edit:
   a copper-only change leaves BOM, CPL, mask, paste, silkscreen and outline the same and moves only the holes you
   moved. Write the result in a "what changed since the last package" section of the notes, and copy the package in
   only after that. Render the 3D images with the same options as before (`--floor --background opaque`); a PNG
   rendered with the defaults is transparent and shows as black next to the old ones.

## 3. Content of `<MODEL>_<REV>_Release.md`

Open with one sentence on the evidence: "read from the design files, no board built yet" or "boards built and tested".

| Section | What goes in it |
|---|---|
| 1. Verdict | Can it be ordered, and after doing what. DRC numbers (errors, unconnected, parity), kicad-cli version, date |
| 2. Files in the package | Folder, file, used for (BOM: rows and part count; CPL: parts on top / bottom). **PCB order options** with the date they were settled: layers, size, thickness, mask colour, finish, copper weight, quantity, board marking. Smallest track / via / slot. **Coordinate origin** and the board outline extent in the Gerber |
| 3. To do on the JLC order page | Assembly type, assembled side(s), polarised parts to check in the assembly preview, rotation (corrected, or left to JLC), through-hole modules JLC hand-solders, the size JLC must read back |
| 4. Parts bought separately, hand-soldered | Each part: part number, stock (date, source), substitute if out of stock and how it differs |
| 5. Changed since last time | Table of change / detail; where the pre-change copies are kept |
| 6. Schematic | What ERC still reports, quick calculations worth keeping (output voltage, dividers, dissipation) |

PCB order options are always asked again from the person ordering, even when an earlier package had them.
