---
name: kicad-pdn-sim
description: Power integrity (PDN) simulation of a KiCad board from the command line - DC voltage drop, current density and via current on the real filled copper, AC impedance at the load pins with every decoupling capacitor, load-step droop, and a voltage budget against the chip's limits, plus what-if runs (other capacitor values, another set-point) without touching the board. Own solver in Python (numpy, scipy), no plugin to install, with a self-test against closed-form cases. Use when the user says "PDN", "power integrity", "IR drop", "voltage drop on the plane", "is the decoupling enough", "target impedance", "how many capacitors does the SoC need", "are there enough power vias", "simulate the power supply", "mô phỏng nguồn", "sụt áp", "đủ via nguồn chưa", "tụ lọc đủ chưa", or before ordering a board with an SoC, DDR or a core rail below 1.2 V. Not a substitute for measuring the rail on the real board, and not a regulator stability analysis.
license: MIT
compatibility: KiCad 10.0.1 (pcbnew for the export), Python 3.12 with numpy, scipy, Pillow, matplotlib. Windows 11; other platforms untested.
metadata:
  version: "1.1"
---

# PDN simulation of a KiCad board

Goal: say which rails have margin, which do not, and which small change (a resistor value, a capacitor value, a via)
buys the most, with every assumed current written next to the result.

## 0. Principles

- **A result is a budget, not a curve.** `|Z|` alone decides nothing. Compare the voltage left at the pin with the range in
  the load chip's datasheet.
- **Assumed currents are labelled.** SoC datasheets often give no current. Write "assumed" in the config note and in the
  report, and report the largest step the rail tolerates.
- **Tag every number "simulated, not measured".**
- **Work on a copy** outside any synced folder. The scripts only read the board, but the copy must be refilled first.
- **Changes to the design are the designer's decision.** Test them as `whatif`, propose, stop.

## 1. Run

1. Copy the board (with its `.kicad_pro`) and refill the zones on the copy:
   `kicad-cli pcb drc --refill-zones --save-board -o drc.json board.kicad_pcb`
2. Export the copper with KiCad's Python:
   `"<KiCad>/bin/python.exe" scripts/pdn_export.py board.kicad_pcb copper.json`
   Rails without a zone need `--nets +3V3,GND,...`. Read the stack-up warning if there is one.
3. Write `config.json` next to it from `references/config_example.json`. Where each input comes from:
   `references/method.md`. Get `vset` from the divider, `vmin` / `vmax` from the load chip.
4. `python scripts/pdn_selftest.py` (2 s, must exit 0), then
   `python scripts/pdn_sim.py config.json --out out`
   Seven rails of a 38 x 38 mm 4-layer board took 40 s on 16 threads. Use `--rail A B` to split a large job.
5. Look at `pdn_<rail>.png` (impedance and load step) and `dc_<rail>.png` (drop and density per layer).
6. For the rails that matter, run again with `--grid 0.05` and compare: results should move by a few percent.

Every rail runs as `base` and `pessimistic` (regulator loop twice as soft, capacitors 20 % lower) plus your `whatif` cases.

## 2. Read the result

| Verdict | Meaning | What to do |
|---|---|---|
| `ok` | inside the range even with worst-case tolerance | nothing |
| `tight` | typical part fine, worst-case tolerance leaves the range | propose a fix, list it as level 2 |
| `LOW MARGIN` | out of range with typical parts at the assumed current | check the assumed current first, then fix before ordering |

Usual fixes, cheapest first:

1. **Set-point.** Regulators set at the lower half of the allowed range waste margin. Aim at the middle of the range plus half
   the drop. One resistor, no layout change.
2. **Capacitor value at the pins.** A peak between 1 and 10 MHz is the bulk capacitors' inductance ringing with the 100 nF
   parts. Larger values flatten it. Do not default to the same footprint: simulate two small parts against one larger part
   (2 x 2.2 uF 0201, 2 x 2.2 uF 0402, 1 x 4.7 uF 0402). When the results are within a few mV, choose by supply and space:
   a value already in the BOM, a bigger case (it usually loses less capacitance under DC bias), fewer parts.
3. **Sense point.** Feedback taken at the inductor leaves the whole plane drop outside the loop. Taking it at the load
   removes it; needs a quiet track.
4. **Copper and vias.** Only when the drop or the via current says so. About 0.5 A per 0.2-0.3 mm via is a common ceiling.

After the designer approves a change:

1. Edit schematic and board on a copy. Change **every** field of the part (value, footprint, maker, part number, order code,
   description), the voltage text next to the divider, the power tree and block diagram, and the revision table.
2. No via in the capacitor pads. Look at the ground side too: the pad needs copper to a nearby ground via.
3. DRC with refilled zones, schematic parity, ERC, and a netlist comparison: only the pins of the changed parts may differ.
4. **Export the copper again and simulate the edited board with the new `vset`.** The what-if used the old pads and copper.
5. Check both ends of the range. A higher set-point also raises the worst-case maximum.
6. Stock and order codes: skill `kicad-jlc-fab`. Never write a code from memory.

**When to run it again**: any later change of a rail's zones, vias, capacitors or divider, also one made "only to tidy up".
Compare per load pin, not only per rail: the worst pin can stay the same while another one gets several times worse. Give
the reader both directions, what improved and what got worse. The checks on the copper itself (current table, vias, zones in
one piece) are in `kicad-pcb-layout/references/power_check.md`.

## 3. Traps

| Trap | Fix |
|---|---|
| Rasterising copper with an image library rounds shapes outward: a 0.2 mm track became 11 % wider | exact point test (`fill`, `capsule`); the self-test watches it |
| Using plane inductance for narrow tracks: 0.2 mm tracks came out several times too inductive | sheet inductance from the local width (`width`, `sheet_l`) |
| Adding the step droop to the drop at full current: the step's resistance counted twice, a healthy rail looked failed | formula in `references/method.md` |
| One very high current density at a board edge that disappears on a finer grid | average over 0.3 mm, confirm with `--grid 0.05` |
| Datasheet file saved under the right part number but holding a sibling part | read the part number on page 1 before using a value |
| Zones not refilled in the copy: the export has old copper or none | step 1 |
| Capacitor chosen by its printed value: small cases lose much of it at the working voltage | use the maker's bias curve; a typical curve is an assumption and goes in the report |
| Report still shows the old numbers after the fix is in the design | mark the old tables "before", add an "after" table and its images |
| DC drop equal or better after a change of copper, so AC was not run again: one pin had gone from 74 to 285 mohm at 1 MHz | run DC and AC for both versions with the same config, only `copper` changed |
| "Pessimistic" result below the limit left out of the report because the base case is ok | give it, with the missing mV and the assumption behind it |
| Load pin on another net behind a 0 ohm resistor: "not connected" | list both nets and a `links` entry |

## 4. Report

```
Board, revision, file date; grid; what was assumed (currents, capacitor curves, regulator loop)
Table per rail: set-point, range, DC drop, |Z| peak and frequency, droop, minimum typical / worst, step limit, verdict
Images of the rails that are not ok
Proposed changes with the same table after each change
Not modelled: package and die, ripple, coupling between rails
Simulated, not measured - and where to put the probe (nearest capacitor to the farthest load pin, 20 MHz limit off)
```

## 5. Validation status

- Self-test: strips over a plane, R exact, L within 13 % of the formula; RC step within 1 %.
- DC compared with an independent 0.05 mm solver on one board: core rail 10.4 against 9.6 mV.
- Regulator model against a datasheet load-transient plot (1.8 A step): 66-69 mV against about 65 mV read from the plot.
- Used on one 4-layer camera-size SoC board, seven rails (12/2026). **Not yet compared with a measurement on a real board**:
  do that on the first one built and record the difference here.
- What-if against the real edit, same board (12/2026): two 100 nF 0201 replaced by one 4.7 uF 0402 and a new divider. The
  what-if run and the run on the re-exported board gave the same DDR minimum, 1334 mV typical and 1298 mV worst case.
- Same board after its power layer was redrawn and the fill inside the SoC footprint removed (12/2026), same config: core rail
  worst case unchanged at 804 mV, DDR from 1298 to 1308 mV; pessimistic 796 mV on the core rail, 4 mV below its limit.
- Independent cross-check if one is needed: KiPI (GPL-3.0 KiCad plugin, DC and AC field solver) or padne (DC only). Neither was
  run here; installing them means running code from GitHub, so ask the user first.
