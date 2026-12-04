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
| 4 | Crystal: <= 5 mm from the chip pins, load capacitors next to the crystal, no signal track underneath, GND guard around it | Weak oscillation, noise pickup, frequency error |
| 5 | RF modules (Wi-Fi/BLE, LoRa, cellular): antenna at the board edge, **no copper on any layer under the antenna area** per the datasheet keep-out. Keep away from switching supplies | Copper under the antenna detunes it and reduces range |
| 6 | Interface protection in the right order: connector, PTC/fuse, TVS, transceiver. TVS close to the connector, with a short TVS ground path | An ESD pulse must be clamped before it enters the board |
| 7 | Partition the board: power / digital / analog / RF / isolated region. Analog tracks do not cross the switching power area | Reduces noise coupling |
| 8 | Parts of the same kind are aligned in rows with the same orientation. Polarised parts in one group point the same way | Easier assembly and inspection, fewer reversed parts |
| 9 | The fab assembles one side only (usually the top): put the SMD parts on that side. Hand-soldered parts go where a soldering iron can reach, >= 2 mm from tall parts | SMD on the bottom means double assembly cost or hand soldering |
| 10 | Leave room for test points on power rails, UART, SWD/programming | No probe point means no debugging |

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
| Isolated regions (optocoupler, isolated supply): stated clearance, no zone crossing the gap | Electrical safety | DRC net class |

## 5. Silkscreen

| Rule | Why | Checked by |
|---|---|---|
| Height >= 0.8 mm (default 1.0), stroke >= 0.15 mm **(house default, JLCPCB)** | Below this the fab prints blurred, unreadable text | audit `silk_text_small` |
| Every designator is visible and carries the **real name** of the part (one released board printed its Ethernet controller IC with designator "Q") | Assembly inspection, field repair | compare ref, value, footprint |
| A label sits next to the part it names (one released board printed RESET next to the BOOT button) | The user presses the wrong button | images |
| No overlap with pads, exposed vias, other text or the outline of another part. >= 0.4 mm from the board edge | Text gets cut or lost | DRC `silk_over_copper`, `silk_overlap`, `silk_edge_clearance` |
| Text reads in at most 2 directions (0 and 90 degrees), nothing upside down | Readable while holding the board | images |
| Polarity marks and pin 1 marks are visible **after the part is mounted** | Reversed parts can be spotted on an assembled board | 3D render |
| Every board carries its name + revision (`REV X.Y`) + date. Connector labels match the schematic (A/B, TX/RX from which side) | Batch traceability, correct wiring | images |
| Boards built for a customer: follow that customer's marking rules (no manufacturer branding, no words the fab's order screening rejects) | Contract terms, fab order screening | read the project notes |
