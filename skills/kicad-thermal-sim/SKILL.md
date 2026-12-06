---
name: kicad-thermal-sim
description: Steady-state 3D thermal simulation of a KiCad board with KiTherm (open source, Gmsh + finite elements), driven from the command line without its web UI - install it outside synced folders, turn a power table into a project file, run it, read part temperatures and thermal resistances, and say clearly which numbers are estimates. Use when the user asks "how hot will this board get", "thermal simulation", "will the regulator overheat", "how much copper / how many thermal vias", "temperature rise", "KiTherm", "mô phỏng nhiệt", "board có nóng không", or before ordering a board with a switching regulator, relays, LDOs, power MOSFETs or a module that dissipates watts. Not a substitute for measuring the real board.
license: MIT
compatibility: KiTherm v0.2.0 (build 20, 2026-12-03), Python 3.12, Gmsh 4.15.2, SPARTA 0.3.9, KiCad 10.0.1, Windows 11, 16 GB RAM. KiTherm is GPL-3.0; SPARTA is AGPL-3.0. They are used as tools; do not copy their code into a product.
metadata:
  version: "1.0"
---

# Thermal simulation of a KiCad board (KiTherm)

Goal: tell the designer which parts run hottest, by how much, and what changes would help, with every input
power written down so the reader can disagree with it. The simulation is only as good as the powers you feed
it, and it is never the final word: the board is measured when it exists.

## 0. Principles

- **Powers are estimates. Say where each one came from** (datasheet efficiency curve, coil resistance, I²R).
  Put the source in the `note` of each entry. A temperature table without its power table is not a result.
- **Tag every number** "simulated, not measured". When the board exists, measure with a thermal camera
  under the same load and put both numbers side by side.
- **Work on a copy outside any synced folder.** KiTherm writes `thermal_sim/` (about 300 MB) next to the board.
- **Steady state only.** No transients (relay pull-in, radio TX bursts), no Joule heating in copper.
  Current through tracks, relay contacts or connectors must be added by hand as power on a part.
- **One ambient for all air.** A board in a closed box sees the air inside the box, not the room. Run at the
  expected internal air temperature (e.g. 45-60 °C for a sealed DIN-rail box), or add the box rise yourself.

## 1. Install (once per machine)

```powershell
New-Item -ItemType Directory -Force D:\dev\kitherm | Out-Null
git clone --depth 1 https://github.com/samerps/KiTherm D:\dev\kitherm\src
python -m venv D:\dev\kitherm\.venv
D:\dev\kitherm\.venv\Scripts\python.exe -m pip install "D:\dev\kitherm\src[all]"
D:\dev\kitherm\.venv\Scripts\kitherm.exe env
```

`[all]` pulls NumPy, SciPy, Gmsh, SPARTA (GPU through Vulkan if present), matplotlib, zstandard. `kitherm env`
must show `ok` for Python, numpy, Gmsh, SciPy. Set `KICAD_CLI` to `kicad-cli.exe` so it is found (only used
for the "kicad" copper source, see traps). Installing means running code from GitHub: ask the user first.

## 2. Run

1. Copy the board: `<out>\<name>.kicad_pcb` (outside the synced tree).
2. Write `powers.json`: one entry per part that dissipates more than ~20 mW. Format and fields in the docstring
   of `scripts/make_thermal_project.py`. Real package bodies for parts whose fab outline wraps the pads.
3. Build the project (validates it):
   ```powershell
   D:\dev\kitherm\.venv\Scripts\python.exe scripts\make_thermal_project.py <copy>.kicad_pcb powers.json --case base --ambient 25
   ```
4. Run in the background and log to a file. The first build is slow (see table in §4); later cases that only
   change powers reuse the cached geometry and mesh:
   ```powershell
   D:\dev\kitherm\.venv\Scripts\kitherm.exe run <copy>.thermal.json --case base *> run_base.log
   D:\dev\kitherm\.venv\Scripts\kitherm.exe report-pdf <copy>.thermal.json --case base
   ```
5. Read the end of the log: per part `Tmax`, `rise`, `Rth`, and the energy balance (`W in = W out`, error
   near 0 %). Results in `thermal_sim/<case>/results.json`; field for ParaView in `mesh/case_t0001.vtu`.
6. For a what-if (more load current, more copper, a different ambient), change only the powers / ambient in the
   same project file, change `case`, and run again: no rebuild. **Do not run `make_thermal_project.py` again for
   the second case** (see traps): edit the project JSON from Python, or keep a copy of the base project file.

## 3. Estimating powers

| Part | Power | Note |
|---|---|---|
| Buck regulator IC | P_out x (1/η - 1) minus inductor and diode loss | η from the datasheet curve at the real V_in, I_out |
| Inductor | I_rms² x DCR | DCR from the part datasheet |
| Catch / reverse-polarity diode | V_f x I_avg | V_f at the real current |
| LDO | (V_in - V_out) x I_out | |
| Relay coil | V² / R_coil | e.g. 5 V / 70 Ω = 0.36 W |
| Relay contact, connector | I² x R_contact | datasheet max contact resistance is pessimistic; say which you used |
| Isolated DC-DC module | P_out x (1/η - 1), and no-load loss at light load | |
| RS-485 driver | V_supply x I_drive while transmitting x duty | small unless the bus is driven continuously |
| Termination resistor | V_diff² / R while driven | |

## 4. Traps (paid for, KiTherm v0.2.0)

| Trap | Fix |
|---|---|
| Body box smaller than the pad envelope on gull-wing parts (SOT-23, LQFP): build stops after the slow fragment step, "heat source ... touches nothing that leads to the board" | Leave `body` out for those parts (fab box incl. leads); give real bodies only where pads sit under the body (SOIC, exposed pad, SMA, inductors) |
| `copper_source: "kicad"` (kicad-cli STEP) produced edges of 3e-5 mm on a 2-layer board: "Gmsh could not mesh the surfaces (Some NULL points exist in 2D mesh)" after 14 min | `geometry.copper_source = "builtin"` (the script sets it) |
| Whole 93 x 87 mm 2-layer board, default mesh (fine 0.1, copper 0.5, pad-edge refinement 0.025): 3.3 M surface triangles, "Out of memory in boundary mesh recovery" on 16 GB | `mesh = {fine 0.3, copper 1.0, max 4, copper_far 2.0, pad_edges false}` (the script's default). Meshed in 115 s: 0.48 M nodes, 2.3 M tetrahedra |
| Geometry fragment step took 35 min for 1124 solids on that board (builtin copper; 10 min with kicad copper) | Run it once, in the background. It is cached in `thermal_sim/geometry.brep`; mesh and power changes reuse it. Crop with `geometry.region` for a quick look at one block |
| Board without a physical stack-up: KiTherm assumes 35 µm copper, 1.55 mm | Set the stack-up in KiCad, or state the assumption. 2 oz copper changes spreading a lot |
| Running `make_thermal_project.py` a second time on a project that already has `thermal_sim/` (to make a second case): KiTherm rebuilt the geometry (about 10 min on a 28 x 38 mm board), then "HXT 3D mesh failed", 0 tetrahedra, and the run stops with "The mesh is out of date" | Build the project once, run the base case, then copy the project JSON and change only the part powers, their `note` and `case` (from Python, no BOM). The new case reuses the cached geometry and mesh. If the mesh is already broken: build the project again from scratch, run base, then do the copy-and-edit |
| Writing the project JSON from PowerShell `ConvertTo-Json \| Out-File -Encoding utf8` adds a BOM: KiTherm fails with JSONDecodeError | Edit the JSON from Python |

Measured run times on that board (16 GB RAM, NVIDIA T400 4 GB): geometry 43 min first time; mesh 2 min; each
solve 30 s on GPU, natural convection needs 3 solves.

## 5. Report

```
Board, revision, file date; KiTherm version; mesh size; ambient and boundary condition
Power table (ref, W, source of the number)
Result table (ref, Tmax, rise, Rth) per case; energy balance
Which parts are near a limit (Tj max, capacitor rating temperature, relay coil class) and by how much
Not modelled: Joule heating in tracks, enclosure air rise, transients, parts below 20 mW
"Simulated, not measured" - and how it will be measured
```

## 6. Validation status

Run on one 2-layer 93 x 87 mm RS-485 relay I/O board (four 5 V relays, buck 24 V to 5 V, isolated DC-DC), two
cases (coils only; plus 5 A through each contact). Not yet compared with a thermal-camera measurement: do that
on the first built board and record the difference here.

Also run (12/2026) on a 28 x 38 mm 2-layer open-hardware ESP32-C3 board with a linear Li-ion charger, two cases
(charge current 100 mA and 667 mA): 68 k nodes, 278 k tetrahedra, each solve 3 s on GPU, energy error 0 %.
Charger IC 0.13 W gave 42 °C, 0.87 W gave 103 °C at 25 °C ambient. Simulated, not measured.
