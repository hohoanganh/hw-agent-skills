---
name: ddr-layout-review
description: Review the DRAM interface (DDR3, DDR3L, DDR4, LPDDR3, LPDDR4/4X) of a SoC or FPGA board, before routing as a plan check and after routing as a measured audit. The bundled ddr_audit.py walks the copper of a KiCad board from the controller pad to each DRAM pad (via barrels from the stackup included), and reports byte-lane skew to DQS, DQS and CK pair skew, address/command vs clock at each chip in fly-by, layers, via counts and outer-layer share, then checks them against a tolerance profile taken from the SoC vendor guide. Rules with sources and reasons are in references/ddr_rules.md. Use when the user says "review the DDR", "check DDR routing", "length matching", "byte lane", "DQS skew", "fly-by", "LPDDR4 layout", "route the DRAM bus", "SoC memory layout", "is the RAM routing OK", or points at a board with a DRAM chip next to a SoC. For the rest of the board use kicad-design-review; for doing the routing itself use kicad-pcb-layout.
license: MIT
---

# DRAM interface review: measured lengths against the vendor's numbers

A DRAM bus is the one part of a board where "looks tidy" says nothing. It works or fails on a few hundred
picoseconds, so this review stands on three things only:

1. **The SoC vendor's DDR layout guide for this exact chip and memory type.** Its numbers override every other
   source, including `references/ddr_rules.md`. If the user has no guide, say that the review is a baseline review
   and which baseline was used.
2. **Lengths measured along the copper, per chip**, by `scripts/ddr_audit.py`. Never from the KiCad net length
   (that sums every branch of a fly-by net) and never estimated by eye.
3. **What the numbers cannot show**, said in the report: package length if not supplied, delay vs length on mixed
   layers, reference-plane gaps, and anything that needs simulation.

The report always says: measured from the design file, not from a built board.

## 0. Inputs (ask for what is missing, in one question)

- Memory type, data rate, number of chips / ranks / channels, controller part number.
- The vendor DDR layout guide (and its revision). Hardware design guides of many SoCs have a DDR chapter with a
  length or delay table; reference boards from the vendor are the next best thing.
- Stackup from the fab with the impedance table (single-ended 40/50 ohm, differential 80-100 ohm as required).
- Controller package lengths or delays if the vendor publishes them (CSV `net,length_mm` for `--pkg-len`).
- Allowed DQ bit / byte swaps for this controller.

Fill a profile from the guide: copy `profiles/template_vendor_guide.json`, put each number with its table
reference in `source`, delete keys you have no number for. Two baselines ship with the skill:
`ddr3_an3940.json` (NXP AN3940, DDR3 up to 1600 MT/s) and `ddr3l_lpddr3_mpu_ds00002814.json` (Microchip, low-speed
MPU). There is **no** built-in DDR4 or LPDDR4 profile on purpose: those limits depend on the controller and are
usually given in ps. Titles, revisions and download links of the baseline documents: `references/sources.md`.

## 1. Before routing: placement and plan review

Check against `references/ddr_rules.md` sections 1-2, 5-7:

- Topology matches the memory type: fly-by with termination after the last chip for multi-chip DDR3/DDR4;
  point-to-point per channel for LPDDR4/4X. Count chips, terminators, VTT regulator.
- Chip placement favours the data lanes (short, direct), the fly-by order is chip 0 -> n, terminators sit after
  the last chip with the VTT island next to them.
- Layer plan: which lanes on which layer, each with a solid ground reference, clocks on one layer, enough layers
  for the BGA break-out (ask; do not decide the layer count).
- Schematic items: ZQ 240 ohm 1 %, VREF divider and decoupling, VTT source shared with VREF, DRAM reset level,
  only allowed swaps used.

Deliver a short table: item, status, source. Stop here if placement must change: moving a chip after routing
means re-routing the bus.

## 2. After routing: run the audit

KiCad boards (validated on KiCad 10.0.1, Windows):

```powershell
.\scripts\run_ddr_audit.ps1 -Board board.kicad_pcb -Profile .\profiles\<project>.json -Out <output folder>
```

or directly: `"<KiCad>\bin\python.exe" scripts\ddr_audit.py board.kicad_pcb --profile p.json --md r.md --json r.json`.
Options: `--net-filter REGEX` to pick one interface when the board has two, `--controller U1` when auto-detection
picks the wrong part, `--pkg-len pkg.csv` to add package length.

The script is read-only and exits 1 on any FAIL. Put the output outside the project and outside any synced folder.

Read the report in this order:

1. **Detection line.** Controller and DRAM references and the count per group (DQ, DQS, DM, CK, ADDR, CMD) must
   match the schematic. A wrong count means a naming pattern was missed: fix with `--net-filter` / `--controller`
   before reading any number. The script drops nets that also touch a non-DRAM part (QSPI flash pins are often
   called DQ0-DQ3 too).
2. **Self-check line.** On two-pad nets the path must be at least as long as the copper. Any hit means the graph
   missed a junction: the numbers for that net are not trustworthy.
3. **Byte lanes**: worst DQ-to-DQS, DQS P/N, via counts (one value per lane), layers, outer-layer length range.
4. **Clock pairs at each DRAM** and **address/command vs clock at each DRAM**. In fly-by the comparison is per
   chip; the worst net is named.
5. **Findings**: FAIL against the profile, WARN for lane consistency.

If a lane fails by a margin close to the package-length difference between its pins, ask for the vendor package
table before asking for a re-route.

Other EDA tools: the rules apply unchanged. Export per-net, per-chip lengths from the tool (Altium xSignals,
for example) and compare them with the same profile by hand; say that the script was not used.

## 3. What the script does not see: review by eye

Export the DDR region per layer and look, with `references/ddr_rules.md` section 6 open:

```powershell
kicad-cli pcb export svg --layers In1.Cu,In2.Cu --mode-single -o out.svg board.kicad_pcb
```

- Every DDR trace has a continuous reference plane under it on the adjacent layer: no splits, no slots from via
  fields, no plane edges within 30-40 mil.
- Spacing: inside a lane vs to other nets (DRC with net classes enforces this if rules exist; check they do).
- Serpentines: loops at least 25 mil apart, tuned near the mismatched end, not crammed under the BGA.
- Ground stitching vias next to signal vias that change reference.
- VREF routing and decoupling, VTT island, DRAM decoupling placement.

## 4. Report

Write it in the user's language. Structure:

1. **Verdict**: ready / fix first / needs simulation. One line why.
2. **Interface**: memory type, rate, topology, controller, chips, profile used and its source.
3. **Measured table** from the script (copy the numbers, do not round them into words), with FAIL items first.
4. **By-eye findings** from section 3, each with location (layer, near which part).
5. **Not checked**: package length (if not given), delay conversion, signal integrity simulation, anything skipped.
6. Measured from the design file with ddr_audit.py on <KiCad version>, not on a built board.

## Traps already paid for (KiCad 10.0.1)

| Trap | What to do |
|---|---|
| `PCB_VIA.GetWidth()` without a layer argument raises an assert and the Python process can hang | Always `via.GetWidth(layer)`. Run scripts with a time limit (`run_ddr_audit.ps1`) and stop only the PID you started |
| The stackup is not reachable through the SWIG API | `ddr_audit.py` parses the `(stackup ...)` block of the file; with no stackup it spreads layers evenly and says ESTIMATED in the report |
| Layer IDs changed (B.Cu = 2, In1.Cu = 4, In2.Cu = 6 ...) | Use `pcbnew.F_Cu`, `pcbnew.In1_Cu`..., never numbers |
| KiCad net length sums every branch | Fly-by needs per-chip lengths; use the script, not the net inspector total |
| Loading a large board takes ~10 s (70 MB file) | Normal; the whole audit of a 2-chip DDR4 x32 bus took about 10 s |
| `Start-Process -PassThru` in Windows PowerShell 5.1 returns an empty `ExitCode` | Read `$p.Handle` once right after starting the process (the wrapper does) |

## Validation status

Run end to end on one routed board: the DDR4 x32 interface (controller plus two x16 chips, 71 nets) of the
`vme-wren` demo shipped with KiCad 10.0.1. Detection matched the schematic groups, the self-check found 0 short
paths on 44 two-pad nets, and DQ lengths came out tuned to equal copper values as the designer intended. That board
matches with package delays the script did not have, so its raw DQS P/N differences (up to 2.5 mm) are an example of
why package length matters, not a defect found. Not yet run on a DDR3, LPDDR4 or two-rank board.
