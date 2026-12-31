# -*- coding: utf-8 -*-
"""Copper left under chosen parts on every layer, and the smallest gap of chosen nets to foreign copper on every layer.
Read only. Made for two questions DRC does not answer:
  - is the ground plane still whole under the inductors of the switching regulators (it should be), and
  - is the copper really gone under a discrete Ethernet transformer, on every layer (it should be)?

  <KiCad python> copper_under.py board.kicad_pcb --refs L1,L3 [--nets E_GND,CHASSIS] [--json out.json]

Per part    zone fill inside the box around its pads, in % of that box, per copper layer, with the nets that make it up.
            Tracks are not counted in the percentage: they are listed by net, a supply or signal of another circuit crossing
            under a transformer is a question of its own
Per net     smallest distance from its tracks and vias to zone fill of any other net, per layer. Pads are left out: the gap
            between two pads of one part is fixed by the part. Give the shield / earth side of the connector here

Fills are read from the file: run it on a copy refilled by `kicad-cli pcb drc --refill-zones --save-board`.
"""
import argparse
import collections
import json
import sys

import pcbnew

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument('board')
ap.add_argument('--refs', default='', help='comma list of parts, e.g. L1,L3')
ap.add_argument('--nets', default='', help='comma list, full or short net names')
ap.add_argument('--json')
A = ap.parse_args()
if not (A.refs or A.nets):
    ap.error('give --refs, --nets or both')

b = pcbnew.LoadBoard(A.board)
mm = pcbnew.ToMM
SHORT = lambda n: n.replace('{slash}', '/').split('/')[-1]
CU = list(b.GetEnabledLayers().CuStack())
NAME = {l: b.GetLayerName(l) for l in CU}
ERR = pcbnew.FromMM(0.002)

fills = collections.defaultdict(list)                          # layer -> [(net, poly)]
for z in b.Zones():
    if z.GetIsRuleArea():
        continue
    for l in z.GetLayerSet().CuStack():
        if z.HasFilledPolysForLayer(l) and z.GetFilledPolysList(l).OutlineCount():
            fills[l].append((z.GetNetname(), z.GetFilledPolysList(l)))
if not fills:
    sys.exit('no filled zone in this file: refill the zones of the copy first')
tracks = list(b.GetTracks())
out = {'parts': {}, 'nets': {}}

for ref in [r.strip() for r in A.refs.split(',') if r.strip()]:
    f = b.FindFootprintByReference(ref)
    if not f or not f.Pads():
        sys.exit('no such part, or a part without pads: ' + ref)
    r = f.Pads()[0].GetBoundingBox()
    for p in f.Pads():
        r.Merge(p.GetBoundingBox())
    area = r.GetWidth() * r.GetHeight()
    own = {p.GetNetname() for p in f.Pads()}
    print(f'\n{ref}  box {mm(r.GetWidth()):.2f} x {mm(r.GetHeight()):.2f} mm, part on {NAME[f.GetLayer()]}')
    out['parts'][ref] = {}
    for l in CU:
        by = collections.Counter()
        for n, poly in fills[l]:
            c = pcbnew.SHAPE_POLY_SET()
            c.NewOutline()
            for x, y in ((r.GetLeft(), r.GetTop()), (r.GetRight(), r.GetTop()), (r.GetRight(), r.GetBottom()), (r.GetLeft(), r.GetBottom())):
                c.Append(int(x), int(y))
            c.BooleanIntersection(poly)
            if c.OutlineCount():
                by[SHORT(n)] += c.Area()
        pct = {n: round(100 * a / area, 1) for n, a in by.items() if 100 * a / area >= 0.05}
        cross = sorted({SHORT(t.GetNetname()) for t in tracks if t.Type() != pcbnew.PCB_VIA_T and t.GetLayer() == l
                        and t.GetNetname() not in own and t.GetEffectiveShape().Collide(pcbnew.SHAPE_RECT(r.GetPosition(), r.GetWidth(), r.GetHeight()), 0)})
        total = round(sum(pct.values()), 1)
        out['parts'][ref][NAME[l]] = {'percent': total, 'nets': pct, 'other_tracks': cross}
        print(f'   {NAME[l]:10} {total:5.1f} %  ' + ', '.join(f'{n} {v}' for n, v in sorted(pct.items(), key=lambda x: -x[1]))
              + (('   | tracks of other nets: ' + ', '.join(cross)) if cross else ''))

known = {t.GetNetname() for t in tracks}
for want in [n.strip() for n in A.nets.split(',') if n.strip()]:
    names = {n for n in known if n == want or SHORT(n) == want}
    if not names:
        sys.exit('no track or via on net: ' + want)
    print(f'\n{want}  smallest gap from tracks and vias to fill of other nets')
    out['nets'][want] = {}
    for l in CU:
        items = [t for t in tracks if t.GetNetname() in names and t.IsOnLayer(l)]
        best = None
        for t in items:
            s = t.GetEffectiveShape(l)
            for n, poly in fills[l]:
                if n in names:
                    continue
                lo, hi = 0, pcbnew.FromMM(5)                    # Collide() answers yes or no: halve the interval
                if best is not None:
                    hi = best[0]
                if not poly.Collide(s, hi):
                    continue
                while hi - lo > ERR:
                    m = (lo + hi) // 2
                    lo, hi = (lo, m) if poly.Collide(s, m) else (m, hi)
                best = (hi, SHORT(n))
        out['nets'][want][NAME[l]] = None if not best else {'gap_mm': round(mm(best[0]), 3), 'to': best[1]}
        print(f'   {NAME[l]:10} ' + ('no copper of this net' if not items else '> 5 mm' if not best else f'{mm(best[0]):.3f} mm to {best[1]}'))

if A.json:
    json.dump(out, open(A.json, 'w', encoding='utf-8'), indent=1)
