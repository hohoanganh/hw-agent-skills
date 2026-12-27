# RS-485 ports and protection of field I/O: rules with number, source and reason

Use this file in the electrical review for every RS-485 port, every input wired to the field
(switches, sensors, relays on long cables) and every mains or 24 V power input.

Order of authority: **the transceiver and protection part datasheets > the standards (TIA/EIA-485-A,
IEC 61000-4-x) > this file**. Every number in a report must name its source. Items marked
*practice* have no number from a document; report them as observations, not violations.
Full titles, revisions and download links: `sources.md` in this folder.

| Short name | Document |
|---|---|
| AN-1057 | TI SNLA049B, *AN-1057 Ten Ways to Bulletproof RS-485 Interfaces*, rev. April 2013 |
| AXELSON | J. Axelson, *Designing RS-485 Circuits*, Circuit Cellar issue 107, June 1999 |
| ISL-OVP | Intersil white paper, *Over-Voltage Protection for RS-485 Bus Nodes*, 2016 |
| BOURNS-485 | Bourns application note, *Implementing Advanced Circuit Protection Technologies for RS-485 Ports* (TBU, GDT, TVS), 2010 |
| SLVA680 | TI SLVA680, *ESD Protection Layout Guide* (already used in `electrical_checks.md`) |
| SLAA593 | TI SLAA593, *ADC Input Protection*, 2013 |
| DK-INPUT | Solutions Cubed for Digi-Key, *Protecting Inputs in Digital Electronics*, 2012 |
| SLYY094 | TI SLYY094, *Overcurrent protection enables more efficient and reliable systems*, 2016 |
| S14-MP | EPCOS product brief, *Multiple Pulse (MP) Disk Varistors, S14*, 2010 |
| B82721 | EPCOS data sheet B82721, current-compensated ring core double chokes |

## 1. Ask first

| Item | Why it matters |
|---|---|
| Where the node sits on the bus: always at an end, always in the middle, or anywhere | Decides whether termination is fitted, removable or absent (section 2) |
| Number of nodes and the unit-load rating of the transceiver | 32 unit loads maximum; 1/2 UL parts allow 64, 1/4 UL allow 128 (AN-1057 section 2) |
| Data rate and the longest cable | About 1200 m at 100 kbps, about 12 m at 32 Mbps (BOURNS-485 table 1); AXELSON: 1200 m at 90 kbps, 120 m at 1 Mbps, 15 m at 10 Mbps |
| Is 24 V or 48 V DC in the same cable, conduit or terminal block as A/B | Then miswiring puts DC on the bus for minutes to weeks (ISL-OVP); a TVS alone does not survive that (section 4) |
| Ground difference between nodes, separate buildings or supplies | RS-485 tolerates 7 V of ground shift, -7 V to +12 V common mode (AN-1057 section 8). More than that needs isolation |
| Required immunity levels (IEC 61000-4-2 ESD, 4-4 EFT, 4-5 surge) and the level for each | A fully compliant port meets all three (BOURNS-485). Without stated levels, say which you assumed |

## 2. Termination, bias and topology (schematic)

| Check | Number | Source | Finding when |
|---|---|---|---|
| Termination only at the two physical ends of the cable | 120 ohm (match cable Z0, 100-120 ohm) | AN-1057 sections 4, 6 | A fixed 120 ohm on a product that can sit mid-bus. Four nodes with 100 ohm each load the driver with 25 ohm instead of 50 ohm; 32 nodes give 3.1 ohm (AN-1057 section 6). Fitted by jumper or DIP switch is correct; state its default |
| Termination resistor power | P = VOD_max^2 / R, VOD_max from the transceiver datasheet into 54 ohm | calculation | Package rating below P |
| Fail-safe bias: idle differential voltage | >= 200 mV across A-B with no driver on | AN-1057 section 12; AXELSON | Below 200 mV. Compute V = Vbias x R_eq / (2 x R_bias + R_eq), R_eq = all terminations and bias-node termination in parallel |
| Bias values copied from a 5 V example onto a 3.3 V supply | AN-1057 example: 750 / 130 / 750 ohm at the bias node, 120 ohm at the far end. At 5 V: 5 x 62.4 / 1562 = 0.20 V; at 3.3 V the same values give 0.13 V | AN-1057 section 12, calculation | Bias resistors not recomputed for the actual supply |
| Transceiver with built-in fail-safe receiver | Threshold moved so 0 V reads as idle (example in AXELSON: logic 0 only below -200 mV, logic 1 above -50 mV) | AXELSON | Then external bias is optional; say which the design relies on |
| Bias at one node only | - | AN-1057 section 12 | Every node fitted with low-value bias resistors: they add load in parallel |
| Daisy chain, short stubs | Stub < 6 in (150 mm) for 10 ns edges; electrically, stub delay < 1/4 of the transition time | AN-1057 sections 3, 6 | Star wiring, or a board that routes A/B to a second connector through a long T |
| No termination at all on a short slow link | Allowed when rise time > 4 x one-way cable delay (about 8 in/ns in copper) | AXELSON | Unterminated port with no stated cable length and rate limit |
| Unit loads | Total <= 32 UL | AN-1057 section 2 | Node count times UL rating above 32 |

## 3. Driver, receiver, ground (schematic)

| Check | Number | Source | Finding when |
|---|---|---|---|
| Driver output at the real supply | VOD >= 1.5 V into 54 ohm | AN-1057 section 8; ISL-OVP fig. 6 | A "3 V to 5 V" transceiver at 3.3 V whose datasheet VOD into 54 ohm is below 1.5 V (ISL-OVP shows one part giving 0.9 V). Also check its minimum supply against the regulator tolerance |
| Receiver output when the receiver is disabled | Pull-up on RO if the MCU pin has none | AXELSON | RE tied to DE with no pull-up on RO: false start bits while transmitting |
| DE state during MCU reset and boot | *practice*: pull-down on DE so the driver stays off until firmware drives it | - | DE floating or pulled up: the node jams the bus while it boots |
| Automatic direction control | Driver released about 40 us after the stop bit in AXELSON's one-shot circuit | AXELSON | One-shot or RC direction circuits used above the rate their delay allows; state the delay and the highest baud rate it supports |
| Signal ground wire | A third conductor; RS-485 recommends 100 ohm >= 0.5 W between node logic ground and the cable ground wire | AN-1057 section 9; AXELSON | Two-wire connector (A, B only) on a product meant for long cables |
| Shield | Low impedance to chassis at one end, series RC at the other | AN-1057 section 9 | Shield tied to logic ground at both ends |
| Isolation | Isolated transceiver plus isolated supply when ground shift can exceed 7 V | AXELSON; AN-1057 section 8 | Nodes in separate buildings or on separate supplies with a non-isolated port |

## 4. Over-voltage, surge and miswiring on the RS-485 port

| Check | Number | Source | Finding when |
|---|---|---|---|
| TVS breakdown above the highest common-mode or DC level | VBR_min >= max VCM + 1 V: >= 13 V for -7 V to +12 V; >= 31 V when 24 V supply shares the cable (24 V systems swing to 30 V) | ISL-OVP | A 5 V or 6.8 V unidirectional TVS on A/B; asymmetric -7 / +12 V parts (SM712 class) are the usual answer |
| TVS clamp below what the transceiver survives | VCL at the expected Ipp < transceiver absolute maximum, or its fault-protection level | ISL-OVP | Clamp voltage higher than the bus pin rating in the datasheet |
| DC miswiring is not a transient | A TVS rated 600 W at 1 ms absorbs about 6 kW at 10 us but only about 200 W at 10 ms | ISL-OVP fig. 2 | 24 V on the same terminal block as A/B, protected only by a TVS. Needs a fault-protected transceiver (±60 V class) or a series current limiter (PTC, TBU) ahead of the TVS |
| Multi-stage protection for exposed lines | Line side GDT -> series current limiter (TBU trips at 100 mA within 1 us in BOURNS-485's example) -> TVS -> transceiver; a fuse per line if sustained power cross is expected | BOURNS-485 | A GDT alone (too slow for ESD) or a TVS alone on an outdoor or long-cable port. Check the order of parts along the net |
| Surge rating against the stated level | TVS or GDT peak current at 8/20 us against the IEC 61000-4-5 level | BOURNS-485 | No level stated: report "surge not assessed" |
| Layout of the clamp path | See the ESD and surge layout table in `electrical_checks.md` | SLVA680 | Any row of that table fails |

## 5. Digital and analog inputs from the field

| Check | Number | Source | Finding when |
|---|---|---|---|
| Inputs on long wires need protection even at 5 V | A switch on 25 ft of wire rang to -5.88 V at the MCU pin | DK-INPUT fig. 4 | Field input wired straight to an MCU pin |
| Series resistor before the pin | 100 ohm to 10 k (1 k typical) | DK-INPUT | No series element: the internal clamp diodes take the full current and are not built for it |
| RC filter | Time constant sized against the fastest valid edge (DK-INPUT assumes edge = 1/100 of the input period; 1 k and 10 nF for 1 kHz) | DK-INPUT | tau longer than the fastest valid signal edge, or no filter on a switch or relay contact input |
| External clamp diodes | Schottky to the rails (conducts near 0.2 V, before the internal 0.7 V diodes), about 10 ohm in series | DK-INPUT | Long-cable input relying on internal diodes only |
| Clamp current into the supply rail | *practice*: current clamped to VDD must be sunk by the rail's load; a Zener to ground after the series R avoids feeding the rail (needs about 1 mA through R for Zener breakdown) | DK-INPUT | Large injected current into a lightly loaded rail: it can lift VDD |
| ADC input range | Op-amp driver supplied from the ADC supply, or external clamps placed after the anti-alias R so the R limits current | SLAA593 sections 2-3 | ADC pin driven by an amplifier on a higher rail with no clamp |
| Protection when unpowered | Inputs must survive with the ADC or MCU off | SLAA593 section 1 | A powered sensor feeding an unpowered MCU through its clamp diodes: it back-powers the chip |
| Clamp diode recovery | Reverse-recovery time delays return to normal operation after overdrive | SLAA593 section 4 | Slow general-purpose diodes on a fast-sampling ADC input |

## 6. Power inputs: varistor, fuse, common-mode choke

| Check | Number | Source | Finding when |
|---|---|---|---|
| Varistor continuous rating | VRMS rating above the highest mains voltage including tolerance (S14K275: 275 V RMS, 350 V DC) | S14-MP | Rating at or below nominal mains |
| Varistor clamp voltage | About 2.5 x the RMS rating at 50 A (S14K275: 710 V at 50 A) | S14-MP | Downstream parts (bridge, bulk cap, primary switch) rated below the clamp voltage |
| Varistor wear | Repetitive surge life is finite (S14K275 MP: 40 pulses of 3 kA, 800 pulses of 750 A at 8/20 us); average power only 0.6 W | S14-MP | Varistor expected to absorb continuous over-voltage, or no fuse ahead of it to open when it fails short |
| Fuse speed | A fuse opens quickly only at 4x its rating or more | SLYY094 | A fuse expected to protect against a fault current close to normal load: use electronic current limiting (eFuse, current-sense comparator) |
| Common-mode choke current | Rated current is derated with temperature; inductance drops < 10 % at rated current | B82721 | Choke rated at 25-40 °C used at the product's maximum ambient without derating |

## 7. Report per port

For each RS-485 port, field input group and power input, give one block:

```
Port J? (RS-485, terminal block, pins A B GND)
  Topology: termination <fitted / jumper (default ...) / none>, bias <node / built-in fail-safe / none>
  Idle differential: <x> mV at <Vbias> V (computed)            >= 200 mV ?
  TVS: <part>, VBR_min <x> V vs max VCM / DC <y> V              ok / FINDING
  DC miswiring: <24 V on same connector? yes/no> -> <fault-protected / series limiter / TVS only>
  Surge level assumed: <IEC 61000-4-5 level or "not stated">
  Layout: see ESD/surge table (distance <x> mm, vias <n>)
  Not checked: <...>
```
