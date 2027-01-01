---
name: kicad-thermal-sim
description: Steady-state 3D thermal simulation of a KiCad board with KiTherm (open source, Gmsh + finite elements) from the command line, and a one-minute check of the heat path under an SoC with an exposed pad (vias, copper, heat sink, posts) - turn a power table into a project, run it, read part temperatures and thermal resistances, and say which numbers are estimates. Use when the user asks "how hot will this board get", "thermal simulation", "will the regulator overheat", "how much copper / how many thermal vias", "temperature rise", "KiTherm", "SoC runs hot", "cooling under the SoC", "heat sink for the SoC", "mô phỏng nhiệt", "board có nóng không", "tản nhiệt SoC", "via nhiệt", or before ordering a board with a switching regulator, relays, LDOs, power MOSFETs or a hot module. Not a substitute for measuring the real board.
license: MIT
compatibility: KiTherm v0.2.0 (build 20, 2026-12-03), Python 3.12, Gmsh 4.15.2, SPARTA 0.3.9, KiCad 10.0.1, Windows 11, 16 GB RAM. KiTherm is GPL-3.0 and SPARTA AGPL-3.0 - used as tools; do not copy their code into a product.
metadata:
  version: "1.2"
---

# Thermal simulation of a KiCad board (KiTherm)

## Rules

- **Powers are estimates.** Put the source of each one in its `note`. A temperature table without its power table is not
  a result.
- **Tag every number "simulated, not measured".** When the board exists, measure it under the same load and show both.
- **Steady state only**: no transients, no Joule heating in copper. Add current through tracks, contacts and connectors by
  hand as power on a part.
- **One ambient for all air.** In a closed box use the air inside it (45-60 °C for a sealed DIN-rail box).
- Work on a copy outside synced folders: KiTherm writes about 300 MB next to the board.

## 1. Install (once; this runs code from GitHub, so ask the user first)

```powershell
New-Item -ItemType Directory -Force D:\dev\kitherm | Out-Null
git clone --depth 1 https://github.com/samerps/KiTherm D:\dev\kitherm\src
python -m venv D:\dev\kitherm\.venv
D:\dev\kitherm\.venv\Scripts\python.exe -m pip install "D:\dev\kitherm\src[all]"
D:\dev\kitherm\.venv\Scripts\kitherm.exe env
```

`kitherm env` must show `ok` for Python, numpy, Gmsh and SciPy.

## 2. Run

Read `references/traps.md` first: the mesh settings and the second-case rule there each cost a failed run.

1. Copy the board to `<out>\<name>.kicad_pcb`.
2. Write `powers.json`: every part above about 20 mW (format in the docstring of `scripts/make_thermal_project.py`,
   sample in `scripts/powers_example.json`).
3. Build the project and run it in the background. The first geometry step can take over 40 min on a large board, then it
   is cached:
   ```powershell
   D:\dev\kitherm\.venv\Scripts\python.exe scripts\make_thermal_project.py <copy>.kicad_pcb powers.json --case base --ambient 25
   D:\dev\kitherm\.venv\Scripts\kitherm.exe run <copy>.thermal.json --case base *> run_base.log
   D:\dev\kitherm\.venv\Scripts\kitherm.exe report-pdf <copy>.thermal.json --case base
   ```
4. Read the end of the log: `Tmax`, `rise`, `Rth` per part, and an energy balance error near 0 %. Data:
   `thermal_sim/<case>/results.json`.
5. For another case edit powers, ambient and `case` in the project JSON **from Python**. Do not run
   `make_thermal_project.py` again.

## 3. Estimating powers

| Part | Power | Note |
|---|---|---|
| Buck regulator IC | P_out x (1/η - 1) minus inductor and diode loss | η from the datasheet curve at the real V_in, I_out |
| Inductor | I_rms² x DCR | |
| Diode | V_f x I_avg | V_f at the real current |
| LDO | (V_in - V_out) x I_out | |
| Relay coil | V² / R_coil | 5 V / 70 Ω = 0.36 W |
| Relay contact, connector | I² x R_contact | datasheet maximum is pessimistic; say which value you used |
| Isolated DC-DC module | P_out x (1/η - 1) | plus no-load loss at light load |
| RS-485 driver | V_supply x I_drive x transmit duty | |
| Termination resistor | V_diff² / R while driven | |

## 4. Cooling an SoC with an exposed pad

For a camera or gateway SoC in a QFN / QFP with an exposed pad, before the layout is approved and again before ordering. The rules and
what was learned are in `references/soc_cooling.md`; read it first. Own solver, no install beyond numpy, scipy and pillow:

```
"<KiCad>\bin\python.exe" scripts/pad_heat_export.py <copy>.kicad_pcb --ref U2 --json copper.json
python scripts/pad_heat.py copper.json --power 1.5 --case "heat sink: top=58" --case "metal posts: post=30"
```

The first command lists the vias in the pad, the copper under it per layer, parts near the chip and free via sites. The second ranks the
changes on the real copper, with a ceiling for everything copper can still give. It ranks; it does not predict the chip
temperature. For that use KiTherm (section 2) and then a measurement.

## 5. Report

```
Board, revision, file date; KiTherm version; mesh size; ambient and boundary condition
Power table (ref, W, source)
Result table (ref, Tmax, rise, Rth) per case; energy balance
Parts near a limit (Tj max, capacitor rating, relay coil class) and by how much
Not modelled: Joule heating in tracks, enclosure air rise, transients, parts below 20 mW
"Simulated, not measured", and how it will be measured
```

Results of this skill have not yet been compared with a thermal-camera measurement; say so.
