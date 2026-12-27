---
name: enclosure-cnc-fit
description: Check a CNC-milled metal enclosure against the real board before ordering it. fit_check.py slides the board into the shell in steps and reports collisions, play, tilt and wall thickness; cnc_check.py finds corners a 3-axis mill cannot reach and lists internal radii from the STEP file. Includes the rules for port openings, posts, thermal contact and drawings. Use when the user says "design the enclosure", "does the board fit the case", "will it assemble", "simulate the assembly", "CNC housing", "aluminium case", "port cutouts", "check the STEP before ordering", or changes a connector on a board that already has a case. For the board itself use kicad-pcb-layout.
license: MIT
---

# CNC enclosure for a board: does it assemble, can it be milled

1. **The board file is the source.** Ports, holes, LEDs and buttons come from the `.kicad_pcb` and the connector datasheets, never from a picture.
2. **A picture of the closed case proves nothing.** Prove the way in: slide the board along its real path.
3. **Everything here is nominal geometry from files.** Say so. A plastic print of both parts comes before the metal order.
4. Ask, do not decide: material, finish and colour, tolerance class, thread types, logo.

## Tools

| Script | Runs in | Use |
|---|---|---|
| `scripts/fit_check.py` | Blender (`blender -b -P fit_check.py -- <mode> ...`), GLB / STL | `insert`, `play`, `tilt`, `wall` |
| `scripts/cnc_check.py` | Python with cadquery, STEP | unreachable corners, internal radii and depth, solid valid |

```bat
kicad-cli pcb export glb --subst-models --include-tracks -o board.glb board.kicad_pcb
blender -b -P scripts/fit_check.py -- insert --moving board.glb card.glb --fixed base.glb --dir 0,0,-1 --travel 24
blender -b -P scripts/fit_check.py -- play   --moving board.glb card.glb --fixed base.glb --dir 0,0,-1 --travel 24
blender -b -P scripts/fit_check.py -- wall   --part base.glb --min-wall 0.5
python scripts/cnc_check.py base.step
```

Put the board into the coordinate system of the case first: all files must share one origin.

## Workflow

1. **Models.** Every part above 1 mm has a 3D model of the right height (`footprint_health.py` in kicad-pcb-layout lists missing ones). Plug-in
   cards, screws, thermal pads and cable plugs are separate files.
2. **Concept**, approved by the user: size, port sides, how it is held, how it opens, where the heat goes.
3. **Shell** by `references/enclosure_rules.md`. Script the CAD (cadquery) so that a moved connector is a new run, not a new drawing.
4. **Assembly order as a list**, then `insert` for every step of it: board into base, cards, lid. Fix until 0 contacts.
5. `play` and `tilt`: below about 0.15 mm or 0.5 degrees in the last millimetres the board needs luck, not hands.
6. `wall`, `cnc_check.py`, then the drawing: threads, finish, tolerances, masked areas.
7. **Report**: contacts, play, tilt, thinnest wall and where, unreachable corners, what is not checked (cables, plugs of other makers, plating).
8. The board changed: run 4 to 6 again, and compare the text on the lid (pin names, polarity) with the netlist.
