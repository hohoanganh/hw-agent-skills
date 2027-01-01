# -*- coding: utf-8 -*-
"""Exposed pad of an SoC: what carries its heat away now, and the copper of the board for pad_heat.py. Read only.

  <KiCad python> pad_heat_export.py board.kicad_pcb --ref U2 --json copper.json [--via 0.6/0.3] [--pitch 1.05]

Prints   exposed pad and its net, vias inside it, fill under it per copper layer, tracks that cut that copper,
         parts close to the chip on both sides (room for a heat sink or a gap pad), screw holes and their nets,
         and the places where one more via of that size fits without moving anything. Nothing is written to the board.
A new via still punches a hole in the rail planes it passes: compare the drop and impedance of those rails afterwards.

A font named in the board but missing on the PC can leave LoadBoard waiting without a message: delete that (face ...) in the copy.
Fills are read from the file: run it on a copy refilled by `kicad-cli pcb drc --refill-zones --save-board`.
Coordinates: mm from the top left corner of the board outline, y down.
"""
import argparse
import collections
import json
import math
import re
import sys

import pcbnew

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument('board')
ap.add_argument('--ref', required=True, help='the chip, e.g. U2')
ap.add_argument('--json', required=True, help='output for pad_heat.py')
ap.add_argument('--via', default='0.6/0.3', help='size/drill of a via to look for room for')
ap.add_argument('--pitch', type=float, default=1.05, help='smallest distance to the next via of the pad, mm')
ap.add_argument('--gap', type=float, default=0.2, help='distance to copper of other nets, mm')
ap.add_argument('--near', type=float, default=2.0, help='list parts within this distance of the body, mm')
A = ap.parse_args()

b = pcbnew.LoadBoard(A.board)
mm, F = pcbnew.ToMM, pcbnew.FromMM
bb = b.GetBoardEdgesBoundingBox()
ox, oy = bb.GetX(), bb.GetY()
R = lambda p: (round(mm(p.x - ox), 3), round(mm(p.y - oy), 3))
CU = list(b.GetEnabledLayers().CuStack())
NAME = {l: b.GetLayerName(l) for l in CU}
STD = {l: b.GetStandardLayerName(l) for l in CU}
SHORT = lambda n: n.replace('{slash}', '/').split('/')[-1]
VIA = pcbnew.PCB_VIA_T


def stackup():
    """copper thickness per layer and dielectric between neighbours, mm"""
    text = open(A.board, encoding='utf-8').read()
    i = text.find('(stackup')
    cu, di, cur = [], [], 0.0
    if i >= 0:
        depth = 0
        for j in range(i, len(text)):
            depth += {'(': 1, ')': -1}.get(text[j], 0)
            if depth == 0:
                break
        for m in re.finditer(r'\(layer "([^"]+)"(.*?)(?=\(layer "|\Z)', text[i:j], re.S):
            t = sum(float(x) for x in re.findall(r'\(thickness ([\d.]+)', m[2]))
            if m[1].endswith('.Cu'):
                if cu:
                    di.append(cur)
                cu.append(t)
                cur = 0.0
            elif 'Mask' not in m[1]:
                cur += t
    if len(cu) != len(CU) or not all(cu) or not all(di):
        print('WARNING: no complete physical stack-up in the file: 35 um copper and equal dielectrics assumed')
        cu = [0.035] * len(CU)
        di = [(mm(b.GetDesignSettings().GetBoardThickness()) - sum(cu)) / (len(CU) - 1)] * (len(CU) - 1)
    return cu, di


def polys(s):
    out = []
    for i in range(s.OutlineCount()):
        ring = lambda c: [R(c.CPoint(k)) for k in range(c.PointCount())]
        out.append([ring(s.Outline(i)), [ring(s.Hole(i, h)) for h in range(s.HoleCount(i))]])
    return out


def box(x0, y0, x1, y1):
    q = pcbnew.SHAPE_POLY_SET()
    q.NewOutline()
    for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
        q.Append(int(x), int(y))
    return q


u = b.FindFootprintByReference(A.ref)
if not u or not u.Pads():
    sys.exit('no such part, or a part without pads: ' + A.ref)
side = pcbnew.B_Cu if u.IsFlipped() else pcbnew.F_Cu
far = pcbnew.F_Cu if u.IsFlipped() else pcbnew.B_Cu
size = lambda p: p.GetBoundingBox().GetWidth() * p.GetBoundingBox().GetHeight()
ep = max(u.Pads(), key=size)
if size(ep) < 5 * sorted(size(p) for p in u.Pads())[len(u.Pads()) // 2]:
    sys.exit(f'{A.ref} has no pad that stands out: no exposed pad to check')
e = ep.GetBoundingBox()
E = (*R(e.GetPosition()), *R(e.GetEnd()))
net = ep.GetNetname()
print(f'{A.ref} {u.GetValue()} on {NAME[side]}: exposed pad {ep.GetNumber()} on {SHORT(net)}, {E[2]-E[0]:.2f} x {E[3]-E[1]:.2f} mm at {E}')

tracks = list(b.GetTracks())
vias = [t for t in tracks if t.Type() == VIA]
inside = [v for v in vias if v.GetNetname() == net and e.Contains(v.GetPosition())]
# thermal vias are also drawn as plated pads: in the chip's own footprint, or as one-pad "stitching via" footprints
holes = [p for f in b.GetFootprints() for p in f.Pads()
         if p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH and p.GetNetname() == net and e.Contains(p.GetPosition())]
HOLE = {p.m_Uuid.AsString() for p in holes}
sizes = collections.Counter(f'{mm(v.GetWidth(side)):.2f}/{mm(v.GetDrillValue()):.2f}' for v in inside)
print(f'vias inside the pad: {len(inside)} {dict(sizes)}' + (f', plus {len(holes)} drawn as plated pads' if holes else ''))

fills = collections.defaultdict(list)
for z in b.Zones():
    if not z.GetIsRuleArea():
        for l in z.GetLayerSet().CuStack():
            if z.HasFilledPolysForLayer(l) and z.GetFilledPolysList(l).OutlineCount():
                fills[l].append((z.GetNetname(), z.GetFilledPolysList(l)))
if not fills:
    sys.exit('no filled zone in this file: refill the zones of the copy first')
print('under the pad, % of its area:')
for l in CU:
    by = collections.Counter()
    for n, poly in fills[l]:
        c = box(e.GetLeft(), e.GetTop(), e.GetRight(), e.GetBottom())
        c.BooleanIntersection(poly)
        if c.OutlineCount():
            by[SHORT(n)] += 100 * c.Area() / size(ep)
    cut = sorted({SHORT(t.GetNetname()) for t in tracks if t.Type() != VIA and t.GetLayer() == l and t.GetNetname() != net
                  and t.GetEffectiveShape().Collide(pcbnew.SHAPE_RECT(e.GetPosition(), e.GetWidth(), e.GetHeight()), 0)})
    print(f'   {NAME[l]:8} ' + (', '.join(f'{n} {v:.0f}' for n, v in by.most_common() if v >= .5) or ('the pad itself' if l == side else 'nothing'))
          + ('   | cut by tracks: ' + ', '.join(cut) if cut else ''))

body = u.GetBoundingBox(False)
body.Inflate(F(A.near))
lone_hole = lambda f: len(f.Pads()) == 1 and f.Pads()[0].GetAttribute() == pcbnew.PAD_ATTRIB_PTH      # stitching via, screw hole
for l in (side, far):
    who = [f'{f.GetReference()} ({f.GetValue()})' for f in b.GetFootprints()
           if f.GetReference() != A.ref and f.Pads() and not lone_hole(f)
           and f.IsFlipped() == (l == pcbnew.B_Cu) and f.GetBoundingBox(False).Intersects(body)]
    print(f'parts within {A.near} mm of the body on {NAME[l]}: ' + (', '.join(who) or 'none'))
posts = {}
for f in b.GetFootprints():
    for p in f.Pads():
        if mm(p.GetDrillSize().x) >= 1.9 and p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH and len(f.Pads()) == 1:
            posts[f.GetReference()] = [*R(p.GetPosition()), round(mm(p.GetBoundingBox().GetWidth()), 2)]
            print(f'screw hole {f.GetReference()} {posts[f.GetReference()][:2]} on {SHORT(p.GetNetname()) or "no net"}')

# room for more vias: clear of foreign tracks, vias and pads on every layer, clear of parts on the far side
D, H = (float(x) for x in A.via.split('/'))
obs = [(t.GetEffectiveShape(), t.GetNetname()) for t in tracks if t.Type() != VIA and t.GetNetname() != net]
pads = [p.GetEffectiveShape(l) for f in b.GetFootprints() for l in (pcbnew.F_Cu, pcbnew.B_Cu) for p in f.Pads()
        if p.IsOnLayer(l) and p.m_Uuid != ep.m_Uuid and p.m_Uuid.AsString() not in HOLE]
near = u.GetBoundingBox(False)
near.Inflate(F(5))
obs = [o for o in obs if o[0].BBox().Intersects(near)]
pads = [p for p in pads if p.BBox().Intersects(near)]
allv = [(R(v.GetPosition()), mm(v.GetWidth(side)) / 2, v.GetNetname()) for v in vias] + [(R(p.GetPosition()), mm(p.GetSizeX()) / 2, net) for p in holes]
own = [p for p, r, n in allv if n == net and E[0] - 2 < p[0] < E[2] + 2 and E[1] - 2 < p[1] < E[3] + 2]
cand = []
m = D / 2 + .1
for i in range(int((E[2] - E[0] - 2 * m) / .05) + 1):
    for j in range(int((E[3] - E[1] - 2 * m) / .05) + 1):
        x, y = round(E[0] + m + i * .05, 2), round(E[1] + m + j * .05, 2)
        if any(math.dist(p, (x, y)) < (A.pitch if n == net else r + D / 2 + A.gap) for p, r, n in allv):
            continue
        s = pcbnew.SHAPE_CIRCLE(pcbnew.VECTOR2I(F(x) + ox, F(y) + oy), F(D / 2))
        if not any(o[0].Collide(s, F(A.gap)) for o in obs) and not any(o.Collide(s, F(A.gap)) for o in pads):
            cand.append((x, y))
add = []
while cand:
    c = max(cand, key=lambda q: min((math.dist(q, p) for p in own + add), default=9))
    add.append(c)
    cand = [q for q in cand if math.dist(q, c) >= A.pitch]
print(f'room for {len(add)} more vias {A.via} without moving anything: ' + (', '.join(map(str, add)) or '-'))

cu, di = stackup()
o = pcbnew.SHAPE_POLY_SET()
b.GetBoardPolygonOutlines(o, False)
out = dict(ref=A.ref, ep=E, side=CU.index(side), layers=[NAME[l] for l in CU], cu_mm=cu, di_mm=di, w=mm(bb.GetWidth()), h=mm(bb.GetHeight()),
           outline=polys(o), zones=[], lines=[], pads=[], posts=posts, new_vias=[[*c, H] for c in add],
           barrels=[[*R(v.GetPosition()), mm(v.GetDrillValue()), mm(v.GetWidth(side)), CU.index(v.TopLayer()), CU.index(v.BottomLayer()),
                     int(v in inside)] for v in vias])
for k, l in enumerate(CU):
    out['zones'] += [[k, p] for n, s in fills[l] for p in polys(s)]
    out['lines'] += [[k, *R(t.GetStart()), *R(t.GetEnd()), mm(t.GetWidth())] for t in tracks if t.Type() != VIA and t.GetLayer() == l]
    for f in b.GetFootprints():
        for p in f.Pads():
            if p.IsOnLayer(l):
                s = pcbnew.SHAPE_POLY_SET()
                p.TransformShapeToPolygon(s, l, 0, F(.01), pcbnew.ERROR_INSIDE)
                out['pads'] += [[k, q] for q in polys(s)]
for f in b.GetFootprints():
    for p in f.Pads():
        if p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH:
            out['barrels'].append([*R(p.GetPosition()), mm(p.GetDrillSize().x), 0, 0, len(CU) - 1, int(p.m_Uuid.AsString() in HOLE)])
json.dump(out, open(A.json, 'w', encoding='utf-8'))
print('->', A.json)
