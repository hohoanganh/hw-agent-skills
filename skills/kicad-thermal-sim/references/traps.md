# KiTherm v0.2.0 traps and run times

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
