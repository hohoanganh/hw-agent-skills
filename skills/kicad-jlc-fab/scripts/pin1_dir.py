r"""Print the direction of pin 1 (and of pins A / K / + / - if present) relative to the part centre, as seen in
JLC's assembly viewer, to compare every polarized part with the preview without opening KiCad.

Run with KiCad's Python (has pcbnew), on a COPY of the board:
  "<KiCad>\bin\python.exe" pin1_dir.py <board folder | board.kicad_pcb> <T|B> [ref ...]

- Bottom side (B): JLC's viewer mirrors about the X axis, the script mirrors the same way.
- No ref given: prints every D, U, Q, P, X, J, SW and polarized capacitor (footprint name contains CP_, Tantalum, _Elec, CASE-).
- Last column "CHECK": a diode / LED whose pad 1 carries pin name A or +. Most diode footprints number pad 1 = cathode
  and draw the silkscreen bar at pad 1; with a symbol numbering pin 1 = anode, silkscreen and CPL show the polarity
  reversed relative to the circuit. Compare with the schematic.
"""
import glob
import os
import re
import sys

import pcbnew

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if len(sys.argv) < 3 or sys.argv[2] not in ("T", "B"):
    sys.exit(__doc__)
src = sys.argv[1]
path = src if src.endswith(".kicad_pcb") else sorted(glob.glob(os.path.join(src, "*.kicad_pcb")))[0]
b = pcbnew.LoadBoard(path)
side, want = sys.argv[2], set(sys.argv[3:])
mm = pcbnew.ToMM
POLAR_FP = re.compile(r"CP_|tantal|_elec|CASE-[A-E]", re.I)


def where(dx, dy):
    s = ""
    if abs(dy) > 0.15:
        s += "top" if dy < 0 else "bottom"
    if abs(dx) > 0.15:
        s += ("-" if s else "") + ("right" if dx > 0 else "left")
    return s or "centre"


rows = []
for fp in b.GetFootprints():
    ref = fp.GetReference()
    if fp.IsFlipped() != (side == "B"):
        continue
    name = fp.GetFPID().GetUniStringLibItemName()
    if want:
        if ref not in want:
            continue
    elif not (re.match(r"^(D|U|P|Q|X|J|SW)\d+$", ref) or POLAR_FP.search(name)):
        continue
    pads = [p for p in fp.Pads() if p.GetNumber()]
    if len(pads) < 2:
        continue
    cx = sum(p.GetPosition().x for p in pads) / len(pads)
    cy = sum(p.GetPosition().y for p in pads) / len(pads)
    out, flag = [], ""
    for p in pads:
        n, fn = p.GetNumber(), p.GetPinFunction()
        base = fn.split("_")[0]  # libraries imported from Altium name pins like "K_1", "A_2"
        if n == "1" or base in ("K", "A", "+", "-", "C") or len(pads) == 2:
            dx, dy = mm(p.GetPosition().x - cx), mm(p.GetPosition().y - cy)
            if side == "B":
                dx = -dx
            out.append("%s[%s]%s:%s" % (n, fn, p.GetNet().GetDisplayNetname().split("/")[-1], where(dx, dy)))
            if n == "1" and base in ("A", "+") and re.match(r"^D\d+$", ref):
                flag = "CHECK: pad 1 = anode"
    rows.append((ref, fp.GetValue()[:22], "%g" % fp.GetOrientationDegrees(), " | ".join(sorted(set(out))), flag))
rows.sort(key=lambda x: (re.match(r"[A-Za-z]+", x[0]).group(0), int(re.search(r"\d+", x[0]).group(0))))
print("%s, side %s, %d parts. Directions as seen on the JLC viewer screen." % (os.path.basename(path), side, len(rows)))
for r in rows:
    print("%-6s %-22s %5s°  %s  %s" % r)
