r"""Via statistics of a board, pointing out the vias that fall into JLC's extra-cost tier (field "Min via hole size/diameter").

Run with KiCad's Python (has pcbnew), on a COPY of the board:
  "<KiCad>\bin\python.exe" via_fee.py <board folder | board.kicad_pcb>

Rules (copied from the tooltip on the JLC quote page, 04/12/2026 - if the page changes, update them here):
- via diameter at least 0.1 mm larger than the hole (0.15 mm recommended);
- hole >= 0.3 mm and diameter >= 0.4 mm: no extra cost;
- hole < 0.3 mm and diameter <= 0.4 mm: extra cost;
- multilayer board, diameter >= 0.45 mm: a 0.2 - 0.25 mm hole also costs nothing extra.
"""
import collections
import glob
import os
import sys

import pcbnew

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
src = sys.argv[1]
path = src if src.endswith(".kicad_pcb") else sorted(glob.glob(os.path.join(src, "*.kicad_pcb")))[0]
b = pcbnew.LoadBoard(path)
mm = pcbnew.ToMM
bb = b.GetBoardEdgesBoundingBox()
nlayers = b.GetCopperLayerCount()
pads = [(p, fp) for fp in b.GetFootprints() for p in fp.Pads()]
hist, small = collections.Counter(), []
for t in b.GetTracks():
    if t.Type() != pcbnew.PCB_VIA_T:
        continue
    dia, drill = round(mm(t.GetWidth(pcbnew.F_Cu)), 3), round(mm(t.GetDrillValue()), 3)
    hist[(dia, drill)] += 1
    if drill < 0.2995 or dia - drill < 0.0995:
        small.append((t, dia, drill))
print("%s: %d copper layers, %d vias" % (os.path.basename(path), nlayers, sum(hist.values())))
for (dia, drill), n in sorted(hist.items(), key=lambda kv: -kv[1]):
    print("  %.2f / %.2f mm x %d" % (dia, drill, n))
fee = 0
for t, dia, drill in small:
    if dia - drill < 0.0995:
        verdict = "ERROR: annular ring below 0.05 mm"
    elif dia <= 0.4005:
        verdict, fee = "EXTRA COST", fee + 1
    elif dia >= 0.4495 and nlayers > 2:
        verdict = "no extra cost (multilayer board, diameter >= 0.45)"
    else:
        verdict = "see the tooltip on the JLC page (2-layer board or diameter 0.40 - 0.45)"
    x, y = t.GetPosition().x, t.GetPosition().y
    near = min(pads, key=lambda q: (q[0].GetPosition().x - x) ** 2 + (q[0].GetPosition().y - y) ** 2)
    print("  via %.2f / %.2f  net %s  from bottom-left corner (%.2f; %.2f)  near %s.%s  -> %s"
          % (dia, drill, t.GetNet().GetDisplayNetname(), mm(x - bb.GetLeft()), mm(bb.GetBottom() - y),
             near[1].GetReference(), near[0].GetNumber(), verdict))
if not small:
    print("  Every via hole >= 0.3 mm: select 0.3 mm in the Min via hole field, no surcharge.")
elif not fee:
    print("  Some via holes are below 0.3 mm, but none falls into the extra-cost tier.")
