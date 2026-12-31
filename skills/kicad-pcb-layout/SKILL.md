---
name: kicad-pcb-layout
description: Lay out a KiCad PCB as an agent (placement, routing, zones, silkscreen) under written geometry rules and fab limits, with a human approving at three gates. Every round ships with kicad-cli DRC, the bundled layout_audit.py geometry audit and images. Use when the user says "lay out this board", "route the PCB", "place the components", "placement", "clean up the routing after the autorouter", "Freerouting", "teardrops", "copper pour", "fix the silkscreen", "make the board look tidy", or points at a .kicad_pcb that needs layout work. For other EDA tools only the rules apply. Before ordering, hand over to kicad-design-review and kicad-jlc-fab.
license: MIT
---

# KiCad PCB layout: the agent does the work, the reviewer approves

- **Never report "looks good" in words.** Every delivery is DRC counts, audit counts and images.
- **Trust DRC and the audit, not what a script says about itself.** Rerun both after every scripted edit.
- **Every rule has a reason** (`references/layout_rules.md`). When a rule does not fit, follow the reason and say so in
  the report.

| Read | When |
|---|---|
| `references/layout_rules.md` | before S1; the rules, sections 1 to 5 |
| `references/kicad_traps.md` | before editing or checking a board by script |
| `references/autorouter_traps.md` | before Freerouting or a home-made router |
| `references/project_file_traps.md` | libraries, 3D models, Altium imports, work copies, Local History |
| `references/power_check.md` | after the zones (S5) and after every later edit of a rail, its vias or zones |
| `references/review_gates.md` | when preparing a gate, or when a part changes while a gate is open |
| `references/module_test_socket.md` | test socket for a castellated module |
| `references/sources.md` | which published document backs a rule |

## 0. Before touching the board

1. Read the project notes (`CLAUDE.md`, `AGENTS.md`, `README.md`).
2. **Do not write a file that is open** (`~*.lck` next to it). Work on a copy outside cloud-synced folders and keep an
   untouched copy of the starting state. Before copying back: KiCad closed, project file byte-compared with the starting
   copy (a difference means the user saved changes: apply yours to their version), dated backup made. Afterwards run the
   final DRC on a fresh copy of the whole project.
3. If the board is also maintained in another EDA tool, state what the other side now lacks.
4. **Ask, do not decide**: layer count, thickness, mask colour, finish, copper weight. In the same question: board and
   enclosure size, fixed positions of connectors, buttons, LEDs and holes, assembled side, hand-soldered parts.
5. **One library per project** (`<project>.pretty`, `<project>.3dshapes`). Convert a board that points elsewhere with
   `project_lib_fp.py` and `kicad-schematic/scripts/project_lib_sym.py`; add new parts with `kicad-lcsc-library`.

## 1. Tools

| Task | Tool |
|---|---|
| DRC, export, render | `kicad-cli` |
| Edit while KiCad is **closed** | KiCad's bundled Python (`pcbnew`) |
| Edit while KiCad is **open** | kicad-python (IPC API); open the board through its project |
| Autorouter | Freerouting 2.5.0 with Java 25; DSN from `pcbnew.ExportSpecctraDSN` |

Scripts in `scripts/` (read-only unless noted):

| Script | Use |
|---|---|
| `layout_audit.py` | geometry audit, plus text that is not English; exits 1 while an ERROR remains |
| `handroute/` | **writes**: hand routing by block scripts, preferred for dense boards; workflow in its `README.md` |
| `jlc_rules.py` | `apply` **writes** the JLCPCB floor into Board Setup and `.kicad_dru`; `check --drc` proves the rule file is read and nothing is looser |
| `power_net_check.py` | track resistance from source to loads, capacitor distance, GND vias per GND pin; zones not counted |
| `rail_drop.py` | voltage drop of each rail on the real copper **including zones**, worst load pin and hottest via; currents are yours to give |
| `footprint_health.py` | what DRC does not report: missing courtyard, missing paste, both pads on one net, open via in pad, missing 3D model |
| `power_copper.py` | tidiness of the rails: pieces per layer, touching zones, vias that do nothing, vias held by fill only, vias too close |
| `copper_under.py` | copper left under chosen parts per layer (inductors: GND whole; Ethernet transformers: none) and the smallest gap of a cable-side ground per layer |
| `anchor_power_vias.py` | gives each power via held by fill alone a track of its own net: 0 / 45 / 90 degree segments, at most one bend, straight into the pad centre; dry run by default, lists the vias it cannot anchor cleanly |
| `pour_audit.py` | which power zones carry current and which only sense a level |
| `zone_islands.py` | islands and area per zone, before / after |
| `netlist_diff.py` | two kicadxml netlists compared pin by pin, optionally through a rename map |
| `renumber_refs.py` | **writes**: renumbers designators in schematic and PCB with an Old,New map |
| `project_lib_fp.py` | **writes** with `--write`: exports footprints and 3D models from the board into the project library |

Standard check, on the working copy. Without `--refill-zones` DRC misses open items that depend on zones:

```bat
kicad-cli pcb drc --format json --severity-all --schematic-parity --refill-zones -o drc.json board.kicad_pcb
"<KiCad>\bin\python.exe" "<skill dir>\scripts\layout_audit.py" board.kicad_pcb --json audit.json
```

## 2. Workflow

```
S1 Setup -> S2 Placement -> [GATE A] -> S3 Critical routing -> S4 Remaining routing + cleanup
   -> S5 Zones, stitching, teardrops -> S6 Silkscreen -> [GATE B] -> fix comments -> [GATE C]
   -> kicad-design-review -> kicad-jlc-fab
```

A gate is passed only by explicit approval of that gate.

**S1 Setup** (rules section 1). Imported board: `footprint_health.py` first. Stackup, net classes, clearances, outline and holes from the enclosure drawing. Set the
fab floor with `jlc_rules.py apply <board> [--courtyard]`, never by hand: its block goes to the top of `.kicad_dru` so
project rules after it win. Courtyard spacing is an error by default; `--spacing-severity warning` is the reviewer's
decision. After every rule edit run `jlc_rules.py check <board> --drc`.

**S2 Placement** (section 2). Fixed mechanical parts, power, MCU + crystal + decoupling, RF, interfaces and protection,
the rest. DRC for courtyards, then **GATE A**: images with designators, "block, position, why" table, measured critical
distances, parts without a good place. **Wait for approval before routing**; moving parts later means re-routing.

**S3 Critical nets first, then lock them**: switching loops, crystal, 50 ohm RF, differential pairs, high current. Never
give these to the autorouter. When routing by script, keep the approved placement as a base file, write one script per
block that addresses pads by name (`'C122.1'`), and rebuild everything in order; footprint edits belong in that pipeline
too, or the next rebuild loses them.

**S4 Remaining routing** (section 3). Dense board (fine-pitch QFNs, parts on both sides, mostly
power copper): block scripts with `scripts/handroute/`; on such a board Freerouting left 240 of 436 connections open.
Otherwise Freerouting for ordinary signals. No track between two pads of one component; if
unavoidable, ask first. After importing the SES: refill, DRC, then the mandatory cleanup (merge collinear, remove micro
segments, chamfer corners, fix pad entries) until audit errors = 0.

**S5 Zones** (section 4). Solid GND plane, a GND via next to signal vias, stitching along the edge and around RF.
Generate teardrops and verify the audit's `teardrops` count after a refill; if it is 0, ask the user to click *Edit > Edit
Teardrops*.

Then the power check, `references/power_check.md`: current table, drop, vias, tidy copper, and the voltage budget for SoC and DDR rails.

**S6 Silkscreen** (section 5). Every designator visible and correct, no overlap, at most 2 reading directions, polarity
and pin 1 marks, board name + revision + date, connector labels matching the schematic. Then **GATE B**; **GATE C** is the
same pack after the fixes plus "what was changed for which comment".

## 3. Evidence pack (Gates B and C)

Save it in the project (for example `review/<date>/`), readable on a phone.

1. **Numbers**, the conditions for delivering at all:

   | Check | Requirement |
   |---|---|
   | DRC errors, including `unconnected_items` | 0 |
   | DRC warnings | one line of explanation per type |
   | Schematic vs PCB, pad by pad | 0 on the wrong net (parity 0 is not proof while net-name warnings remain) |
   | `layout_audit.py` ERROR | 0 |
   | 90 degree corners on signal nets | 0; wide power nets with a reason |
   | Off-centre / oblique entry, SMD pads up to 0805 | 0 |
   | `track_between_pads` | 0 except approved places, listed |
   | Signal vias without a GND via | 0 on high-speed nets; count for the rest |
   | Zones | connection style and islands per rules section 4 |
   | Power | table of `power_check.md` section 6; `power_copper.py`: 0 touching zones, 0 one-layer vias, close pairs listed |

2. **Images**: `kicad-cli pcb render --side top|bottom --quality high -w 2000 -h 1500`; per-layer SVG with
   `kicad-cli pcb export svg --mode-multi --fit-page-to-board --exclude-drawing-sheet`; close-ups of the S3 blocks.
3. **Decisions you took alone** and **open questions**.

Report measurements ("38 acute angles -> 0"), and separate what DRC/audit verified from what only a reviewer or real
hardware can (power loop, RF). Add a new costly trap to the matching traps file with its KiCad version.
