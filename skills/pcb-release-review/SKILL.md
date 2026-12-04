---
name: pcb-release-review
description: Review a PCB manufacturing release package (Altium Designer outputs, ordered at JLCPCB) before the board is ordered. Checks that all files are present, reads the Gerber and drill data, cross-checks the BOM against the pick-and-place file, reviews the schematic PDF electrically, checks board views and fabrication notes, and reports what blocks the order. Use when the user says "review the release", "check the release package", "check before ordering the board", "ready to order the PCB?", "order at JLCPCB", "review the gerber", "review the BOM", "check BOM against pick and place", or points at a release folder of a hardware project (for example a path ending in 03_Released_Files/Electronics). Also use when the user only gives a release folder path and does not say "review".
license: MIT
compatibility: Altium Designer outputs, ordering at JLCPCB. Needs Python 3. Optional - PyMuPDF (fitz) to render the schematic PDF, UnRAR to extract .rar Gerber archives (.zip needs nothing). Developed on Windows. Run scripts/review_release.py first, it runs all automatic steps in one command.
metadata:
  version: "1.0"
---

# PCB release package review

Goal: answer one question, **"can this be ordered, and what still has to be fixed?"**,
with evidence read from the real files. No guessing. Every conclusion must trace back
to a specific file.

## 0. Principles

- **Read the source data, do not trust file names.** Extract the Gerbers and read them,
  parse the BOM, parse the pick-and-place file, render the schematic PDF to images and
  look at them. The Comment field in a BOM can disagree with the MPN. The MPN and the
  LCSC part number are what gets assembled on the board.
- **Cross-check three sources**: schematic, BOM, pick-and-place. A designator mismatch
  between these three files blocks the order.
- **Sort findings into three levels** in the report: (1) blocks the order, must be fixed
  first; (2) needs confirmation, a technical doubt to check against a datasheet;
  (3) checked and passed. The user needs level 3 too, to know what WAS looked at. A
  report that lists only faults is not usable.

## House defaults (adjust to your own)

The items below are the author's own conventions, not universal rules. The checks in
this skill refer to them as "house default". Replace them with your own before use.
The scripts keep the folder and file names in constants at the top of each file.

| Item | House default |
|---|---|
| Release folder layout | See the tree below |
| File naming | `<NAME>_<REV>` in every file name, same rev in all files |
| Via size | 0.3 mm drill / 0.5 mm pad |
| Panel | Fixed 70 x 70 mm, chosen for a JLCPCB price tier (see section 2) |
| "no-BOM" parts | Parts present in pick-and-place and on the PCB but left out of the assembly BOM on purpose. Usually plug-in connectors (HY-2.0, pin headers) that the user buys and hand-solders after the boards arrive |
| `Fabrication_Notes_<NAME>_<REV>.txt` | Ordering instructions for this rev, kept in the manufacturing folder (section 5) |
| `Review_Log_<NAME>_<REV>.txt` | Append-only review history, same folder (section 6) |

```
03_Released_Files/Electronics/
|-- 01_Schematic/        Schematic_<NAME>_<REV>.pdf
|-- 02_Manufacturing/    <NAME>_<REV>.rar (gerber + drill), BOM .xlsx,
|                        Pick Place .csv, Fabrication_Notes_<NAME>_<REV>.txt
|-- 03_Board_View/       _Top.png, _Bottom.png, _ISO.png
`-- 04_Source_Files/     zip of the Altium source
```

## 1. Run the script first

One command replaces step-by-step exploration:

```
python scripts/review_release.py "<path>/03_Released_Files/Electronics"
```

The script lists the inventory with timestamps, prints the fabrication notes (or
reports them missing), extracts the Gerber archive, runs `gerber_stats.py` and
`check_bom_pnp.py`, and lists the board views. UnRAR is looked up in this order: the
`UNRAR` environment variable, then `PATH`, then the default WinRAR install path. A
`.zip` archive needs no external tool.

**Read this text output first.** Do not list folders by hand or write a new parser.
That work is already done and repeating it costs time and tokens. Use
`--render-schematic` (or call `render_pdf.py` directly) and read PNG files only when
the text output points at something that needs a visual check. Images cost far more
tokens than text.

Check in the "1. FILE INVENTORY" part:

- **Empty folders.** `04_Source_Files` is often forgotten. Report it.
- **Consistent timeline.** The SchDoc and PcbDoc (in the design source folder, not in
  this inventory) must be OLDER than every output file. Outputs older than the source
  mean the source was edited after generation. The package is stale and must be
  generated again. A quick glob for those two files is enough when in doubt. Do not
  list the whole hardware folder recursively.
- File names carry the right rev and agree with each other.

## 2. Gerber + drill

Read the "4. GERBER + DRILL" part of the `review_release.py` output (it already ran
`gerber_stats.py`). **Full 2-layer set**: GTL GBL GTS GBS GTO GBO GTP GKO + TXT (drill)
+ DRR. GM1 is usually empty. The outline in GKO is enough, this is not a fault.

| Check | Threshold |
|---|---|
| Smallest trace/gap | >= 5/5 mil (0.127 mm). 6 mil and above is comfortable |
| Via | House default 0.3/0.5 mm. See the note below for 0.2 mm drills |
| Via annular ring | >= 0.1 mm per side, (pad - drill) / 2 |
| Units and format | Altium exports INCH 2:5. Confirm in the file header |

Via note: JLCPCB prices vias by the tooltip of the "Min via hole size/diameter" field
on its order page (read 04/12/2026): a hole >= 0.3 mm with a diameter >= 0.4 mm costs
nothing extra; a hole < 0.3 mm with a diameter <= 0.4 mm carries a surcharge; on a
multilayer board a 0.2 to 0.25 mm hole with a diameter >= 0.45 mm carries no surcharge
either. A small via that does not fall in the surcharge band is a NOTE, not an
order-blocking fault. The order page changes: read the tooltip again when ordering.

The Altium drill TXT holds PTH and NPTH in one file (`;TYPE=PLATED` /
`;TYPE=NON_PLATED`). For NPTH holes, work out from the coordinates whether they sit on
the board or on the panel frame. NPTH holes on a frame that is thrown away are harmless
even if the fab plates them by mistake. Note it, not a fault.

**Panel**: compute the real board size from GKO and compare it with the panel frame.
House default: the user fixes the panel at **70 x 70 mm because, in the author's
experience, this is the limit of a JLCPCB "economic" price tier** (below it the PCB
unit price is lowest). This is a deliberate choice. **It is not wasted area. Do not
suggest "adding more boards to use the space".** Mention a multi-board panel only if
the user asks, or if the order quantity is large (a few dozen boards or more) so that
handling many separate panels costs real effort.

## 3. BOM + pick-and-place

Read the "5. BOM + PICK AND PLACE" part of the `review_release.py` output (it already
ran `check_bom_pnp.py`). The script parses the xlsx as raw XML because recent openpyxl
versions **often fail** on xlsx files exported by Altium: `CellStyle 'xxid'`. Call
`check_bom_pnp.py` directly only when the BOM and pick-and-place files are outside
the standard folder layout.

Checklist:

- **Designators match 100%** between BOM and pick-and-place. A mismatch blocks the
  order, **unless the part is a "no-BOM" part** (house default, see the table above).
  That is a deliberate design decision, not a missing BOM line. When a designator is in
  pick-and-place but not in the BOM: list it under "needs confirmation" and ask the user
  whether it really is no-BOM. Do not report it as order-blocking by default. Once the
  user confirms, write the no-BOM list into `Fabrication_Notes_*.txt` (section 5) so
  the question is not asked again.
- **Altium header in the pick-and-place file.** Altium writes a 12-line preamble
  ("Altium Designer Pick and Place Locations", path, date...). The JLCPCB upload
  expects the column names on line 1, so the preamble **must be removed before
  upload**. This mistake has repeated many times. Always check.
- **Description vs MPN**: go through every line. Do the packages in Description,
  Footprint and Package agree (SOD-123 vs SOD-323, 0402 vs 0603)? Does the MPN in
  Comment match the MPN column? These mismatches do not block a JLCPCB order (JLCPCB
  uses the LCSC part number) but list them so they get fixed.
- **Rotation**: the script lists the rotation of U, Q and D parts. Report the IC
  rotations and remind the user: JLCPCB rotates by its own convention. **Always check
  the assembly preview on the JLCPCB site.** It is the number one source of assembly
  errors. When the preview is off, the user picks one of two fixes: correct the angle
  in the pick-and-place file, or let JLCPCB rotate by the polarity mark on the
  silkscreen (**Confirm Parts Placement = Yes** plus a remark, then approve the
  assembly drawing JLCPCB sends back). The second only works when the silkscreen
  polarity marks were already checked against the schematic: look at every diode, LED
  and polarised capacitor in the board view (section 5).
- **Two BOM lines with the same LCSC part number** (same part, different footprint
  name): JLCPCB reports a duplicate. Merge them into one line before upload.
- **Through-hole parts are not no-BOM by default**: JLCPCB hand-solders them for a
  small fee (an order of 10 boards with two through-hole parts: under 5 USD, quote of
  12/2026). Ask the user part by part.
- All parts on one side or on two sides (Layer column in pick-and-place). This
  affects the assembly price.

## 4. Schematic: electrical review

Render the PDF: `scripts/render_pdf.py <pdf> <outdir> [dpi]` (PyMuPDF, works where
pdftoppm is not installed). Read each page at 180 dpi. For small text (component
values, pin numbers) render a crop at 600 dpi and read again. Do not conclude a
component value from a blurry image.

Go block by block. **Recalculate the numbers, do not trust the labels.**

- **Buck supply**: recalculate the feedback divider from the datasheet Vref (example:
  LV2842, Vref 0.765 V, Vout = 0.765 * (1 + R1/R2)). Catch diode direction, bootstrap
  capacitor between CB and SW, bootstrap capacitor value against the datasheet.
  Voltage rating of the input diode and input capacitors against the **DCIN max
  written on the schematic**. A margin below 10% must be reported. Drop of the
  reverse-protection diode at DCIN min (is 5 V - 0.35 V still above the buck Vin(min)?).
  An MLCC at high DC bias loses 70 to 90% of its capacitance. A 10 uF / 50 V 0805 part
  at 36 V has only 1 to 2 uF left.
- **Line protection**: correct order is **connector -> PTC -> TVS -> transceiver**.
  PTC: look up the real MPN for hold current and Rmax. Two PTCs in series on a
  differential pair with a large Rmax against the 60 ohm RS485 load is a problem. The
  TVS must be the right type for RS485 (SM712, -7/+12 V).
- **MCU**: compare pin numbers with the datasheet (alternate functions of UART, I2C,
  SWD), BOOT0 pulled down, NRST, enough decoupling on VDD/VDDA, I2C pull-ups.
- **Sensor**: thermal isolation slot in the PCB under a temperature/humidity sensor,
  decoupling capacitor close to the pin.
- **Pins and nets that go nowhere** (spare headers, floating nets). List them and
  propose removal in the next rev.

## 5. Board view + fabrication notes

Read the three PNG files Top/Bottom/ISO: silkscreen shows the right rev and date,
connector pin labels match the schematic (RS485 A/B not swapped against the
transceiver convention), orientation of polarised parts.

**Fabrication notes** (house default file). Look for `Fabrication_Notes_*.txt` in
`02_Manufacturing`. If it is missing, ASK the user for the order parameters
(thickness, mask colour, surface finish). Do not assume them. They change per project,
for example black mask or 1.0 mm thickness. Then **create the file** and record: layer
count, panel, thickness, mask colour, copper weight, surface finish, the no-BOM part
list, a reminder to remove the pick-and-place header, a reminder to check rotation.
Surface finish: a board with DFN/QFN parts or pitch <= 0.65 mm gets a **recommendation
for ENIG** instead of HASL.

**Board thickness is a mandatory check, not a suggestion.** Every board goes into an
enclosure whose slots or rails were designed for one fixed thickness. Order the wrong
thickness (for example the 1.6 mm default instead of 1.0 mm) and the boards **will
not fit**. The whole batch is scrap. Therefore:

- If `Fabrication_Notes_*.txt` states the thickness: quote it in the report and remind
  the user to compare it with the mechanical drawing or enclosure before ordering.
  Treat it as level (2), needs confirmation, even though it is written down.
- If it is not stated: it is the first question when asking for order parameters. Do
  not guess and do not leave the fab default (1.6 mm).

**Conformal coating: check when the board has an open sensor (humidity, gas,
pressure...).** Coating applied over the whole board blocks the sensor membrane and
destroys the measurement function for good. It cannot be repaired. If the BOM has such
a part (SHT4x, CO2/O2 sensors, MEMS microphones...) and the user plans to order
conformal coating: take the designator and exact coordinates from the pick-and-place
file (X, Y, layer, rotation; far more reliable than a description in words), write an
English remark asking for that area to be masked, and **remind the user not to rely on
the remark alone**. They should contact JLCPCB support directly by chat or ticket and
get written confirmation before coating starts. In the author's experience the coating
process is mostly automatic and a text remark is easily missed. Save the remark in
`Fabrication_Notes_*.txt` so it does not have to be written again.

**If `02_Manufacturing` holds screenshots of the JLCPCB order** (order spec, panel,
SMT view, price...), this is a high-value check. Do it even when the user did not ask:
compare every parameter in the screenshots (thickness, colour, **surface finish**,
panel) with `Fabrication_Notes_*.txt`. In the author's experience the surface finish
often ends up at the default **HASL (with lead)** although ENIG was recommended.
Leaded HASL also **violates RoHS** if the BOM claims RoHS (quick check: the BOM nearly
always has ROHS in the Description column). This fault is common and easy to miss
because it is outside the Gerber and BOM data. It only shows in the real order
screenshots.

**When the user is working through the JLCPCB order page** (file upload, BOM tab,
component placement tab, Quote & Order) and asks for a check at each step: follow
section 5 of the sibling skill `kicad-jlc-fab` (a checklist per tab, handling parts
out of stock, the two ways to fix rotation, adding up the quote, the Product
Description and Remark fields). That section does not depend on KiCad. The agent only
reads the page; saving the cart, confirming the order and paying are the user's job.

## 6. Report format

Answer in the user's language, in exactly this frame:

```
## 1. Release package contents       <- file table + status, timeline, board size
## 2. Must fix before ordering        <- numbered; each item states the consequence if skipped
## 3. Needs confirmation              <- technical doubts with the calculated numbers
## 4. Checked and passed              <- specific list (which pinout, which calculation)
**Conclusion:** can order / cannot order yet, with conditions.
```

Link files with relative markdown links so the user can click to open them.

**When the user asks to "record" or "save" this review** (house default): do not put
it into Fabrication_Notes. That file holds ordering instructions and looks forward.
Create or append to a separate file `Review_Log_<NAME>_<REV>.txt` in the same
`02_Manufacturing` folder. Each review adds one block "SESSION N, date": purpose, what
was checked, what was found (number the findings continuously across sessions so they
can be traced), what was fixed since the previous session, conclusion. This is a
historical log. Unlike Fabrication_Notes it is never overwritten, only appended.

## 7. Saving time and tokens

A full review (schematic + Gerber + BOM + board view) takes many tool calls and
images. Do the full review only when it is really needed. Ways to cut cost without
cutting quality:

- **Always run `review_release.py` first** (section 1) instead of listing folders and
  writing a new parser. This was the largest waste: the first review done before these
  scripts existed took about 20 exploratory tool calls. Now it is one command.
- **Render and read images only when the text output names the item to verify.** Do
  not read all schematic pages and all three board views "to be safe" when the
  question concerns one circuit block.
- **Incremental review**: if this rev is a small fix on a design that was already
  reviewed, ask the user what changed since the previous rev and look only at that
  (schematic diff, BOM diff). There is no need to run the whole section 4 checklist
  again.
- **Keep the fabrication notes complete from the start of the project** (copy from
  the previous rev, change the numbers). This avoids repeating the questions about
  thickness, mask colour and no-BOM parts at every review.
- **Pick the model by difficulty**: a mechanical review (comparing numbers,
  cross-checking designators, reading tables) is fine and faster on a mid-tier model.
  Keep the strongest model for the first review of a new circuit topology or when deep
  reasoning is needed (voltage margins, risks of a design not seen before).
