---
name: kicad-pcb-layout
description: Lay out a KiCad PCB as an agent (component placement, routing, copper zones, silkscreen) under written geometry rules and fab constraints, with a human reviewer approving at three gates. Every fix round ships with measurements, namely kicad-cli DRC and the bundled layout_audit.py geometry audit (acute angles, micro segments, dangling ends, off-centre pad entry, tracks between pads, signal vias without a return via, small or upside-down silkscreen text), plus images for review. Use when the user says "lay out this board", "route the PCB", "place the components", "placement", "do the PCB in KiCad", "clean up the routing after the autorouter", "Freerouting", "teardrops", "copper pour", "fix the silkscreen", "make the board look tidy", or points at a .kicad_pcb file that needs layout work. For boards in other EDA tools only the rules apply, not the tooling. Before ordering, hand over to the sibling skills kicad-design-review and kicad-jlc-fab.
license: MIT
---

# KiCad PCB layout: the agent does the work, the reviewer approves

The reviewer **does not route with you**. The reviewer only approves at 3 gates. Therefore:

- **Never report "looks good" or "done" in words.** Every delivery is an evidence pack: DRC counts,
  `layout_audit.py` counts, images. The reviewer looks at numbers and images and does not re-read the whole board.
- **Trust the tools, not the numbers a script reports about itself.** On one board with about 400 designators the
  label placement script reported "416/416 placed" while DRC found 199 overlapping texts. After every scripted
  edit, run DRC and the audit again.
- **Every rule has a reason** (in `references/layout_rules.md`). When a rule does not fit the case, follow the
  reason behind it and say so in the report. Do not apply it mechanically and do not skip it silently.
  The rules a published document backs are mapped to it in `references/sources.md`; the rest are practice.

## 0. Before touching the board

1. Read the project notes (`CLAUDE.md`, `AGENTS.md` or `README.md` of the project), then
   `references/kicad_traps.md` (KiCad traps that already cost time on real boards).
2. **Do not write a file that is open.** A `~*.lck` file next to the `.kicad_pcb` means KiCad has it open. Work on
   a copy in a local folder outside any cloud-synced directory (sync clients lock files), wait for the user to
   close KiCad, then copy back. Before overwriting the real file, save a dated backup copy in the project
   (for example `backup/<description>_<date>.kicad_pcb`). Keep an untouched copy of the project file as it was
   when you started, and byte-compare the project file with it just before copying back: users open KiCad during
   a long session, and a difference means they saved changes that your copy would erase. Then apply your change to
   their version instead. After copying, compare again (project file = checked copy), and run the final DRC on a
   fresh copy of the whole project (board, every sheet, `.pretty`, `.3dshapes`), not on your working copy.
3. If the board is maintained in parallel in KiCad and another EDA tool, after editing one side state what the
   other side now lacks.
4. **Ask, do not decide**: layer count, board thickness, solder mask colour, surface finish, copper weight. A
   wrong choice here scraps the whole batch. In the same question ask for what only the user knows: enclosure and
   board size, fixed positions of connectors, buttons, LEDs and mounting holes, which side the fab assembles
   (usually the top side only), which parts are hand-soldered.
5. **One library per project.** The board takes its footprints and 3D models from `<project>.pretty` and
   `<project>.3dshapes` in the project folder, holding only what this board uses; `fp-lib-table` has that one
   entry. Updating a footprint to fix this board must not change any other board, and the project must not depend
   on the KiCad install folder for 3D. A board that still points elsewhere is converted with
   `scripts/project_lib_fp.py` (exports from the board, see section 1) together with
   `kicad-schematic/scripts/project_lib_sym.py`. A new part goes into the same library
   (`kicad-lcsc-library` does that).

## 1. Tools

The rules and traps were validated on KiCad 10.0.1. On another version or machine, check paths and API names
first.

| Task | Tool |
|---|---|
| DRC, Gerber/SVG export, 3D render | `kicad-cli`, wherever KiCad is installed. Windows per-user install example: `%LOCALAPPDATA%\Programs\KiCad\<version>\bin\kicad-cli.exe` |
| Scripted board edits while KiCad is **closed** | KiCad's bundled Python (same `bin` folder, `python.exe`; it has the `pcbnew` module) |
| Board edits while KiCad is **open** | kicad-python (IPC API) in its own virtual environment. The board must be opened **through its project** |
| Quick add of tracks / vias | A KiCad MCP server, if one is connected. The one used so far can add items but **cannot delete** them. Delete with kicad-python |
| Autorouter | Freerouting 2.5.0. It needs **Java 25** (it does not run on Java 21). Export the DSN with `pcbnew.ExportSpecctraDSN` |
| Geometry audit | `scripts/layout_audit.py` (this skill) |
| Setting and checking the fab floor (JLCPCB) | `scripts/jlc_rules.py` (this skill): `apply` writes the Board Setup constraints and a JLC rule block, `check --drc` proves KiCad reads the rule file and that no rule is looser than the floor |
| Which power zones carry current, which only sense a level | `scripts/pour_audit.py` (this skill, read-only) |
| Islands and area of every zone per layer, before / after a change | `scripts/zone_islands.py` (this skill, read-only) |
| Is the power tree wide enough, are the capacitors close, how many GND vias | `scripts/power_net_check.py` (this skill, KiCad's Python, read-only): DC resistance from a source pad to each load along the tracks, nearest capacitors of every supply pin, GND vias at every GND pin. Zones are not counted |
| Test socket for a castellated module (pogo strips, bent pins, printed frame) | `references/module_test_socket.md` |
| Proof that a scripted schematic edit kept every connection | `scripts/netlist_diff.py` (this skill): compares two `kicad-cli sch export netlist --format kicadxml` files pin by pin and net name by net name, optionally through a designator map |
| Renumbering designators (each prefix 1..n by sheet and position) in schematic and PCB together | `scripts/renumber_refs.py` (this skill): also rewrites auto-generated net names in the PCB and writes an Old,New map for `netlist_diff.py --map` and for updating documents |
| Moving a board onto its own project library | `scripts/project_lib_fp.py` (this skill, KiCad's Python, dry run without `--write`): exports every footprint the board uses into `<project>.pretty` **from the board** (board copies are often hand-edited after import; reloading them from an old library undoes that), copies external 3D models into `<project>.3dshapes`, rewrites footprint ids and model paths in the `.kicad_pcb` as text, leaves `fp-lib-table` with one entry. Then DRC: `lib_footprint_mismatch` should list only footprints edited one by one. Checked on a 108-part, 2-layer board: 28 footprints, 8 model files, mismatches 31 → 5 |
| Per-project helper scripts | A layout project usually grows a small set of scripts: placement, GND stitching vias, silkscreen label placement, corner chamfering, turning track bundles into pours, clearance fixes, SES import, pad-by-pad netlist comparison, an HTML board viewer. Keep them in the project. For a new project, copy them and edit the copy, never edit them in place |

Standard check commands (run on the working copy):

```bat
kicad-cli pcb drc --format json --severity-all --schematic-parity --refill-zones -o drc.json board.kicad_pcb
"<KiCad>\bin\python.exe" "<skill dir>\scripts\layout_audit.py" board.kicad_pcb --json audit.json
```

`--refill-zones` is mandatory. Without a refill, DRC does not see unconnected items that depend on zone fills.
`layout_audit.py` is read-only and exits with code 1 while any ERROR-level finding remains.

## 2. Workflow: 6 steps, 3 review gates

```
S1 Setup -> S2 Placement -> [GATE A] -> S3 Critical routing -> S4 Remaining routing + cleanup
   -> S5 Zones, stitching vias, teardrops -> S6 Silkscreen -> [GATE B] -> fix review comments -> [GATE C]
   -> kicad-design-review -> kicad-jlc-fab
```

**S1. Setup.** Board Setup per `references/layout_rules.md` section 1: stackup with the agreed layer count, net
classes (Default / Power / project-specific classes), via 0.3/0.5 mm, clearances, default silkscreen text 1.0 mm
high with 0.15 mm stroke (via size and text size are house defaults, change them to your fab and taste). Board
outline and mounting holes from the enclosure drawing. Save the constraints as a `.kicad_dru` file so that DRC
enforces the rules instead of memory.
Do not type the fab floor by hand: `scripts/jlc_rules.py apply <board> [--courtyard]` (on the working copy) writes
the Board Setup constraints for the layer count and inserts the JLC rule block at the **top** of `.kicad_dru`,
keeping the project's own rules after it (a later rule wins in KiCad, so project rules override the floor).
The component spacing block (`--courtyard`) defaults to error level; lowering it to warning is the reviewer's
decision per board (`--spacing-severity warning`). Leave the option out and the next `apply` keeps the level in
the file. After every edit of the rule file run `jlc_rules.py check <board> --drc`: it exits 1 when Board Setup,
a net class or a custom rule is below the JLC floor, or when KiCad does not read the rule file at all (see
`references/kicad_traps.md`).

**S2. Placement** in the order of section 2 of the rules: fixed mechanical parts, power stage, MCU + crystal +
decoupling, RF, interfaces and protection, everything else. After placement run DRC (courtyards), then deliver
**GATE A**.

> **GATE A: placement review.** This is the cheapest point to change anything. Moving a part after routing means
> redoing the routing.
> Evidence pack: SVG of top and bottom with designators, 3D render of both sides, a table "block, position, why
> it is there", measured distances for the critical pairs (decoupling capacitor to pin, crystal to chip, power
> loop), and the list of parts that have no good place yet. **Wait for approval before routing.**

**S3. Route the critical nets first, by hand or script, then lock them**: switching power current loops, crystal,
50 ohm RF, differential pairs (USB, Ethernet), high-current paths. Do not give these to the autorouter.

**Routing by script, block by block, as a rebuild pipeline.** When the agent routes by hand (no autorouter), keep
the approved placement as a base file and write one script per block (power, MCU, Ethernet, audio, RS-485, the
rest), then zones, pour + stitching vias, silkscreen. A build script copies the base and runs them in order. A
placement fix or a footprint change is then a rebuild of a few minutes instead of re-routing by hand, and each
block's DRC + audit numbers can be compared run to run. Each script places tracks by named pad (`'C122.1'`) and a
few way points, never by copying coordinates from a screenshot. Steps that touch the footprints themselves (3D
model offsets, silkscreen trims) belong in the pipeline too, or the next rebuild loses them. Used on a 4-layer,
263-part board: 9 block scripts, about 1260 tracks, rebuild 5 to 10 minutes.

**S4. Remaining routing.** Freerouting for ordinary signals, with the S3 tracks locked in the DSN. Do not route a
track between two pads of one component. Where passing through is truly unavoidable, ask the reviewer first
(Freerouting often routes between IC pins, so check `track_between_pads` after importing the SES). Import the
SES, refill zones, run DRC. The "unrouted" count in the Freerouting log is not the real number of unconnected
items. **Cleanup is mandatory** after the autorouter (section 3 of the rules): merge collinear segments, remove
micro segments, chamfer 90 degree corners, fix pad entries. Run `layout_audit.py` until ERROR-level findings = 0.

**S5. Zones, stitching vias, teardrops.** Solid GND plane (section 4), a GND via next to every signal via,
stitching vias along the board edge and around RF. Teardrops: enable them in Board Setup and generate them.
Verify with the `teardrops` count of the audit after a refill. A count of 0 means they were not generated. In
that case ask the user to click *Edit > Edit Teardrops* instead of guessing the API.

**S6. Silkscreen** (section 5): every designator visible and carrying the real name of the part, no overlap with
pads, vias or other text, at most 2 reading directions. Board name + revision + date. Connector labels match the
schematic.

> **GATE B: review of the complete layout.** Evidence pack as in section 3 below. Fix the review comments and
> rerun every check.
> **GATE C** is the same pack after the fixes, plus a list "what was changed for which comment". After approval,
> switch to the sibling skills `kicad-design-review` and `kicad-jlc-fab` to check and export the order package.

Entry conditions, package contents, what the reviewer checks and the possible outcomes of each gate, plus how to
handle a part change that arrives while a gate is open: `references/review_gates.md`. A gate is passed only by an
explicit approval of that gate.

## 3. Evidence pack for every delivery (Gates B and C)

Put images and the report **inside the project folder** (for example `review/<date>/`) and send them to the
reviewer in a form that can also be read on a phone.

1. **Numbers table**. These are the conditions for delivering at all:

   | Check | Requirement |
   |---|---|
   | DRC errors (`--severity-all --refill-zones`) | 0, including `unconnected_items` |
   | DRC warnings | one line of explanation per remaining warning type |
   | Schematic vs PCB netlist comparison | 0 pads on the wrong net (do not trust the 0 of `--schematic-parity` when there are net name warnings) |
   | `layout_audit.py` ERROR level | 0 |
   | 90 degree corners on signal nets | 0 (wide power nets may keep them with a stated reason) |
   | Off-centre / oblique pad entry, SMD pads of 0805 and smaller | 0 |
   | Track between two pads of one component (`track_between_pads`) | 0, except places the reviewer approved (listed in the report) |
   | Signal vias without a GND via | 0 on high-speed nets; report the count for the rest |
   | Zones | pad connection style and island removal per section 4 of the rules |

2. **Images**: 3D top and bottom (`kicad-cli pcb render --side top|bottom --quality high -w 2000 -h 1500`), SVG of
   each copper layer + silkscreen (`kicad-cli pcb export svg --mode-multi --fit-page-to-board
   --exclude-drawing-sheet`), close-ups of the S3 blocks. For a large board, build an HTML board viewer page from
   these exports.
3. **Decisions you took on your own** (footprint changes, parts moved away from an approved position, deviations
   from a rule) and **open questions**.

## 4. Progress reporting

- Report measurements, not impressions: "audit: 38 acute angles -> 0, 560 micro segments -> 0; DRC 0 errors, 12
  silk_edge warnings explained".
- Separate "verified by DRC/audit" from "cannot be verified by a tool" (is the power loop small enough, does the
  RF path perform). The second group is for the reviewer or for measurement on real hardware.
- A new trap that cost real time to find goes into `references/kicad_traps.md` of this skill (shared by all
  projects), with the KiCad version it was seen on.
