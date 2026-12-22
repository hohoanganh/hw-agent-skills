---
name: kicad-design-review
description: Review a KiCad hardware design (schematic + PCB) before the board is ordered and answer one question - can it be ordered, and what must be fixed first. Runs DRC, ERC, schematic/PCB parity, netlist export, board statistics, BOM cross-check and renders with one script, then guides a block-by-block electrical review where every claim is backed by a number computed from the design files. Use when the user says "review this board", "check my KiCad project", "design review", "is this ready to order", "pre-order check", "review schematic and layout", "sanity check before fab", "check the RS-485 port", "is the protection enough", "TVS / surge / ESD review", or points at a folder containing .kicad_pcb / .kicad_sch files. For doing the layout itself use kicad-pcb-layout.
license: MIT
---

# KiCad design review

Goal: tell the designer **whether the board can be ordered and what to fix first**, with
evidence read from the design files. Every finding must trace back to a file, a net or a
calculation. A reader who disagrees should be able to check the number in one minute.

## 0. Principles

- **Collect with tools, judge by hand.** The script gathers facts. It does not understand
  the circuit. The electrical review in section 3 is the part a customer pays for.
- **Never write to the source project.** The script works on a copy. If the board is open
  in KiCad (a `~*.lck` file exists) the copy reflects the last save; say so in the report.
- **Recompute, do not trust labels.** A net called `+3V3` is whatever the feedback divider
  makes it. Compute it.
- **Datasheet values come from the datasheet.** If a reference voltage, a leakage current or
  an absolute maximum was taken from memory or from a search snippet, the report must say
  so. Do not present it as verified.
- **Say what was not checked.** A report without a "not checked" section claims more than
  the review did. Nothing in this skill measures a real board.
- **Three levels for every finding:** (1) must fix before ordering, (2) needs confirmation
  from the designer, (3) checked and passed. The third list matters: it shows the customer
  what was actually looked at.

## 1. Collect the evidence (one command)

```
python scripts/kicad_review.py <project-folder or board.kicad_pcb> --out <work-folder> [--bom bom.csv]
```

Only the standard library is needed. `kicad-cli` is found from `--kicad-bin`, the
`KICAD_BIN` environment variable, `PATH`, or the usual install folders. Put `--out`
outside any cloud-synced folder.

The script prints a summary and leaves these files in the work folder:

| File | Content |
|---|---|
| `drc.json` | DRC with all severities, zones refilled, schematic parity |
| `erc.json` | ERC with all severities |
| `netlist.txt` | Every component (value, footprint, datasheet field) and every net with its pins and pin functions |
| `board_stats.json` | Board size, layers, thickness, track widths, via sizes, per-net length and widths, every footprint with side and position |
| `layout_audit.json` | Geometry audit, only if the sibling skill `kicad-pcb-layout` is installed next to this one |
| `board_top.png`, `board_bottom.png` | 3D renders |
| `summary.json` | The numbers of the printed summary |

Read the printed summary first. Open the images only when a finding needs to be confirmed
by eye.

How to read the tool output:

- `unconnected` must be 0. Anything else is a level 1 finding.
- **DRC errors** are not automatically level 1. Classify each type: does it open or short a
  net, or weaken a joint, or is it a rule the designer set stricter than the fab needs?
  State the count, the rule value and the measured value.
- **DRC counts are not always repeatable.** kicad-cli 10.0.1 reported 3 or 5 of the same 6
  fiducial-to-mounting-hole violations on identical input. The script runs DRC three times
  and keeps the union, and prints a note when the runs disagree. When a violation involves
  a repeated pattern (fiducials, mounting holes, connector pins), measure every instance
  from `board_stats.json` or with pcbnew before stating a count.
- **Parity issues**: separate field mismatches and logo-only footprints from real net or
  footprint differences. Only the second kind matters for ordering.
- **Library warnings** (`lib_symbol_issues`, `footprint_link_issues`, `lib_footprint_issues`)
  appear in bulk when the project libraries are not installed on the review machine. Report
  the count once and move on.
- **Project library**: list the library nicknames used (`lib_id` in the sheets, `(footprint "nick:...` and
  `(model` paths in the board). More than one symbol and one footprint library, a library of another project, or
  3D models in the KiCad install folder is a level 2 finding: the board cannot be rebuilt without those files, and
  fixing a part there changes other boards. The fix is `kicad-schematic/scripts/project_lib_sym.py` plus
  `kicad-pcb-layout/scripts/project_lib_fp.py`.
- **Format upgrade**: when the source was made in an older KiCad, DRC ran on an upgraded
  copy. Say which version the file came from and which version checked it.
- **BOM**: designators on the board but not in the BOM are either logos and fiducials or
  parts that will not be assembled. A supplier or part-number column that is empty on every
  row means the BOM cannot be ordered from.
- **Files**: no placement file and no part numbers blocks assembly, not bare-board
  fabrication. Say which of the two the finding blocks.

## 2. Things the script cannot tell you, check them explicitly

- Do the Gerbers in the repository match the current board file? If they were not
  regenerated in this review, list this under "not checked".
- Fabrication parameters: thickness, copper weight, mask colour, surface finish. Never
  assume them. Ask, or list them as open.
- Does the board fit its enclosure? Thickness and connector positions are mechanical
  constraints that only the designer knows.

## 3. Electrical review, block by block

Work from `netlist.txt`. For each block write down the nets involved, the part values and
the result of the calculation. Typical blocks and what to compute:

**Power input and power path**
- Voltage at every regulator input in the worst case: source minimum, minus every series
  diode and switch on the way. Compare with the regulator's minimum input and dropout.
- Reverse-biased Schottky diodes leak, and leakage rises steeply with temperature. Follow
  where that current goes. In a P-FET power-path circuit it flows into the gate pull-down
  and raises the gate voltage: V = I_leak x R_pulldown. It also drains the battery.
- Voltage rating of input capacitors and diodes against the maximum input printed on the
  schematic. Flag margins under 10 %.
- Ceramic capacitors lose most of their capacitance under DC bias in small packages. A
  22 uF 6.3 V 0603 part at 5 V is far below 22 uF. Ask for the bias curve of the real part.

**Linear regulators and rails that can be fed twice**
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

**Switching regulators**
- Recompute the output: Vout = Vref x (1 + R_top / R_bottom), with Vref from the
  datasheet. Then the spread from resistor tolerance and Vref tolerance. A feedback resistor
  with no stated tolerance in the BOM is a finding.
- Inductor saturation current against peak load. Bootstrap capacitor and catch diode
  direction where the topology has them.
- Use `board_stats.json` for the switch-node net: short length, no vias.

**Battery chargers**
- Charge current from the programming resistor.
- Headroom: charger supply after series diodes must exceed the float voltage plus dropout
  at the lowest expected USB voltage, including cable drop.
- Is there a capacitor on the battery pin? Many linear chargers are unstable with the
  battery unplugged and no output capacitor.

**Dividers into ADC or GPIO pins**
- Compute the pin voltage at the maximum input, not the nominal one. Compare with the MCU
  supply and with the absolute maximum. Include the case where a rail is fed directly
  through a header and bypasses a series diode.
- Source impedance and divider current. A divider on a battery draws current forever.
- Note when a divider is only connected through a solder jumper that is open by default.

**MCU and modules**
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

**USB and external connectors**
- USB-C: one 5.1 k resistor to ground on each CC pin for a device.
- Differential pair length mismatch from `board_stats.json`.
- ESD protection on every pin that leaves the board. Absence is acceptable on a
  development board and a finding on a consumer product. Say which you assumed.

**ESD and surge protection layout** (for every protected connector)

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

**RS-485 ports, field inputs and power inputs**

Open `references/rs485_protection_rules.md` and go through it port by port. It holds the
rules with their number, source document and reason; `references/sources.md` lists every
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

**RF**
- Module antenna position against the board edge, copper under the antenna, and metal
  nearby: mounting screws, connectors, battery. Measure distances from footprint positions
  in `board_stats.json`.

**Parts that may be redundant** (cheapest to settle before layout, still worth a pass before ordering)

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

**Documentation defects**
- Datasheet fields pointing at the wrong part, value fields that disagree with the
  datasheet link, silkscreen revision and date. They do not stop an order but they mislead
  whoever builds or repairs the board.

## 4. Layout numbers

If `layout_audit.json` exists, report its counts in a separate section. They are measured
against one set of layout rules, so present items there as improvements for the next
revision unless they also violate a fab limit. Always state:

- smallest track width and how many segments use it, against the fab's minimum;
- smallest via and its annular ring;
- whether parts are on one side or both, since two-sided assembly costs more.

## 5. Report format

Write in the user's language. Conclusion first, then evidence.

```
Title, review date, source (repository, commit or file date), licence if public
Three-line summary: can it be ordered, how many findings, what kind of design this is
Scope note: what the conclusions are based on, and that no real board was measured

1. Design package      table of files and status; board size, layers, part count
2. Must fix before ordering   each item: finding / consequence if ignored / action
3. Needs confirmation  table: point / numbers / assessment
4. Checked and passed  table: item / result with the number
5. Layout numbers      table: item / count / status / note
6. Not checked         bullet list
Conclusion: one paragraph, with conditions
```

Rules for the text:

- Numbers carry units and conditions: "3.41 V at 5.0 V input", not "slightly too high".
- One idea per sentence. No summary paragraph that repeats the findings.
- Level 2 items state what would settle them: a datasheet value, a measurement, a decision.
- Do not soften a level 1 finding and do not inflate a level 2 finding to look thorough.

Keep the raw `drc.json`, `erc.json` and audit JSON next to the report so the customer can
check any count.

## 6. Cost control

- Run the script once. Do not re-derive its numbers with ad-hoc commands.
- Read images only for findings that need eyes. Two renders are usually enough.
- For a follow-up revision, ask what changed and review only those blocks, then rerun the
  script to confirm DRC, parity and BOM.
