# Source documents behind the layout rules

Most rows in `layout_rules.md` are practice: they come from boards that were built and reviewed, and their
reason is written next to them. The rows below are the ones a published document backs. The table says what the
document actually states, so a rule that is stricter than its source (a number in mm where the document only says
"as close as possible") can be told apart from the source itself.

The PDFs are not stored in this repository: they belong to their publishers. Links were checked on 04/12/2026 (SNVA638, SNLA387: 31/12/2026).
Where no link is given, search for the exact title and document number.

## Documents

| Short name | Document | Revision used | Get it |
|---|---|---|---|
| AN2867 | ST AN2867, *Oscillator design guide for STM8AF/AL/S and STM32 microcontrollers* (now titled *Guidelines for oscillator design on STM8AF/AL/S and STM32 MCUs/MPUs*) | Rev. 11 | https://www.st.com/resource/en/application_note/an2867-guidelines-for-oscillator-design-on-stm8afals-and-stm32-mcusmpus-stmicroelectronics.pdf |
| AN1709 | ST AN1709, *EMC design guide for ST microcontrollers* | Rev. 2 | https://www.st.com/resource/en/application_note/an1709-emc-design-guide-for-stm8-stm32-and-legacy-mcus-stmicroelectronics.pdf |
| C39E | Murata C39E, *Application Manual for Power Supply Noise Suppression and Decoupling for Digital ICs* | 20/07/2010 | Search "C39E" on murata.com (the old catalogue link returns 404) |
| AN045 | Richtek AN045, *Reducing EMI in buck converters* | January 2016 | https://www.richtek.com/Design%20Support/Technical%20Document/AN045 |
| SPRAAR7 | TI SPRAAR7, *High-Speed Interface Layout Guidelines* | G, July 2017 | https://www.ti.com/lit/pdf/spraar7 (serves the latest revision, J on 04/12/2026) |
| SLVA680 | TI SLVA680, *ESD Protection Layout Guide* | - | https://www.ti.com/lit/pdf/slva680 |
| SNVA638 | TI SNVA638 (AN-2155), *Layout Tips for EMI Reduction in DC / DC Converters* | A, April 2013 | https://www.ti.com/lit/pdf/snva638 |
| SNLA387 | TI SNLA387, *Ethernet PHY PCB Design Layout Checklist* | June 2021 | https://www.ti.com/lit/pdf/snla387 |
| JLC-CAP | JLCPCB, *PCB Manufacturing & Assembly Capabilities* (web page) | Read 03/12/2026 for `jlc_rules.py`; read again when ordering: it changes | https://jlcpcb.com/capabilities/pcb-capabilities |
| JLC-SMD | JLCPCB help article *Minimum spacing for SMD components* | Version of 09/09/2026 | https://jlcpcb.com/help/article/minimum-spacing-for-smd-components |
| IPC-2152 | IPC-2152, *Standard for Determining Current Carrying Capacity in Printed Board Design* | - | Sold by IPC; most online track-width calculators implement it |

## Rule to source

| Rule in `layout_rules.md` | What the source says | Source | This skill adds |
|---|---|---|---|
| 1. Track, clearance, via, copper to edge **(house default, JLCPCB)** | Minimum track, gap, drill, annular ring and edge clearance for each process | JLC-CAP | Defaults above the minimum, so boards stay on the standard price and process |
| 1. JLCPCB floor set by `jlc_rules.py` | Minimum track / gap per layer count, via sizes with and without surcharge, hole and annular ring limits, copper to edge, silkscreen limits; spacing between SMD components by package | JLC-CAP, JLC-SMD | The floor goes into the board as DRC rules, at the top of `.kicad_dru`, and is checked rule by rule so no custom rule can undercut it |
| 1. Power net class: width from the current | Current capacity as a function of width, copper weight and temperature rise | IPC-2152 | 1 oz copper, 10 °C rise as the default case |
| 2.2 Switching stage: smallest pulsed-current loop, small SW node | Input capacitor placed close to the switching loop cuts radiation and ringing; measured on boards with good and bad placement (sections on input capacitor placement, figures 16 and 39); vias to the ground plane shorten a long top-layer loop | AN045 | Nothing under the inductor |
| 2.3 Decoupling capacitor next to the supply pin, short path | Place the capacitor near the IC; keep the pattern between IC and capacitor thick and short; wiring and via inductance (ESL(PCB)) reduce the capacitor's effect at high frequency (sections 2, 3.2) | C39E | The number: <= 2 mm, supply track through the capacitor pad first |
| 2.3 (same) | Decoupling capacitor very close to the MCU supply pins; 0.1 to 1 uF ceramic for high frequency (section 4.1.2) | AN1709 | - |
| 2.4 Crystal close to the chip, guard ring, nothing underneath | Crystal as close as possible to the MCU; guard ring connected to ground around the oscillator; high-frequency paths away from the oscillator; dedicated ground underneath (PCB design guidelines section) | AN2867 | The number: <= 5 mm |
| 2.4 (same) | The oscillator loop must be especially small; about 10 nH per cm² of loop area (section 4.1.1) | AN1709 | - |
| 2.6 Protection order: connector, fuse, TVS, transceiver; TVS close, short ground | Clamp path inductance adds to the clamp voltage; place the TVS at the connector, no stub, no via before it | SLVA680 | Detailed checks in the `kicad-design-review` skill |
| 3. Limit vias | Board vias are inductances; avoid them, use several in parallel when needed (section 4.1.1) | AN1709 | - |
| 4. Solid GND plane next to signal layers, no splits under fast tracks | Route high-speed signals over a solid ground reference, not across a split or void; stitching capacitors when a split cannot be avoided | SPRAAR7 | Applied to every signal layer, not only high-speed ones |
| 4. GND via next to every signal via | Stitching vias within 200 mil (5 mm), closer is better, where a signal changes reference plane | SPRAAR7 | Tighter: <= 1 mm (house default) |
| 4. GND plane stays whole under the inductor of a regulator | Six versions of one buck board, measured against CISPR 22: the solid plane had 6 dB more margin than the plane cut beneath the high-current path (results table) | SNVA638 | Applied to the inductor area as a whole; the test cut the plane under the switch node path |
| 4. No fill under a discrete Ethernet transformer | No metal below the magnetics; void about 20 mil past the edge of the component; two layers (part layer and the one below) is the minimum, all layers for automotive | SNLA387 | All layers for every product. The same document also voids the plane under chokes, coupling capacitors and ESD diodes in the pairs: follow the guide of the PHY in use for those |
| 4. Cable-side ground: gap, width, own rule | Earth ground is kept apart from board ground on the layers and joined to it with a capacitor and a resistor of 1 Mohm or more | SNLA387 | The number: >= 0.5 mm, a minimum for small boards. Take the distance from the surge level or the standard the product must pass |

Rows not listed (pad entry, no track between pads, collinear segments, thermal relief, island removal, silkscreen
rules, placement order) are practice from built boards. Their reason is in `layout_rules.md`; do not cite a
document for them.

## Adding a source

1. Add the document to the first table with its exact title, number and revision.
2. Add a row to the second table that quotes what the document says, separately from what the rule adds.
3. If the rule is stricter than the document, say so in "This skill adds".
