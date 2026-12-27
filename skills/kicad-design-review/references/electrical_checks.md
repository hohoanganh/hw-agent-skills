# Electrical checks, block by block

Read only the sections for blocks this board has.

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

## Switching regulators

- Recompute the output: Vout = Vref x (1 + R_top / R_bottom), with Vref from the
  datasheet. Then the spread from resistor tolerance and Vref tolerance. A feedback resistor
  with no stated tolerance in the BOM is a finding.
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
- Push buttons with 4 pads: which pads are joined inside comes from the maker's drawing, not from the library symbol. The
  wrong pairing holds reset low for ever, and nothing in DRC or ERC shows it.
- A reset button on the output of a supervisor needs an open-drain supervisor.
- **Is the programming or debug port still there with the parts that will really be fitted?** Check again each time a
  header moves to "not fitted".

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
  development board and a finding on a consumer product. Say which you assumed.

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

## Documentation defects

- Datasheet fields pointing at the wrong part, value fields that disagree with the
  datasheet link, silkscreen revision and date. They do not stop an order but they mislead
  whoever builds or repairs the board.
