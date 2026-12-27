---
name: ddr-layout-review
description: Review the DRAM interface (DDR3, DDR3L, DDR4, LPDDR3, LPDDR4/4X) of a SoC or FPGA board, as a plan check before routing and a measured audit after. ddr_audit.py walks the copper from the controller pad to each DRAM pad and reports byte-lane, DQS and CK skew, address vs clock at each chip, layers and vias against a profile from the vendor guide. Use when the user says "review the DDR", "check DDR routing", "length matching", "byte lane", "DQS skew", "fly-by", "LPDDR4 layout", "route the DRAM bus", "is the RAM routing OK", or points at a board with a DRAM chip next to a SoC. For the rest of the board use kicad-design-review; to route use kicad-pcb-layout.
license: MIT
---

# DRAM interface review: measured lengths against the vendor's numbers

1. **The SoC vendor's DDR layout guide for this chip and memory type overrides everything**, including
   `references/ddr_rules.md`. Without it, call the result a baseline review and name the baseline.
2. **Lengths are measured per chip by `ddr_audit.py`**, never taken from the KiCad net length (it sums every fly-by
   branch) or judged by eye.
3. **The report says what numbers cannot show**: package length, delay on mixed layers, reference gaps, anything that needs
   simulation. It is measured from the design file, not a built board.

## 0. Inputs (ask for what is missing, in one question)

- Memory type, data rate, chips / ranks / channels, controller part number.
- Vendor DDR layout guide and its revision, or a vendor reference board.
- Fab stackup with impedance table.
- Controller package lengths (CSV `net,length_mm`), allowed DQ bit / byte swaps.

Copy `profiles/template_vendor_guide.json`, fill each number with its table in `source`, and delete keys without a number.
Baselines included: `ddr3_an3940.json` (up to 1600 MT/s) and `ddr3l_lpddr3_mpu_ds00002814.json` (low-speed MPU). DDR4 and
LPDDR4 have none on purpose: the limits depend on the controller. `lpddr4_am62x_sprad06c.json` holds one vendor's LPDDR4
numbers, for comparison only. Documents: `references/sources.md`.

## 1. Before routing

Check with `references/ddr_rules.md` sections 1-2 and 5-7:

- Topology: fly-by with end termination for multi-chip DDR3/DDR4, point-to-point per channel for LPDDR4/4X.
- Placement: short direct data lanes, fly-by order 0 -> n, terminators and VTT after the last chip.
- Layers: each lane next to a solid ground, clocks on one layer, enough layers for the BGA break-out (ask).
- Routing order and KiCad traps: `references/ddr_rules.md` section 10.
- Schematic: ZQ 240 ohm 1 %, VREF divider and decoupling, VTT, reset level, allowed swaps only.

Deliver item / status / source. Stop here if placement must change.

## 2. After routing

```powershell
.\scripts\run_ddr_audit.ps1 -Board board.kicad_pcb -Profile .\profiles\<project>.json -Out <output folder>
```

Or directly: `"<KiCad>\bin\python.exe" scripts\ddr_audit.py board.kicad_pcb --profile p.json --md r.md --json r.json`.
**Lanes that mix outer and inner layers: add `--ps-outer 6.0 --ps-inner 6.9` (ps/mm of this stackup) and judge the skew in time**
(section 9). Options: `--net-filter REGEX` (one of two interfaces), `--controller U1`, `--pkg-len pkg.csv`. Read-only, exits 1 on any
FAIL. Put the output outside the project and synced folders.

Read in this order:

1. **Detection**: controller, DRAMs and counts per group match the schematic. Fix this before reading any number.
2. **Self-check**: any hit means the lengths of that net are not trustworthy.
3. **Byte lanes**, then **clock pairs** and **address/command vs clock at each DRAM**.
4. **Findings**: FAIL against the profile, WARN for lane consistency.

If a lane fails by about the package-length difference of its pins, ask for the package table before a re-route. For other
EDA tools export per-chip lengths (Altium xSignals), compare by hand with the same profile, and say the script was not used.

## 3. By eye

Export each layer (`kicad-cli pcb export svg --layers In1.Cu,In2.Cu --mode-single -o out.svg board.kicad_pcb`) and check with
`references/ddr_rules.md` section 6:

- continuous reference plane under every trace: no splits, via slots, or plane edges within 30-40 mil;
- spacing inside a lane and to other nets, enforced by DRC rules;
- serpentine loops at least 25 mil apart, near the mismatched end, not under the BGA;
- ground vias next to signal vias that change reference;
- VREF routing, VTT island, DRAM decoupling.

## 4. Report

In the user's language: **verdict** (ready / fix first / needs simulation) and why; interface and profile with its source;
measured table, FAIL first; by-eye findings with location; not checked; tool and KiCad version. The script was validated on
one DDR4 x32 and one LPDDR4 x32 board: say so when reviewing DDR3 or two ranks.

## Traps when changing the script (KiCad 10.0.1)

- `PCB_VIA.GetWidth()` without a layer can hang Python: use `via.GetWidth(layer)`, run with a time limit, and stop only the
  PID you started.
- The stackup is not in the SWIG API: the script parses the file, and reports ESTIMATED when there is none.
- Use `pcbnew.F_Cu`, `pcbnew.In1_Cu`, never layer numbers.
- PowerShell 5.1 `Start-Process -PassThru` gives an empty `ExitCode` unless `$p.Handle` is read right after starting.
