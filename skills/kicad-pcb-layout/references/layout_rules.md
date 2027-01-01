# PCB layout rules, with reasons

Every rule has a **Why**. When a rule does not fit the case, follow the reason and note it in the review report.
The "Checked by" column names the tool that catches the rule. A rule with no tool must be shown in the images or
tables of the delivery.

Rows marked **(house default)** are preferences of the team these rules come from: the assumed fab is JLCPCB,
with its standard process limits and price points. Change them to match your own fab and taste. The rest is
general practice. Rules that a published document backs (ST, Murata, Richtek, TI app notes, IPC-2152, the fab's
capability page) are mapped to that document in `sources.md`, with what the document says and what the rule adds.

## 1. Fab constraints and board setup

| Rule | Why | Checked by |
|---|---|---|
| Layer count, thickness, colour, surface finish, copper weight: **ask the user** | The enclosure has slots sized for the board thickness. A wrong order scraps the whole batch | none |
| Track / clearance default 0.2 / 0.2 mm (about 8 mil). Minimum 0.15 / 0.15 when space is tight. Never below 0.127 (5 mil) **(house default, JLCPCB)** | From 6 mil up the fab builds at the standard price with fewer etching defects | DRC |
| Via 0.3 / 0.5 mm (drill / diameter). 0.2 / 0.45 only when a fine-pitch BGA/QFN forces it **(house default)** | A 0.3 mm via is cheap and robust. Smaller drills raise the plating risk | DRC |
| Copper to board edge >= 0.3 mm. Copper to a V-cut line >= 0.5 mm | Milling and V-cut expose copper, which can touch a metal enclosure | DRC (`copper_edge_clearance`) |
| 4-layer board: inner layers are **signal layers with zones**, not negative plane layers **(house default)** | Keeps one convention across EDA tools and makes local edits easy | check the stackup |
| Copy rules, stackup and net classes from a similar KiCad project and edit them. Do not start from an empty board | Avoids forgetting rules that were learned the hard way. Check the layer count when copying (see `kicad_traps.md`) | none |
| Panel: small boards are grouped within 70 x 70 mm **(house default, JLCPCB)** | This is the fab's "economic" price point. It is intentional, so do not suggest adding more boards to the panel | none |
| JLCPCB floor (capability page read 2026-12-03, 1 oz) is set with `jlc_rules.py apply`, and is **not** a design value: track / gap 0.10 (1 to 2 layers) / 0.09 (multilayer, 3 mil at BGA fanout); via 0.15/0.25 carries a surcharge, 0.20/0.45 and up carries none; via hole to track 0.20, PTH hole to track 0.28 (inner layers 0.30); via hole to hole 0.20, pad holes 0.45; SMD pad to SMD pad 0.15; NPTH >= 0.5; PTH annular ring >= 0.18 (2 layers) / 0.15 (multilayer); copper to routed edge 0.20, to V-cut 0.40; silkscreen stroke >= 0.15, pad to silkscreen 0.15 | The floor is where the fab can still build. Design values come from the rows above and the net class table | `jlc_rules.py check --drc` |

Suggested net classes (adjust to the real currents; calculate the width from the current, do not guess):

| Class | Track | Clearance | Notes |
|---|---|---|---|
| Default | 0.2 | 0.2 | signals |
| Power | >= 0.5 | 0.25 | sized by current, 1 oz copper, 10 degC temperature rise |
| HV / isolation | by voltage | >= 1.0 or per the applicable standard | isolated regions (optocoupler, isolated supply) have a stated clearance |
| RF_50 | from the stackup (impedance calculation) | >= 3x the track width to other copper | no teardrops |

## 2. Component placement, in this order

| # | Rule | Why |
|---|---|---|
| 1 | Fixed parts first: connectors, buttons, indicator LEDs, mounting holes, from the enclosure drawing. Connectors at the board edge with the mating side facing outward | The enclosure decides. Moving these later means changing the enclosure |
| 2 | Switching power stage: **smallest possible pulsed-current loop**. Input capacitor, IC and diode/inductor close together on the same side. Keep the SW node copper small and do not route under the inductor | The pulsed loop is the number one EMI source. A large SW node is an antenna |
| 3 | 100 nF decoupling capacitors: <= 2 mm from the supply pin. The supply track runs **through the capacitor pad and then to the pin**. GND via right at the capacitor pad | A distant capacitor is a series inductor and stops working at high frequency |
| 3b | **Linear regulators (LDO) are a power block too**: input, output and tab/GND on short pours, 2-3 GND vias at the GND pin (between the pin rows of a SOT-23-5 there is room), a GND pour on the part side stitched to the plane. "Datasheet allows 0.5 inch to the capacitor" is a limit, not a target | A SOT-23-5 loses its heat through the leads: 250 C/W on a minimum footprint means 0.4 W at 25 C. A board with 0.4 mm tracks and one via per GND pin passes DRC and still runs hot. Check: `power_net_check.py --ics` |
| 3c | The bulk and 100 nF capacitors of a chip sit **at the chip**, not at the jumper or connector that feeds its rail | Seen on a board where the flash was 230 mm of track away from its 10 uF: the netlist and DRC were clean. Check: `power_net_check.py --ics` |
| 4 | Crystal: <= 5 mm from the chip pins, load capacitors next to the crystal, no signal track underneath, GND guard around it | Weak oscillation, noise pickup, frequency error |
| 5 | RF modules (Wi-Fi/BLE, LoRa, cellular): antenna at the board edge, **no copper on any layer under the antenna area** per the datasheet keep-out. Keep away from switching supplies | Copper under the antenna detunes it and reduces range |
| 6 | Interface protection in the right order: connector, PTC/fuse, TVS, transceiver. TVS close to the connector, with a short TVS ground path | An ESD pulse must be clamped before it enters the board |
| 7 | Partition the board: power / digital / analog / RF / isolated region. Analog tracks do not cross the switching power area | Reduces noise coupling |
| 8 | Parts of the same kind are aligned in rows with the same orientation. **Polarised parts (electrolytic and tantalum capacitors, diodes, LEDs, unidirectional TVS) point the same way across the whole board**, not only within one group. Where one must point differently, give the reason in the report | One look (by eye or AOI) shows a reversed part. Easier assembly, fewer reversed parts |
| 9 | The fab assembles one side only (usually the top): put the SMD parts on that side. Hand-soldered parts go where a soldering iron can reach, >= 2 mm from tall parts | SMD on the bottom means double assembly cost or hand soldering |
| 10 | Leave room for test points on power rails, UART, SWD/programming | No probe point means no debugging |
| 11 | **Courtyard 0.15 mm outside the pads and the body for 0201/0402 chips, 0.25 mm for every other part** (IPC-7351 nominal) **(house default, chosen 04/12/2026)**. With the JLC 0.15 mm spacing between courtyards, two 0201/0402 side by side end up 0.45 mm pad to pad (0.65 mm with a 0.25 margin), a closed rectangle or outline on F/B.CrtYd, line 0.05 mm. The JLC part spacing table is then applied **between courtyards** on top of that margin (`jlc_rules.py apply --courtyard`). Footprints imported from EasyEDA/LCSC draw the courtyard on the pad edge: redraw it before placement | 0.15 mm for 0201/0402 was chosen after comparing the three margins on a dense 38 x 38 mm board: 0.45 mm pad to pad leaves room for the nozzle and for rework, 0.65 mm would have moved most of the board. With the courtyard on the pad edge the spacing rules only measure pad to pad, parts end up closer than the pick-and-place nozzle and rework need, and the board passes DRC while being tighter than intended. Measured on one released board: 87 SMD footprints with a 0.02 to 0.03 mm margin; redrawn to 0.25 mm, 86 spacing violations appeared |

Boards with an enclosure or tall connectors, checked before gate A:

- **Plastic pegs of a connector need holes.** An imported footprint often has the pads and not the peg holes: the model then goes straight
  through the board. Compare the STEP model with the holes of every connector; `enclosure-cnc-fit` has the method.
- **No copper under moving contacts** (SIM, SD, card edge springs): keep tracks and vias out of the area the springs touch.
- A debug header needs room for the plug and fingers, not only for itself: 3 mm from a wall cannot be used.
- Plug-in cards (M.2, mini PCIe) need their own screw post; position and height come from the module standard and the connector datasheet.

## 3. Routing geometry

| Rule | Why | Checked by |
|---|---|---|
| Only 4 directions: 0 / 45 / 90 / 135 degrees (arcs are allowed when intentional, for example RF and differential pairs) | Tidy, readable, etches consistently | audit `off_45` |
| **No acute angles < 90 degrees** | Acid traps during etching, signal reflections | audit `acute_angle` |
| No hard 90 degree corner on signal tracks: chamfer with **one** 45 degree segment | Appearance, slight reflection at high frequency | audit `corner_90` |
| Exactly one chamfer segment per change of direction. **No micro segments or staircases** (scattered 0.05 to 0.3 mm segments) | A sign of autorouter output that was not cleaned up. Hard to edit | audit `micro_segment` |
| Merge collinear segments of the same net, layer and width into one | Smaller file, and dragging a track does not break it into pieces | audit `collinear_unmerged` |
| **Enter and leave a pad at its centre, along the pad axis** (horizontal or vertical). Run straight for a short length, then turn 45 degrees | An oblique entry at the pad edge pulls solder to one side, can tombstone small parts, and looks careless | audit `pad_entry_off_center`, `pad_entry_oblique` |
| **No track between two pads of the same component** (between two IC pins, two connector pins, or under a resistor / capacitor body between its pads), even when DRC clearance is still met. Where passing through is truly unavoidable, **ask the reviewer first**, route it only after approval, and list it in the report | The gap between two pins is left at the bare minimum: solder bridges easily, hand rework is hard, and it cannot be inspected by eye. A track under a component body cannot be probed or cut. This rule came from a review of one board where +3V3 ran between pins 6 and 7 of an IC | audit `track_between_pads` (ERROR level; pass approved places with `--allow-between`) |
| Wide track into a narrow pad: neck the last segment down to the pad width | A track wider than the pad violates clearance to the neighbouring pad | DRC clearance |
| No dangling track ends, no dangling vias | Small antennas, junk in the file | audit `dangling`, DRC `track_dangling` |
| Limit T-junctions on signals: daisy-chain through the pads instead | A T branch is a stub. It is acceptable on wide power nets | audit `t_junction` |
| Tracks of one group (bus, I2C, SPI, UART, LED array) run in parallel, turn in the same direction, with even spacing, on the same layer | Readable, easy to inspect, even coupling | images |
| One net keeps <= 2 widths (the main width + the neck-down into pads) | Random widths are a sign of autorouter output or patchwork | audit `net_many_widths` |
| Limit vias: change layer only when needed. Prefer one main direction per layer | Every via interrupts the return current path | via count |
| Differential pairs: parallel for the whole length, length-matched within the tolerance of the standard, no stray via in between | Imbalance turns into common-mode noise | KiCad length tuning |

## 4. Ground, zones, return current

| Rule | Why | Checked by |
|---|---|---|
| The layer next to a signal layer is a **solid GND plane**. Do not split GND under high-speed tracks | The return current flows directly under the track. A slot means a large loop, which means EMI | layer images |
| Every signal via has a GND via within <= 1 mm | The return current changes layer with the signal | audit `signal_via_no_return` |
| GND stitching vias along the board edge (pitch about 5 mm) and around the RF area (pitch <= wavelength/20) | Keeps the GND layers at the same potential and blocks edge radiation | images |
| Default pad connection is **Thermal relief**. **Solid** only for high-current power pads and the thermal pads of power ICs, MOSFETs and LDOs | A solid connection on 0402/0603 parts tombstones them in reflow. A through-hole GND pin with a solid connection is very hard to hand solder | audit lists the zones |
| Island removal: **Always** (or Below area). Keep an island only when it is stitched with >= 2 GND vias | A floating island is an antenna | audit `zone_islands_kept`, DRC `isolated_copper` |
| High-current power nodes (buck input/output, battery) are routed as **zones** instead of bundles of parallel tracks | Lower resistance, less heat, tidier | images |
| Widen supply tracks to whatever the gap allows, not to the net class minimum. Compare the drop at the expected current with the tolerance of the rail, low-voltage core rails first | A 1.5 V core rail with 0.2 ohm of track loses 4 % at 300 mA. Going from 0.4 to 1.0 mm where there was room halved it without moving a part | `power_net_check.py --net` |
| **Only nets that really carry current get a zone or a wide track.** Trace each net to its pins in the schematic: IC supply pins, inductors, diodes, FETs, fuses, connectors and capacitors are current paths; resistors >= 1k, FB / SENSE / EN / ADC pins and test points only sense a level and get a normal track | A net named like a rail that only senses a level, once poured, takes room and tears up the zone of the rail that does carry current (seen: a 77 mm2 `+24V` zone that only led to a 100k divider resistor cut the 3.3 V rail zone into 3 islands) | `scripts/pour_audit.py`, power layer image coloured by net |
| **One rail, one piece of copper per area**: zones of one net that touch are drawn as one outline; loads of a few tens of mA get a track, not a strip of zone that cuts another rail | Loose zones hide necks and split their neighbours. Details and numbers: `power_check.md` section 3 | `scripts/power_copper.py` (`pieces`, `touching`) |
| Rings of vias on one net keep >= 0.10 mm, better 0.15 mm **(house default)**; a power via with copper of its net on one layer only is removed; every power via has a track to a pad or track of its own net | A cluster perforates the planes; a via held by fill alone can change net on a refill | `scripts/power_copper.py` |
| No fill between the pin row and the exposed pad of a QFN; keep it out with a rule area **(house default)** | Slivers, solder bridges, hard rework. Check the impedance of the supply pins afterwards | layer image |
| **SoC or power IC with an exposed pad: GND vias over the whole pad**, pitch about 1.0-1.2 mm, 0.3 mm drill **(house default)**, solid to every GND layer, first inner layer whole under it. Then decide how the heat leaves the board (heat sink on the chip, metal posts, gap pad) at placement, with its height and keep-out. Do not open the far-side mask unless something touches it | Tracks under the pad leave one corner without vias. Once the plane is whole, more copper gives under 1 K; the way out of the board gives tens | skill `kicad-thermal-sim`: `pad_heat_export.py` (empty areas, free via sites), `pad_heat.py` (gain of each change) |
| **Under the inductor of a switching regulator the GND plane stays whole.** Do not cut it. Only the part side is different: no foreign track or fill between the two pads | The plane carries the mirror current that cancels the field of the loop. Cutting it makes the loop larger and the emission worse | `scripts/copper_under.py --refs`: GND percentage on the plane layer |
| **Under a discrete Ethernet transformer there is no fill of any net, on every layer**, from about 0.5 mm outside the part. Draw it as a rule area that blocks zones, one per part. Keep the plane under the pairs on the chip side: the area stops where a pair runs along the edge of the part | Fill under the part couples common-mode noise and surges from the cable into the board ground, around the isolation the transformer is there for | `scripts/copper_under.py --refs`: about 0 % on every layer |
| **Cable-side ground** (jack shield, 75 ohm terminations, surge parts): >= 0.5 mm to all other copper on every layer, and wide copper of its own (>= 0.5 mm track or a pour), joined to board GND only through its high-voltage capacitor and, where fitted, a bleed resistor of 1 Mohm or more beside it. Write the gap as a `.kicad_dru` rule on the net; rules written for the signal pairs do not cover it | A surge goes down this net. At the default gap of 0.13 mm it jumps to the plane next to it, and a 0.13 mm track is the fuse. DRC is clean either way until the rule exists | DRC rule, `scripts/copper_under.py --nets` |
| **Before cutting a plane or a pour, trace what it feeds.** Rail copper found in the area to be cleared often serves one capacitor or one feedback resistor: give a feedback resistor a sense track from the output capacitor, and move a decoupling capacitor to the pin it serves. Afterwards: unconnected items 0, return vias still joined, drop of every rail that lost copper compared before / after | A void placed blindly opens a rail or leaves a pin behind a thread of copper | DRC, `power_copper.py`, skill `kicad-pdn-sim` |
| Isolated regions (optocoupler, isolated supply, relay contacts): stated clearance, no zone crossing the gap. **Zones keep >= 1.0 mm from copper of another domain** through a `.kicad_dru` rule on the domain net classes; do not let the default zone clearance of 0.2 to 0.25 mm decide. Around IO connectors a zone must not slip between pins of different domains | Electrical safety. A zone wraps around pads of another domain with its default clearance, so the gap looks wide on the overview but is 0.2 mm at the connector pin | DRC net class + a script that measures the gap per layer including filled copper |
| After setting a wide zone clearance, **refill and count unconnected items**: a pin surrounded by another domain (a GND pin between isolated pins) loses its zone connection and needs its own track, and a current path carried by the zone can shrink to a 0.2 mm thread. **Also count the islands of every plane before / after**: a ground plane cut in two still gives 0 unconnected items while the halves stay joined by a thin track on another layer | Seen on one board: after setting 1.0 mm, two pins of an IO connector and two 0402 capacitors went open and the battery negative path was left on a 0.2 mm track; the isolated ground plane on an inner layer split into 2 islands (the corridor between vias of the other domain closed) while DRC still showed 0 open, exposed only by one new `via_dangling` | DRC `unconnected_items`, `starved_thermal`; compare `via_dangling` / `track_dangling` with the run before the change; islands per zone (`scripts/zone_islands.py`); copper width along the current path |

## 5. Silkscreen

| Rule | Why | Checked by |
|---|---|---|
| Height >= 0.8 mm (default 1.0), stroke >= 0.15 mm **(house default, JLCPCB)** | Below this the fab prints blurred, unreadable text | audit `silk_text_small` |
| Every designator is visible and carries the **real name** of the part (one released board printed its Ethernet controller IC with designator "Q") | Assembly inspection, field repair | compare ref, value, footprint |
| A label sits next to the part it names (one released board printed RESET next to the BOOT button) | The user presses the wrong button | images |
| No overlap with pads, exposed vias, other text or the outline of another part. >= 0.4 mm from the board edge | Text gets cut or lost | DRC `silk_over_copper`, `silk_overlap`, `silk_edge_clearance` |
| Text reads in at most 2 directions (0 and 90 degrees), nothing upside down | Readable while holding the board | audit `silk_text_upside_down` (drawn angle 180 / 270), images |
| **Do not move a designator to the other side**: a top-side part keeps its designator on the top silkscreen, never on the bottom just to find room | The inspector looks at the side with the part. Bottom text is mirrored and needs the board turned over | `Reference().GetLayer()` on the same side as the footprint |
| No room next to the part: **place the text outside the dense area, same side, with a leader line** of 0.15 mm silkscreen from the text to just outside the part body. Straight or one 45/90 degree bend, <= about 10 mm, stopping about 0.2 mm from the courtyard, not crossing pads, exposed vias or other text. Several labels in one area are grouped and aligned. Draw the leader inside the footprint so it moves with the part. The assembly drawing (F.Fab) still carries every designator as a backup | The text still points at the right part. This is the usual practice of fabs and EDA vendors for dense boards | DRC silk + images |
| One designator prefix per kind: capacitors `C`, resistors `R`, **every connector / header / jumper `J`** (no `JP`) **(house default)** | One kind, one prefix: the BOM and assembly inspection do not mix them up | netlist: no `JP*` references |
| Polarity marks and pin 1 marks are visible **after the part is mounted** | Reversed parts can be spotted on an assembled board | 3D render |
| **Every part with an orientation carries a clear, unambiguous silkscreen mark**: ICs (dot or chamfered corner at pin 1, outside the body, next to pin 1), diodes and unidirectional TVS (cathode bar), LEDs (+ or cathode bar), polarized capacitors (+), SOT transistors and regulators (outline complete enough to show the pin rows), keyed connectors (pin 1). An outline clipped away at the pads with no pin 1 mark left counts as **no mark**. Footprints imported from LCSC / EasyEDA often lose this mark: add it to the footprint in the project library before placing the part | The assembler orients parts by the silkscreen mark. Without it the fab emails a question and holds the order until you answer. Seen on an SO-8 PowerPAD regulator left with two outline strokes and no pin 1 dot: the CPL rotation was correct and the order was still held for confirmation | `pin1_dir.py` (kicad-jlc-fab) + an image of the silkscreen of every IC |
| **All text in the board files in English**: silkscreen, fab and user layers, footprint fields (Value, Description, vendor fields), net class names, rule names and comments in `.kicad_dru`. Vietnamese without diacritics counts as not English. Unit signs (Ω, ±, ℃) copied into footprint fields from distributor descriptions are accepted | The fab, the assembler and a customer's engineer read these; rule names appear in every DRC report. Seen on one board: rule names `JLC_khe ...` and Vietnamese comments in `.kicad_dru`, Vietnamese part descriptions carried from the schematic | audit `text_not_english` |
| Every board carries its name + revision (`REV X.Y`) + date. Connector labels match the schematic (A/B, TX/RX from which side) | Batch traceability, correct wiring | images |
| Boards built for a customer: follow that customer's marking rules (no manufacturer branding, no words the fab's order screening rejects) | Contract terms, fab order screening | read the project notes |
