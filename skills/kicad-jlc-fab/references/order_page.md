# On the JLCPCB order page

The person ordering works in their own browser; the agent reads the page (page text, screenshots) and compares it with the fabrication notes. **Do not click SAVE TO CART, do not confirm the order, do not pay, do not enter login details.** Each time the person moves to the next step, read the page again; do not rely on an earlier reading.

## 1. PCB tab

| Field | Check |
|---|---|
| Size and layer count JLC reads | Match the board and the fabrication notes |
| Thickness, colour, surface finish, outer / inner copper, quantity | Each item exactly as agreed. The surface finish tends to fall back to leaded HASL: for a RoHS board use ENIG or lead-free HASL |
| Specify Stackup | Board with impedance-controlled traces (antenna, USB, Ethernet): select Yes and the exact stackup used to calculate the trace widths. A different stackup (thinner prepreg) makes the calculated widths wrong |
| Min via hole size/diameter | Per the `via_fee.py` result |
| Mark on PCB | Per the convention of the person ordering; write the choice into the fabrication notes |
| Confirm Production file | Yes means JLC sends the production files for approval before manufacturing, fee about 1 USD |
| Optional paid items (4-Wire Kelvin Test, extra inspection...) | State the amount and let the person ordering decide to keep or drop each |

## 2. Bill of Materials tab

- The summary line must read "N parts detected, N parts confirmed" with N equal to the number of BOM rows. If rows are still unticked, read the reason on each row.
- The part JLC matched must be the LCSC part number in the BOM (JLC sometimes proposes a different one).
- **Out of stock**: find a replacement with the same package, same pinout and a voltage range that covers the circuit; change it in the **schematic and PCB** and export again, not only in the CSV, so the next order does not go back to the old part. Write the old -> new pair and the differences (tolerance, manufacturer) into the fabrication notes.
- Stock checked yesterday is not stock today: the stock shown on the BOM page at order time is what counts.
- The number of Extended parts sets the Feeders Loading fee in the quote (section 4 below).
- Before going to the page: `python scripts/jlc_stock.py <BOM>.csv --boards N` lists the stock of every line, lowest first, and marks parts with less than twice the need. It uses the undocumented endpoints of the web pages; the BOM tab still decides.

## 3. Component Placements tab: rotation

The KiCad footprint library and the JLC library put pin 1 by different conventions for some packages, so the CPL rotation often disagrees with JLC's model, worst on the bottom side. The script has **no built-in offset table**, because a wrong table is worse than none. Check the preview and tell the person ordering which parts are off; there are two ways to handle it, and **the person ordering chooses**:

**Option A - offset in the CPL** (board ordered again and again, or a correct preview is needed):
- for one footprint: add a field `JLC_ROT` (degrees, added) to the footprint in KiCad;
- for a whole package type: add it to a JSON file of the project, for example `{"SOT-23": 180, "QFN-32": -90}` (the key is a regex matched against the footprint name), and rerun with `--rot`;
- keep the JSON file in the project folder and record the confirmed angles in the project's instructions file.

**Option B - let JLC rotate** (urgent order, prototype): leave the CPL as is and select **Confirm Parts Placement = Yes** (free of charge in the quote of 12/2026). A JLC engineer orients the parts by the silkscreen polarity marks and sends the placement drawing for approval before production. Conditions:
- the silkscreen polarity marks have been checked against the circuit (`polarity_and_vias.md`);
- write into the Remark field, for example:
  `Rotation in the CPL is not corrected. Please orient all polarized parts and ICs according to the silkscreen polarity / pin-1 marks (tantalum capacitors, diodes, LEDs, all ICs on both sides). Please send the placement drawing for my confirmation before production.`
- write into the fabrication notes: rotation not corrected, which parts looked off in the preview, and that the remaining task is to approve the drawing JLC sends back (check tantalum capacitors, diodes, LEDs, pin 1 of every IC, most carefully on the bottom side).

Once the decision is "let JLC rotate", stop checking individual angles and do not go on building an offset table.

## 4. Quote & Order tab

- Add it up: the sum of the PCB lines, the sum of the PCBA lines, and PCB + PCBA must equal the total on the page. Compare the PCB price with the previous reading: if it changed while nobody changed an option, find which field changed by itself.
- Report the largest items. For a prototype order with many Extended parts the usual order is Components, Feeders Loading fee, Setup fee. Feeders Loading is charged per Extended row: to reduce it, move to Basic parts in a later revision, not at order time.
- Assembly lead time has faster options with a surcharge: state each option, the person ordering chooses.
- Two fields that are often left empty: **Product Description** (mandatory; pick a generic description, the person ordering decides) and **Remark** (the text from section 3 if option B is used).
- The prices on the page do not include shipping and tax: say so when reporting the total.

## 5. After ordering

Write into the fabrication notes and the review log of the package: the parameters chosen on the page (including optional paid items), the final hand-solder list, part numbers changed because of stock, how rotation was handled, what is left for the next revision. A repeat order reads this file instead of asking everything again.
