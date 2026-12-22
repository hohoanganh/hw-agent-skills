---
name: kicad-jlc-fab
description: Export a JLCPCB order package from a KiCad project with one command - Gerber + drill in a zip, BOM and CPL with the columns JLC expects - then cross-check the BOM against the CPL, report rows without an LCSC part number, bottom-side parts, split out hand-soldered parts, check polarity marks and vias that cost extra, and walk the person placing the order through each step of the JLC order page (file upload, BOM, component placements, quote). Use when the user says "export gerbers from KiCad", "export files for JLC", "make BOM and CPL for JLC", "prepare a KiCad board for ordering", "JLC assembly order", "KiCad pick and place", "centroid file", "kicad-cli export", "check the JLC order page", "check the JLC price again", "which parts do I hand solder", "JLC says out of stock", or points at a folder with a .kicad_pcb and wants to order the board. To review the design before exporting use kicad-design-review.
license: MIT
compatibility: KiCad 10 (kicad-cli), standard Python 3; the two board check scripts need KiCad's bundled Python (pcbnew). Run on Windows 11 with KiCad 10.0.1.
metadata:
  version: "1.1"
---

# JLCPCB order package from KiCad

Goal: get the three things JLC needs (Gerber + drill zip, BOM, CPL) out of a KiCad project in
one command, and point out what a person has to decide before ordering. The scripts do not guess
what only a person knows: the order parameters, rotation offsets, which parts are hand-soldered.

Order of work: export (sections 1, 2) -> split out hand-soldered parts (section 3) -> check polarity
marks and vias (section 4) -> go through the JLC order page with the person ordering (section 5).
The person ordering logs in, saves the cart and pays on their own.

## 1. Run

```
python scripts/jlc_export.py <project folder | board.kicad_pcb> --out <output folder> [--rot jlc_rotation.json] [--no-bom] [--drill-origin]
```

- Put `--out` outside any cloud-synced folder (for example a local build folder such as `<build root>/<project>_jlc`). This folder is the **original export**: leave it as it is, later steps rebuild from it.
- The script copies the project to `<out>/_work`, upgrades the file format of the copy, and only then runs `kicad-cli`. The source project is not modified.
- `--no-bom`: bare PCB order only, produces just the Gerber zip.
- `--drill-origin`: if the board has a Drill/Place File Origin set, add this flag so Gerber, drill and CPL share one origin.

Three files are written to `--out`:

| File | Content |
|---|---|
| `<name>_gerber.zip` | Copper (inner layers too, if any), paste, silkscreen, mask, Edge.Cuts, separate PTH/NPTH drill files, drill maps, job file |
| `<name>_BOM_JLC.csv` | `Comment, Designator, Footprint, JLCPCB Part #`, grouped by value + footprint + LCSC part number, DNP excluded; two rows with the same LCSC part number are merged into one |
| `<name>_CPL_JLC.csv` | `Designator, Mid X, Mid Y, Layer, Rotation`, in mm, rotation offset added if one was declared |

**Release package** (one folder per board, `01_Schematic` … `04_Source_Files` plus `<MODEL>_<REV>_Release.md`):
layout in `references/release_package.md`, built by `scripts/release_pack.py` after step 1 (and step 3 if parts are
hand-soldered).

## 2. Read the result

**Gerber.** The script reports the number of copper layers and warns when top copper, bottom copper,
board outline or drill is missing. KiCad's board outline has the extension `.gm1`; JLC reads it.
After uploading the zip to JLC, compare the size and layer count JLC reads with the board.

**CPL.**
- Footprints without pads (logos, CE/RoHS marks) are dropped from the CPL, and the list is printed.
- Negative Y coordinates are normal: kicad-cli exports with the Y axis pointing up. JLC accepts it.
- Bottom-side parts are reported. Double-sided assembly costs more, and bottom-side rotation must be checked separately.

**BOM.**
- The script finds the LCSC part number field by name: `LCSC`, `LCSC Part`, `LCSC Part #`, `LCSC Part Number`, `JLCPCB Part #`, `Supplier Part`... If none is found it reports `NONE`.
- JLC does not assemble a row without an LCSC part number. The script lists every such row.
- A "merged N rows with duplicate LCSC part number" line: the same part with a different footprint name or a different way of writing the value. JLC reports a duplicate error if both rows stay. Same part number with clearly different values means a wrong part number: check it.
- Fiducials, screw holes, test points and logos go into a "not assembled" group and are not counted as missing a part number.

**BOM vs CPL cross-check.** A designator present on one side but not the other is usually a plug-in
connector, a hand-soldered part or a symbol. Ask the designer; do not assume it is an error.

## 3. Hand-soldered parts: split them with the script, do not edit the CSV by hand

Ask the person ordering which parts stay out of the assembly order (plug-in parts, separately bought modules, consigned parts), then:

```
python scripts/jlc_hand_solder.py --raw <jlc_export output folder> --dest <release package folder> --refs J5,J6,RL1,U16
```

This writes a BOM and a CPL with those parts removed, plus `<name>_Hand_Solder.csv` (LCSC part number + coordinates, for buying and soldering them yourself; **do not upload it to JLC**).

- This list often changes while ordering (one more module added, two plug-in parts given back to JLC). Each time, rerun the command with the new `--refs`: the script always rebuilds from the original export, so nothing is missed and the row order does not drift.
- After every change: update the BOM row count and the CPL part count (top / bottom) in the fabrication notes and in the package README, add a line to the review log ("Gerber unchanged"), and upload **both BOM and CPL** to JLC again.
- Do not assume plug-in parts must be hand-soldered. JLC can hand-solder through-hole parts and the fee is low: one order of 10 boards with two plug-in parts came to under 5 USD for hand soldering and manual assembly together (quote of 12/2026). Ask the person ordering part by part; what should be hand-soldered is what JLC has no stock of, consigned parts, or parts that need adjusting or testing before soldering.
- A BOM row with part number `-` or empty (consigned module) that is still in the BOM stays at "no part selected" on JLC: either split it out as hand-soldered, or confirm with the person ordering that the row is skipped.

## 4. Check before uploading

Two scripts read the board through `pcbnew`. Run them with KiCad's Python on a **copy** (the `_work` folder from step 1 works):

```
"<KiCad>\bin\python.exe" scripts/pin1_dir.py <_work> T
"<KiCad>\bin\python.exe" scripts/pin1_dir.py <_work> B
"<KiCad>\bin\python.exe" scripts/via_fee.py <_work>
```

**The polarity marks on the silkscreen must match the circuit before rotation is discussed at all.** JLC (and anyone hand-soldering) orients parts by the silkscreen mark. If the mark is wrong, no rotation offset will stop the part going in backwards.

- `pin1_dir.py` prints every diode, LED, polarized capacitor and IC: which pad carries which pin name, which net it connects to, and which side of the part it sits on (mirrored for the bottom side, as in JLC's viewer).
- For every diode and LED: the cathode in the table must be the pad with the bar / mark on the silkscreen, **and** its net must match the circuit (flyback or clamp diode: cathode toward the positive supply).
- **Fix the footprint before exporting if any oriented part has no silkscreen mark**: an IC without a pin 1 dot or chamfer, a diode without a cathode bar, a polarized capacitor without a +. A silkscreen outline clipped around the pads with no pin 1 mark left counts as missing. JLC emails a question about such a part and holds the order even when the CPL rotation is right (seen 08/12/2026 on an SO-8 PowerPAD regulator).
- Line `CHECK: pad 1 = anode`: most diode footprints number pad 1 = cathode and draw the bar at pad 1. A symbol that numbers pin 1 = anode paired with such a footprint still gives a "correct" netlist, DRC and schematic/PCB parity are clean, but the silkscreen and the CPL show the polarity reversed. Seen on a relay flyback diode: assembled by the silkscreen, switching the relay on would short the supply (04/12/2026). Fix it by rotating the footprint 180 degrees in place and swapping the two pad numbers, keeping the nets on the existing copper.
- Write the result into the fabrication notes: which part uses which kind of mark (bar, chamfered corner, + sign, arrow), so there is something to compare against when approving the assembly drawing.
- 0402 LEDs and small dual LEDs look smaller than their pads in JLC's preview. Before suspecting a wrong footprint, compare the body size in the datasheet with the pads.

**Vias that cost extra.** `via_fee.py` prints a table of via sizes and lists every via with a hole below 0.3 mm with its position. JLC's rule (tooltip of the "Min via hole size/diameter" field, 04/12/2026): hole >= 0.3 mm and diameter >= 0.4 mm costs nothing extra; hole < 0.3 mm with diameter <= 0.4 mm costs extra; on a multilayer board with diameter >= 0.45 mm a 0.2 - 0.25 mm hole also costs nothing extra. If no via falls into the extra-cost case, select 0.3 mm when ordering. JLC's price table can change: if the tooltip on the page differs from this paragraph, update the script and this paragraph.

## 5. On the JLC order page

The person ordering works in their own browser; the agent reads the page (page text, screenshots) and compares it with the fabrication notes. **Do not click SAVE TO CART, do not confirm the order, do not pay, do not enter login details.** Each time the person moves to the next step, read the page again; do not rely on an earlier reading.

### 5.1 PCB tab

| Field | Check |
|---|---|
| Size and layer count JLC reads | Match the board and the fabrication notes |
| Thickness, colour, surface finish, outer / inner copper, quantity | Each item exactly as agreed. The surface finish tends to fall back to leaded HASL: for a RoHS board use ENIG or lead-free HASL |
| Specify Stackup | Board with impedance-controlled traces (antenna, USB, Ethernet): select Yes and the exact stackup used to calculate the trace widths. A different stackup (thinner prepreg) makes the calculated widths wrong |
| Min via hole size/diameter | Per the `via_fee.py` result (section 4) |
| Mark on PCB | Per the convention of the person ordering; write the choice into the fabrication notes |
| Confirm Production file | Yes means JLC sends the production files for approval before manufacturing, fee about 1 USD |
| Optional paid items (4-Wire Kelvin Test, extra inspection...) | State the amount and let the person ordering decide to keep or drop each |

### 5.2 Bill of Materials tab

- The summary line must read "N parts detected, N parts confirmed" with N equal to the number of BOM rows. If rows are still unticked, read the reason on each row.
- The part JLC matched must be the LCSC part number in the BOM (JLC sometimes proposes a different one).
- **Out of stock**: find a replacement with the same package, same pinout and a voltage range that covers the circuit; change it in the **schematic and PCB** and export again, not only in the CSV, so the next order does not go back to the old part. Write the old -> new pair and the differences (tolerance, manufacturer) into the fabrication notes.
- Stock checked yesterday is not stock today: the stock shown on the BOM page at order time is what counts.
- The number of Extended parts sets the Feeders Loading fee in the quote (section 5.4).
- Before going to the page: `python scripts/jlc_stock.py <BOM>.csv --boards N` lists the stock of every line, lowest first, and marks parts with less than twice the need. It uses the undocumented endpoints of the web pages; the BOM tab still decides.

### 5.3 Component Placements tab: rotation

The KiCad footprint library and the JLC library put pin 1 by different conventions for some packages, so the CPL rotation often disagrees with JLC's model, worst on the bottom side. The script has **no built-in offset table**, because a wrong table is worse than none. Check the preview and tell the person ordering which parts are off; there are two ways to handle it, and **the person ordering chooses**:

**Option A - offset in the CPL** (board ordered again and again, or a correct preview is needed):
- for one footprint: add a field `JLC_ROT` (degrees, added) to the footprint in KiCad;
- for a whole package type: add it to a JSON file of the project, for example `{"SOT-23": 180, "QFN-32": -90}` (the key is a regex matched against the footprint name), and rerun with `--rot`;
- keep the JSON file in the project folder and record the confirmed angles in the project's instructions file.

**Option B - let JLC rotate** (urgent order, prototype): leave the CPL as is and select **Confirm Parts Placement = Yes** (free of charge in the quote of 12/2026). A JLC engineer orients the parts by the silkscreen polarity marks and sends the placement drawing for approval before production. Conditions:
- the silkscreen polarity marks have been checked against the circuit (section 4);
- write into the Remark field, for example:
  `Rotation in the CPL is not corrected. Please orient all polarized parts and ICs according to the silkscreen polarity / pin-1 marks (tantalum capacitors, diodes, LEDs, all ICs on both sides). Please send the placement drawing for my confirmation before production.`
- write into the fabrication notes: rotation not corrected, which parts looked off in the preview, and that the remaining task is to approve the drawing JLC sends back (check tantalum capacitors, diodes, LEDs, pin 1 of every IC, most carefully on the bottom side).

Once the decision is "let JLC rotate", stop checking individual angles and do not go on building an offset table.

### 5.4 Quote & Order tab

- Add it up: the sum of the PCB lines, the sum of the PCBA lines, and PCB + PCBA must equal the total on the page. Compare the PCB price with the previous reading: if it changed while nobody changed an option, find which field changed by itself.
- Report the largest items. For a prototype order with many Extended parts the usual order is Components, Feeders Loading fee, Setup fee. Feeders Loading is charged per Extended row: to reduce it, move to Basic parts in a later revision, not at order time.
- Assembly lead time has faster options with a surcharge: state each option, the person ordering chooses.
- Two fields that are often left empty: **Product Description** (mandatory; pick a generic description, the person ordering decides) and **Remark** (the text from section 5.3 if option B is used).
- The prices on the page do not include shipping and tax: say so when reporting the total.

### 5.5 After ordering

Write into the fabrication notes and the review log of the package: the parameters chosen on the page (including optional paid items), the final hand-solder list, part numbers changed because of stock, how rotation was handled, what is left for the next revision. A repeat order reads this file instead of asking everything again.

## 6. Always ask, never choose

Board thickness, solder mask colour, surface finish, copper weight and quantity: **always ask**. The thickness must fit the enclosure slot.
For a board with QFN/DFN or pitch <= 0.65 mm, recommend ENIG **(house default)**. Also ask, do not decide: which parts are hand-soldered,
offset the rotation or let JLC rotate, keep or drop optional paid items. Record the agreed parameters in the project's fabrication
notes (`Fabrication_Notes_*.txt`).

## 7. Verified on which real boards

| Date | Board | Result |
|---|---|---|
| 28/11/2026 | Olimex ESP32-C3-DevKit-Lipo Rev D (open hardware, KiCad 7 upgraded to 10.0.1 in the copy) | Zip of 14 files (9 layers, 2 drill, 2 drill maps, 1 job); CPL 53 parts (22 top, 31 bottom), 5 logos dropped; BOM 28 rows, the schematic has no LCSC part number field; BOM - CPL match. Not uploaded to JLC |
| 04/12/2026 | 4-layer board, double-sided assembly, 389 parts (KiCad 10.0.1) | Zip of 16 files; BOM 117 rows after merging 1 duplicate part number row; 8 parts split out as hand-soldered leaving BOM 109 rows, CPL 381 (196 top, 185 bottom), BOM - CPL 0 mismatches. Uploaded to JLC: size and layer count read correctly, "109 parts detected, 109 confirmed". Rotation off on both sides, handled with option B. `via_fee.py`: 736 vias, 2 vias with a 0.25 mm hole, neither costs extra. Boards not received yet, JLC's assembly drawing not reviewed yet |

## 8. Traps

| Trap | How to avoid it |
|---|---|
| Schematic has no LCSC part number field: the BOM has all rows but JLC assembles nothing | Read the "LCSC part number field" line of the output. Add an `LCSC` field to every symbol before ordering |
| `kicad-cli pcb export pos` includes pad-less logos in the position file | The script already filters by pad count |
| A footprint with the "Exclude from position files" attribute is missing from the CPL | Intended for hand-soldered parts. Otherwise clear that attribute in KiCad |
| Old KiCad project (6, 7): DRC and export run on the format-upgraded copy | The original is left untouched. Check layer count and size again on the JLC page |
| Double-sided board: bottom-side rotation is wrong most often | Check the bottom side separately in the preview |
| An inner layer of type `power` (GND plane) was once dropped from the Gerber zip: the script only accepted `signal` layers, a 4-layer board gave a 3-layer package (03/12/2026, fixed) | Compare the "copper layers" line the script prints with the board's layer count, and open the zip and count the `.g1`, `.g2` files |
| Two BOM rows with the same LCSC part number (same part, different footprint name): JLC reports a duplicate (04/12/2026, the script now merges them) | Read the "merged N rows with duplicate LCSC part number" line |
| Diode symbol pin 1 = anode, footprint pad 1 = cathode: silkscreen and CPL show reversed polarity, DRC and netlist comparison are both clean (04/12/2026) | `pin1_dir.py`, the `CHECK` lines, compare the cathode net with the circuit (section 4) |
| Editing BOM / CPL by hand over several rounds while ordering (removing, adding parts back): row counts drift between files, notes and the JLC page | `jlc_hand_solder.py` rebuilds from the original export; update the counts in the notes right after each run |
| Replacing an out-of-stock part only in the CSV: the next export goes back to the old part | Change the part number field in the schematic (and PCB), export again |
| `print` of a character outside the Windows console code page (`℃`, `Ω`) stops a script with `UnicodeEncodeError` | Set `PYTHONIOENCODING=utf-8`, or call `sys.stdout.reconfigure(encoding="utf-8")` at the top of the script |

## 9. Related

- Design review before exporting: sibling skill `kicad-design-review`.
- Layout: `kicad-pcb-layout`.
- Symbols / footprints from an LCSC part number: `kicad-lcsc-library`. Symbols imported with that skill already carry an `LCSC Part` field, so the BOM comes out with every order part number.
