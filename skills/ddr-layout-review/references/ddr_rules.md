# DRAM interface layout rules, with the reason behind each

Order of authority: **the SoC vendor's DDR layout guide > the memory vendor's notes (JEDEC, Micron TN) > this file**.
The numbers here come from two public application notes and are a baseline for a first review, not a sign-off.
Every number in a report must name its source.

| Short name | Document |
|---|---|
| AN3940 | NXP (Freescale) AN3940 Rev. 6, *Hardware and Layout Design Considerations for DDR3 SDRAM Memory Interfaces*, 2013 |
| DS00002814 | Microchip DS00002814A, *SAMA5D2 Layout Recommendations*, section 2.3 DDR Memory |
| SPRAAR7 | TI SPRAAR7G, *High-Speed Interface Layout Guidelines*, 2017 (general high-speed, not DDR-specific) |

Full titles, revisions and download links: `sources.md` in this folder.

Units: 1 mil = 0.0254 mm. 1 inch = 25.4 mm.

## 1. Know the interface before judging the layout

Collect these first. Without them a review is guessing.

| Item | Why it matters |
|---|---|
| Memory type and data rate (DDR3L-1600, DDR4-2400, LPDDR4X-3200 ...) | Tolerances scale with the bit period. A rule written for 800 MT/s is wrong at 3200 MT/s |
| Topology: number of chips, ranks, channels | Discrete DDR3/DDR4 with 2+ chips uses fly-by for address/command/clock and needs VTT termination; LPDDR4/4X is point-to-point per channel, no VTT |
| Whether the controller has write leveling and read/write training | Training absorbs lane-to-lane and clock-to-strobe differences, so those limits are loose; it does **not** absorb skew inside a byte lane |
| Package (pin-to-die) lengths or delays of the controller | Vendors publish them for big BGAs. Matching board length without them can be off by millimetres; matched designs sometimes look "unmatched" on the board alone for exactly this reason |
| Which bit and byte swaps the controller allows | Swapping DQ bits inside a byte lane is usually allowed and saves vias; swapping bits **across** lanes never is (AN3940 item 45). DQ0 is often fixed for training on some controllers: check |
| Stackup with impedance numbers from the fab | Width and gap for 40/50 ohm single-ended and the differential target only exist for one stackup |

## 2. Signal groups

| Group | Members | Timed against |
|---|---|---|
| Data (one per byte lane) | DQ[8n..8n+7], DM/DMI n, DQS n P/N | Its own DQS (source synchronous, both edges) |
| Address / command | A, BA, BG, RAS/CAS/WE (DDR3), ACT/PAR (DDR4), CA (LPDDR) | CK, at each chip |
| Control | CS, CKE, ODT | CK, at each chip |
| Clock | CK P/N per rank or channel | The reference for the two groups above |
| Not timed | RESET, ALERT, ZQ, VREF | Routing quality only (VREF: noise) |

## 3. Byte lanes (the tightest part)

| Rule | Number | Source | Reason |
|---|---|---|---|
| Every signal of a lane matched to its DQS | ±20 mil (0.508 mm) up to 1600 MT/s; ±5 mil above | AN3940 item 28 | DQ is captured on the DQS edge. Skew inside the lane eats the setup/hold window directly and training cannot remove it per bit on most controllers |
| Same, low-speed MPU | ≤ 100 mil (2.54 mm) | DS00002814 | Wider bit period |
| Whole lane on the same layer(s) with the same via count | - | AN3940 items 25, Table 4 | Same layer = same propagation speed and same reference. Equal via count = equal via delay and discontinuity |
| Lanes alternate between routing layers | - | AN3940 Table 4, Fig. 1-2 | Eases BGA break-out and keeps a lane's signals together |
| Lane-to-lane (all lanes) | within 2.0 in (50.8 mm), some parts 1.0 in | AN3940 item 27 | Bound by tDQSS / write leveling range; far looser than inside a lane |
| Route the longest lane first | - | AN3940 item 22 | It sets the target for the serpentines on the shorter lanes |
| Spacing inside a lane | 1.5-2x width at 40 ohm; 2.5-3x at 50 ohm | AN3940 item 26 | Crosstalk between bits of the same lane |
| Spacing to non-DDR nets | 4x width; DS00002814: > 20 mil | AN3940 item 26 | Aggressors from other buses are not synchronous with DQS |
| Serpentine loops in parallel | ≥ 25 mil apart | AN3940 item 29 | Coupling between turns of a meander shortens its electrical length |

## 4. Strobe and clock pairs

| Rule | Number | Source | Reason |
|---|---|---|---|
| DQS P to N | ±5 mil (0.127 mm); DS00002814: ≤ 20 mil | AN3940 item 30 | P/N skew moves the crossing point, which is the timing edge |
| DQS impedance | 75-95 ohm diff (90-95 above 1600 MT/s); DS00002814: 100 ohm ±10 % | AN3940 item 30 | |
| DQS on the same layer as its lane, never split P and N across layers | - | AN3940 item 30 | |
| CK P to N | ±5 mil; DS00002814: ≤ 20 mil | AN3940 item 32 | |
| All clock pairs on one critical layer next to solid ground | - | AN3940 item 33 | Clock is the reference for every address/command edge |
| Diff pair to any other trace | ≥ 25 mil | AN3940 item 34 | |
| Clock vs strobe per lane (fly-by with write leveling) | clock not shorter than the strobe by more than 3.0 in (76.2 mm) | AN3940 item 54 | Write leveling can only delay DQS, so the clock must arrive no earlier than the window allows |
| One clock pair per chip select, terminated after the last chip | - | AN3940 items 6, 46 | |

## 5. Address / command / control (fly-by)

| Rule | Number | Source | Reason |
|---|---|---|---|
| Fly-by order chip 0 -> chip n, ending at the termination resistors after the last chip | - | AN3940 items 31, 51 | A T-branch for 2+ chips creates reflections at the split; fly-by plus write leveling is the JEDEC topology for DDR3 and later |
| Address/command matched to CK **at each chip** | ±10 mil (0.254 mm); DS00002814: ≤ 200 mil (5.08 mm) | AN3940 item 31 | The chip samples the command on its own CK edge; what matters is arrival time at that chip, not total net length |
| Lead-in length | ≤ 7 in | AN3940 item 23 | |
| Short stubs from the fly-by trunk to each chip | as short as possible | - | Every stub is a reflection |
| Multiple ranks: same clock-to-strobe skew per lane for every rank | difference < 0.5 in | AN3940 item 53 | Leveling is per lane, shared by ranks |

## 6. Reference planes, vias, layers

| Rule | Number | Source | Reason |
|---|---|---|---|
| Never route a DDR signal over a split or void | - | AN3940 item 21; SPRAAR7 2.4 | The return current detours around the gap: inductance, crosstalk, EMI |
| Keep away from the edge of the reference plane | 30-40 mil (AN3940); 90 mil for diff pairs (SPRAAR7) | AN3940 item 21 | Impedance rises near the plane edge |
| No more than half a trace width over a via antipad | - | AN3940 item 21 | Same as a void, locally |
| Ground stitching via beside a signal via that changes reference | within 200 mil, closer is better | SPRAAR7 | Gives the return current a path between planes |
| Via stub | < 15 mil, else back-drill or blind via | SPRAAR7 | Stubs resonate and add loss; matters above a few Gbit/s |
| Lanes that change layer pairs | reference must stay ground, or a consistent supply plane with decoupling | DS00002814 Fig. 3-4 | |
| Equal length is equal delay only on the same layer type | - | physics | Outer layers (microstrip) are faster than inner layers (stripline). Two signals with equal length but different outer/inner shares arrive at different times. Match the share, not only the sum |

## 7. Power, VREF, VTT, ZQ

| Rule | Number | Source | Reason |
|---|---|---|---|
| VREF trace | ≥ 20-25 mil wide, 20-25 mil from others, ideally guarded by ground | AN3940 items 14-15 | VREF noise is directly a threshold error on every input |
| VREF decoupling | 0.1 uF at the source and at every VREF pin | AN3940 item 16 | |
| VREF divider | two equal resistors, 1 % | AN3940 item 19 | Must track VDDQ/2 |
| VREF and VTT not on the same plane, but from the same source | - | AN3940 section 3 | VTT carries switching current |
| VTT island at the end of the bus, wide (~150 mil), regulator close, 1 low-ESL cap per 4 resistors, 4.7 uF and 47-220 uF at each end | - | AN3940 items 9-13 | Worst case all address lines low: about 350 mA transient on VTT for ~28 lines (AN3940 section 4) |
| Termination resistor power | about 8 mW each (13 mA in 47 ohm), 1/16 W parts are enough | AN3940 section 2 | |
| DRAM decoupling | about five low-ESL caps per chip, or per the memory vendor | AN3940 item 48 | |
| ZQ resistor | 240 ohm 1 % to ground, close to the pin, nothing else on the net | JEDEC; most SoC guides | Calibration reference for drive strength and ODT |

## 8. What to measure, and what length cannot tell you

- Measure **controller pad -> DRAM pad along the copper**, per chip, with via barrels. The KiCad net length is the
  sum of all copper on the net, including stubs to other chips and to the termination, so it is wrong for fly-by.
  `scripts/ddr_audit.py` does the per-chip walk.
- Add package length when the vendor gives it, otherwise say in the report that it is not included.
- Length is a proxy for delay. When a vendor gives limits in ps, convert with the delay of this stackup (from the
  fab or a field solver), and keep the lane on one layer type so the conversion is the same for every member.
- Above roughly DDR3-1600, and for any LPDDR4/4X or DDR4 board that has not copied a vendor reference layout
  closely, length rules are necessary but not sufficient: ask for an IBIS simulation of the worst lane and the
  address bus before ordering, or plan a margin test on the built board (memory stress test across temperature).

## 9. Match in time, not in millimetres (LPDDR4, DDR4)

An inner trace is slower than an outer one. On an 8-layer 1.6 mm board with 3313 prepreg the fab calculator gave 6.01 ps/mm
outside and 6.90 ps/mm inside (one board; take the numbers of your own stackup).

| Net of one lane | Copper | Delay |
|---|---|---|
| DQ, top layer only | 21.90 mm | 131.6 ps |
| DQS, inner layer plus 2 vias | 18.62 mm | 132.2 ps |

3.3 mm apart by ruler, 0.6 ps apart in time. The reverse is the dangerous one: a lane equal within 0.18 mm by ruler can be off once
the outer / inner shares differ. So give `ddr_audit.py` the two numbers (`--ps-outer`, `--ps-inner`) and judge the "Skew in time" table.

- Weight every segment by its own layer. A home-made script that looked only at the layer of the middle of the net called six DQ
  matched that were 15-20 ps off.
- A tuning wave drawn to equal millimetres has to be redrawn after any layer change.
- KiCad 10 can tune by time: Board Setup > Tuning Profiles, then rules in ps. Compare its numbers with the script once.

Reference numbers for LPDDR4 (SPRAD06C; they belong to the AM62x, use them only for comparison):

| Rule | Number |
|---|---|
| Inside a lane, DQ / DM to DQS | below 20 ps aimed at, 150 ps at most |
| DQS pair, P to N | 1.5 ps |
| CK pair, P to N | 0.75 ps |
| Between lanes | no matching needed |
| CK to DQS | CK longer than every DQS |
| Vias in a lane | the same number, 2 at most |
| Spacing to other nets | 3 trace widths |

Some SoC vendors publish no skew limits at all and ask you to copy their reference layout. Then say so in the report: "compared with the
AM62x numbers", never "meets the guide".

## 10. Routing order that worked (LPDDR4 x32, one chip, 8 layers; design files only, board not built yet)

1. **Compare the reference design file with its own fab output or picture first.** One imported reference board had lost a copper layer.
   Check its licence too: a layout you may study is not always one you may copy.
2. Route the DRAM on a small board of its own (SoC, DRAM, their capacitors), then merge it, lock it, and compare every segment with the
   approved copy after each later step. Autorouters and via clean-up scripts do touch "finished" DRAM nets.
3. CK first (outer layer, no via if the ball-out allows), then lane by lane: DQS pair, lock it, then its DQ and DM; then CA, CKE and
   CS against CK of the **same channel**; RESET last. **Set the CK target from the longest DQS before
   drawing CK**: routed first and kept short, it ended 37-106 ps shorter than the strobes. The published reference board it was compared with has
   CK 5-74 ps shorter as well, so this SoC lives with some of it; measure the reference before calling it a defect.
4. Same via count inside a lane: every net 2, or every net 0. In time the difference can cancel out; the via still adds a discontinuity
   that a length table does not show.
5. The plane next to an inner signal layer is its reference even when it is a supply plane: keep tracks, rows of vias and splits out of it
   under the bus.

Traps in KiCad while doing it:

| Trap | What to do |
|---|---|
| One net gets only one `skew` rule. After adding a rule for the P/N skew of DQS, DQS is no longer compared with its DQ and DRC stays clean | Keep the one `skew` rule for the lane and check P/N with `ddr_audit.py` |
| The Altium file of a reference board does not open ("No plugin found"): EasyEDA exports `.PcbDoc` as **ASCII**, KiCad 10 reads only the binary one | It is plain text, one line per item, `RECORD=Track` and then `KEY=value` fields: copy pads, tracks, arcs and vias of the DRAM nets into a new board with pcbnew. Arc angles are rounded, so close gaps of a few um or `ddr_audit.py` calls nets open |
| A pair is seen as a pair only when the names end in `_P/_N` or `+/-` | Rename the nets before routing |
| DRC stops at 199 hits per type (499 for unconnected) | A count of exactly 199 means "more"; fix and rerun |
| `intersectsCourtyard('U1')` never fires when the BGA has no courtyard | Use a named rule area; move it together with the chip. `footprint_health.py` in kicad-pcb-layout lists parts without a courtyard |
| Width per layer for one impedance | In `.kicad_dru`, one rule per layer (`A.Layer == 'F.Cu'`), not in the net class |
| A rule that is never wrong is not proven to work | Break the layout on purpose in a copy (one long DQ, one narrow track): DRC must report it |
