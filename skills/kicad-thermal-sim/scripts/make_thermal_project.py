r"""Build a KiTherm project (<board>.thermal.json) from a small power table, without the web UI.

Run with the Python that has KiTherm installed:
    python make_thermal_project.py <board copy.kicad_pcb> <powers.json> [--case NAME] [--ambient 25]
        [--bc natural|coldplate] [--scale-contacts AMPS]

powers.json (one entry per heat source; every number is an ESTIMATE and should carry its source in "note"):
{
  "U6":  {"w": 0.30, "preset": "exposed_pad", "body": [4.9, 3.9, 1.5], "note": "buck IC, 88 % efficiency at 2.3 W out"},
  "K1":  {"w": 0.36, "body": [19.0, 15.4, 15.5], "k": 1.0, "contact_ohm": 0.05, "note": "relay coil 5 V / 70 ohm"}
}
- "preset": smd_package (default), exposed_pad, resistor, bare_die, custom (KiTherm's presets).
- "body": real package body w x h x t in mm, in the footprint's own (unrotated) axes. Give it: a body taken from a
  fab outline that wraps the pads is too big, and the part reads cooler or hotter than it is. Exception: the body
  must still reach the pads. For gull-wing parts whose pads sit outside the body (SOT-23, LQFP) leave "body" out so
  the fab box (body + leads) is used; a body that misses the pads stops the build after the slow fragment step
  with "heat source ... touches nothing that leads to the board".
- "k": effective body conductivity W/(m K) (plastic relay or module: ~1-2; leave out for IC packages).
- "contact_ohm": a part that carries load current (relay contact, connector, shunt): --scale-contacts A adds A^2 x ohm
  to its power. KiTherm does not compute Joule heating in copper, so the load current's track loss is not modelled.
The board copy should live outside any synced folder: KiTherm writes thermal_sim/ next to it.
"""
import argparse, json
from pathlib import Path
from kitherm import kicad, project

ap = argparse.ArgumentParser()
ap.add_argument("board")
ap.add_argument("powers")
ap.add_argument("--case", default="baseline")
ap.add_argument("--ambient", type=float, default=25.0)
ap.add_argument("--bc", choices=("natural", "coldplate"), default="natural")
ap.add_argument("--scale-contacts", type=float, default=0.0, help="load current through parts with contact_ohm, A")
a = ap.parse_args()

board_path = Path(a.board).resolve()
b = kicad.load_board(board_path)
fps = {f.ref: f for f in b.footprints}
table = json.loads(Path(a.powers).read_text(encoding="utf-8"))
p = project.default_project(board_path, b)
p["case"] = a.case
for ref, e in table.items():
    if ref.startswith("_"):
        continue
    if ref not in fps:
        raise SystemExit("not on the board: " + ref)
    w = float(e["w"]) + a.scale_contacts ** 2 * float(e.get("contact_ohm", 0))
    s = project.new_source(fps[ref], preset=e.get("preset", "smd_package"), power=w, outline="fab")
    if "body" in e:
        s["body"]["w"], s["body"]["h"], s["body"]["t"] = (float(v) for v in e["body"])
    if "k" in e:
        s["body"]["k"] = float(e["k"])
    s["note"] = e.get("note", "")
    p["sources"].append(s)
if a.bc == "natural":
    p["boundaries"] = [{"name": "Natural convection + radiation", "type": "convection", "h_mode": "natural", "h": 10,
                        "emissivity": 0.9, "surfaces": ["top_cu", "top_bare", "bottom_cu", "bottom_bare", "edges",
                                                        "sources_top", "sources_sides"]}]
p["ambient_C"] = a.ambient
# kicad-cli copper STEP left 3e-5 mm edges on a 2-layer board and Gmsh failed ("NULL points"): own reader instead.
p["geometry"]["copper_source"] = "builtin"
# Default mesh (fine 0.1, copper 0.5, pad edges 0.025) ran out of memory on a 93 x 87 mm board with 16 GB RAM.
# This one meshed it in 2 min (0.48 M nodes). Refine locally only if a part's result matters to 1 K.
p["mesh"] = {"fine": 0.3, "copper": 1.0, "max": 4.0, "copper_far": 2.0, "pad_edges": False}
probs = project.validate(p, b)
if probs:
    raise SystemExit("KiTherm validate: %s" % probs)
out = board_path.with_suffix(".thermal.json")
out.write_text(json.dumps(p, indent=2), encoding="utf-8")
print("%d sources, %.2f W total, ambient %.0f C, %s -> %s" % (len(p["sources"]), sum(s["power"] for s in p["sources"]),
                                                             a.ambient, a.bc, out))
for s in p["sources"]:
    bd = s["body"]
    print("  %-6s %6.3f W  body %.1f x %.1f x %.1f mm" % (s["ref"], s["power"], bd["w"], bd["h"], bd["t"]))
