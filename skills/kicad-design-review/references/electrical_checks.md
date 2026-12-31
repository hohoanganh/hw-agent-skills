# Electrical checks, block by block

Read only the sections for blocks this board has.

## How to run the pass

1. **Draw the power tree first**: source, every switch, diode, regulator, 0 ohm link and ferrite, every load. One row per
   rail: how its value is set, minimum / nominal / maximum with tolerances, load range from the datasheet, current,
   what enables it. Most findings that change a part come from this table.
2. Then one block at a time, one sheet at a time. For each part ask three questions: what does it do here, what does its
   datasheet require around it, what happens if it is missing.
3. Read the **exact** part that will be ordered: open the datasheet from the order code, not from the value field, and check
   the part number printed on page 1.
4. Write the checks that passed with their numbers too. The next revision starts from that list.
5. **Prove that a fix changed only what it should**: netlist before / after, pin by pin. Every group that differs must be on
   the list of intended changes. ERC and DRC by type, before / after.
6. A fix that adds or moves a part also changes the BOM, the voltage texts on the sheets, the power tree and block diagram,
   and the age of every exported order file. Say so in the report.

Work from `netlist.txt`. For each block write down the nets involved, the part values and
the result of the calculation. Typical blocks and what to compute:

## Power input and power path

- Voltage at every regulator input in the worst case: source minimum, minus every series
  diode and switch on the way. Compare with the regulator's minimum input and dropout.
- Reverse-biased Schottky diodes leak, and leakage rises steeply with temperature. Follow
  where that current goes. In a P-FET power-path circuit it flows into the gate pull-down
  and raises the gate voltage: V = I_leak x R_pulldown. It also drains the battery.
- Voltage rating of input capacitors and diodes against the maximum input printed on the
  schematic. Flag margins under 10 %.
- **Input TVS against the regulator behind it.** Two conditions: stand-off voltage above the highest normal input, and
  clamping voltage at the surge current near or below the absolute maximum of the regulator. Seen: a 28 V TVS on a 12 V
  input clamped at 45 V in front of a 19 V buck, so it protected nothing. A 13 V part of the same case clamps at 21.5 V:
  better, still above 19 V at full pulse current, and the report must say so.
- **0 ohm resistors carry a current limit** like any part: a common 0402 jumper is rated 1 A continuous. Add up the peak
  current behind each one. Copper is the better link where nobody will ever lift the part.
- Ceramic capacitors lose most of their capacitance under DC bias in small packages. A
  22 uF 6.3 V 0603 part at 5 V is far below 22 uF. Ask for the bias curve of the real part.

## Linear regulators and rails that can be fed twice

- Dissipation (Vin - Vout) x I against the package: 250 C/W for a SOT-23-5 gives about 0.4 W at 25 C. When one LDO
  feeds others, add their currents. If the load current is unknown, state the current the regulator can stand and list
  it as open.
- A chip with an internal regulator whose core pins are also brought out: an external supply on those pins runs in
  parallel with the internal one. Ask the maker, and give the first power-up a step where the external one is off.
- **A module or package pin can be bonded to several die pads, of different supplies.** Read the bonding or package
  table, not only the pin name: a pin called `VDDH_FLASH` that also carries two `VDDH` pads ties both rails together
  inside the chip. Fatal when one of them can be switched to 5 V, and it spoils a current measurement through a jumper.
- When a rail changes value (5 V option removed, battery instead of 3.3 V), recompute every divider fed from it against
  the threshold of the pin it drives, at the highest supply of that pin.
- List the jumpers without which a rail does not exist, with their default position.
- Bypass / noise pin (`BP`, `NR`): capacitor present and in the datasheet range. Some parts must not have it open.
- Dropout at the real load: lowest input minus highest output against the maximum dropout, not the typical one.

## Supply sequence and start-up

- Find the order the SoC, DDR, sensor or PHY asks for, then compute the time at which each rail is in range: enable
  threshold (minimum and maximum) through its RC, plus soft start (minimum and maximum). **When the windows overlap, the order
  is not guaranteed**, even if the nominal times look right.
- Chaining power-good of one rail to the enable of the next gives a real order for a track per rail. Check that PG is
  open drain, the voltage it is pulled up to, and the limit of the EN pin.
- Hold time of every reset: RC time constant against the minimum low time in the datasheet, counted from the moment the
  supply **and** the clock are valid. If the RC is too short, firmware must drive the reset, and the report says how long.
- State of every enable, reset and load-control net while the SoC is still in reset. Follow it onto the other board when
  the resistor sits there.

## Load switches (P-FET or integrated)

- **Turn-on inrush.** A gate pulled straight to ground opens the FET in microseconds. The empty capacitors behind it then
  take their charge from the capacitors in front of it, and the feeding rail dips. First look: capacitance switched on
  against capacitance on the feeding side next to the switch. When they are of the same order, simulate it.
- Fix: a resistor in series with the gate pull-down, together with a gate-source capacitor, so the output rises in 0.3 to
  1 ms. Seen on a radio supply behind a cable: without the resistor the simulation gave a dip of the 3.3 V rail to about
  2.0 V, with 10 kohm 3.28 V and a peak of 0.6 A. Simulated, not measured.
- Recheck after the fix: gate voltage when fully on (the divider must still give the rated V_GS), turn-off time, and the
  delay firmware must wait before it uses the load.

## Switching regulators

- Recompute the output: Vout = Vref x (1 + R_top / R_bottom), with Vref from the
  datasheet. Then the spread from resistor tolerance and Vref tolerance. A feedback resistor
  with no stated tolerance in the BOM is a finding.
- **Set-point against the range of the load.** Take the range from the load chip. Copper drop and load steps only pull the
  voltage down, so aim at the middle of the range or slightly above, not at the bottom. A core rail set to 0.82 V in a
  0.80 to 0.88 V range had 3 mV left with tolerances, before any drop. Then simulate it: skill `kicad-pdn-sim`.
- Inductor saturation current against peak load. Bootstrap capacitor and catch diode
  direction where the topology has them.
- Use `board_stats.json` for the switch-node net: short length, no vias.

## Battery chargers

- Charge current from the programming resistor.
- Headroom: charger supply after series diodes must exceed the float voltage plus dropout
  at the lowest expected USB voltage, including cable drop.
- Is there a capacitor on the battery pin? Many linear chargers are unstable with the
  battery unplugged and no output capacitor.

## Dividers into ADC or GPIO pins

- Compute the pin voltage at the maximum input, not the nominal one. Compare with the MCU
  supply and with the absolute maximum. Include the case where a rail is fed directly
  through a header and bypasses a series diode.
- Source impedance and divider current. A divider on a battery draws current forever.
- Note when a divider is only connected through a solder jumper that is open by default.

## MCU and modules

- Strapping pins: required level at reset, and what else hangs on the net (LED, pull-up,
  button, external connector).
- Enable or reset RC: time constant from the pull-up and the capacitor.
- Decoupling on every supply pin. Pull-ups on I2C. Pin functions against the datasheet
  alternate-function table when a peripheral is assigned.
- Nets with a single pin that are not marked as no-connect.
- A strap pin shared with an LED or a transistor gate: compute its level at reset with everything on the net.
- SPI flash: chip select, WP and HOLD (IO2 / IO3) pulled up when the flash can be read in single or dual mode.
- Push buttons with 4 pads: which pads are joined inside comes from the maker's drawing, not from the library symbol. The
  wrong pairing holds reset low for ever, and nothing in DRC or ERC shows it.
- A reset button on the output of a supervisor needs an open-drain supervisor.
- **Is the programming or debug port still there with the parts that will really be fitted?** Check again each time a
  header moves to "not fitted".

## Crystals and clocks

- Load capacitance: `C1 x C2 / (C1 + C2) + stray` (3 to 5 pF as an assumption) against the CL of the **ordered** crystal.
  Seen: a 20 pF crystal with 12 pF capacitors, because the text in the description field belonged to another part.
- Add frequency tolerance, temperature drift and the error from the load. Compare with the strictest user of that clock,
  often not the SoC: RMII and Ethernet want +/- 50 ppm.
- Prefer a crystal with a lower CL over large capacitors: they slow the start and raise the drive level.

## Microphone, speaker, indicators, one-shot drivers

- Microphone bias: compute the attenuation of its RC filter at the frequencies that really are on the supply (217 Hz for
  cellular, 1 kHz for USB frames, the audio band). Computed on one board: 13 dB at 217 Hz with one stage, 37 dB with two.
- Amplifier: gain from the resistors, low cut-off from the input capacitor, power into the real load at the real supply,
  and the shutdown pin held low during boot.
- Amplifier ground pins on a board with a separate analog ground for the codec or microphone: the amplifier's own
  analog ground pin (AGND next to PGND) belongs to the amplifier, not to the codec's ground. Tie it to the main ground
  under the part, as its datasheet layout does. Seen: an amplifier AGND pin and its reference capacitor wired 10 mm
  across the board to the codec's analog ground island, so the speaker current shared the path back to the one tie point.
- An ESD array on a handset or headset cable: the cable lines run **through** the array pads (pin in, pass-through pin
  out) where the package allows. A line that reaches the array on a branch from a via is a stub in the clamp path
  (section "ESD and surge protection layout"). Say which lines could not be routed through and why.
- LED current from the real forward voltage. A blue, white or true-green LED (about 3.0 V) on a 3.3 V rail with 1 kohm gets
  0.3 mA; a red one on the same resistor gets 1.3 mA.
- Drivers with a timing capacitor (IR-cut filter, solenoid): pulse width from the datasheet formula against the time the
  coil needs. State the shortest interval firmware may use.

## SoC boards (Linux class)

- **IO bank voltage on both ends.** For each bank: the rail on the schematic, the level of every chip connected to it, and the voltage
  declared in the device tree (`vccioX-supply` and its regulator). A bank fed with 3.3 V and declared as 1.8 V can damage the pins.
- Enable threshold of load switches and regulators driven by a 1.8 V GPIO: many need 2 V.
- Pin functions: compare the netlist with the pinctrl table of the kernel for this SoC, not only with the reference schematic. Generate the pin
  table for the firmware from the netlist, never by hand.
- eMMC, DRAM and Wi-Fi parts: on the SoC vendor's support list, for this **stepping** of the SoC, and still in production.
- Suffixes are different parts: the same LAN controller with another suffix can need another core voltage. Order code against datasheet.
- Rise time of the 3.3 V rail of LAN and modem chips: the datasheet can give a minimum as well as a maximum. Check it against the soft start of
  the load switch.
- Cellular module on a mini PCIe card: some need more than 3.4 V on the "3.3 V" pins. Check the exact card, its peak current (2.7 A on one
  module) and the bulk capacitance.
- Unused blocks (audio codec, second display port): tie supplies and inputs as the SoC checklist says, do not leave them open by default.
- GPIOs of an IO microcontroller move while its bootloader runs. Every output that drives a load needs a defined level by resistor.
- Connector pin order from the maker's drawing: micro HDMI (type D) is not in the order of type A, LEDs in an RJ45 jack and LED
  footprints are numbered both ways.

## USB and external connectors

- USB-C: one 5.1 k resistor to ground on each CC pin for a device.
- Differential pair length mismatch from `board_stats.json`.
- ESD protection on every pin that leaves the board. Absence is acceptable on a
  development board and a finding on a consumer product. Say which you assumed. Buttons on a cable outside the case count.
- Capacitance of each protection part against the bus (SD card: one SoC vendor asks for less than 10 pF, USB 2.0:
  a few pF). Use the maximum from the datasheet, and place the part at the connector, not on the other board.

## Two boards joined by a cable

- Compare both connectors **pin by pin from the two netlists**, not from the drawings. Then check the direction again with
  the cable in place: contact side of each connector, same-side or opposite-side cable, pin 1 at both ends.
- Pull-ups, series resistors and protection present on both sides: keep one set, on the side where it works.
- Current per contact and per conductor, with the number of ground returns. Add the cable to the voltage drop.
- A net that looks undefined on one board can have its resistor on the other. Review the pair, not one board.

## ESD and surge protection layout

(for every protected connector)

The part number of a TVS says nothing about whether it works on this board. What
matters is the inductance between the connector pin, the TVS and the ground it clamps
to. During an IEC 61000-4-2 8 kV contact discharge the current rises about 30 A in under
1 ns. So every 0.25 nH in the clamp path adds roughly 10 V on top of the TVS clamping
voltage (TI application note SLVA680). Check and report for each protected line:

| Check | How to measure | Finding when |
|---|---|---|
| Order of parts on the net | `netlist.txt` plus track geometry: connector -> (fuse or PTC) -> TVS -> series resistor or common-mode choke -> IC | Any other part sits between connector and TVS |
| TVS distance to the connector pin | footprint positions in `board_stats.json`, pin to TVS pad | More than about 10 mm. State the distance |
| No stub to the TVS | The signal trace passes through the TVS pad. It does not branch off to the TVS on a T | A T-branch longer than about 1 mm. The stub's inductance is in series with the clamp |
| No via between connector and TVS on the signal | track layers along the net | A via before the TVS |
| TVS ground path | via count and length from the TVS ground pad to the ground plane. Look for at least one via at the pad, ideally two | The ground pad reaches the plane through a thin trace or a single far via |
| Protected and unprotected trace separation | The trace before the TVS does not run parallel to traces after it or to other signals | Coupling lets the pulse skip the TVS |
| Rating | TVS working voltage above the line's maximum signal level, including common-mode range | Example: an RS-485 bus at -7 V to +12 V needs an asymmetric part (SM712 class), not a 5 V unidirectional TVS |
| Surge (IEC 61000-4-5) | Required only for long cables and power inputs. Check the TVS power rating against the stated surge level | A long-cable port with an ESD-only TVS. Say which surge level you assumed |

Report the numbers (mm, number of vias, working voltage against signal range) for each
connector. Without numbers this check is an opinion. If the layout makes a check
impossible to measure from the files, list it under "not checked".

## RS-485 ports, field inputs and power inputs

Open `rs485_protection_rules.md` and go through it port by port. It holds the
rules with their number, source document and reason; `sources.md` lists every
document with its revision and download link. Ask its section 1 questions first
(position on the bus, node count, cable length and rate, whether 24 V shares the cable,
required IEC levels) in one message. The checks that most often find something:

- Termination fixed at 120 ohm on a node that can sit mid-bus. Four such nodes load the
  driver with 25 ohm instead of 50 ohm.
- Fail-safe bias copied from a 5 V example onto a 3.3 V transceiver. Compute the idle
  differential voltage; it must be at least 200 mV. The classic 750 / 130 / 750 ohm network
  gives 0.20 V at 5 V and 0.13 V at 3.3 V.
- TVS breakdown below the common-mode range (at least 13 V for -7 V to +12 V, at least
  31 V when 24 V runs in the same cable), or a TVS as the only protection against a
  24 V miswire. A TVS does not survive a DC fault; that needs a fault-protected
  transceiver or a series current limiter.
- Field inputs (switches, relay contacts on long wires) wired straight to an MCU pin with
  no series resistor, filter or clamp.

Use the report block in its section 7 for each port.

- Replacing the transceiver: the driver's **edge time** sets the allowed stub. With stub delay at 1/10 of the edge and 5 ns per
  metre of cable, a 5 ns driver allows about 0.1 m and a 280 ns one about 5.6 m (the 1/4 limit in `rs485_protection_rules.md` gives 2.5 times that). A "faster, pin-compatible" part can break an installed line.
- Digital input for 24 V: power in the series resistor at the **highest** input voltage (one 0.25 W part had 0.26 W at 36 V).
- Terminal names from the user's side: a pin called "24 V" must say whether it is an input or an output.

## RF

- Module antenna position against the board edge, copper under the antenna, and metal
  nearby: mounting screws, connectors, battery. Measure distances from footprint positions
  in `board_stats.json`.

## Parts that may be redundant

(cheapest to settle before layout, still worth a pass before ordering)

```
python scripts/redundant_parts.py <work-folder>/netlist.xml [--json redundant.json]
```

It reads the netlist `kicad_review.py` wrote (`kicadxml`), or any `kicad-cli sch export netlist` file, and lists
candidates only:
0 ohm links and closed solder jumpers (with the pin they sit in series with), two-pin parts shorted to one net,
parts of 2 to 4 pins with a pin alone on its net, parts with no net, same-value parts in parallel between the same two
nets, several resistors from one signal to the same rail, DNP / excluded parts. Judge each one and give a reason
in the report:

- A 0 ohm link in series with **one pin only** (a crystal drive pin, a reserved pin that must go to ground) is a
  placeholder. Removing it shortens the track and drops a part. Keep it only if someone will actually fit a
  value there.
- A 0 ohm link that joins two grounds or a shield to ground (`CHS_GND`, a connector shell, a single-point return)
  is a design choice, usually an EMC option. Keep it and say so; do not count it as waste.
- A solder jumper in series with a termination resistor is a user option. Keep.
- Parallel decoupling: find the IC pin each capacitor serves (nearest pad on the same rail). Several 100 nF parts
  at **one** pin, or three or more at the output of one converter, are the usual waste; one per supply pin is not.
- DNP parts keep their pads on the board. Ask whether the option will ever be used; a large DNP footprint (a
  supercapacitor next to a fitted battery) costs board area. A DNP minimum load on an unregulated isolated
  converter is worth keeping.
- IC pins without a net are not in the list on purpose; check NC / reserved pins against the datasheet in the
  MCU block above.

Seen on a 263-part, 4-layer board: 8 links, 10 parallel groups, 3 DNP. Two links (crystal drive, reserved pin)
and about 5 capacitors were real candidates; the other links were ground and shield options.

## Order data against the circuit

- For every IC, crystal, inductor, TVS and polarised part: order code, value, description and footprint belong to one part.
  When they disagree, the board is built from the order code.
- One value written in two ways (`0.1uF`, `100nF`) splits a BOM row.
- **Leftover assembly variants**: an imported project can keep a variant that marks fitted parts as not fitted. Look for them
  in the project file, the sheets and the board, and compare the DNP list with the BOM.
- Stock of every row at the quantity to be built, on the day of the order.

## Documentation defects

- Datasheet fields pointing at the wrong part, value fields that disagree with the
  datasheet link, silkscreen revision and date. They do not stop an order but they mislead
  whoever builds or repairs the board.
