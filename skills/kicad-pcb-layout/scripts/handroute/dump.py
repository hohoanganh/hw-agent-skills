# Dump pads / tracks / vias / filled zones to JSON for view.py and drc_sum.py. Run with KiCad's Python.
# python dump.py <board.kicad_pcb> <dump.json>   (mm, origin at the bottom-left of the board, y up)
import sys, json, pcbnew
b = pcbnew.LoadBoard(sys.argv[1])
bb = b.GetBoardEdgesBoundingBox()
X0 = pcbnew.ToMM(bb.GetX()); Y1 = pcbnew.ToMM(bb.GetBottom())
mm = pcbnew.ToMM
P = lambda q: (round(mm(q.x) - X0, 3), round(Y1 - mm(q.y), 3))
L = {pcbnew.F_Cu: 'F', pcbnew.B_Cu: 'B', pcbnew.In1_Cu: '1', pcbnew.In2_Cu: '2'}
out = {'pads': [], 'tracks': [], 'vias': [], 'fp': [], 'zones': [],
       'origin': [X0, Y1], 'size': [mm(bb.GetWidth()), mm(bb.GetHeight())]}
for f in b.GetFootprints():
    out['fp'].append([f.GetReference()] + list(P(f.GetPosition())) + [f.IsFlipped()])
    for p in f.Pads():
        r = p.GetBoundingBox()
        ls = [L[l] for l in p.GetLayerSet().CuStack() if l in L]
        out['pads'].append({'ref': f.GetReference(), 'n': p.GetNumber(), 'net': p.GetNetname(),
                            'x0': round(mm(r.GetX()) - X0, 3), 'x1': round(mm(r.GetRight()) - X0, 3),
                            'y0': round(Y1 - mm(r.GetBottom()), 3), 'y1': round(Y1 - mm(r.GetY()), 3),
                            'th': p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH, 'lay': ls,
                            'round': p.GetShape() in (pcbnew.PAD_SHAPE_CIRCLE, pcbnew.PAD_SHAPE_OVAL)})
for t in b.GetTracks():
    if t.GetClass() == 'PCB_VIA':
        out['vias'].append(list(P(t.GetPosition())) + [mm(t.GetWidth(pcbnew.F_Cu)), t.GetNetname()])
    else:
        out['tracks'].append(list(P(t.GetStart())) + list(P(t.GetEnd())) + [mm(t.GetWidth()), L.get(t.GetLayer(), '?'), t.GetNetname()])
for z in b.Zones():
    if z.GetIsRuleArea(): continue
    for l in z.GetLayerSet().CuStack():
        if l not in L: continue
        poly = z.GetFilledPolysList(l)
        for i in range(poly.OutlineCount()):
            o = poly.Outline(i)
            out['zones'].append({'lay': L[l], 'net': z.GetNetname(), 'pts': [P(o.CPoint(k)) for k in range(o.PointCount())]})
json.dump(out, open(sys.argv[2], 'w'))
