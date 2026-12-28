"""Export copper, vias, pads, parts and stack-up of a KiCad board for pdn_sim.py.

Run with KiCad's own Python (it needs pcbnew), on a copy of the board:
    <KiCad>/bin/python.exe pdn_export.py board.kicad_pcb copper.json [--nets +3V3,GND,...]

Without --nets it exports every net that owns a filled zone. Zones are read as they are filled in the file:
refill and save the copy first (kicad-cli pcb drc --refill-zones --save-board).
Coordinates: mm, x from the left board edge, y from the bottom edge upward.
"""
import json
import re
import sys

import pcbnew


def stackup(path, n):
    """[(name, z_mid_mm, thickness_mm)] of the copper layers, top to bottom, from the physical stack-up."""
    text = open(path, encoding="utf-8").read()
    i = text.find("(stackup")
    out, z = [], 0.0
    if i >= 0:
        depth = 0
        for j in range(i, len(text)):
            depth += {"(": 1, ")": -1}.get(text[j], 0)
            if depth == 0:
                break
        for m in re.finditer(r'\(layer "([^"]+)"(.*?)(?=\(layer "|\Z)', text[i:j], re.S):
            kind = re.search(r'\(type "([^"]+)"', m[2])
            # a dielectric can hold several sub-layers, each with its own thickness
            t = sum(float(x) for x in re.findall(r"\(thickness ([\d.]+)", m[2]))
            if kind and kind[1] == "copper":
                out.append([m[1], z + t / 2, t])
                z += t
            elif out or (kind and kind[1] in ("core", "prepreg")):
                z += t
    if len(out) != n:
        print("WARNING: no usable stack-up in the board file, assuming 1.6 mm evenly spaced, 35 um copper")
        out = [["Cu%d" % (k + 1), 0.0175 + k * (1.53 / max(1, n - 1)), 0.035] for k in range(n)]
    return out


def main():
    path, dest = sys.argv[1:3]
    board = pcbnew.LoadBoard(path)
    mm = pcbnew.ToMM
    edge = board.GetBoardEdgesBoundingBox()
    pt = lambda p: [round(mm(p.x - edge.GetLeft()), 5), round(mm(edge.GetBottom() - p.y), 5)]
    layers = list(board.GetEnabledLayers().CuStack())
    index = {l: k for k, l in enumerate(layers)}
    if "--nets" in sys.argv:
        names = sys.argv[sys.argv.index("--nets") + 1].split(",")
    else:
        names = sorted({z.GetNetname() for z in board.Zones() if not z.GetIsRuleArea() and z.GetNetname()})
    nets = {n: dict(poly=[], trk=[], via=[], pad=[]) for n in names}
    for z in board.Zones():
        if z.GetIsRuleArea() or z.GetNetname() not in nets:
            continue
        for l in z.GetLayerSet().Seq():
            if l in index:
                fill = z.GetFilledPolysList(l)
                for i in range(fill.OutlineCount()):
                    o = fill.Outline(i)
                    nets[z.GetNetname()]["poly"].append([index[l], [pt(o.CPoint(k)) for k in range(o.PointCount())]])
    for d in board.GetDrawings():  # filled copper shapes that carry a net
        n = d.GetNetname() if hasattr(d, "GetNetname") else ""
        if n in nets and d.GetLayer() in index and hasattr(d, "TransformShapeToPolygon"):
            s = pcbnew.SHAPE_POLY_SET()
            d.TransformShapeToPolygon(s, d.GetLayer(), 0, 2000, pcbnew.ERROR_INSIDE)
            for i in range(s.OutlineCount()):
                o = s.Outline(i)
                nets[n]["poly"].append([index[d.GetLayer()], [pt(o.CPoint(k)) for k in range(o.PointCount())]])
    for t in board.GetTracks():
        n = t.GetNetname()
        if n not in nets:
            continue
        if t.Type() == pcbnew.PCB_VIA_T:
            nets[n]["via"].append(pt(t.GetPosition()) + [mm(t.GetWidth(layers[0])), mm(t.GetDrillValue())])
        else:
            nets[n]["trk"].append([index[t.GetLayer()]] + pt(t.GetStart()) + pt(t.GetEnd()) + [mm(t.GetWidth())])
    parts = {}
    for f in board.GetFootprints():
        parts[f.GetReference()] = dict(value=f.GetValue(), footprint=f.GetFPID().GetLibItemName().wx_str()
                                       if hasattr(f.GetFPID().GetLibItemName(), "wx_str") else str(f.GetFPID().GetLibItemName()),
                                       dnp=bool(f.IsDNP()))
        for p in f.Pads():
            n = p.GetNetname()
            if n not in nets:
                continue
            for l in layers:
                if p.IsOnLayer(l):
                    s = pcbnew.SHAPE_POLY_SET()
                    p.TransformShapeToPolygon(s, l, 0, 2000, pcbnew.ERROR_INSIDE)
                    if not s.OutlineCount():
                        continue
                    o = s.Outline(0)
                    drill = mm(p.GetDrillSizeX()) if p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH else 0
                    nets[n]["pad"].append([f.GetReference() + "." + p.GetNumber(), index[l],
                                           [pt(o.CPoint(k)) for k in range(o.PointCount())], pt(p.GetPosition()), drill])
    size = [mm(edge.GetWidth()), mm(edge.GetHeight())]
    json.dump(dict(size=size, stack=stackup(path, len(layers)), nets=nets, parts=parts), open(dest, "w"))
    print("board %.2f x %.2f mm, %d copper layers, %d nets" % (*size, len(layers), len(nets)))
    for n, o in nets.items():
        if not any(o.values()):
            print("WARNING: net %r has no copper on this board (name wrong?)" % n)


main()
